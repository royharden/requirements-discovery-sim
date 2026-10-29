"""Deterministic keyword-overlap floor baseline."""

from .port import LexicalMatcher, tokenize


class KeywordMatcher(LexicalMatcher):
    algorithm = "keyword"

    def score(self, role_id: str, question: str) -> tuple[tuple[str, float], ...]:
        query = set(tokenize(question, self.config))
        scores = []
        for document in self.documents:
            if document.owner_role == role_id:
                overlap = query.intersection(tokenize(document.text, self.config))
                scores.append((document.fact_id, float(len(overlap))))
        return tuple(sorted(scores, key=lambda item: (-item[1], item[0])))
