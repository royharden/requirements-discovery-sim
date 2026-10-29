"""Deterministic full-slot journal; orchestration metadata never goes to a provider.

One writer, a fresh local output directory, immutable input pins. An interrupted
started slot halts resume for reconciliation instead of dispatching it twice.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import random

CELLS = ("FULL", "HIDDEN_NOACCESS", "ACCESS_FREE", "ACCESS_GATED")
REQUIRED_PINS = frozenset({"data_hash", "prompt_hash", "schema_hash", "matcher_hash", "provider_hash", "protocol_hash"})


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("duplicate grid journal JSON key")
        record[key] = value
    return record


def _reject_constant(value: str) -> None:
    raise ValueError("nonfinite grid journal JSON value")


@dataclass(frozen=True)
class Slot:
    slot_id: str
    trial_id: str
    scenario_id: str
    cell: str
    agent_id: str
    repeat: int
    seed: int


def make_schedule(
    *, scenario_ids: Sequence[str], agent_ids: Sequence[str], repeats: int, seed: int,
    cells: Sequence[str] = CELLS,
) -> tuple[Slot, ...]:
    if type(repeats) is not int or repeats < 1 or type(seed) is not int:
        raise ValueError("positive repeats and integer seed required")
    for values in (scenario_ids, agent_ids, cells):
        if not values or len(set(values)) != len(values) or any(not isinstance(x, str) or not x for x in values):
            raise ValueError("schedule axes must be nonempty unique strings")
    if set(cells) != set(CELLS):
        raise ValueError("frozen protocol requires all four cells")
    slots = []
    for scenario in sorted(scenario_ids):
        for agent in sorted(agent_ids):
            for repeat in range(repeats):
                # Same episode seed across paired cells; opaque trial id differs.
                paired = sha256(_canonical([seed, scenario, agent, repeat]).encode()).hexdigest()
                episode_seed = int(paired[:16], 16)
                for cell in sorted(cells):
                    identity = sha256(_canonical([scenario, cell, agent, repeat, seed]).encode()).hexdigest()
                    slots.append(Slot(identity, identity, scenario, cell, agent, repeat, episode_seed))
    random.Random(seed).shuffle(slots)
    return tuple(slots)


def _append(path: Path, record: Mapping) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(record) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def run_grid(
    *, schedule: Sequence[Slot], input_pins: Mapping[str, str], output_dir: str | Path,
    episode_runner: Callable[[Slot], Mapping],
) -> dict:
    """D2 supplies episode_runner(slot), including graded final-state exports.

    Results must be JSON objects. A completed aborted episode is retained verbatim.
    A callable exception is recorded as unscored and halts the campaign; it does
    not silently disappear from denominators. Never rerun started/finished slots.
    """
    if not schedule or len({s.slot_id for s in schedule}) != len(schedule):
        raise ValueError("empty or duplicate schedule")
    if not REQUIRED_PINS <= input_pins.keys() or any(
        not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v)
        for v in input_pins.values()
    ):
        raise ValueError("data/prompt/schema/matcher/provider/protocol SHA256 pins required")
    axes = {(s.scenario_id, s.cell, s.agent_id, s.repeat) for s in schedule}
    scenarios = {s.scenario_id for s in schedule}
    agents = {s.agent_id for s in schedule}
    repeats = {s.repeat for s in schedule}
    if (any(type(s.repeat) is not int or s.repeat < 0 or type(s.seed) is not int for s in schedule)
            or repeats != set(range(max(repeats) + 1))
            or axes != {(scenario, cell, agent, repeat) for scenario in scenarios
                        for cell in CELLS for agent in agents for repeat in repeats}
            or len(axes) != len(schedule)):
        raise ValueError("grid must retain every unique scheduled slot in all four cells")
    for scenario in scenarios:
        for agent in agents:
            for repeat in repeats:
                if len({s.seed for s in schedule if (s.scenario_id, s.agent_id, s.repeat)
                        == (scenario, agent, repeat)}) != 1:
                    raise ValueError("paired cells must share the same seed")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "schedule.json"
    journal_path = directory / "slots.jsonl"
    manifest = {"format": "reqsim-grid-v1", "input_pins": dict(input_pins),
                "slots": [asdict(s) for s in schedule]}
    manifest_bytes = (_canonical(manifest) + "\n").encode("utf-8")
    if manifest_path.exists():
        if manifest_path.read_bytes() != manifest_bytes:
            raise ValueError("schedule/input hash mismatch; campaign stopped")
    else:
        if journal_path.exists():
            raise ValueError("journal without frozen schedule")
        with manifest_path.open("xb") as stream:
            stream.write(manifest_bytes)
            stream.flush()
            os.fsync(stream.fileno())
    states: dict[str, dict] = {}
    scheduled = {s.slot_id for s in schedule}
    if journal_path.exists():
        for line in journal_path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
            if not isinstance(event, dict):
                raise ValueError("grid journal record must be an object")
            _canonical(event)  # Includes exponent overflow such as 1e999, not just NaN/Infinity literals.
            identity = event.get("slot_id")
            if identity not in scheduled:
                raise ValueError("unscheduled slot in journal")
            previous = states.get(identity)
            if event.get("status") == "started":
                if previous is not None:
                    raise ValueError("duplicate slot dispatch in journal")
            elif event.get("status") in {"completed", "unscored"}:
                if previous is None or previous["status"] != "started":
                    raise ValueError("terminal slot without unique start")
                if event["status"] == "completed" and not isinstance(event.get("result"), dict):
                    raise ValueError("completed slot lacks result; inference suppressed")
            else:
                raise ValueError("unknown slot status")
            states[identity] = event
    # Crash recovery cannot prove nondispatch. Preserve all slots and halt.
    ambiguous = [identity for identity, state in states.items() if state["status"] in {"started", "unscored"}]
    if not ambiguous:
        for slot in schedule:
            if slot.slot_id in states:
                continue
            started = {"slot_id": slot.slot_id, "status": "started"}
            _append(journal_path, started)
            states[slot.slot_id] = started
            try:
                result = dict(episode_runner(slot))
                _canonical(result)  # Reject unserializable results before terminal write.
                finished = {"slot_id": slot.slot_id, "status": "completed", "result": result}
            except Exception as error:
                finished = {"slot_id": slot.slot_id, "status": "unscored",
                            "error_type": type(error).__name__, "reason": "episode failed; no automatic resend"}
            _append(journal_path, finished)
            states[slot.slot_id] = finished
            if finished["status"] == "unscored":
                ambiguous.append(slot.slot_id)
                break
    rows = [dict(asdict(slot), **{k: v for k, v in states.get(slot.slot_id, {"status": "pending"}).items()
                                if k != "slot_id"}) for slot in schedule]
    complete = not ambiguous and all(row["status"] == "completed" for row in rows)
    return {"format": "reqsim-grid-v1", "schedule_hash": sha256(manifest_bytes).hexdigest(),
            "planned": len(rows), "completed": sum(row["status"] == "completed" for row in rows),
            "rows": rows, "inference_allowed": complete,
            "status": "COMPLETE_UNVALIDATED" if complete else "HALTED_RECONCILIATION_REQUIRED",
            "ambiguous_slots": ambiguous, "runtime_validation": "NOT_ASSERTED"}
