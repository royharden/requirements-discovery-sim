"""Public-only provider boundary. No transport or credential discovery lives here."""

from dataclasses import dataclass
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class CallLimits:
    max_output_tokens: int = 1024
    timeout_seconds: int = 30

    def __post_init__(self) -> None:
        if type(self.max_output_tokens) is not int or self.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be a positive integer")
        if type(self.timeout_seconds) is not int or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive integer")


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int

    def __post_init__(self) -> None:
        if any(type(n) is not int or n < 0 for n in (self.input_tokens, self.output_tokens)):
            raise ValueError("usage counts must be nonnegative integers")


@dataclass(frozen=True)
class ProviderResult:
    # Raw output is authoritative for diagnostics, including malformed JSON.
    raw_output: str
    returned_model: str
    attempt_id: str
    usage: Usage | None = None
    simulated: bool = True


class Provider(Protocol):
    def complete(
        self, request: Sequence[Mapping[str, str]], limits: CallLimits, *, attempt_id: str
    ) -> ProviderResult: ...
