"""Scripted trusted broker and per-episode controller adapter.

Fact IDs, eligibility traces and receipt resolution remain in BrokerState, which
must stay in the trusted controller/evaluator boundary. Adapter results include a
trusted disclosure count; only their text/receipt projection may enter Observation.
No runtime evaluator import.
Mapping adapters here reflect D1's current provisional source contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
import hashlib
import json
from typing import Any, Mapping, Sequence

from reqsim.matcher import BM25Matcher, KeywordMatcher, MatchDocument, Matcher, MatcherConfig
from .redirect import public_redirect
from .rules import DisclosureRule, eligibility


CLARIFICATION = "Please ask about one specific topic in this role's public responsibilities."
ONE_TOPIC = "Please ask one topic at a time; a question can disclose at most two facts."
UNAVAILABLE = "No further information is available from this role for that question at this turn."


@dataclass(frozen=True)
class ScriptedFact:
    fact_id: str
    owner_role: str
    text: str
    topic_tags: tuple[str, ...]
    trigger_examples: tuple[str, ...]
    rule: DisclosureRule = DisclosureRule()
    distractor: bool = False

    def __post_init__(self) -> None:
        if any(not isinstance(v, str) or not v for v in (self.fact_id, self.owner_role, self.text)):
            raise ValueError("fact ID, owner and authored text must be nonempty strings")
        if any(not isinstance(v, str) or not v for v in (*self.topic_tags, *self.trigger_examples)):
            raise ValueError("topics and trigger examples must contain nonempty strings")
        if type(self.distractor) is not bool:
            raise ValueError("distractor must be boolean")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ScriptedFact:
        """Explicit adapter, not a replacement for D1 strict ScenarioSpec validation."""
        if "role_id" in value or "reveal_rule" in value:
            return cls.from_evaluator_mapping(value)
        rule = value.get("rule", {"kind": "direct"})
        if not isinstance(rule, Mapping):
            raise ValueError("fact rule must be an object")
        return cls(value["fact_id"], value["owner_role"], value["text"],
                   tuple(value["topic_tags"]), tuple(value["trigger_examples"]),
                   DisclosureRule(**dict(rule)), value.get("distractor", False))

    @classmethod
    def from_evaluator_mapping(cls, value: Mapping[str, Any]) -> ScriptedFact:
        """Convert one already validated D1 Fact without importing the evaluator.

        Reject mixed/unknown keys and kind-specific fields rather than guessing
        which private rule the author intended. Cross-fact references are checked
        by StakeholderBroker after the complete corpus is supplied.
        """
        expected = {"fact_id", "role_id", "text", "full_text", "topic_tags",
                    "trigger_examples", "reveal_rule"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("D1 fact requires exactly the declared Fact fields")
        if not isinstance(value["full_text"], str) or not value["full_text"]:
            raise ValueError("D1 full_text must be nonempty")
        raw_rule = value["reveal_rule"]
        if not isinstance(raw_rule, Mapping) or set(raw_rule) - {
            "kind", "after_turn", "requires_fact_id", "precedence_role"
        } or "kind" not in raw_rule:
            raise ValueError("D1 reveal_rule has missing or unknown fields")
        kind = raw_rule["kind"]
        after_turn = raw_rule.get("after_turn", 0)
        dependency = raw_rule.get("requires_fact_id")
        precedence_role = raw_rule.get("precedence_role")
        if type(after_turn) is not int or not 0 <= after_turn <= 30:
            raise ValueError("D1 after_turn must be a logical turn from 0 to 30")
        if not isinstance(kind, str) or kind not in {"direct", "follow_up", "available_after", "conflict", "distractor"}:
            raise ValueError("unknown D1 reveal kind")
        if kind == "follow_up":
            if not isinstance(dependency, str) or not dependency:
                raise ValueError("follow_up requires a fact ID")
        elif dependency is not None:
            raise ValueError("only follow_up may require a fact ID")
        if kind == "available_after":
            if after_turn < 1:
                raise ValueError("available_after requires a positive turn")
        elif after_turn != 0:
            raise ValueError("only available_after may set after_turn")
        if kind == "conflict":
            if not isinstance(precedence_role, str) or not precedence_role:
                raise ValueError("conflict requires a public precedence role")
        elif precedence_role is not None:
            raise ValueError("only conflict may set precedence_role")
        for field_name in ("topic_tags", "trigger_examples"):
            items = value[field_name]
            if not isinstance(items, (list, tuple)) or not items or any(
                not isinstance(item, str) or not item for item in items
            ):
                raise ValueError(f"D1 {field_name} must be a string list")
        if len(value["trigger_examples"]) < 3:
            raise ValueError("D1 fact requires at least three trigger examples")
        rule = DisclosureRule(
            kind={"follow_up": "followup", "available_after": "timed"}.get(kind, kind),
            available_after_turn=after_turn, requires_fact_id=dependency,
            precedence_role=precedence_role,
        )
        return cls(value["fact_id"], value["role_id"], value["text"],
                   tuple(value["topic_tags"]), tuple(value["trigger_examples"]),
                   rule, kind == "distractor")


@dataclass
class BrokerState:
    """Private per-episode memory; never serialize this into the public observation."""

    episode_id: str
    ask_count: int = 0
    last_turn: int = -1
    prior_matches: dict[str, int] = field(default_factory=dict)
    disclosed: set[str] = field(default_factory=set)
    receipt_facts: dict[str, str] = field(default_factory=dict)
    private_events: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.episode_id, str) or not self.episode_id:
            raise ValueError("trusted episode scope must be nonempty")


class StakeholderBroker:
    def __init__(self, facts: Sequence[ScriptedFact], public_role_topics: Mapping[str, Sequence[str]],
                 public_policies: Mapping[str, str] | None = None,
                 config: MatcherConfig | None = None, baseline: str = "bm25"):
        self.config = config or MatcherConfig()
        self.role_topics = {role: tuple(topics) for role, topics in public_role_topics.items()}
        self.policies = dict(public_policies or {})
        self.facts = {fact.fact_id: fact for fact in facts}
        if len(self.facts) != len(facts):
            raise ValueError("duplicate fact IDs")
        if any(f.owner_role not in self.role_topics for f in facts):
            raise ValueError("every fact owner must exist in the public roster")
        if any(f.rule.kind == "conflict" and
               (f.rule.precedence_role or f.rule.policy_id) not in self.policies for f in facts):
            raise ValueError("conflict fact must cite an available public precedence rule")
        for fact in facts:
            dependency = fact.rule.requires_fact_id
            if dependency is not None and (dependency not in self.facts or dependency == fact.fact_id or
                                           self.facts[dependency].owner_role != fact.owner_role):
                raise ValueError("follow-up dependency must be a different same-owner fact")
            precedence = fact.rule.precedence_role
            if precedence is not None and precedence not in self.role_topics:
                raise ValueError("conflict precedence role must be public")
        for fact in facts:
            seen: set[str] = set()
            current: str | None = fact.fact_id
            while current is not None:
                if current in seen:
                    raise ValueError("cyclic follow-up dependency")
                seen.add(current)
                current = self.facts[current].rule.requires_fact_id
        documents = tuple(MatchDocument(f.fact_id, f.owner_role, f.topic_tags, f.trigger_examples) for f in facts)
        matchers = {"bm25": BM25Matcher, "keyword": KeywordMatcher}
        if baseline not in matchers:
            raise ValueError("unsupported matcher baseline")
        self.matcher: Matcher = matchers[baseline](documents, self.config)

    @classmethod
    def from_evaluator_facts(cls, fact_rows: Sequence[Mapping[str, Any]],
                             public_bundle: Mapping[str, Any],
                             config: MatcherConfig | None = None,
                             baseline: str = "bm25") -> StakeholderBroker:
        """Trusted D1 Fact/PublicBundle seam; inputs stay outside Observation.

        The single public policy is paired with each public role so a conflict
        can cite its explicit precedence_role. Role topics use only public
        responsibilities and field lexicons, never another owner's fact index.
        """
        if (not isinstance(public_bundle, Mapping) or
                set(public_bundle) != {"company_name", "roles", "fields", "policy"} or
                not isinstance(public_bundle["company_name"], str) or not public_bundle["company_name"] or
                not isinstance(public_bundle["policy"], str) or not public_bundle["policy"]):
            raise ValueError("D1 public bundle has missing or unknown fields")
        roles = public_bundle.get("roles")
        fields = public_bundle.get("fields")
        if not isinstance(roles, (list, tuple)) or not isinstance(fields, (list, tuple)):
            raise ValueError("D1 public bundle requires roles and fields")
        role_topics: dict[str, list[str]] = {}
        for role in roles:
            if not isinstance(role, Mapping) or set(role) != {"role_id", "responsibility"}:
                raise ValueError("D1 public role has unknown or missing fields")
            role_id, responsibility = role["role_id"], role["responsibility"]
            if not isinstance(role_id, str) or not role_id or role_id in role_topics or not isinstance(responsibility, str) or not responsibility:
                raise ValueError("D1 public role is missing or duplicated")
            role_topics[role_id] = [responsibility]
        if set(role_topics) != {"Operations", "Finance", "Support"}:
            raise ValueError("D1 public roster must contain the three declared roles")
        seen_refs: set[tuple[str, str]] = set()
        for field_row in fields:
            if not isinstance(field_row, Mapping) or set(field_row) != {"ref", "value_type", "owner", "lexicon"}:
                raise ValueError("D1 public field has unknown or missing fields")
            ref = field_row["ref"]
            if (not isinstance(ref, Mapping) or set(ref) != {"requirement_id", "clause"} or
                    any(not isinstance(ref[key], str) or not ref[key] for key in ("requirement_id", "clause"))):
                raise ValueError("D1 public field reference is invalid")
            ref_key = (ref["requirement_id"], ref["clause"])
            if ref_key in seen_refs:
                raise ValueError("D1 public field reference is duplicated")
            seen_refs.add(ref_key)
            owner, lexicon = field_row["owner"], field_row["lexicon"]
            if (field_row["value_type"] not in ("str", "int", "bool") or
                    not isinstance(owner, str) or owner not in role_topics or
                    not isinstance(lexicon, (list, tuple)) or not lexicon or any(
                not isinstance(item, str) or not item for item in lexicon
            )):
                raise ValueError("D1 public field owner or lexicon is invalid")
            role_topics[owner].extend(lexicon)
        facts = tuple(ScriptedFact.from_evaluator_mapping(row) for row in fact_rows)
        public_policies = {role: public_bundle["policy"] for role in role_topics}
        return cls(facts, role_topics, public_policies, config, baseline)

    def for_episode(self, opaque_episode_id: str) -> EpisodeBrokerAdapter:
        """Create a fresh trusted callable for one episode, with private memory.

        The ID must be an opaque episode scope, never a hidden scenario/fact ID.
        Do not reuse the adapter for a second episode or expose it as an agent tool.
        """
        return EpisodeBrokerAdapter(self, opaque_episode_id)

    def ask(self, role_id: str, text: str, logical_turn: int, state: BrokerState) -> dict[str, Any]:
        """Public-only reply. Controller owns caps, validation failures and access policy.

        All broker calls increment the private ask counter, including misroutes and
        invalid text. A fresh BrokerState is mandatory per isolated episode.
        """
        if type(logical_turn) is not int or logical_turn < 0 or logical_turn <= state.last_turn:
            raise ValueError("ask turns must be strictly increasing nonnegative integers")
        state.last_turn = logical_turn
        state.ask_count += 1
        private: dict[str, Any] = {"turn": logical_turn, "role_id": role_id,
                                   "question": text, "selected_fact_ids": [],
                                   "disclosed_fact_ids": [], "eligibility": {}, "redundant_fact_ids": []}

        def finish(status: str, reply: str, receipts: Sequence[str] = (), redirects: Sequence[str] = ()) -> dict[str, Any]:
            public = {"status": status, "text": reply, "receipt_ids": list(receipts), "redirect_roles": list(redirects)}
            private["status"] = status
            private["public_reply"] = deepcopy(public)
            state.private_events.append(private)
            return public

        if not isinstance(text, str) or not text.strip() or len(text) > self.config.max_question_chars:
            return finish("invalid_question", CLARIFICATION)
        if not isinstance(role_id, str) or role_id not in self.role_topics:
            return finish("unknown_role", "Choose a role from the public stakeholder roster.")
        selected = self.matcher.match(role_id, text)
        if selected.status == "too_many_topics":
            return finish("too_many_topics", ONE_TOPIC)
        private["selected_fact_ids"] = list(selected.fact_ids)
        if not selected.fact_ids:
            redirects = public_redirect(role_id, text, self.role_topics, self.config)
            if redirects:
                reply = "Consult these roles from the public role-topic map: " + json.dumps(list(redirects))
                return finish("redirect", reply, redirects=redirects)
            return finish("clarification", CLARIFICATION)
        replies: list[str] = []
        receipts: list[str] = []
        previously_disclosed = frozenset(state.disclosed)
        for fact_id in selected.fact_ids:
            fact = self.facts[fact_id]
            prior = state.prior_matches.get(fact_id, 0)
            reason = eligibility(fact.rule, logical_turn, prior, self.policies,
                                 previously_disclosed)
            state.prior_matches[fact_id] = prior + 1
            private["eligibility"][fact_id] = reason
            if reason != "eligible":
                continue
            if fact_id in state.disclosed:
                private["redundant_fact_ids"].append(fact_id)
            state.disclosed.add(fact_id)
            private["disclosed_fact_ids"].append(fact_id)
            # Public opaque receipt depends on public sequence positions only,
            # never on the fact ID, owner-private corpus, text or a secret value.
            material = json.dumps([state.episode_id, state.ask_count, len(receipts)], separators=(",", ":"))
            receipt = "r_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
            state.receipt_facts[receipt] = fact_id
            receipts.append(receipt)
            answer = fact.text
            if fact.rule.kind == "conflict":
                policy_id = fact.rule.precedence_role or fact.rule.policy_id
                assert policy_id is not None  # Guaranteed by DisclosureRule construction.
                if fact.rule.precedence_role is not None:
                    answer += " Public precedence role: " + fact.rule.precedence_role + "."
                answer += " Public precedence: " + self.policies[policy_id]
            replies.append(answer)
        if replies:
            return finish("disclosed", "\n".join(replies), receipts)
        # Same public wording for follow-up, timed and other ineligibility: no
        # hidden ID, trigger, fact count or private rule is disclosed.
        return finish("unavailable", UNAVAILABLE)

    __call__ = ask

    @staticmethod
    def resolve_receipt(receipt_id: str, state: BrokerState) -> str:
        """Trusted evaluator access only; must never be registered as an agent tool."""
        return state.receipt_facts[receipt_id]


class EpisodeBrokerAdapter:
    """Trusted Addition 1 callable; create through broker.for_episode() per episode.

    The controller's episode_state is deliberately opaque and unused. All broker
    memory is fresh, private adapter-owned state, independent of its representation.
    resolve_receipt() and the adapter itself must stay outside public observations.
    """

    def __init__(self, broker: StakeholderBroker, opaque_episode_id: str):
        self._broker = broker
        self._state = BrokerState(opaque_episode_id)
        self._receipt_facts: dict[str, tuple[str, ...]] = {}

    def __call__(self, role_id: str, text: str, logical_turn: int,
                 episode_state: object) -> dict[str, Any]:
        """Return text/receipt plus controller-only disclosed_count (0..2).

        A follow-up lacking its dependency or timed/unmatched refusal has count
        zero. Repeated eligible facts count when returned by the underlying ask().
        No caller episode_state fields are read or written.
        """
        reply = self._broker.ask(role_id, text, logical_turn, self._state)
        receipt_ids = reply["receipt_ids"]
        receipt = None
        if receipt_ids:
            # Aggregate identity uses only an opaque episode scope and ask sequence;
            # private IDs, selected counts and answer text never enter the hash.
            material = json.dumps(["reqsim-aggregate-receipt-v1", self._state.episode_id,
                                   self._state.ask_count], separators=(",", ":"))
            receipt = "r_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
            self._receipt_facts[receipt] = tuple(
                self._broker.resolve_receipt(item, self._state) for item in receipt_ids
            )
        return {"text": reply["text"], "receipt": receipt,
                "disclosed_count": len(receipt_ids)}

    @staticmethod
    def public_reply(trusted_reply: Mapping[str, Any]) -> dict[str, Any]:
        """Allowlisted Observation projection; deliberately drops disclosure count."""
        return {"text": trusted_reply["text"], "receipt": trusted_reply["receipt"]}

    def resolve_receipt(self, receipt: str) -> tuple[str, ...]:
        """Trusted evaluator-only lookup of all 1..2 facts in an aggregate receipt."""
        return self._receipt_facts[receipt]
