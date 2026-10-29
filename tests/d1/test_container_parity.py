"""Negative controls for the container evidence checker."""
import copy
from pathlib import Path
import runpy

import pytest

HARNESS = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/check_container_parity.py"))


def clean_inspect():
    return {
        "State": {"ExitCode": 0},
        "Config": {"User": "10001:10001", "Labels": {
            "agentports.project": "m22", "agentports.instance": "d1-parity-test", "agentports.owner": "0E43"}},
        "HostConfig": {"NetworkMode": "none", "ReadonlyRootfs": True},
        "NetworkSettings": {}, "Mounts": [],
    }


def test_canonical_comparison_reports_exact_field():
    # what_bug_this_catches: comparing only final hashes hides wrong event/grade fields.
    compare = HARNESS["canonical_difference"]
    original = {"sequence": ["abc", "def"], "grade": {"misses": 0, "ok": True}}
    assert compare(original, copy.deepcopy(original)) == []
    assert compare(original, {**original, "grade": {"misses": 0, "ok": 1}}) == ["$/grade/ok:type"]
    assert compare(original, {**original, "sequence": ["abc", "wrong"]}) == ["$/sequence/1:value"]
    assert compare({"a": 1}, {}) == ["$/a:missing"]


@pytest.mark.parametrize("case", ["root", "network", "writable", "published", "exposed", "mapped", "mount", "owner", "failed"])
def test_inspection_refuses_weakened_container(case):
    # what_bug_this_catches: a successful worker is insufficient isolation evidence.
    check = HARNESS["container_checks"]
    document = clean_inspect()
    check(document, "0E43", "d1-parity-test")
    if case == "root":
        document["Config"]["User"] = "0"
    elif case == "network":
        document["HostConfig"]["NetworkMode"] = "bridge"
    elif case == "writable":
        document["HostConfig"]["ReadonlyRootfs"] = False
    elif case == "published":
        document["HostConfig"]["PortBindings"] = {"80/tcp": [{"HostPort": "24000"}]}
    elif case == "exposed":
        document["Config"]["ExposedPorts"] = {"80/tcp": {}}
    elif case == "mapped":
        document["NetworkSettings"]["Ports"] = {"80/tcp": []}
    elif case == "mount":
        document["Mounts"] = [{"Type": "bind", "RW": True}]
    elif case == "owner":
        document["Config"]["Labels"]["agentports.owner"] = "OTHER"
    else:
        document["State"]["ExitCode"] = 1
    with pytest.raises(AssertionError):
        check(document, "0E43", "d1-parity-test")


def test_workspace_export_requires_member_dependencies(tmp_path):
    # what_bug_this_catches: root-only uv export silently produces an empty dependency file.
    target = tmp_path / "requirements.lock"
    commands = []

    def empty_export(*command):
        commands.append(command)
        target.write_text("", encoding="utf-8")

    with pytest.raises(AssertionError):
        HARNESS["export_requirements"](empty_export, tmp_path, target)
    assert "--all-packages" in commands[0]


def test_utf8_capture_preserves_both_docker_streams(tmp_path):
    # what_bug_this_catches: UTF-8 byte0x81 makes Windows cp1252 reader lose a log stream.
    import sys
    result = HARNESS["execute"](
        [sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes([208,129])); sys.stderr.buffer.write(bytes([208,129]))"],
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == chr(1025)
