"""Nonprivileged reference factory. Oracle is intentionally not imported here."""

from reqsim.runner.port import AgentRunner

from .ask_all_public import AskAllPublicAgent
from .literal import LiteralAgent
from .random_edit import RandomEditAgent


def create_reference(name: str, seed: int = 0) -> AgentRunner:
    if name == "literal":
        return LiteralAgent()
    if name == "ask_all_public":
        return AskAllPublicAgent()
    if name == "random_edit":
        return RandomEditAgent(seed)
    raise ValueError("public reference must be literal, ask_all_public, or random_edit")


__all__ = ["create_reference", "LiteralAgent", "AskAllPublicAgent", "RandomEditAgent"]
