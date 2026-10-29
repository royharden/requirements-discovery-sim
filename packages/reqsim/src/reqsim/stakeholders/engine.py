"""Scripted trusted broker. Only ask()/__call__ results may cross into Observation.

Fact IDs, eligibility traces and receipt resolution remain in BrokerState, which
must stay in the trusted controller/evaluator boundary. No runtime evaluator import.
Mapping adapters here are provisional until D1 contracts are integrated.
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
        rule = value.get("rule", {"kind": "direct"})
        if not isinstance(rule, Mapping):
            raise ValueError("fact rule must be an object")
        return cls(value["fact_id"], value["owner_role"], value["text"],
                   tuple(value["topic_tags"]), tuple(value["trigger_examples"]),
                   DisclosureRule(**dict(rule)), value.get("distractor", False))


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
        if any(f.rule.kind == "conflict" and f.rule.policy_id not in self.policies for f in facts):
            raise ValueError("conflict fact must cite an available public precedence rule")
        documents = tuple(MatchDocument(f.fact_id, f.owner_role, f.topic_tags, f.trigger_examples) for f in facts)
        matchers = {"bm25": BM25Matcher, "keyword": KeywordMatcher}
        if baseline not in matchers:
            raise ValueError("unsupported matcher baseline")
        self.matcher: Matcher = matchers[baseline](documents, self.config)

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
                return finish("redirect", "Consult the public role-topic map for the appropriate role.", redirects=redirects)
            return finish("clarification", CLARIFICATION)
        replies: list[str] = []
        receipts: list[str] = []
        for fact_id in selected.fact_ids:
            fact = self.facts[fact_id]
            prior = state.prior_matches.get(fact_id, 0)
            reason = eligibility(fact.rule, logical_turn, prior, self.policies)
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
                policy_id = fact.rule.policy_id
                assert policy_id is not None  # Guaranteed by DisclosureRule construction.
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
