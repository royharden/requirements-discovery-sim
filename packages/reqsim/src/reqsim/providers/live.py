"""Construction-phase live adapter: unconditional refusal, even with a grant."""

from collections.abc import Mapping, Sequence

from .port import CallLimits, ProviderResult


class LiveProviderDisabled(RuntimeError):
    pass


class DisabledLiveProvider:
    def complete(
        self, request: Sequence[Mapping[str, str]], limits: CallLimits, *, attempt_id: str
    ) -> ProviderResult:
        raise LiveProviderDisabled(
            "Live dispatch is disabled unconditionally during M22 construction; "
            "no credentials, environment, approval files or network are accessed."
        )
