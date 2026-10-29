"""Bounded deterministic multipart splitting; neither executes nor interprets instructions."""

import re


def split_question(text: str, max_chars: int = 4096) -> tuple[str, ...]:
    if not isinstance(text, str):
        raise TypeError("question must be a string")
    if len(text) > max_chars:
        raise ValueError("question exceeds configured character limit")
    # Preserve ordinary conjunctions inside topics. Each literal delimiter or
    # 'also' starts a part; the union of selected facts is capped by the matcher.
    return tuple(p.strip() for p in re.split(r"[;?\n]+|\balso\b", text, flags=re.IGNORECASE) if p.strip())
