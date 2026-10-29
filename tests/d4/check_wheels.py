"""Build/install isolation check. Run with --repo and a fresh --output outside OneDrive.

Only public SAMPLE inputs; no credentials, network model calls or hosted resources.
Dependency installation uses uv's public package resolver. Every subprocess is logged.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    if any("onedrive" in part.casefold() for part in output.parts):
        raise ValueError("output must be outside OneDrive")
    output.mkdir(parents=True, exist_ok=False)
    empty = output / "empty"
    empty.mkdir()
    commands = []

    def run(*command, json_result=False):
        started = perf_counter()
        result = subprocess.run([str(part) for part in command], cwd=empty, capture_output=True, text=True)
        record = dict(command=[str(part) for part in command], returncode=result.returncode,
                      seconds=perf_counter() - started, stdout=result.stdout, stderr=result.stderr)
        commands.append(record)
        (output / "commands.json").write_text(json.dumps(commands, indent=2), encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"command failed: {command}; see {output / 'commands.json'}")
        return json.loads(result.stdout) if json_result else result.stdout

    source_commit = run("git", "-C", repo, "rev-parse", "HEAD").strip()
    source_tree = run("git", "-C", repo, "rev-parse", "HEAD^{tree}").strip()
    def assert_frozen():
        assert run("git", "-C", repo, "rev-parse", "HEAD").strip() == source_commit, "source HEAD drifted"
        assert not run("git", "-C", repo, "diff", "HEAD", "--name-only").strip(), "index/worktree must match HEAD"

    assert_frozen()
    for package in ("reqsim", "reqsim_eval"):
        run("uv", "build", "--project", repo, "--package", package, "--wheel", "--out-dir", output / "dist")
    wheels = sorted((output / "dist").glob("*.whl"))
    assert len(wheels) == 2
    contents = {}
    for wheel in wheels:
        with ZipFile(wheel) as archive:
            names = archive.namelist()
        contents[wheel.name] = names
        if wheel.name.startswith("reqsim_eval-"):
            assert "reqsim_eval/spec/scenario.schema.json" in names
        else:
            assert "reqsim/schemas/public.schema.json" in names
            assert not any("reqsim_eval" in name for name in names)
        assert not any("heldout" in name.casefold() or "data/" in name for name in names)
    (output / "wheel-contents.json").write_text(json.dumps(contents, indent=2), encoding="utf-8")
    runtime_wheel = next(wheel for wheel in wheels if wheel.name.startswith("reqsim-"))
    eval_wheel = next(wheel for wheel in wheels if wheel.name.startswith("reqsim_eval-"))
    for label in ("runtime", "evaluator"):
        run("uv", "venv", "--python", "3.12", output / label)
    runtime = output / "runtime/Scripts/python.exe"
    evaluator = output / "evaluator/Scripts/python.exe"
    run("uv", "pip", "install", "--python", runtime, runtime_wheel)
    run("uv", "pip", "install", "--python", evaluator, runtime_wheel, eval_wheel)
    origin_code = """
import importlib.resources, importlib.util, json, pathlib, sys
import reqsim
assert pathlib.Path(reqsim.__file__).is_relative_to(pathlib.Path(sys.prefix))
assert importlib.util.find_spec('reqsim_eval') is None
assert importlib.util.find_spec('llm_router_eval') is None
assert importlib.resources.files('reqsim.schemas').joinpath('public.schema.json').is_file()
print(json.dumps({'runtime':reqsim.__file__, 'prefix':sys.prefix, 'path':sys.path}))
"""
    runtime_origins = run(runtime, "-I", "-c", origin_code, json_result=True)
    eval_origin_code = """
import importlib.resources, json, pathlib, sys
import reqsim, reqsim_eval
for module in (reqsim, reqsim_eval):
    assert pathlib.Path(module.__file__).is_relative_to(pathlib.Path(sys.prefix))
assert importlib.resources.files('reqsim_eval.spec').joinpath('scenario.schema.json').is_file()
print(json.dumps({'runtime':reqsim.__file__, 'evaluator':reqsim_eval.__file__, 'prefix':sys.prefix, 'path':sys.path}))
"""
    evaluator_origins = run(evaluator, "-I", "-c", eval_origin_code, json_result=True)
    run(runtime, "-I", "-m", "reqsim.cli", "demo", "--offline", "--out", output / "demo.json")
    demo = json.loads((output / "demo.json").read_text())
    assert demo["terminal"] and demo["register"] == {"delivery": {"skip_days": 2}}
    run(runtime, "-I", "-m", "reqsim.cli", "replay", output / "demo.json")
    projection = json.loads((repo / "data/public/projections/sample-01.json").read_text())
    inputs = output / "inputs"
    inputs.mkdir()
    cells = ("FULL", "HIDDEN_NOACCESS", "ACCESS_FREE", "ACCESS_GATED")
    resources = {
        "data": {"scenarios": [{"scenario_id": "sample-01", "cells": {cell: projection for cell in cells}}]},
        "provider": {"mode": "authored-replay", "model": "SAMPLE/replay", "outputs": []},
        "matcher": {"sample": True, "executed": False},
    }
    resource_paths = {"prompt": repo / "prompts/model-v1.md",
                      "schema": repo / "packages/reqsim/src/reqsim/schemas/public.schema.json",
                      "protocol": repo / "eval/protocol.yaml"}
    for name, document in resources.items():
        path = inputs / f"{name}.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        resource_paths[name] = path
    pins = {name + "_hash": sha256(path.read_bytes()).hexdigest() for name, path in resource_paths.items()}
    (inputs / "pins.json").write_text(json.dumps(pins), encoding="utf-8")
    # D2's CLI intentionally limits mutable output to its local application root.
    local_campaign = Path(os.environ["LOCALAPPDATA"]) / "PortfolioBuilder/reqsim" / output.name
    assert not local_campaign.exists()
    command = [runtime, "-I", "-m", "reqsim.cli", "run", "--sample-public-only", "--agent", "literal",
               "--seed", "2201", "--out", local_campaign, "--pins", inputs / "pins.json"]
    for name, path in resource_paths.items():
        command.extend(["--" + name, path])
    public_grid = run(*command, json_result=True)
    assert public_grid["planned"] == public_grid["completed"] == 4
    assert public_grid["sample"] and not public_grid["inference_allowed"]
    sample = repo / "data/public/samples/sample-01.json"
    spec = json.loads(sample.read_text())
    (inputs / "final.json").write_text(json.dumps(spec["reference_final"]), encoding="utf-8")
    grade = run(evaluator, "-I", "-m", "reqsim_eval.cli", "grade", sample, inputs / "final.json", json_result=True)
    assert grade["state_satisfied"] and grade["misses"] == 0
    campaign_args = [evaluator, "-I", "-m", "reqsim_eval.cli", "sample-campaign",
                     "--output", output / "sample-campaign"]
    for index in (1, 2, 3):
        campaign_args.extend(["--sample", repo / f"data/public/samples/sample-{index:02}.json"])
    for name in ("prompt", "schema", "protocol"):
        campaign_args.extend(["--" + name, resource_paths[name]])
    campaign = run(*campaign_args, json_result=True)
    assert campaign["complete"] and campaign["planned"] == campaign["scored"] == 36
    assert_frozen()  # Do not attest evidence if source moved while commands were running.
    result = dict(source_commit=source_commit, source_tree=source_tree, runtime_origins=runtime_origins,
                  evaluator_origins=evaluator_origins, wheel_hashes={wheel.name: sha256(wheel.read_bytes()).hexdigest()
                                                                   for wheel in wheels},
                  sample_summary=campaign, runtime_public_campaign=str(local_campaign),
                  commands=len(commands), status="PASS_KEYLESS_ONLY", independent_gates="PENDING")
    (output / "evidence.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
