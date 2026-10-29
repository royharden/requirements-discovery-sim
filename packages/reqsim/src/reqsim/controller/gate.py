"""Owner/field confirmation gate. Constructor accepts public mappings only."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence


def normalized_tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE))


def _contains(question: tuple[str, ...], phrase: tuple[str, ...]) -> bool:
    return bool(phrase) and any(question[i:i + len(phrase)] == phrase
                               for i in range(len(question) - len(phrase) + 1))


class OwnerAskGate:
    def __init__(self, owners: Mapping[str, Mapping[str, str]], lexicon: Mapping):
        self._owners = {(req, clause): role for req, clauses in owners.items()
                        for clause, role in clauses.items()}
        self._lexicon = {}
        for req, clause in self._owners:
            nested = lexicon.get(req, {})
            words = nested.get(clause, ()) if isinstance(nested, Mapping) else ()
            if not words:
                words = lexicon.get(clause, ())
            if isinstance(words, str) or not isinstance(words, Sequence):
                raise ValueError("public field lexicon must contain lists of phrases")
            if any(not isinstance(word, str) or not normalized_tokens(word) for word in words):
                raise ValueError("field lexicon contains an invalid phrase")
            self._lexicon[(req, clause)] = tuple(normalized_tokens(word) for word in words)
        self._confirmed: set[tuple[str, str]] = set()

    def ask(self, role_id: str, text: str) -> set[tuple[str, str]]:
        question = normalized_tokens(text)
        matched = {cell for cell, owner in self._owners.items()
                   if owner == role_id and any(_contains(question, phrase)
                                              for phrase in self._lexicon[cell])}
        newly = matched - self._confirmed
        self._confirmed.update(matched)
        return newly

    def declare(self, requirement_id: str, clause: str) -> bool:
        cell = (requirement_id, clause)
        if cell not in self._owners:
            return False
        self._confirmed.add(cell)
        return True

    def allows(self, requirement_id: str, clause: str) -> bool:
        return (requirement_id, clause) in self._confirmed
