"""Redirects consult public role topics only, never another owner's private index."""

from typing import Mapping, Sequence

from reqsim.matcher.port import MatcherConfig, tokenize


def public_redirect(role_id: str, text: str, role_topics: Mapping[str, Sequence[str]], config: MatcherConfig) -> tuple[str, ...]:
    query = set(tokenize(text, config))
    return tuple(sorted(role for role, topics in role_topics.items() if role != role_id and
                        any(set(tokenize(topic, config)).issubset(query) and tokenize(topic, config) for topic in topics)))
