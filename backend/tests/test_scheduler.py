import asyncio
import fcntl

from backend.app.database import init_db
from scripts.hourly_run import LOCK_PATH, is_scheduler_paused, run_hourly_cycle, set_scheduler_paused


def test_scheduler_pause_and_resume(tmp_path):
    db_file = tmp_path / "sched.db"
    init_db(db_file)
    assert is_scheduler_paused(db_file) is False
    set_scheduler_paused(True, db_file)
    assert is_scheduler_paused(db_file) is True
    res = asyncio.run(run_hourly_cycle(db_path=db_file))
    assert res["status"] == "paused"
    set_scheduler_paused(False, db_file)
    assert is_scheduler_paused(db_file) is False


def test_scheduler_prevents_overlap(tmp_path):
    db_file = tmp_path / "sched_lock.db"
    init_db(db_file)
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        res = asyncio.run(run_hourly_cycle(db_path=db_file))
        fcntl.flock(lf, fcntl.LOCK_UN)
    assert res["status"] == "skipped_overlap"
