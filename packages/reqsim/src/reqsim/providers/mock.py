"""Authored replay only: exhaustion is explicit and never silently recycled."""

from collections.abc import Mapping, Sequence

from .port import CallLimits, ProviderResult


class MockReplayProvider:
    def __init__(self, outputs: Sequence[str], *, model: str = "SAMPLE/replay") -> None:
        self._outputs = tuple(outputs)
        if any(not isinstance(output, str) for output in self._outputs):
            raise ValueError("replay outputs must be raw strings")
        self._model = model
        self._index = 0
        self._attempts: set[str] = set()

    def complete(
        self, request: Sequence[Mapping[str, str]], limits: CallLimits, *, attempt_id: str
    ) -> ProviderResult:
        if attempt_id in self._attempts:
            raise RuntimeError("attempt already dispatched; replay refuses resend")
        if self._index >= len(self._outputs):
            raise RuntimeError("SAMPLE replay exhausted")
        self._attempts.add(attempt_id)
        output = self._outputs[self._index]
        self._index += 1
        # Token usage is unknown: string length is not provider billing evidence.
        return ProviderResult(output, self._model, attempt_id, usage=None, simulated=True)
