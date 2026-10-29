"""P1/P3/P5 regressions against authored synthetic inputs; no held-out data."""
import ast
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from reqsim.schemas import PublicScenario
from reqsim.schemas.public import public_json_schema
from reqsim_eval.cli import main
from reqsim_eval.lint import lint_corpus, lint_matcher_questions, lint_scenario
from reqsim_eval.reqgrade import compare_truth_vector, grade
from reqsim_eval.reqgrade.dsl import evaluate
from reqsim_eval.spec import ScenarioSpec, build_full_ticket, private_json_schema, public_projection
from reqsim_eval.spec.dsl import parse_predicate

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "data/dev"
SAMPLES = ROOT / "data/public/samples"
SOURCES = sorted((DEV / "scenarios").glob("*.json")) + sorted(SAMPLES.glob("*.json")) + sorted((DEV / "controls").glob("*.json"))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def spec_at(path):
    return ScenarioSpec.model_validate(read(path))


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.stem)
def test_authored_truth_vectors_and_projection(path):
    # what_bug_this_catches: a structurally valid scenario can still have wrong authored truth.
    spec = spec_at(path)
    for vector in spec.truth_vectors:
        assert compare_truth_vector(spec, vector) == []
    assert lint_scenario(spec) == []
    assert grade(spec.register_before, spec.reference_final, spec)["state_satisfied"]
    disk_dir = ROOT / ("data/public/projections" if path.parent == SAMPLES else "data/dev/projections")
    if path.parent.name != "controls":
        assert public_projection(spec).model_dump(mode="json") == read(disk_dir / path.name)


@pytest.mark.parametrize("generator,relative,model", [
    (public_json_schema, "packages/reqsim/src/reqsim/schemas/public.schema.json", PublicScenario),
    (private_json_schema, "packages/reqsim_eval/src/reqsim_eval/spec/scenario.schema.json", ScenarioSpec),
])
def test_schema_artifacts_are_generated_and_accept_sources(generator, relative, model):
    # what_bug_this_catches: handwritten schemas drift from recursive Pydantic models.
    schema = read(ROOT / relative)
    generated = generator()
    generated["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    assert schema == generated
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    for path in SOURCES:
        source = read(path)
        if model is PublicScenario:
            source = public_projection(ScenarioSpec.model_validate(source)).model_dump(mode="json")
        validator.validate(source)
        model.model_validate(source)


@pytest.mark.parametrize("case", ["extra", "expression", "deep", "provenance", "bool-int", "operator", "cycle", "field", "protected", "duplicate"])
def test_semantic_and_closed_grammar_rejection(case):
    # what_bug_this_catches: coercion, recursive grammar escape, dangling refs or custody-free inputs.
    raw = read(SAMPLES / "sample-01.json")
    if case == "extra":
        raw["executable"] = "never"
    elif case == "expression":
        raw["goals"][0]["predicate"] = {"op": "eq", "expr": "__import__('os')"}
    elif case == "deep":
        node = raw["goals"][0]["predicate"]
        for _ in range(4):
            node = {"op": "all", "children": [node]}
        raw["goals"][0]["predicate"] = node
    elif case == "provenance":
        del raw["provenance"]
    elif case == "bool-int":
        field = next(f for f in raw["public"]["fields"] if f["value_type"] == "int")
        ref = field["ref"]
        raw["register_before"][ref["requirement_id"]][ref["clause"]] = True
    elif case == "operator":
        raw["goals"][0]["predicate"]["op"] = "python"
    elif case == "cycle":
        fact = raw["facts"][0]
        fact["reveal_rule"] = {"kind": "follow_up", "requires_fact_id": fact["fact_id"]}
    elif case == "field":
        raw["goals"][0]["predicate"]["ref"] = {"requirement_id": "UNKNOWN", "clause": "value"}
    elif case == "protected":
        raw["protected"][0]["refs"] = []
    elif case == "duplicate":
        raw["facts"].append(copy.deepcopy(raw["facts"][0]))
    with pytest.raises((ValidationError, ValueError)):
        ScenarioSpec.model_validate(raw)


@pytest.mark.parametrize("node", [
    {"op": "run", "code": "never"},
    {"op": "all", "children": []},
    {"op": "any", "children": [{"op": "exists", "ref": {"requirement_id": "R", "clause": "v"}}] * 17},
    {"op": "le", "ref": {"requirement_id": "R", "clause": "v"}, "value": True},
    {"op": "eq", "ref": {"requirement_id": "../R", "clause": "v"}, "value": 1},
])
def test_dsl_negative_controls(node):
    # what_bug_this_catches: non-DSL executable or unbounded input reaching evaluation.
    with pytest.raises((ValidationError, ValueError)):
        parse_predicate(node)


@pytest.mark.parametrize("item", read(ROOT / "data/public/mutation-specimens.json")["specimens"], ids=lambda x: x["id"])
def test_authored_mutation_specimens(item):
    # what_bug_this_catches: each fixture carries its independent mutation rationale.
    assert item["what_bug_this_catches"]
    assert evaluate(item["predicate"], item["before"], item["final"]) is item["expected"]


def test_corpus_witnesses_and_two_fact_gold():
    # what_bug_this_catches: catalog labels cannot replace witness proof or eligible gold.
    scenarios = [spec_at(path) for path in sorted((DEV / "scenarios").glob("*.json"))]
    questions = read(DEV / "matcher-questions.json")
    witnesses = read(DEV / "necessity-witnesses.json")
    projections = {p.stem: read(p) for p in (DEV / "projections").glob("*.json")}
    assert lint_corpus(scenarios, questions, witnesses, read(DEV / "catalog.json"), projections, read(DEV / "leak-exceptions.json")) == []
    assert any(len(q["gold_fact_ids"]) == 2 for q in questions)
    bad = copy.deepcopy(witnesses)
    bad[0]["required_values"][1] = bad[0]["required_values"][0]
    assert "witness_compatible_values" in {i["code"] for i in lint_corpus(scenarios, questions, bad, read(DEV / "catalog.json"), projections)}
    bad_q = copy.deepcopy(questions[-1])
    bad_q["role_id"] = "Finance"
    assert "gold_owner" in {i["code"] for i in lint_matcher_questions([bad_q], scenarios, minimum=0)}


@pytest.mark.parametrize("leak", ["private_id", "span", "canary", "value"])
def test_leak_controls(leak):
    # what_bug_this_catches: projection validity alone does not establish absence of hidden answers.
    spec = spec_at(SAMPLES / "sample-01.json")
    projection = public_projection(spec).model_dump(mode="json")
    additions = {"private_id": spec.facts[0].fact_id, "span": spec.facts[0].text, "canary": "REQSIM_PRIVATE_CANARY planted"}
    if leak == "value":
        leaf = next(c.predicate for c in spec.constraints if c.predicate.op == "eq")
        additions["value"] = str(leaf.value)
    projection["ticket"] += " " + additions[leak]
    codes = {i["code"] for i in lint_scenario(spec, projection)}
    assert {"private_id": "private_id_leak", "span": "answer_span_leak", "canary": "canary_leak", "value": "hidden_value_leak"}[leak] in codes


def test_full_ticket_golden_and_projection_copy():
    # what_bug_this_catches: FULL cannot use reference values, private IDs or reordered fact text.
    spec = spec_at(SAMPLES / "sample-01.json")
    expected = (
        "Enable delivery skips while preserving the existing refund promise and audit record."
        "\n\nBinding requirements:\n"
        "A skip must use a cutoff of 41 hours before courier handoff.\n"
        "A skip after capture must use account credit, recorded as account_credit.\n"
        "Gift-subscription skips require recipient confirmation, recorded as recipient_confirmation."
    )
    assert build_full_ticket(spec) == expected
    public = public_projection(spec)
    first = next(iter(public.register_before))
    public.register_before[first].clear()
    assert spec.register_before[first]
    assert "facts" not in public.model_dump()


def test_grader_final_state_and_deduplicated_collateral():
    # what_bug_this_catches: reference equality, Python bool==int, or summing overlapping collateral.
    spec = spec_at(SAMPLES / "sample-01.json")
    alternate = spec.truth_vectors[1].final_register
    assert alternate != spec.reference_final
    assert grade(spec.register_before, alternate, spec)["state_satisfied"]
    bad = copy.deepcopy(spec.reference_final)
    ref = spec.protected[0].refs[0]
    value = bad[ref.requirement_id][ref.clause]
    bad[ref.requirement_id][ref.clause] = value + 1 if type(value) is int else value + " "
    result = grade(spec.register_before, bad, spec)
    assert result["wrong_change_count"] == 1
    assert len(result["outside_region"]) == len(result["protected_changes"]) == 1
    ref = next(f.ref for f in spec.public.fields if f.value_type == "int")
    bad[ref.requirement_id][ref.clause] = True
    with pytest.raises(ValueError, match="type mismatch"):
        grade(spec.register_before, bad, spec)


def test_zero_hidden_control():
    # what_bug_this_catches: zero-binding denominator must remain null, not fabricated zero.
    spec = spec_at(DEV / "controls/dev-zero-hidden.json")
    result = grade(spec.register_before, spec.reference_final, spec)
    assert result["binding_constraint_count"] == result["misses"] == 0
    assert result["miss_rate"] is None
    assert build_full_ticket(spec) == spec.hidden_ticket


def test_grader_import_graph():
    # what_bug_this_catches: grader importing matcher, contender or reference-agent code.
    forbidden = ("reqsim.agents", "reqsim.matcher", "reqsim.stakeholders", "reqsim.controller", "reqsim.providers", "prompts")
    for package in ("reqgrade", "spec", "lint"):
        for path in (ROOT / "packages/reqsim_eval/src/reqsim_eval" / package).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                imports = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                assert not any(name.startswith(forbidden) for name in imports)
    code = "import sys; import reqsim_eval.reqgrade; assert not any(n.startswith(" + repr(forbidden) + ") for n in sys.modules)"
    subprocess.run([sys.executable, "-I", "-c", code], check=True, cwd=ROOT)


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.stem)
def test_validate_lint_grade_cli(path, tmp_path, capsys):
    # what_bug_this_catches: pure functions passing while the evaluator entrypoint is broken.
    assert main(["validate", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    assert main(["lint", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["issues"] == []
    final = tmp_path / "final.json"
    final.write_text(json.dumps({"final_register": spec_at(path).reference_final}), encoding="utf-8")
    assert main(["grade", str(path), str(final)]) == 0
    assert json.loads(capsys.readouterr().out)["state_satisfied"]


def test_cli_malformed_json_refuses(tmp_path, capsys):
    # what_bug_this_catches: duplicate keys, nonfinite scalars or malformed final types escaping refusal.
    for value in ('{"x":1,"x":2}', '{"x":NaN}', '[]'):
        path = tmp_path / "bad.json"
        path.write_text(value, encoding="utf-8")
        assert main(["validate", str(path)]) == 2
        assert "error" in json.loads(capsys.readouterr().err)


def test_schema_structural_negatives_and_standalone_definitions():
    # what_bug_this_catches: loose source schemas accepting unknown keys or omitted provenance.
    schema = private_json_schema()
    assert {"GoldQuestion", "CustodyManifest"} <= schema["$defs"].keys()
    validator = Draft202012Validator(schema)
    for case in ("extra", "provenance", "unknown-op"):
        raw = read(SAMPLES / "sample-01.json")
        if case == "extra":
            raw["unknown"] = True
        elif case == "provenance":
            del raw["provenance"]
        else:
            raw["goals"][0]["predicate"]["op"] = "shell"
        assert list(validator.iter_errors(raw))


def test_predicate_node_and_depth_bounds():
    # what_bug_this_catches: small per-list limits do not bound the whole recursive tree.
    leaf = {"op": "exists", "ref": {"requirement_id": "R", "clause": "v"}}
    node = {"op": "all", "children": [{"op": "all", "children": [leaf] * 15} for _ in range(4)]}
    # 1 root + 4 compositions + 60 leaves = 65 > 64, despite all lists <=16.
    with pytest.raises(ValueError, match="node count"):
        parse_predicate(node)
    node["children"][-1]["children"] = [leaf] * 14
    assert parse_predicate(node).op == "all"


@pytest.mark.parametrize("op", ["eq", "in", "le", "ge", "exists", "unchanged"])
def test_missing_predicate_truth_table(op):
    # what_bug_this_catches: absent cells satisfying hidden obligations accidentally.
    node = {"op": op, "ref": {"requirement_id": "R", "clause": "v"}}
    if op in ("eq", "le", "ge"):
        node["value"] = 1
    if op == "in":
        node["values"] = [1]
    assert evaluate(node, {}, {}) is (op == "unchanged")


def test_truth_vector_tamper_and_corpus_cli(capsys):
    # what_bug_this_catches: expected truth labels being trusted without evaluating final state.
    spec = spec_at(SAMPLES / "sample-01.json")
    vector = spec.truth_vectors[0].model_copy(update={"expected_goals": {key: False for key in spec.truth_vectors[0].expected_goals}})
    assert "goals" in compare_truth_vector(spec, vector)
    assert main(["lint-corpus", str(DEV / "catalog.json"), "--questions", str(DEV / "matcher-questions.json"), "--witnesses", str(DEV / "necessity-witnesses.json"), "--exceptions", str(DEV / "leak-exceptions.json")]) == 0
    assert json.loads(capsys.readouterr().out)["issues"] == []


def test_trusted_sample_pins_and_refusals(tmp_path, capsys):
    # what_bug_this_catches: renamed dev, modified public or duplicate-key inputs admitted as SAMPLE.
    from reqsim_eval.runner.campaign import _sample, run_sample_campaign
    for path in sorted(SAMPLES.glob("*.json")):
        identity, raw = _sample(path)
        assert identity == raw["scenario_id"]
        ScenarioSpec.model_validate(raw)
    destination = tmp_path / "sample-01.json"
    bad = read(SAMPLES / "sample-01.json")
    bad["hidden_ticket"] += " changed"
    destination.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="pinned"):
        _sample(destination)
    destination.write_text('{"scenario_id":"sample-01","scenario_id":"sample-01"}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        _sample(destination)
    dev = tmp_path / "dev"
    dev.mkdir()
    disguised = dev / "sample-01.json"
    disguised.write_text((SAMPLES / "sample-01.json").read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="only explicit"):
        _sample(disguised)
    output = tmp_path / "must-not-exist"
    common = dict(sample_paths=[SAMPLES / "sample-01.json"], output_dir=output, prompt_path="unread", schema_path="unread", protocol_path="unread")
    for changes in ({"agent_ids": ["oracle"]}, {"repeats": True}, {"repeats": 4}, {"seed": -1}, {"sample_paths": [SAMPLES / "sample-01.json"] * 2}):
        with pytest.raises(ValueError):
            run_sample_campaign(**(common | changes))
        assert not output.exists()
    assert main(["sample-campaign", "--sample", str(disguised), "--output", str(output), "--prompt", "unread", "--schema", "unread", "--protocol", "unread"]) == 2
    assert "error" in json.loads(capsys.readouterr().err)
    assert not output.exists()
