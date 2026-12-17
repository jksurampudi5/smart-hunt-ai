import asyncio
import datetime
import fcntl
import json
import os
import time
from pathlib import Path
from typing import Any

from backend.app.agents.application import update_application_status
from backend.app.agents.browser_prep import (
    classify_application_readiness,
    passes_standing_authorization,
    run_browser_application_prep,
)

from backend.app.agents.discovery import (
    DEFAULT_SOURCES,
    fetch_all_remote_portals,
    fetch_greenhouse_board,
    fetch_lever_board,
    save_jobs,
)
from backend.app.agents.matcher import match_all_jobs
from backend.app.agents.resume_ai import generate_tailored_resume
from backend.app.config import settings
from backend.app.database import get_db, init_db

LOCK_PATH = settings.db_path.parent / "scheduler.lock"


def is_scheduler_paused(db_path: Path | None = None) -> bool:
    with get_db(db_path) as conn:
        row = conn.execute("SELECT paused FROM scheduler_state WHERE id = 1").fetchone()
        return bool(row and row["paused"])


def set_scheduler_paused(paused: bool, db_path: Path | None = None) -> None:
    with get_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO scheduler_state (id, paused, updated_at)
            VALUES (1, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET paused = excluded.paused, updated_at = datetime('now')
            """,
            (1 if paused else 0,),
        )
        conn.commit()


async def run_hourly_cycle(db_path: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    if is_scheduler_paused(db_path):
        if db_path is None:
            from scripts.cloud_batch import generate_private_preview
            generate_private_preview()

        return {"status": "paused", "jobs_discovered": 0, "resumes_generated": 0, "applications_processed": 0}

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        if db_path is None:
            from scripts.cloud_batch import generate_private_preview
            generate_private_preview()

        return {"status": "skipped_overlap", "jobs_discovered": 0, "resumes_generated": 0, "applications_processed": 0}

    started_dt = datetime.datetime.now(datetime.timezone.utc)
    t0 = time.monotonic()
    errors: list[dict[str, str]] = []
    all_jobs = []
    resumes_generated = 0
    apps_processed = 0

    try:
        for src in DEFAULT_SOURCES:
            try:
                if src["type"] == "greenhouse":
                    all_jobs.extend(await fetch_greenhouse_board(src["token"], src["company"]))
                elif src["type"] == "lever":
                    all_jobs.extend(await fetch_lever_board(src["token"], src["company"]))
            except Exception as exc:
                errors.append({"source": src["company"], "error": str(exc)})

        remote_jobs, remote_errors = await fetch_all_remote_portals()
        all_jobs.extend(remote_jobs)
        errors.extend(remote_errors)

        stats = save_jobs(all_jobs, db_path=db_path)
        match_all_jobs(db_path=db_path)

        # Generate tailored resumes for eligible jobs not yet in resume_versions (never auto-submit)
        with get_db(db_path) as conn:
            rows = conn.execute(
                """
                SELECT j.id, j.match_details
                FROM jobs j
                LEFT JOIN resume_versions r ON r.job_id = j.id
                WHERE r.id IS NULL
                """
            ).fetchall()

        for r in rows:
            details = json.loads(r["match_details"] or "{}")
            if str(details.get("eligibility_status", "")).startswith("Excluded"):
                continue
            try:
                res = generate_tailored_resume(r["id"], db_path=db_path)
                if not res.get("cached"):
                    resumes_generated += 1
            except Exception as exc:
                errors.append({"job_id": str(r["id"]), "error": str(exc)})

        # Unattended submission within standing authorization rules (only when UNATTENDED_SUBMIT=true)
        if os.environ.get("UNATTENDED_SUBMIT", "false").lower() == "true":
            with get_db(db_path) as conn:
                unattempted = conn.execute(
                    """
                    SELECT j.* FROM jobs j
                    LEFT JOIN applications a ON a.job_id = j.id
                    WHERE a.id IS NULL
                    """
                ).fetchall()
            for j in unattempted:
                job_dict = dict(j)
                readiness = classify_application_readiness(job_dict["id"], db_path=db_path)
                ok, reason = passes_standing_authorization(job_dict, readiness)
                if ok:
                    await run_browser_application_prep(job_dict["id"], db_path=db_path, dry_run=False)
                    apps_processed += 1
                else:
                    update_application_status(job_dict["id"], "Manual Action Required", reason, db_path=db_path)

        ended_dt = datetime.datetime.now(datetime.timezone.utc)
        duration = round(time.monotonic() - t0, 2)
        run_status = "completed_with_errors" if errors else "completed"

        with get_db(db_path) as conn:
            conn.execute(
                """
                INSERT INTO scheduler_runs (
                    started_at, ended_at, duration_seconds, status,
                    jobs_discovered, resumes_generated, applications_processed, errors_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    started_dt.isoformat(),
                    ended_dt.isoformat(),
                    duration,
                    run_status,
                    stats["inserted"],
                    resumes_generated,
                    apps_processed,
                    json.dumps(errors),
                ),
            )
            conn.commit()

        if db_path is None:
            from scripts.cloud_batch import generate_private_preview
            generate_private_preview()

        return {
            "status": run_status,
            "started_at": started_dt.isoformat(),
            "ended_at": ended_dt.isoformat(),
            "duration_seconds": duration,
            "jobs_discovered": stats["inserted"],
            "resumes_generated": resumes_generated,
            "applications_processed": apps_processed,
            "errors": errors,
        }
    finally:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
        lock_file.close()


if __name__ == "__main__":
    result = asyncio.run(run_hourly_cycle())
    print(json.dumps(result, indent=2))
