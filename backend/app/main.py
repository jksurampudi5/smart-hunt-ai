from contextlib import asynccontextmanager
import json
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel

from .agents.application import (
    get_dashboard_metrics,
    prepare_application,
    update_application_status,
)
from .agents.discovery import fetch_greenhouse_board, fetch_lever_board, save_jobs
from .agents.interview import generate_interview_prep
from .agents.matcher import match_all_jobs
from .agents.resume_ai import generate_tailored_resume
from .config import settings
from .database import get_db, init_db


DEFAULT_SOURCES = [
    {"type": "greenhouse", "token": "databricks", "company": "Databricks"},
    {"type": "greenhouse", "token": "airbnb", "company": "Airbnb"},
    {"type": "lever", "token": "atlassian", "company": "Atlassian"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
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
