"""P2 public world positive/negative controls, with local-only SQLite files."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from reqsim.runner.replay import ReplayError, verify_snapshot
from reqsim.world.canonical import state_hash
from reqsim.world.db import SQLiteWorld, runtime_path

INITIAL = {"R": {"n": 1, "s": "original", "b": False}}


def disk_path():
    return runtime_path("d2-validation", uuid.uuid4().hex)


def test_cas_types_terminal_detachment_and_replay():
    with SQLiteWorld(":memory:", INITIAL) as world:
        detached = world.register()
        detached["R"]["n"] = 999
        assert world.register() == INITIAL
        assert world.edit("R", "n", 2, 0)["status"] == "applied"
        for args, reason in [(("R", "n", 3, 0), "stale_revision"),
                             (("R", "n", True, 1), "invalid_value_type"),
                             (("R", "n", 3, True), "invalid_revision"),
                             (("X", "n", 3, 0), "unknown_cell")]:
            assert world.edit(*args)["reason"] == reason
        assert world.register()["R"]["n"] == 2
        # Equal-value accepted CAS still advances revision.
        assert world.edit("R", "n", 2, 1)["revision"] == 2
        submit = world.submit()
        before = world.snapshot()
        assert world.submit() == submit
        assert world.edit("R", "n", 4, 2)["reason"] == "terminal"
        assert world.snapshot() == before
        with pytest.raises(ValueError, match="terminal"):
            world.record("test", {})
        assert verify_snapshot(before) == before


def test_strings_are_data_and_snapshots_are_exclusive(tmp_path):
    text = "'; DROP TABLE world; -- https://example.invalid/ $(touch NEVER)"
    with SQLiteWorld(":memory:", INITIAL) as world:
        world.edit("R", "s", text, 0)
        assert world.register()["R"]["s"] == text
        path = world.export_snapshot(tmp_path / "snapshot.json")
        with pytest.raises(FileExistsError):
            world.export_snapshot(path)
        assert verify_snapshot(world.snapshot())["register"]["R"]["s"] == text


@pytest.mark.parametrize("mutation", ["before_hash", "state_hash", "sequence", "revision", "final", "missing", "after_terminal"])
def test_replay_rejects_corruption(mutation):
    with SQLiteWorld(":memory:", INITIAL) as world:
        world.edit("R", "n", 2, 0)
        world.submit()
        snapshot = world.snapshot()
    if mutation in {"before_hash", "state_hash"}:
        snapshot["events"][0][mutation] = "0" * 64
    elif mutation == "sequence":
        snapshot["events"][0]["sequence"] = True
    elif mutation == "revision":
        snapshot["events"][0]["payload"]["revision"] = True
    elif mutation == "final":
        snapshot["register"]["R"]["n"] = 3
    elif mutation == "missing":
        snapshot["events"].pop(0)
    else:
        snapshot["events"].append(deepcopy(snapshot["events"][-1]))
        snapshot["events"][-1]["sequence"] = 3
    with pytest.raises(ReplayError):
        verify_snapshot(snapshot)


def test_transaction_failure_rolls_back_state_and_event():
    with SQLiteWorld(":memory:", INITIAL) as world:
        before = world.snapshot()
        append = world._append
        def fail(*args):
            append(*args)
            raise RuntimeError("injected after event insert")
        world._append = fail
        with pytest.raises(RuntimeError, match="injected"):
            world.edit("R", "n", 2, 0)
        assert world.snapshot() == before


def test_two_connections_stale_cas_and_reopen():
    path = disk_path()
    with SQLiteWorld(path, INITIAL) as first, SQLiteWorld(path) as second:
        assert first.edit("R", "n", 2, 0)["status"] == "applied"
        assert second.edit("R", "n", 3, 0)["reason"] == "stale_revision"
        assert second.register()["R"]["n"] == 2
    with SQLiteWorld(path, INITIAL) as reopened:
        assert reopened.revisions()["R"]["n"] == 1
        verify_snapshot(reopened.snapshot())
    with pytest.raises(ValueError, match="differs"):
        SQLiteWorld(path, {"R": {"n": 10}})


@pytest.mark.parametrize("committed", [False, True])
def test_process_crash_reopen_atomicity(committed):
    path = disk_path()
    code = '''import os,sys
from reqsim.world.db import SQLiteWorld
w=SQLiteWorld(sys.argv[1], {"R":{"n":1,"s":"original","b":False}})
if sys.argv[2] == "True":
    w.edit("R","n",2,0)
else:
    original=w._append
    def crash(*args):
        original(*args)
        os._exit(73)
    w._append=crash
    w.edit("R","n",2,0)
os._exit(73)
'''
    process = subprocess.run([sys.executable, "-c", code, str(path), str(committed)], capture_output=True)
    assert process.returncode == 73, process.stderr
    with SQLiteWorld(path, INITIAL) as world:
        assert world.register()["R"]["n"] == (2 if committed else 1)
        assert len(world.events()) == (1 if committed else 0)
        verify_snapshot(world.snapshot())


def test_disk_world_close_reopen_revisions_and_snapshot_match():
    """A closed disk world is readable by a later connection on the same LOCALAPPDATA file."""
    path = disk_path()
    root = path.parents[1]
    assert root == Path(os.environ["LOCALAPPDATA"]).resolve() / "PortfolioBuilder" / "reqsim"
    assert "onedrive" not in str(path).casefold()
    with SQLiteWorld(path, INITIAL) as writer:
        assert writer.edit("R", "n", 2, 0)["status"] == "applied"
        written_revisions = writer.revisions()
        written_snapshot = writer.snapshot()
    assert path.is_file()
    with SQLiteWorld(path) as reader:
        assert reader.revisions() == written_revisions
        assert reader.snapshot() == written_snapshot
        verify_snapshot(reader.snapshot())


def test_local_path_refusal_and_trial_isolation(tmp_path):
    with pytest.raises(ValueError, match="LOCALAPPDATA"):
        SQLiteWorld(tmp_path / "forbidden.sqlite3", INITIAL)
    for token in ("../escape", "a/b", "", "x.y"):
        with pytest.raises(ValueError, match="safe opaque"):
            runtime_path(token, "trial")
    with SQLiteWorld(":memory:", INITIAL) as first, SQLiteWorld(":memory:", INITIAL) as second:
        first.edit("R", "n", 2, 0)
        assert second.register() == INITIAL
        assert second.events() == []
    assert state_hash(INITIAL) == state_hash({"R": {"s": "original", "b": False, "n": 1}})
