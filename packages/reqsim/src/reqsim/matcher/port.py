"""Trusted matcher port; never expose documents or fact IDs to an agent."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import re
import unicodedata
from typing import Protocol, Sequence


@dataclass(frozen=True)
class MatcherConfig:
    """Provisional dev-only settings. Thresholds require dev measurement before freeze."""

    version: str = "matcher-v3-dev"
    normalization: str = "nfkc-casefold-ascii-word-v1"
    stopwords: tuple[str, ...] = ("a", "an", "the", "is", "are", "what", "which", "please", "must")
    k1: float = 1.5
    b: float = 0.75
    threshold: float = 0.5
    # Tuned on authored DEV only. Every override is included in digest. Unknown
    # roles retain the scalar threshold; explicit () restores the v1 settings.
    role_thresholds: tuple[tuple[str, str, float], ...] = (
        ("bm25", "Finance", 0.6), ("bm25", "Support", 1.8),
        ("keyword", "Finance", 2.0), ("keyword", "Operations", 2.0),
        ("keyword", "Support", 3.0),
    )
    max_facts: int = 2
    max_question_chars: int = 4096

    def __post_init__(self) -> None:
        if not isinstance(self.version, str) or not self.version:
            raise ValueError("config version must be nonempty")
        if self.normalization != "nfkc-casefold-ascii-word-v1":
            raise ValueError("unsupported normalization")
        if any(not isinstance(word, str) or not re.fullmatch(r"[a-z0-9]+", word) for word in self.stopwords):
            raise ValueError("stopwords must be normalized word tokens")
        object.__setattr__(self, "stopwords", tuple(sorted(set(self.stopwords))))
        if type(self.k1) not in (int, float) or not math.isfinite(self.k1) or self.k1 <= 0:
            raise ValueError("k1 must be positive and finite")
        if type(self.b) not in (int, float) or not math.isfinite(self.b) or not 0 <= self.b <= 1:
            raise ValueError("b must be between zero and one")
        if type(self.threshold) not in (int, float) or not math.isfinite(self.threshold) or self.threshold <= 0:
            raise ValueError("threshold must be positive and finite")
        overrides = []
        seen = set()
        for row in self.role_thresholds:
            if not isinstance(row, (tuple, list)) or len(row) != 3:
                raise ValueError("role thresholds require algorithm, role and positive score")
            algorithm, role, threshold = row
            if (algorithm not in ("bm25", "keyword") or not isinstance(role, str) or not role
                    or type(threshold) not in (int, float) or not math.isfinite(threshold) or threshold <= 0):
                raise ValueError("invalid role threshold")
            if (algorithm, role) in seen:
                raise ValueError("duplicate role threshold")
            seen.add((algorithm, role))
            overrides.append((algorithm, role, float(threshold)))
        object.__setattr__(self, "role_thresholds", tuple(sorted(overrides)))
        if self.max_facts != 2 or type(self.max_question_chars) is not int or self.max_question_chars < 1:
            raise ValueError("two-fact cap and positive question limit required")

    @property
    def digest(self) -> str:
        raw = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def threshold_for(self, algorithm: str, role_id: str) -> float:
        return next((score for method, role, score in self.role_thresholds
                     if method == algorithm and role == role_id), self.threshold)


def tokenize(text: str, config: MatcherConfig | None = None) -> tuple[str, ...]:
    """Versioned lexical normalization only. User text is always data."""
    settings = config or MatcherConfig()
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return tuple(t for t in re.findall(r"[a-z0-9]+", normalized) if t not in settings.stopwords)


@dataclass(frozen=True)
class MatchDocument:
    fact_id: str
    owner_role: str
    topic_tags: tuple[str, ...]
    trigger_examples: tuple[str, ...]

    @property
    def text(self) -> str:
        return " ".join((*self.topic_tags, *self.trigger_examples))


@dataclass(frozen=True)
class MatchSelection:
    fact_ids: tuple[str, ...]
    scores: tuple[tuple[str, float], ...]
    status: str  # matched | abstain | too_many_topics


class Matcher(Protocol):
    config: MatcherConfig

    def match(self, role_id: str, question: str) -> MatchSelection: ...


class LexicalMatcher:
    """Owner-scoped corpus. Subclasses implement scores, never cross-owner search."""

    algorithm = "unspecified"

    def __init__(self, documents: Sequence[MatchDocument], config: MatcherConfig | None = None):
        self.config = config or MatcherConfig()
        docs = tuple(documents)
        ids = [d.fact_id for d in docs]
        if len(ids) != len(set(ids)) or any(not d.fact_id or not d.owner_role for d in docs):
            raise ValueError("fact IDs must be unique and owners nonempty")
        self.documents = tuple(sorted(docs, key=lambda d: d.fact_id))

    def score(self, role_id: str, question: str) -> tuple[tuple[str, float], ...]:
        raise NotImplementedError

    def match(self, role_id: str, question: str) -> MatchSelection:
        from .split import split_question

        parts = split_question(question, self.config.max_question_chars)
        best: dict[str, float] = {}
        for part in parts:
            # All above-threshold candidates count toward the cap. Do not truncate
            # before detecting an overfull question, including within one part.
            for fact_id, score in self.score(role_id, part):
                if score >= self.config.threshold_for(self.algorithm, role_id):
                    best[fact_id] = max(best.get(fact_id, 0.0), score)
        ranked = tuple(sorted(best.items(), key=lambda item: (-item[1], item[0])))
        if len(ranked) > self.config.max_facts:
            return MatchSelection((), (), "too_many_topics")
        return MatchSelection(tuple(i for i, _ in ranked), ranked, "matched" if ranked else "abstain")
