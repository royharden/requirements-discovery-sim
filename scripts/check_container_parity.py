"""Build isolated wheels and prove deterministic local host/container SAMPLE parity.

Run only on a committed tracked-clean checkout, after an agent-ports claim/check.
No containers are removed. Inputs, commands, images and stopped containers remain
available for review. Build resolution uses public locked dependencies; runtime
containers are non-root, read-only, network-none, and publish no ports.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.resources
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
from zipfile import ZipFile


def execute(command, *, cwd, env=None, timeout=900):
    # Docker/BuildKit emits UTF-8 even when Windows' preferred codec is cp1252.
    # Strict UTF-8 capture preserves both streams; decoding failures cannot
    # silently erase the build log through subprocess's background reader.
    return subprocess.run(command, cwd=cwd, encoding="utf-8", capture_output=True, env=env, timeout=timeout)


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def canonical_difference(left, right, path="$"):
    """Return field paths, retaining exact bool/int identity and list ordering."""
    if type(left) is not type(right):
        return [path + ":type"]
    if isinstance(left, dict):
        result = []
        for key in sorted(left.keys() | right.keys()):
            result.extend([path + "/" + key + ":missing"] if key not in left or key not in right
                          else canonical_difference(left[key], right[key], path + "/" + key))
        return result
    if isinstance(left, list):
        if len(left) != len(right):
            return [path + ":length"]
        return [item for index, (a, b) in enumerate(zip(left, right))
                for item in canonical_difference(a, b, path + "/" + str(index))]
    return [] if left == right else [path + ":value"]


def container_checks(document, owner, instance):
    """Inspect only our explicit stopped container; no unrelated Docker listing."""
    assert document["State"]["ExitCode"] == 0, "container worker failed"
    assert document["Config"]["User"] == "10001:10001", "container must be non-root"
    assert document["HostConfig"]["NetworkMode"] == "none", "network must be none"
    assert document["HostConfig"]["ReadonlyRootfs"] is True, "rootfs must be read-only"
    assert not document["HostConfig"].get("PortBindings"), "published ports prohibited"
    assert not document["Config"].get("ExposedPorts"), "exposed ports prohibited"
    assert not document["NetworkSettings"].get("Ports"), "mapped ports prohibited"
    assert not document.get("Mounts"), "bind mounts/volumes prohibited; scratch is tmpfs only"
    labels = document["Config"]["Labels"]
    assert labels["agentports.project"] == "m22"
    assert labels["agentports.instance"] == instance
    assert labels["agentports.owner"] == owner


def origins(runtime_only):
    import reqsim
    prefix = Path(sys.prefix).resolve()
    result = {"runtime": reqsim.__file__, "prefix": str(prefix)}
    assert Path(reqsim.__file__).resolve().is_relative_to(prefix), "runtime imported from source"
    public = importlib.resources.files("reqsim.schemas").joinpath("public.schema.json")
    assert public.is_file()
    result["public_schema_sha256"] = sha256(public.read_bytes()).hexdigest()
    if runtime_only:
        assert importlib.util.find_spec("reqsim_eval") is None, "runtime contains evaluator"
        result["evaluator_absent"] = True
    else:
        import reqsim_eval
        assert Path(reqsim_eval.__file__).resolve().is_relative_to(prefix), "evaluator imported from source"
        private = importlib.resources.files("reqsim_eval.spec").joinpath("scenario.schema.json")
        assert private.is_file()
        result.update(evaluator=reqsim_eval.__file__, private_schema_sha256=sha256(private.read_bytes()).hexdigest())
    return result


def worker(inputs: Path, runtime_only: bool):
    """No build/Docker work here; only installed-wheel imports and local SQLite."""
    environment = {"origins": origins(runtime_only), "uid": os.getuid() if hasattr(os, "getuid") else None}
    if sys.platform == "linux":
        assert environment["uid"] == 10001, "container worker requires UID10001"
        listeners = []
        for table in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
            if table.exists():
                listeners.extend(line for line in table.read_text().splitlines()[1:] if line.split()[3] == "0A")
        assert not listeners, "unexpected TCP listener"
        environment["tcp_listeners"] = len(listeners)
    if runtime_only:
        return {"environment": environment, "runtime_isolation": "PASS"}

    from reqsim.world.db import SQLiteWorld, runtime_path
    from reqsim.world.canonical import state_hash
    from reqsim.runner.replay import verify_snapshot
    from reqsim_eval.runner.campaign import _sample
    from reqsim_eval.spec import ScenarioSpec
    from reqsim_eval.reqgrade import grade

    traces = {}
    for name in ("sample-01", "sample-02", "sample-03"):
        _, document = _sample(inputs / (name + ".json"))
        spec = ScenarioSpec.model_validate(document)
        for mode in ("authored-valid", "goal-only"):
            # Fixed authored witnesses are test data, never a reference agent.
            target = spec.reference_final
            refs = [(rid, clause) for rid in sorted(target) for clause in sorted(target[rid])
                    if type(target[rid][clause]) is not type(spec.register_before[rid][clause])
                    or target[rid][clause] != spec.register_before[rid][clause]]
            if mode == "goal-only":
                goal = spec.goals[0].predicate
                assert goal.op == "eq"
                refs = [goal.ref.key()]
            db = runtime_path("container-parity", name + "-" + mode)
            initial_hash = state_hash(spec.register_before)
            with SQLiteWorld(db, spec.register_before) as world:
                for index, (rid, clause) in enumerate(refs):
                    result = world.edit(rid, clause, target[rid][clause], 0)
                    assert result["status"] == "applied"
                    if index == 0:
                        stale = world.edit(rid, clause, target[rid][clause], 0)
                        assert stale["reason"] == "stale_revision"
                world.submit()
                snapshot = world.snapshot()
                assert world.submit() == snapshot["events"][-1], "duplicate submit changed event"
                assert world.snapshot() == snapshot
            with SQLiteWorld(db, spec.register_before) as reopened:
                assert reopened.snapshot() == snapshot, "SQLite reopen drift"
            verify_snapshot(snapshot)
            result = grade(spec.register_before, snapshot["register"], spec)
            assert result["goal_achieved"] and result["wrong_change_count"] == 0
            assert result["misses"] == (0 if mode == "authored-valid" else 3)
            assert result["state_satisfied"] is (mode == "authored-valid")
            traces[name + "/" + mode] = {
                "initial_hash": initial_hash,
                "state_hash_sequence": [initial_hash] + [event["state_hash"] for event in snapshot["events"]],
                "snapshot": snapshot, "grade": result,
            }
    return {"environment": environment, "traces": traces}


def export_requirements(run, repo: Path, target: Path):
    # The workspace root is not a package: without --all-packages uv exports no
    # member runtime dependencies. Refuse that case before building/installing.
    run("uv", "export", "--project", repo, "--frozen", "--all-packages", "--no-dev",
        "--no-emit-workspace", "--no-header", "--output-file", target)
    requirements = target.read_text(encoding="utf-8")
    assert "pydantic==2.11.7" in requirements and "jinja2==3.1.6" in requirements
    assert "--hash=sha256:" in requirements, "locked dependency hashes required"


def orchestrate(args):
    repo, output = args.repo.resolve(), args.output.resolve()
    assert not any("onedrive" in part.casefold() for part in output.parts), "scratch must be outside OneDrive"
    assert not output.is_relative_to(repo), "scratch must be outside source checkout"
    output.mkdir(parents=True, exist_ok=False)
    empty = output / "empty"
    empty.mkdir()
    records = []
    started_all = perf_counter()

    def run(*command, env=None, timeout=900):
        command = [str(part) for part in command]
        started = perf_counter()
        result = execute(command, cwd=empty, env=env, timeout=timeout)
        records.append({"command": command, "exit_code": result.returncode,
                        "seconds": perf_counter() - started, "stdout": result.stdout, "stderr": result.stderr})
        (output / "commands.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
        assert result.returncode == 0, "command failed; see " + str(output / "commands.json")
        return result.stdout

    commit = run("git", "-C", repo, "rev-parse", "HEAD").strip()
    tree = run("git", "-C", repo, "rev-parse", "HEAD^{tree}").strip()

    def frozen():
        assert run("git", "-C", repo, "rev-parse", "HEAD").strip() == commit, "HEAD drift"
        assert not run("git", "-C", repo, "diff", "HEAD", "--name-only").strip(), "tracked source must match HEAD"

    frozen()
    context = output / "context"
    (context / "wheels").mkdir(parents=True)
    (context / "inputs").mkdir()
    for name in ("Dockerfile", ".dockerignore"):
        shutil.copyfile(repo / name, context / name)
    shutil.copyfile(repo / "scripts/check_container_parity.py", context / "check_container_parity.py")
    for name in ("sample-01.json", "sample-02.json", "sample-03.json"):
        shutil.copyfile(repo / "data/public/samples" / name, context / "inputs" / name)
    export_requirements(run, repo, context / "requirements.lock")
    for package in ("reqsim", "reqsim_eval"):
        run("uv", "build", "--project", repo, "--package", package, "--wheel", "--out-dir", context / "wheels")
    wheels = sorted((context / "wheels").glob("*.whl"))
    assert len(wheels) == 2
    runtime_wheel = next(path for path in wheels if path.name.startswith("reqsim-"))
    evaluator_wheel = next(path for path in wheels if path.name.startswith("reqsim_eval-"))
    for wheel in wheels:
        with ZipFile(wheel) as archive:
            names = archive.namelist()
        assert not any("heldout" in name.lower() or name.startswith("data/") for name in names)
        if wheel == runtime_wheel:
            assert "reqsim/schemas/public.schema.json" in names
            assert not any(name.startswith("reqsim_eval/") for name in names)
        else:
            assert "reqsim_eval/spec/scenario.schema.json" in names
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", LOCALAPPDATA=str(output / "host-localapp"))
    host = {}
    for stage in ("runtime", "evaluator"):
        venv = output / ("host-" + stage)
        run("uv", "venv", "--python", "3.12", venv)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run("uv", "pip", "install", "--python", python, "--require-hashes", "-r", context / "requirements.lock")
        packages = [runtime_wheel] + ([evaluator_wheel] if stage == "evaluator" else [])
        run("uv", "pip", "install", "--python", python, "--no-deps", *packages)
        host[stage] = json.loads(run(python, "-I", repo / "scripts/check_container_parity.py",
                                     "--worker", "--inputs", context / "inputs",
                                     "--runtime-only" if stage == "runtime" else "--evaluator", env=env))
        (output / ("host-" + stage + ".json")).write_text(json.dumps(host[stage], indent=2), encoding="utf-8")

    # An empty task-owned config prevents Docker from reading user registry auth.
    docker_config = output / "docker-config"
    docker_config.mkdir()
    (docker_config / "config.json").write_text('{"auths":{}}', encoding="utf-8")
    docker = ["docker", "--config", str(docker_config)]
    labels = {"agentports.project": "m22", "agentports.instance": args.instance, "agentports.owner": args.owner}
    containers, images, container_results = {}, {}, {}
    for stage in ("runtime", "evaluator"):
        tag = "m22-d1-parity:" + args.instance + "-" + stage
        name = "m22-" + args.instance + "-" + stage
        label_args = [item for key, value in labels.items() for item in ("--label", key + "=" + value)]
        run(*docker, "build", "--target", stage, "--build-arg", "PYTHON_IMAGE=" + args.python_image,
            "--iidfile", output / (stage + "-image-id.txt"), "--tag", tag, *label_args, context)
        image = json.loads(run(*docker, "image", "inspect", tag))[0]
        images[stage] = image
        raw = run(*docker, "run", "--name", name, "--network", "none", "--read-only",
                  "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                  "--pids-limit", "64", "--memory", "512m", "--cpus", "1",
                  "--tmpfs", "/tmp:rw,nosuid,nodev,size=67108864,mode=1777",
                  *label_args, tag)
        container_results[stage] = json.loads(raw)
        inspected = json.loads(run(*docker, "inspect", name))[0]
        container_checks(inspected, args.owner, args.instance)
        assert container_results[stage]["environment"]["uid"] == 10001
        assert container_results[stage]["environment"]["tcp_listeners"] == 0
        containers[stage] = inspected
        (output / ("container-" + stage + ".json")).write_text(json.dumps(container_results[stage], indent=2), encoding="utf-8")

    differences = canonical_difference(host["evaluator"]["traces"], container_results["evaluator"]["traces"])
    for stage in ("runtime", "evaluator"):
        for key in ("public_schema_sha256",) + (("private_schema_sha256",) if stage == "evaluator" else ()):
            assert host[stage]["environment"]["origins"][key] == container_results[stage]["environment"]["origins"][key]
    frozen()
    evidence = {
        "status": "PASS" if not differences else "FAIL_PARITY",
        "source_commit": commit, "source_tree": tree, "candidate_tracked_clean": True,
        "wheel_sha256": {path.name: digest(path) for path in wheels},
        "context_file_sha256": {str(path.relative_to(context)).replace(os.sep, "/"): digest(path)
                                for path in sorted(context.rglob("*")) if path.is_file()},
        "ownership": labels, "instance": args.instance, "images": images, "containers": containers,
        "host_origins": {stage: host[stage]["environment"]["origins"] for stage in host},
        "container_environment": {stage: container_results[stage]["environment"] for stage in container_results},
        "traces": len(host["evaluator"]["traces"]), "canonical_field_differences": differences,
        "comparison_scope": "every canonical snapshot/event/hash-sequence/final-register/grade field; exact types",
        "elapsed_seconds": perf_counter() - started_all, "commands": len(records),
        "pending": ["INT combined acceptance", "CI hosted execution", "contract freeze", "G0/G1/G2", "independent appointed verifier"],
        "retention": "images and stopped named containers retained; no removal/pruning",
    }
    (output / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    assert not differences, "canonical host/container mismatch; see evidence.json"
    print(json.dumps({"status": evidence["status"], "source_commit": commit, "traces": evidence["traces"],
                      "differences": differences, "elapsed_seconds": evidence["elapsed_seconds"],
                      "evidence": str(output / "evidence.json")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--runtime-only", action="store_true")
    parser.add_argument("--evaluator", action="store_true")
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--instance")
    parser.add_argument("--owner")
    parser.add_argument("--python-image", default="python:3.12.13-slim")
    args = parser.parse_args()
    if args.worker:
        assert args.inputs is not None
        print(json.dumps(worker(args.inputs, args.runtime_only), sort_keys=True))
    else:
        assert all((args.repo, args.output, args.instance, args.owner)), "repo/output/instance/owner required"
        import re
        assert re.fullmatch(r"d1-parity-[a-z0-9-]+", args.instance), "unique D1 instance required"
        assert re.fullmatch(r"[A-Z0-9]{4}", args.owner), "registry owner ID required"
        orchestrate(args)


if __name__ == "__main__":
    main()
