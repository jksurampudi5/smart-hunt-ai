from contextlib import asynccontextmanager
import datetime
import json
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from pydantic import BaseModel

from .agents.application import (
    bulk_decide_applications,
    get_dashboard_metrics,
    list_applications,
    list_bulk_review_items,
    prepare_application,
    update_application_status,
)
from .agents.browser_prep import (
    build_batch_snapshot,
    classify_application_readiness,
    run_browser_application_prep,
)
from .agents.discovery import (
    DEFAULT_SOURCES,
    fetch_all_remote_portals,
    fetch_greenhouse_board,
    fetch_lever_board,
    save_jobs,
)
from .agents.interview import generate_interview_prep
from .agents.matcher import match_all_jobs
from .agents.profile import get_candidate_profile, update_candidate_profile
from .agents.resume_ai import generate_tailored_resume
from .config import settings
from .database import get_db, init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://jksurampudi5.github.io",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.app_name,
        "db_path": str(settings.db_path),
    }


@app.get("/api/jobs")
def list_jobs(limit: int = 50):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY discovered_at DESC LIMIT ?", (limit,)
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["required_skills"] = json.loads(item["required_skills"] or "[]")
        item["preferred_skills"] = json.loads(item["preferred_skills"] or "[]")
        result.append(item)
    return {"jobs": result, "count": len(result)}


@app.post("/api/jobs/discover")
async def discover_jobs():
    all_jobs = []
    errors = []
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
    stats = save_jobs(all_jobs)
    matched = match_all_jobs()
    return {"discovered": len(all_jobs), **stats, "matched": matched, "errors": errors}


@app.post("/api/jobs/match")
def run_matching():
    updated = match_all_jobs()
    return {"matched": updated}


@app.post("/api/jobs/{job_id}/tailor-resume")
def tailor_resume(job_id: int):
    try:
        return generate_tailored_resume(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class StatusUpdate(BaseModel):
    status: str
    notes: str = ""


@app.post("/api/applications/{job_id}/prepare")
def api_prepare_application(job_id: int):
    try:
        return prepare_application(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.patch("/api/applications/{job_id}/status")
def api_update_status(job_id: int, body: StatusUpdate):
    try:
        return update_application_status(job_id, body.status, body.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/metrics")
def api_metrics():
    return get_dashboard_metrics()


@app.post("/api/jobs/{job_id}/interview-prep")
def api_interview_prep(job_id: int):
    try:
        return generate_interview_prep(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


def _safe_data_file(file_path: str) -> Path:
    resolved = Path(file_path).resolve()
    data_root = (settings.db_path.parent).resolve()
    if not str(resolved).startswith(str(data_root)) or not resolved.exists():
        raise HTTPException(status_code=404, detail="Document not found")
    return resolved


@app.get("/api/resumes")
def api_list_resumes():
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT r.*, j.company, j.title, j.location
            FROM resume_versions r
            JOIN jobs j ON r.job_id = j.id
            ORDER BY r.created_at DESC
            """
        ).fetchall()
    return {"resumes": [dict(r) for r in rows]}


@app.get("/api/resumes/bulk-review")
def api_bulk_review():
    return {"items": list_bulk_review_items()}


@app.get("/api/resumes/{resume_id}")
def api_get_resume(resume_id: int):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM resume_versions WHERE id = ?", (resume_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Resume version not found")
    return dict(row)


@app.get("/api/resumes/{resume_id}/download")
def api_download_resume(resume_id: int, format: str = Query("pdf", pattern="^(pdf|docx)$")):
    with get_db() as conn:
        row = conn.execute(
            "SELECT pdf_path, docx_path FROM resume_versions WHERE id = ?", (resume_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Resume version not found")
    target = row["pdf_path"] if format == "pdf" else row["docx_path"]
    safe_path = _safe_data_file(target or "")
    return FileResponse(safe_path, filename=safe_path.name)


@app.get("/api/resumes/{resume_id}/cover-letter")
def api_download_cover_letter(resume_id: int, format: str = Query("pdf", pattern="^(pdf|txt)$")):
    with get_db() as conn:
        row = conn.execute(
            "SELECT pdf_path FROM resume_versions WHERE id = ?", (resume_id,)
        ).fetchone()
    if not row or not row["pdf_path"]:
        raise HTTPException(status_code=404, detail="Cover letter not found")
    cl_path = Path(row["pdf_path"]).parent / f"cover_letter.{format}"
    safe_path = _safe_data_file(str(cl_path))
    return FileResponse(safe_path, filename=safe_path.name)


@app.get("/api/applications")
def api_list_applications():
    return {"applications": list_applications()}


@app.post("/api/applications/{job_id}/browser-prepare")
def api_browser_prepare(job_id: int):
    try:
        return classify_application_readiness(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/applications/{job_id}/automate")
async def api_browser_automate(
    job_id: int, dry_run: bool = True, confirm_submit: bool = False
):
    if not dry_run and not confirm_submit:
        raise HTTPException(
            status_code=400,
            detail="Live submission requires explicit confirm_submit=true",
        )
    try:
        return await run_browser_application_prep(job_id, dry_run=dry_run)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/profile")
def api_get_profile():
    return get_candidate_profile()


@app.put("/api/profile")
def api_update_profile(updates: dict):
    return update_candidate_profile(updates)


@app.get("/api/reports")
def api_list_reports():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM daily_reports ORDER BY report_date DESC LIMIT 30"
        ).fetchall()
    return {"reports": [dict(r) for r in rows]}


class BulkDecisionRequest(BaseModel):
    job_ids: list[int]
    action: str
    notes: str = ""


@app.post("/api/applications/bulk-decision")
def api_bulk_decision(body: BulkDecisionRequest):
    try:
        return bulk_decide_applications(body.job_ids, body.action, body.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/applications/batch-preview")
def api_batch_preview():
    return build_batch_snapshot()


@app.post("/api/applications/batch-submit")
async def api_batch_submit(
    dry_run: bool = True, confirm_batch: bool = False, snapshot_hash: str = ""
):
    if not dry_run and not confirm_batch:
        raise HTTPException(
            status_code=400,
            detail="Batch live submission requires explicit confirm_batch=true",
        )
    snapshot = build_batch_snapshot()
    if not dry_run and snapshot_hash != snapshot["snapshot_hash"]:
        raise HTTPException(
            status_code=409,
            detail="Batch snapshot mismatch: approved jobs or PDFs changed; refresh preview and re-authorize.",
        )
    results = []
    for item in snapshot["ready_items"]:
        results.append(await run_browser_application_prep(item["job_id"], dry_run=dry_run))
    return {
        "processed": len(results),
        "excluded": snapshot["excluded_count"],
        "snapshot_hash": snapshot["snapshot_hash"],
        "dry_run": dry_run,
        "results": results,
    }


@app.get("/api/scheduler/status")
def api_scheduler_status():
    init_db()
    with get_db() as conn:
        state = conn.execute("SELECT paused, updated_at FROM scheduler_state WHERE id = 1").fetchone()
        runs = conn.execute(
            "SELECT * FROM scheduler_runs ORDER BY id DESC LIMIT 20"
        ).fetchall()
    paused = bool(state and state["paused"])
    history = []
    for r in runs:
        item = dict(r)
        item["errors"] = json.loads(item.get("errors_json") or "[]")
        history.append(item)
    last_run = history[0] if history else None
    next_exec = None
    if last_run and last_run.get("started_at") and not paused:
        dt = datetime.datetime.fromisoformat(last_run["started_at"])
        next_exec = (dt + datetime.timedelta(seconds=3600)).isoformat()
    return {
        "enabled": not paused,
        "interval_seconds": 3600,
        "last_run": last_run,
        "next_execution": next_exec,
        "history": history,
    }


@app.post("/api/scheduler/pause")
def api_scheduler_pause():
    init_db()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO scheduler_state (id, paused, updated_at) VALUES (1, 1, datetime('now')) ON CONFLICT(id) DO UPDATE SET paused = 1, updated_at = datetime('now')"
        )
        conn.commit()
    return {"enabled": False}


@app.post("/api/scheduler/resume")
def api_scheduler_resume():
    init_db()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO scheduler_state (id, paused, updated_at) VALUES (1, 0, datetime('now')) ON CONFLICT(id) DO UPDATE SET paused = 0, updated_at = datetime('now')"
        )
        conn.commit()
    return {"enabled": True}
