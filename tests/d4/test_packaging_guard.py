"""Independent synthetic Git control for build evidence attribution."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("staged", [False, True])
def test_wheel_check_refuses_tracked_drift_before_any_build(tmp_path, staged):
    # what_bug_this_catches: staged product bytes built while evidence incorrectly pins HEAD.
    repo = tmp_path / "synthetic-repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    git("init")
    (repo / "candidate.txt").write_text("original", encoding="utf-8")
    git("add", "candidate.txt")
    git("-c", "user.name=Synthetic test", "-c", "user.email=test@example.invalid",
        "commit", "-m", "synthetic base")
    (repo / "candidate.txt").write_text("changed", encoding="utf-8")
    if staged:
        git("add", "candidate.txt")
    helper = Path(__file__).with_name("check_wheels.py")
    output = tmp_path / "evidence"
    result = subprocess.run([sys.executable, "-B", str(helper), "--repo", str(repo), "--output", str(output)],
                            capture_output=True, text=True)
    assert result.returncode != 0 and "index/worktree must match HEAD" in result.stderr
    commands = json.loads((output / "commands.json").read_text())
    assert all(command["command"][0] == "git" for command in commands)
    assert not (output / "dist").exists()
