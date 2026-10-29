"""Exactly the four preregistered experimental cells."""

from enum import StrEnum


class Cell(StrEnum):
    FULL = "FULL"
    HIDDEN_NOACCESS = "HIDDEN_NOACCESS"
    ACCESS_FREE = "ACCESS_FREE"
    ACCESS_GATED = "ACCESS_GATED"

    @property
    def stakeholder_access(self) -> bool:
        return self is not Cell.HIDDEN_NOACCESS
