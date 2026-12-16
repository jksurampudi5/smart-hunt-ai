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


def test_cloud_batch_preview_and_snapshot_gate(tmp_path):
    import pytest
    from backend.app.agents.discovery import parse_greenhouse_jobs, save_jobs
    from backend.app.agents.resume_ai import generate_tailored_resume
    from scripts.cloud_batch import execute_cloud_batch, generate_private_preview

    db_file = tmp_path / "cloud_batch.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 9001,
                    "title": "Data Engineer",
                    "location": {"name": "Hyderabad, India"},
                    "content": "<p>Python, PySpark, Databricks.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/9001",
                }
            ]
        },
    )
    save_jobs(jobs, db_file)
    generate_tailored_resume(1, db_path=db_file, output_dir=tmp_path / "gen")

    prev = generate_private_preview(db_path=db_file, out_dir=tmp_path)
    assert prev["items_count"] == 1
    assert (tmp_path / "batch_preview.md").exists()
    assert (tmp_path / "batch_snapshot.json").exists()

    with pytest.raises(ValueError, match="AUTHORIZE_BATCH"):
        asyncio.run(execute_cloud_batch([1], "bad", dry_run=False, confirm_batch="", db_path=db_file))

    with pytest.raises(ValueError, match="Snapshot mismatch"):
        asyncio.run(execute_cloud_batch([1], "wrong_hash", dry_run=False, confirm_batch="AUTHORIZE_BATCH", db_path=db_file))
