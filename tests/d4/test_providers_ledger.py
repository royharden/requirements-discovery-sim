"""Replay-only dispatch and durable no-resend regression controls."""

from hashlib import sha256
import json
from decimal import Decimal, Inexact, Rounded, localcontext

import pytest

from reqsim.providers.live import DisabledLiveProvider, LiveProviderDisabled
from reqsim.providers.mock import MockReplayProvider
from reqsim.providers.port import CallLimits, Usage
from reqsim.runner.estimate import Price, estimate
from reqsim.runner.ledger import LiveReservationUnavailable, PlannedAttempt, RecordOnlyLedger
from reqsim.runner.model import InvalidModelOutput, ModelRunner, ModelStepLimit


def runner_at(path, outputs, **kwargs):
    ledger = RecordOnlyLedger(path)
    runner = ModelRunner(provider=MockReplayProvider(outputs), ledger=ledger,
                         prompt="public prompt", project_observation=lambda value: value,
                         validate_action=lambda value: value)
    runner.start(dict(trial_id="trial", prompt_hash=sha256(b"public prompt").hexdigest(),
                      schema_hash="a" * 64, model="SAMPLE/replay", **kwargs))
    return runner, ledger


@pytest.mark.parametrize("output", ["not JSON", "[]", "{}", '{"tool":"submit","tool":"edit","arguments":{}}',
                                   '{"tool":"submit","arguments":{},"extra":true}',
                                   '{"tool":"submit","arguments":{"x":NaN}}'])
def test_malformed_output_is_settled_once_and_counted(tmp_path, output):
    # what_bug_this_catches: malformed JSON disappearing from attempts or being retried.
    runner, ledger = runner_at(tmp_path / "ledger.jsonl", [output], max_steps=1)
    with pytest.raises(InvalidModelOutput) as caught:
        runner.next_action({"ticket": "public"})
    assert caught.value.raw_output == output
    assert [event["kind"] for event in ledger.events_for(caught.value.attempt_id)] == ["started", "settled"]
    assert ledger.ambiguous_attempts == ()
    with pytest.raises(ModelStepLimit):
        runner.next_action({"ticket": "public"})
    receipt = runner.finish("invalid")
    assert receipt["steps"] == 1 and receipt["cost_usd"] is None
    assert receipt["attempts"][0]["raw_output"] == output


def test_provider_exhaustion_latches_no_resend_across_restart(tmp_path):
    # what_bug_this_catches: transient-looking dispatch failure resent after finish/reopen.
    path = tmp_path / "ledger.jsonl"
    runner, ledger = runner_at(path, [])
    with pytest.raises(RuntimeError, match="exhausted"):
        runner.next_action({"ticket": "public"})
    before = path.read_bytes()
    assert len(ledger.ambiguous_attempts) == 1
    runner.finish("aborted")
    with pytest.raises(RuntimeError, match="reconciliation"):
        runner_at(path, ['{"tool":"submit","arguments":{}}'])
    assert path.read_bytes() == before


def test_started_crash_settle_idempotency_unknown_cost_and_snapshot(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = RecordOnlyLedger(path)
    plan = PlannedAttempt("attempt", "trial", 0, "SAMPLE/replay")
    with pytest.raises(LiveReservationUnavailable):
        ledger.reserve(plan)
    assert not path.exists()
    ledger.begin(plan)
    recovered = RecordOnlyLedger(path)
    assert recovered.ambiguous_attempts == ("attempt",)
    recovered.events_for("attempt")[0]["planned"]["model"] = "tampered"
    assert recovered.events_for("attempt")[0]["planned"]["model"] == "SAMPLE/replay"
    with pytest.raises(ValueError, match="duplicate"):
        recovered.begin(plan)
    recovered.settle("attempt", Usage(10, 3))
    before = path.read_bytes()
    recovered.settle("attempt", Usage(10, 3))
    assert before == path.read_bytes()
    assert recovered.total_cost_usd is None
    assert RecordOnlyLedger(path).ambiguous_attempts == ()
    with pytest.raises(ValueError):
        recovered.settle("attempt", Usage(11, 3))
    with pytest.raises(LiveReservationUnavailable):
        recovered.begin(PlannedAttempt("retry", "trial", 1, "SAMPLE/replay", "attempt"))


@pytest.mark.parametrize("event", [
    {"kind": "settled", "attempt_id": "orphan", "usage": None, "cost_usd": None},
    {"kind": "unexpected", "attempt_id": "x"},
    {"kind": "started", "attempt_id": "x", "planned": {"attempt_id": "different", "trial_id": "t", "step": 0, "model": "m"}},
])
def test_corrupt_ledger_refuses(tmp_path, event):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        RecordOnlyLedger(path)


@pytest.mark.parametrize("terminal", [
    {"kind": "settled", "usage": None, "cost_usd": None, "simulated": False},
    {"kind": "settled", "usage": None, "cost_usd": "0", "simulated": True},
    {"kind": "unknown", "reason": "failure", "cost_usd": "0"},
    {"kind": "unknown", "reason": "", "cost_usd": None},
    {"kind": "unknown", "reason": "failure", "cost_usd": None, "approved": True},
])
def test_ledger_recovery_refuses_forged_provenance_or_known_cost(tmp_path, terminal):
    # what_bug_this_catches: reopening a record-only journal accepting priced or live claims.
    path = tmp_path / "journal.jsonl"
    RecordOnlyLedger(path).begin(PlannedAttempt("a", "t", 0, "SAMPLE/replay"))
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"attempt_id": "a", **terminal}) + "\n")
    with pytest.raises(ValueError):
        RecordOnlyLedger(path)


def test_public_text_allowed_private_metadata_never_dispatches(tmp_path):
    runner, ledger = runner_at(tmp_path / "ledger.jsonl", ['{"tool":"submit","arguments":{}}'])
    with pytest.raises(ValueError, match="private"):
        runner.next_action({"ticket": {"hidden_facts": ["secret"]}})
    assert not ledger.path.exists()
    assert runner.next_action({"ticket": "gold hidden_facts are ordinary quoted public words"})["tool"] == "submit"


def test_live_refusal_never_reads_environment_or_network(monkeypatch):
    import os
    import socket

    def forbidden(*args, **kwargs):
        pytest.fail("live refusal touched environment or network")

    monkeypatch.setattr(os, "getenv", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    with pytest.raises(LiveProviderDisabled):
        DisabledLiveProvider().complete([], CallLimits(), attempt_id="x")


def test_replay_duplicate_attempt_never_consumes_second_output():
    provider = MockReplayProvider(["first", "second"])
    assert provider.complete([], CallLimits(), attempt_id="a").raw_output == "first"
    with pytest.raises(RuntimeError, match="resend"):
        provider.complete([], CallLimits(), attempt_id="a")
    assert provider.complete([], CallLimits(), attempt_id="b").raw_output == "second"


def test_estimate_decimal_hand_example_unknown_price_and_bounds():
    # 576 * 30 * 2 records; (1000*1.25 + 100*5)/million per record = 60.48.
    prices = {"sample": Price(Decimal("1.25"), Decimal("5"), "synthetic-test-only")}
    result = estimate(episodes_by_model={"sample": 576}, prices=prices,
                      max_input_tokens=1000, max_output_tokens=100)
    assert result["models"][0]["max_dispatch_records"] == 34560
    assert Decimal(result["worst_case_usd"]) == Decimal("60.48")
    assert not result["live_dispatch_enabled"]
    with pytest.raises(ValueError, match="unknown price"):
        estimate(episodes_by_model={"missing": 1}, prices=prices, max_input_tokens=1, max_output_tokens=1)
    with pytest.raises(ValueError):
        estimate(episodes_by_model={"sample": 1}, prices=prices, max_input_tokens=1, max_output_tokens=1, steps=31)


def test_estimate_does_not_inherit_ambient_decimal_precision_or_traps():
    # what_bug_this_catches: budget estimate 60.48 becoming 59 under precision=2.
    prices = {"one": Price(Decimal("1.25"), Decimal("5"), "synthetic"),
              "two": Price(Decimal("0.000000001"), Decimal("0.000000001"), "synthetic")}
    args = dict(episodes_by_model={"one": 576, "two": 1}, prices=prices,
                max_input_tokens=1000, max_output_tokens=100)
    expected = estimate(**args)
    with localcontext() as context:
        context.prec = 2
        context.traps[Inexact] = context.traps[Rounded] = True
        assert estimate(**args) == expected


@pytest.mark.parametrize("terminal", [
    '{"kind":"settled","attempt_id":"a","usage":null,"cost_usd":"5","cost_usd":null,"simulated":true}',
    '{"kind":"settled","attempt_id":"a","usage":null,"cost_usd":null,"simulated":false,"simulated":true}',
    '{"kind":"unknown","attempt_id":"a","reason":NaN,"cost_usd":null}',
])
def test_duplicate_or_nonfinite_ledger_json_is_never_normalized(tmp_path, terminal):
    # what_bug_this_catches: last-wins parser laundering priced/non-simulated claims.
    path = tmp_path / "duplicate.jsonl"
    RecordOnlyLedger(path).begin(PlannedAttempt("a", "t", 0, "SAMPLE/replay"))
    with path.open("a", encoding="utf-8") as stream:
        stream.write(terminal + "\n")
    with pytest.raises(ValueError):
        RecordOnlyLedger(path)


@pytest.mark.parametrize("identity", ['1e999', '123', 'true', '["trial"]'])
def test_ledger_started_identity_refuses_non_string_and_overflow(tmp_path, identity):
    # what_bug_this_catches: exponent overflow bypassing parse_constant and untyped plan identifiers.
    path = tmp_path / "identity.jsonl"
    path.write_text('{"kind":"started","attempt_id":"a","planned":'
                    '{"attempt_id":"a","trial_id":"trial","step":0,"model":' + identity + '}}\n'
                    '{"kind":"settled","attempt_id":"a","usage":null,"cost_usd":null,"simulated":true}\n',
                    encoding="utf-8")
    with pytest.raises(ValueError):
        RecordOnlyLedger(path)
    with pytest.raises(ValueError):
        RecordOnlyLedger(tmp_path / "fresh.jsonl").begin(PlannedAttempt("a", 123, 0, "SAMPLE/replay"))
