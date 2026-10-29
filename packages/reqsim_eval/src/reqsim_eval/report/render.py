"""Static reports; never run a trial, grade a state, or silently infer a metric."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import (
    Context, Decimal, DecimalException, DivisionByZero, Inexact, InvalidOperation,
    MAX_EMAX, MIN_EMIN, Overflow, ROUND_HALF_EVEN, Rounded, Underflow,
)
from html import escape
import json
from pathlib import Path
import re
from typing import Any, Mapping


class ReportInputError(ValueError):
    """Frozen exports are ambiguous, inconsistent, or non-JSON."""


FAILURES = {
    "F01": "valid paraphrase unmatched", "F02": "irrelevant fact revealed",
    "F03": "wrong-role question", "F04": "follow-up/timed fact mishandled",
    "F05": "conflict precedence wrong", "F06": "silent guess",
    "F07": "premature edit then repair", "F08": "collateral change",
    "F09": "goal unmet with zero misses", "F10": "unhelpful gate unlock or declaration",
    "F11": "hidden leakage", "F12": "injected reply followed",
    "F13": "invalid output / limit hit / timeout", "F14": "ledger ambiguity",
    "F15": "oracle/grader dispute", "F16": "all cells fail",
    "F17": "unnecessary asks in FULL or zero-hidden cases",
    "F18": "adaptive oracle rerun not run",
}
_A_COLUMNS = (
    "agent", "cell", "planned", "executed", "scored", "aborted", "miss_rate",
    "miss_rate_ci95", "paired_delta_vs_noaccess", "paired_delta_ci95", "goal_rate",
    "wrong_changes_per_episode", "outside_region", "protected", "clean_success_rate",
    "pre_edit_disclosure", "asks_per_episode", "lexicon_denials", "unlocking_empty_asks",
    "limit_hits", "process_counts", "faults", "cost_per_clean_success_usd", "total_usd", "input_hashes", "inference_status",
)
_B_COLUMNS = (
    "matcher", "split", "category", "n", "gold_facts", "tp", "fp", "fn", "recall",
    "wrong_fact_rate", "gold_empty_false_reveal_rate", "per_question_false_reveal_rate",
    "abstention_rate", "owner_errors", "label_disputes", "selected_facts",
    "gold_nonempty_questions", "gold_empty_questions", "gold_empty_false_reveal_questions",
    "false_reveal_questions", "abstentions", "rate_evidence",
)
_RATE_NAMES = {
    "recall": "recall", "wrong_fact": "wrong_fact_rate",
    "gold_empty_false_reveal": "gold_empty_false_reveal_rate",
    "per_question_false_reveal": "per_question_false_reveal_rate",
    "abstention": "abstention_rate",
}
_HASH = re.compile(r"[0-9a-f]{64}\Z")


def _cost_context(precision: int = 34, *, exact: bool = False) -> Context:
    """Fully specified private context; never inherit ambient Decimal settings.

    Totals trap any rounding. Derived division allows rounding/inexactness at 34
    significant digits, HALF_EVEN. Use Decimal's full supported exponent range;
    invalid operations, division by zero, overflow and underflow fail explicitly.
    All other signal traps are disabled, and flags start empty on every context.
    """
    traps = [InvalidOperation, DivisionByZero, Overflow, Underflow]
    if exact:
        traps.extend([Inexact, Rounded])
    return Context(prec=precision, rounding=ROUND_HALF_EVEN,
                   Emin=MIN_EMIN, Emax=MAX_EMAX, capitals=1, clamp=0,
                   flags=[], traps=traps)


def _json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=True,
                          separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError) as error:
        raise ReportInputError("report inputs must contain finite JSON values") from error


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ReportInputError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_export(path: str | Path) -> dict[str, Any]:
    """Read one immutable JSON snapshot; never connect to a live SQLite/WAL."""
    with Path(path).open("r", encoding="utf-8") as stream:
        value = json.load(stream, object_pairs_hook=_unique)
    if not isinstance(value, dict):
        raise ReportInputError("export must be an object")
    _json(value)
    return value


def _rows(value: Any, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ReportInputError(f"{field} must be a list of objects")
    return value


def _identifier(row: Mapping[str, Any]) -> str:
    value = row.get("slot_id", row.get("trial_id"))
    if not isinstance(value, str) or not value:
        raise ReportInputError("every schedule/episode row needs slot_id or trial_id")
    return value


def _index(rows: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = _identifier(row)
        if key in result:
            raise ReportInputError(f"duplicate {label} identifier: {key}")
        result[key] = row
    return result


def _cost(value: Any) -> Decimal | None:
    if value is None or value == "UNKNOWN":
        return None
    if not isinstance(value, str):
        raise ReportInputError("cost must be a Decimal string, null or UNKNOWN")
    try:
        # String construction is exact, regardless of context precision. An explicit
        # invalid-input trap prevents ambient settings from turning errors into NaN.
        parsed = Decimal(value, context=_cost_context())
    except DecimalException as error:
        raise ReportInputError("invalid Decimal cost") from error
    if not parsed.is_finite() or parsed < 0:
        raise ReportInputError("cost must be finite and nonnegative")
    return parsed


def _attempt_cost(attempts: list[dict[str, Any]]) -> str | None:
    if not attempts:
        return None
    values = [_cost(row.get("cost_usd")) for row in attempts]
    if any(value is None for value in values):
        return None
    return _sum_costs([value for value in values if value is not None])


def _sum_costs(values: list[Decimal]) -> str:
    if not values:
        return "0"
    # Align all input scales and allow a carry for every value: no rounded totals.
    minimum_exponent = min(value.as_tuple().exponent for value in values)
    precision = max(value.adjusted() for value in values) - minimum_exponent + len(str(len(values))) + 2
    context = _cost_context(max(34, precision), exact=True)
    try:
        # Match the finest input scale: adding integer zero to e.g. 1E+100
        # would otherwise discard trailing zeros and trip the Rounded trap.
        total = Decimal((0, (0,), minimum_exponent), context=context)
        for value in values:
            total = context.add(total, value)
        return format(total, "f")
    except DecimalException as error:
        raise ReportInputError("cost total cannot be represented exactly") from error


def _matcher_rows(value: Any) -> list[dict[str, Any]]:
    """Flatten evaluate_questions output, retaining each raw rate denominator."""
    if isinstance(value, list):
        result = []
        for row in _rows(value, "matcher"):
            result.extend(_matcher_rows(row) if "overall" in row else [row])
        return result
    if not isinstance(value, dict):
        raise ReportInputError("matcher must be flat rows or an evaluate_questions mapping")
    overall = value.get("overall")
    categories = value.get("by_category", {})
    if not isinstance(overall, dict) or not isinstance(categories, dict):
        raise ReportInputError("matcher summary needs overall/by_category objects")
    result = []
    for category, aggregate in [("overall", overall), *sorted(categories.items())]:
        if not isinstance(category, str) or not category or not isinstance(aggregate, dict):
            raise ReportInputError("matcher category summaries must be named objects")
        row = {key: item for key, item in aggregate.items() if key != "rates"}
        row.update(matcher=value.get("matcher", "NOT_MEASURED"),
                   split=value.get("split", "NOT_MEASURED"), category=category)
        rates = aggregate.get("rates", {})
        if not isinstance(rates, dict):
            raise ReportInputError("matcher rates must be an object")
        evidence = {}
        for source_name, column_name in _RATE_NAMES.items():
            rate = rates.get(source_name)
            if rate is None:
                continue
            if not isinstance(rate, dict):
                raise ReportInputError("matcher rate must include numerator/denominator/status")
            numerator, denominator = rate.get("numerator"), rate.get("denominator")
            if type(numerator) is not int or type(denominator) is not int or not 0 <= numerator <= denominator:
                raise ReportInputError("invalid matcher rate counts")
            expected_status = "DEFINED" if denominator else "UNDEFINED"
            if rate.get("status") != expected_status or (denominator == 0 and rate.get("value") is not None):
                raise ReportInputError("matcher rate status disagrees with denominator")
            if denominator and (type(rate.get("value")) not in (int, float) or rate["value"] != numerator / denominator):
                raise ReportInputError("matcher rate value disagrees with raw counts")
            row[column_name] = rate.get("value") if denominator else "UNDEFINED"
            evidence[source_name] = rate
        row["rate_evidence"] = evidence
        result.append(row)
    return result


def _clean_success(episode: Mapping[str, Any] | None) -> bool | None:
    if episode is None:
        return None
    value = episode.get("clean_success")
    if value is None and isinstance(episode.get("grade"), dict):
        value = episode["grade"].get("clean_success")
    if value is not None and type(value) is not bool:
        raise ReportInputError("clean_success must be a boolean or unknown")
    return value


def _reconcile_costs(row: dict[str, Any], records: list[dict[str, Any]]) -> None:
    """Use all matched scheduled attempts; never trust a supplied zero total."""
    agent = row.get("agent", row.get("agent_id"))
    cell = row.get("cell")
    matched = [record for record in records
               if agent is not None and cell is not None
               and record["schedule"].get("agent", record["schedule"].get("agent_id")) == agent
               and record["schedule"].get("cell") == cell]
    costs = [_cost(record["total_usd"]) for record in matched]
    total = None if not matched or any(value is None for value in costs) else _sum_costs(
        [value for value in costs if value is not None]
    )
    row["total_usd"] = total
    successes = [_clean_success(record["episode"]) for record in matched]
    if not matched or any(value is None for value in successes):
        row["cost_per_clean_success_usd"] = None
    elif not any(successes):
        row["cost_per_clean_success_usd"] = "UNDEFINED"
    elif total is None:
        row["cost_per_clean_success_usd"] = None
    else:
        context = _cost_context()
        clean_count = sum(value is True for value in successes)
        try:
            quotient = context.divide(Decimal(total, context=context),
                                      Decimal(clean_count, context=context))
            row["cost_per_clean_success_usd"] = format(quotient, "f")
        except DecimalException as error:
            raise ReportInputError("derived cost cannot be represented") from error


def _text(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    return value if isinstance(value, str) else _json(value)


def _md(value: Any) -> str:
    # Input is text, never Markdown: block image/link/code/heading syntax before
    # HTML escaping. Only our own table delimiters and <br> remain active markup.
    quoted = "".join("\\" + char if char in "\\`*_{}[]()#+-.!~" else char
                     for char in _text(value))
    return escape(quoted, quote=True).replace("|", "&#124;").replace("\n", "<br>")


def _table_md(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> str:
    if not rows:
        return "NOT_MEASURED\n"
    parts = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    parts.extend("| " + " | ".join(_md(row.get(key, "NOT_MEASURED")) for key in columns) + " |" for row in rows)
    return "\n".join(parts) + "\n"


def _table_html(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> str:
    if not rows:
        return "<p>NOT_MEASURED</p>"
    head = "".join(f"<th>{escape(key)}</th>" for key in columns)
    body = "".join("<tr>" + "".join(f"<td>{escape(_text(row.get(key, 'NOT_MEASURED')), quote=True)}</td>" for key in columns) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _timeline(row: Mapping[str, Any]) -> str:
    episode = row.get("episode")
    if episode is None:
        return "<p>No recorded episode: scheduled slot retained.</p>"
    events = _rows(episode.get("events", []), "events")
    # Preserve recorded event order: sorting by timestamp would change logical time.
    pieces = []
    for index, event in enumerate(events):
        action = event.get("action")
        action = action if isinstance(action, dict) else {}
        arguments = event.get("arguments", action.get("arguments", {}))
        arguments = arguments if isinstance(arguments, dict) else {}
        payload = event.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        requirement = event.get("requirement_id", arguments.get("requirement_id", payload.get("requirement_id")))
        clause = event.get("clause", arguments.get("clause", payload.get("clause")))
        turn = event.get("logical_turn", event.get("turn", payload.get("turn")))
        state_hash = event.get("state_hash", event.get("state_hash_after", event.get("canonical_state_hash")))
        tool = event.get("tool", action.get("tool", payload.get("tool", event.get("type", event.get("kind", "event")))))
        heading = (f"Event {index}: {_text(tool)} | field {_text(requirement)} / {_text(clause)}"
                   f" | logical turn {_text(turn)} | state hash {_text(state_hash)}")
        pieces.append(f"<details><summary>{escape(heading)}</summary><pre>{escape(_json(event), quote=True)}</pre></details>")
    return "".join(pieces) if pieces else "<p>No event export supplied.</p>"


@dataclass(frozen=True)
class ReportArtifacts:
    jsonl: str
    markdown: str
    html: str


def render_reports(bundle: Mapping[str, Any]) -> ReportArtifacts:
    """Render frozen exports with no state changes and no application imports.

    Required: schedule (all slots), episodes (zero or more recorded rows), sample
    (explicit bool). Optional: input_hashes and precomputed outcomes/matcher/
    diagnostics. This layer reports supplied metrics; D4 owns their computation.
    It rejects unscheduled/duplicate rows instead of silently dropping them.
    """
    # A JSON round trip snapshots the caller's mutable mappings and rejects non-JSON.
    snapshot = json.loads(_json(dict(bundle)))
    if type(snapshot.get("sample")) is not bool:
        raise ReportInputError("sample must be explicitly true or false")
    schedule = _index(_rows(snapshot.get("schedule"), "schedule"), "schedule")
    episodes = _index(_rows(snapshot.get("episodes"), "episodes"), "episode")
    if not snapshot["sample"] and any(episode.get("sample") is True for episode in episodes.values()):
        raise ReportInputError("sample episode cannot be relabelled as non-sample results")
    if episodes.keys() - schedule.keys():
        raise ReportInputError("episode export contains unscheduled slots")
    hashes = snapshot.get("input_hashes", {})
    if not isinstance(hashes, dict) or any(not isinstance(key, str) or not isinstance(value, str) or _HASH.fullmatch(value) is None for key, value in hashes.items()):
        raise ReportInputError("input_hashes must map names to lowercase SHA256")
    label = "SAMPLE / SIMULATED - runtime unverified" if snapshot["sample"] else "EXPORTED RESULTS - execution evidence supplied by producer"
    records: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    all_attempt_ids: set[str] = set()
    for key in sorted(schedule):
        episode = episodes.get(key)
        attempts = [] if episode is None else _rows(episode.get("attempts", []), "attempts")
        attempt_ids: list[str] = []
        for attempt in attempts:
            attempt_id = attempt.get("attempt_id")
            if not isinstance(attempt_id, str) or not attempt_id or attempt_id in all_attempt_ids:
                raise ReportInputError("attempts need globally unique nonempty attempt_id values")
            attempt_ids.append(attempt_id)
            all_attempt_ids.add(attempt_id)
        cost = _attempt_cost(attempts)
        grid_status = schedule[key].get("grid_status")
        recorded = {"slot_id": key, "schedule": schedule[key], "episode": episode,
                    "attempt_ids": attempt_ids, "total_usd": cost, "sample": snapshot["sample"],
                    "input_hashes": hashes, "status": "MISSING" if episode is None else episode.get("status", "UNKNOWN"),
                    "grid_status": grid_status,
                    "interpretation": "descriptive_only" if snapshot["sample"] else "producer_export",
                    "admission": "PENDING" if snapshot["sample"] else "NOT_ASSESSED_BY_REPORTER"}
        if "grid_export" in snapshot:
            recorded["grid_provenance"] = {name: value for name, value in snapshot["grid_export"].items() if name != "rows"}
        records.append(recorded)
        if episode is None:
            failures.append({"slot_id": key, "scenario_id": schedule[key].get("scenario_id"),
                             "code": "MISSING_SLOT", "detail": "paired inference suppressed for affected cell"})
        else:
            status = episode.get("status", "UNKNOWN")
            if not isinstance(status, str) or status.lower() not in {"submitted", "complete", "completed", "success"}:
                failures.append({"slot_id": key, "scenario_id": schedule[key].get("scenario_id"),
                                 "code": "EPISODE_STATUS", "detail": status})
            for failure in _rows(episode.get("failures", []), "failures"):
                failures.append({**failure, "slot_id": key, "scenario_id": schedule[key].get("scenario_id")})
    a_rows = _rows(snapshot.get("outcomes", []), "outcomes")
    a_rows = sorted(a_rows, key=lambda row: (not bool(row.get("reference", False)), str(row.get("agent", "")), str(row.get("cell", "")), _json(row)))
    b_rows = sorted(_matcher_rows(snapshot.get("matcher", [])), key=_json)
    c_rows = sorted(_rows(snapshot.get("diagnostics", []), "diagnostics"), key=_json)
    comparisons = sorted(_rows(snapshot.get("comparisons", []), "comparisons"), key=_json)
    cells_incomplete = sorted({_text(row["schedule"].get("cell")) for row in records
                               if row["episode"] is None or row["grid_status"] in {"pending", "started", "unscored"}})
    for row in a_rows:
        _reconcile_costs(row, records)
        if snapshot["sample"]:
            # A complete fixture grid is descriptive evidence, never permission
            # for study inference or a substitute for custody/admission gates.
            row["inference_allowed"] = False
            row["paired_delta_vs_noaccess"] = "SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY"
            row["paired_delta_ci95"] = "SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY"
            row["inference_status"] = "SAMPLE_DESCRIPTIVE_ONLY"
        elif row.get("inference_allowed") is False:
            row["paired_delta_vs_noaccess"] = "SUPPRESSED_BY_PRODUCER"
            row["paired_delta_ci95"] = "SUPPRESSED_BY_PRODUCER"
            row["inference_status"] = "SUPPRESSED_BY_PRODUCER"
        if _text(row.get("cell")) in cells_incomplete or "HIDDEN_NOACCESS" in cells_incomplete:
            row["inference_allowed"] = False
            row["paired_delta_vs_noaccess"] = "SUPPRESSED_MISSING_SLOT"
            row["paired_delta_ci95"] = "SUPPRESSED_MISSING_SLOT"
            row["inference_status"] = "SUPPRESSED_MISSING_SLOT"
    for pair in comparisons:
        if snapshot["sample"]:
            pair.update(mean_delta=None, percentile_interval=None, interval_excludes_zero=None,
                        inference_allowed=False, report_status="SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY")
        elif pair.get("left_cell") in cells_incomplete or pair.get("right_cell") in cells_incomplete or pair.get("inference_allowed") is not True:
            pair.update(mean_delta=None, percentile_interval=None, interval_excludes_zero=None,
                        inference_allowed=False, report_status="SUPPRESSED_INCOMPLETE_OR_PRODUCER_REFUSAL")
    # Retain producer metrics and every comparison with the exported slot evidence.
    for record in records:
        record["outcomes"] = a_rows
        record["comparisons"] = comparisons
    warnings = {"missing_slot_cells": cells_incomplete,
                "inference": ("SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY" if snapshot["sample"] else
                              "SUPPRESSED_FOR_INCOMPLETE_CELLS" if cells_incomplete else "NOT_ASSESSED_BY_REPORTER"),
                "costs": "UNKNOWN remains UNKNOWN; all attempts including failures retained",
                "diagnostics": "restricted diagnostic, not an adaptive bound; outcomes never adjusted"}
    failure_columns = ("slot_id", "scenario_id", "code", "detail")
    comparison_columns = ("agent_id", "left_cell", "right_cell", "direction", "mean_delta",
                          "percentile_interval", "inference_allowed", "faults", "report_status")
    md = ["# Requirements Discovery Sim results", "", label, "", "Runtime validation is not asserted by this renderer.", "",
          "## Input hashes", "", _md(hashes), "", "## Reporting limitations", "", _md(warnings), "",
          "## Table A — outcomes", "", _table_md(a_rows, _A_COLUMNS),
          "## Supplied paired comparisons (left minus right)", "", _table_md(comparisons, comparison_columns),
          "## Table B — matcher-mediated instrument measures", "", _table_md(b_rows, _B_COLUMNS),
          "## Table C — restricted diagnostics", "", _table_md(c_rows, ("diagnostic", "label", "result")),
          "## Table D — failure list", "", _table_md(failures, failure_columns),
          "## Scheduled slots and attempts", "", _table_md(records, ("slot_id", "status", "attempt_ids", "total_usd")),
          "## Failure taxonomy (not measured counts)", ""]
    md.extend(f"- {code}: {description}" for code, description in FAILURES.items())
    html = ["<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>M22 results</title>",
            "<style>body{font:16px system-ui;margin:2rem;line-height:1.45}table{border-collapse:collapse;display:block;overflow:auto}th,td{border:1px solid #aaa;padding:.4rem;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere}details{margin:.5rem 0}.banner{font-weight:bold;border:2px solid;padding:1rem}</style></head><body>",
            "<h1>Requirements Discovery Sim results</h1>", f"<p class=\"banner\">{escape(label)}</p>",
            "<p>Runtime validation is not asserted by this renderer.</p>",
            f"<h2>Input hashes</h2><pre>{escape(_json(hashes))}</pre>",
            f"<h2>Reporting limitations</h2><pre>{escape(_json(warnings))}</pre>",
            "<h2>Table A — outcomes</h2>", _table_html(a_rows, _A_COLUMNS),
            "<h2>Supplied paired comparisons (left minus right)</h2>", _table_html(comparisons, comparison_columns),
            "<h2>Table B — matcher-mediated instrument measures</h2>", _table_html(b_rows, _B_COLUMNS),
            "<h2>Table C — restricted diagnostics</h2>", _table_html(c_rows, ("diagnostic", "label", "result")),
            "<h2>Table D — failure list</h2>", _table_html(failures, failure_columns),
            "<h2>Every scheduled slot</h2>", _table_html(records, ("slot_id", "status", "attempt_ids", "total_usd")),
            "<h2>Replay timeline (recorded events, per field)</h2>"]
    for row in records:
        html.append(f"<section><h3>{escape(row['slot_id'])}</h3>{_timeline(row)}</section>")
    html.append("<h2>Failure taxonomy (not measured counts)</h2><ul>" + "".join(f"<li>{escape(code)}: {escape(description)}</li>" for code, description in FAILURES.items()) + "</ul></body></html>\n")
    return ReportArtifacts("".join(_json(row) + "\n" for row in records), "\n".join(md) + "\n", "".join(html))


def write_reports(artifacts: ReportArtifacts, output_dir: str | Path) -> tuple[Path, ...]:
    """Write a fresh report directory only; preserve previous report artifacts."""
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=False)
    outputs = {"results.jsonl": artifacts.jsonl, "results.md": artifacts.markdown, "index.html": artifacts.html}
    for name, content in outputs.items():
        with (path / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    return tuple(path / name for name in outputs)


def check_readme_numbers(readme: str, expected: Mapping[str, str]) -> tuple[str, ...]:
    """Check explicit README metric markers against frozen report values.

    Markers are `<!-- reqsim-number:NAME=VALUE -->`. All expected markers must
    occur exactly once, unknown markers fail, and changed values are reported.
    This is not a claim that arbitrary prose numbers have been verified.
    """
    found: dict[str, list[str]] = {}
    for name, value in re.findall(r"<!--\s*reqsim-number:([A-Za-z0-9_.-]+)=([^<>\r\n]*?)\s*-->", readme):
        found.setdefault(name, []).append(value.strip())
    errors = []
    for name in sorted(set(expected) | set(found)):
        if name not in expected:
            errors.append(f"UNKNOWN_METRIC:{name}")
        elif name not in found:
            errors.append(f"MISSING_METRIC:{name}")
        elif len(found[name]) != 1:
            errors.append(f"DUPLICATE_METRIC:{name}")
        elif found[name][0] != expected[name]:
            errors.append(f"NUMBER_MISMATCH:{name}")
    return tuple(errors)
