"""Public-observation model runner with replay-only dispatch and no tool effects.

D2 injects its strict action validator and a D1 public-observation projector.
InvalidModelOutput must be counted by D2 as a failed step, not retried here.
"""

from collections.abc import Callable, Mapping
from hashlib import sha256
import json

from reqsim.providers.mock import MockReplayProvider
from reqsim.providers.port import CallLimits, ProviderResult
from reqsim.runner.ledger import PlannedAttempt, RecordOnlyLedger


class InvalidModelOutput(ValueError):
    def __init__(self, raw_output: str, reason: str, attempt_id: str) -> None:
        super().__init__(reason)
        self.raw_output = raw_output
        self.attempt_id = attempt_id


class ModelStepLimit(RuntimeError):
    pass


PUBLIC_OBSERVATION_KEYS = frozenset({
    "ticket", "register", "revisions", "roles", "tool_schemas", "replies",
    "remaining_caps", "policy", "fields", "owners", "field_lexicon",
})
PRIVATE_KEYS = frozenset({
    "cell", "cell_id", "family", "family_id", "scenario_id", "hidden_facts",
    "fact_id", "fact_ids", "private_spec", "constraints", "goals", "gold",
    "trigger_examples", "reference_solution", "truth_vectors",
})


def _check_public(value: object) -> None:
    if isinstance(value, Mapping):
        if PRIVATE_KEYS.intersection(value):
            raise ValueError("private metadata refused at provider boundary")
        for nested in value.values():
            _check_public(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            _check_public(nested)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def project_d1_observation(observation: object) -> dict:
    """Adapt D1 Observation.model_dump(mode='json') without evaluator imports.

    Accept the exact public JSON shape, never a private spec with keys stripped.
    Keep complete field definitions (including owner/lexicon), policy and replies.
    The only renamed key is remaining -> remaining_caps. D2 owns construction
    and validation of the public Observation before invoking this projector.
    """
    expected = {"ticket", "register", "revisions", "roles", "policy", "fields",
                "tool_schemas", "replies", "remaining"}
    if not isinstance(observation, Mapping) or set(observation) != expected:
        raise ValueError("exact D1 public Observation JSON required")
    _check_public(observation)
    caps = observation["remaining"]
    if (not isinstance(caps, Mapping) or set(caps) != {"calls", "asks", "edits"}
            or any(type(caps[key]) is not int or not 0 <= caps[key] <= maximum
                   for key, maximum in (("calls", 30), ("asks", 8), ("edits", 8)))):
        raise ValueError("invalid public remaining caps")
    # Snapshot nested data; caller mutations cannot change a dispatched message.
    public = json.loads(json.dumps(dict(observation), allow_nan=False))
    public["remaining_caps"] = public.pop("remaining")
    return public


class ModelRunner:
    def __init__(
        self, *, provider: MockReplayProvider, ledger: RecordOnlyLedger,
        prompt: str, project_observation: Callable[[object], Mapping],
        validate_action: Callable[[dict], object], limits: CallLimits = CallLimits(),
    ) -> None:
        # Do not accept a transport disguised as a structural Provider in this phase.
        if type(provider) is not MockReplayProvider or type(ledger) is not RecordOnlyLedger:
            raise ValueError("construction permits exact replay and record-only adapters only")
        self.provider = provider
        self.ledger = ledger
        self.prompt = prompt
        self.prompt_hash = sha256(prompt.encode("utf-8")).hexdigest()
        self.project_observation = project_observation
        self.validate_action = validate_action
        self.limits = limits
        self._spec: dict | None = None
        self._messages: list[dict[str, str]] = []
        self._results: list[ProviderResult] = []
        self._step = 0
        self._dispatch_blocked = False

    def _guard_dispatch(self) -> None:
        if self._dispatch_blocked or self.ledger.ambiguous_attempts:
            self._dispatch_blocked = True
            raise RuntimeError("ambiguous or failed attempt: reconciliation required; no dispatch")

    def start(self, spec: Mapping) -> None:
        if self._spec is not None:
            raise RuntimeError("finish the current trial before starting another")
        allowed = {"trial_id", "seed", "prompt_hash", "schema_hash", "max_steps", "model"}
        if set(spec) - allowed or not {"trial_id", "prompt_hash", "schema_hash", "model"} <= set(spec):
            raise ValueError("PublicRunSpec needs explicit public pins only")
        if spec["prompt_hash"] != self.prompt_hash:
            raise ValueError("prompt hash mismatch")
        if not all(isinstance(spec[key], str) and spec[key] for key in ("trial_id", "schema_hash", "model")):
            raise ValueError("nonempty public identity pins required")
        maximum = spec.get("max_steps", 30)
        if type(maximum) is not int or not 1 <= maximum <= 30:
            raise ValueError("max_steps exceeds frozen protocol")
        self._guard_dispatch()
        self._spec = dict(spec, max_steps=maximum)
        self._messages = [{"role": "system", "content": self.prompt}]
        self._results = []
        self._step = 0

    def next_action(self, observation: object) -> object:
        if self._spec is None:
            raise RuntimeError("runner not started")
        self._guard_dispatch()
        if self._step >= self._spec["max_steps"]:
            raise ModelStepLimit("provider step cap reached; preserve last valid register")
        public = dict(self.project_observation(observation))
        if set(public) - PUBLIC_OBSERVATION_KEYS:
            raise ValueError("unknown observation keys; reconcile public contract before dispatch")
        _check_public(public)
        encoded = json.dumps(public, sort_keys=True, separators=(",", ":"), allow_nan=False)
        attempt_id = sha256(f"{self._spec['trial_id']}:{self._step}".encode()).hexdigest()
        planned = PlannedAttempt(attempt_id, self._spec["trial_id"], self._step, self._spec["model"])
        # Projection is injected, so check again immediately before starting an attempt.
        self._guard_dispatch()
        # Only successful settlement clears this latch; start/finish never reset it.
        # This also covers ledger writes that fail after partially persisting an event.
        self._dispatch_blocked = True
        self.ledger.begin(planned)
        self._step += 1  # Invalid output still consumes a provider step.
        self._messages.append({"role": "user", "content": encoded})
        try:
            result = self.provider.complete(tuple(dict(m) for m in self._messages), self.limits, attempt_id=attempt_id)
        except Exception as error:
            self.ledger.mark_unknown(attempt_id, type(error).__name__)
            raise  # No automatic retries, even for exceptions that look transient.
        self._results.append(result)
        self._messages.append({"role": "assistant", "content": result.raw_output})
        if result.attempt_id != attempt_id or result.returned_model != self._spec["model"]:
            self.ledger.mark_unknown(attempt_id, "provider identity mismatch")
            raise RuntimeError("provider returned a different model or attempt identity")
        self.ledger.settle(attempt_id, result.usage)
        self._dispatch_blocked = False
        try:
            action = json.loads(result.raw_output, object_pairs_hook=_unique_object,
                                parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
            if not isinstance(action, dict) or set(action) != {"tool", "arguments"}:
                raise ValueError("one closed tool action required")
            if not isinstance(action["tool"], str) or not isinstance(action["arguments"], dict):
                raise ValueError("tool and arguments types invalid")
            return self.validate_action(action)
        except (ValueError, TypeError) as error:
            raise InvalidModelOutput(result.raw_output, str(error), attempt_id) from error

    def finish(self, status: str) -> dict:
        if self._spec is None:
            raise RuntimeError("runner not started")
        receipt = {
            "trial_id": self._spec["trial_id"], "status": status, "steps": self._step,
            "prompt_hash": self.prompt_hash, "schema_hash": self._spec["schema_hash"],
            "model": self._spec["model"], "simulated": True, "cost_usd": None,
            "attempts": [{"attempt_id": r.attempt_id, "raw_output": r.raw_output,
                          "returned_model": r.returned_model} for r in self._results],
            "ambiguous_attempts": list(self.ledger.ambiguous_attempts),
        }
        self._spec = None
        self._messages = []
        return receipt
