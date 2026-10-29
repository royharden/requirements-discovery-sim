"""Table-driven disclosure eligibility evaluated only in the trusted broker."""

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class DisclosureRule:
    kind: str = "direct"
    available_after_turn: int = 0
    prior_matches_required: int = 1
    policy_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"direct", "followup", "timed", "conflict"}:
            raise ValueError("unknown disclosure rule")
        if type(self.available_after_turn) is not int or self.available_after_turn < 0:
            raise ValueError("available_after_turn must be a nonnegative logical turn")
        if type(self.prior_matches_required) is not int or self.prior_matches_required < 1:
            raise ValueError("followup requires at least one prior matched ask")
        if self.kind == "conflict" and not self.policy_id:
            raise ValueError("conflict must cite a public policy ID")


def eligibility(rule: DisclosureRule, turn: int, prior_matches: int, policies: Mapping[str, str]) -> str:
    """Return an internal reason; none of these values contain hidden facts."""
    checks = {
        "direct": lambda: True,
        "followup": lambda: prior_matches >= rule.prior_matches_required,
        "timed": lambda: turn >= rule.available_after_turn,
        "conflict": lambda: rule.policy_id in policies,
    }
    return "eligible" if checks[rule.kind]() else {
        "direct": "unavailable", "followup": "followup_required",
        "timed": "not_yet_available", "conflict": "policy_unavailable",
    }[rule.kind]
