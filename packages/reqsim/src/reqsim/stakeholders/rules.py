"""Table-driven disclosure eligibility evaluated only in the trusted broker."""

from dataclasses import dataclass
from typing import AbstractSet, Mapping


@dataclass(frozen=True)
class DisclosureRule:
    kind: str = "direct"
    available_after_turn: int = 0
    prior_matches_required: int = 1
    policy_id: str | None = None
    requires_fact_id: str | None = None
    precedence_role: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or self.kind not in {"direct", "followup", "timed", "conflict", "distractor"}:
            raise ValueError("unknown disclosure rule")
        if type(self.available_after_turn) is not int or self.available_after_turn < 0:
            raise ValueError("available_after_turn must be a nonnegative logical turn")
        if type(self.prior_matches_required) is not int or self.prior_matches_required < 1:
            raise ValueError("followup requires at least one prior matched ask")
        if self.kind == "conflict" and bool(self.policy_id) == bool(self.precedence_role):
            raise ValueError("conflict requires exactly one public precedence source")
        if self.policy_id is not None and (not isinstance(self.policy_id, str) or not self.policy_id):
            raise ValueError("policy ID must be a nonempty string")
        if self.policy_id is not None and self.kind != "conflict":
            raise ValueError("only conflict may cite a policy ID")
        if self.requires_fact_id is not None and (not isinstance(self.requires_fact_id, str) or not self.requires_fact_id):
            raise ValueError("followup dependency must be a nonempty fact ID")
        if self.requires_fact_id is not None and self.kind != "followup":
            raise ValueError("only followup may require a prior fact")
        if self.precedence_role is not None and (not isinstance(self.precedence_role, str) or not self.precedence_role):
            raise ValueError("precedence role must be a nonempty string")
        if self.precedence_role is not None and self.kind != "conflict":
            raise ValueError("only conflict may name a precedence role")


def eligibility(rule: DisclosureRule, turn: int, prior_matches: int,
                policies: Mapping[str, str], previously_disclosed: AbstractSet[str]) -> str:
    """Return an internal reason; none of these values contain hidden facts."""
    checks = {
        "direct": lambda: True,
        "followup": lambda: (rule.requires_fact_id in previously_disclosed
                             if rule.requires_fact_id is not None
                             else prior_matches >= rule.prior_matches_required),
        "timed": lambda: turn >= rule.available_after_turn,
        "conflict": lambda: (rule.precedence_role or rule.policy_id) in policies,
        "distractor": lambda: True,
    }
    return "eligible" if checks[rule.kind]() else {
        "direct": "unavailable", "followup": "followup_required",
        "timed": "not_yet_available", "conflict": "policy_unavailable",
        "distractor": "unavailable",
    }[rule.kind]
