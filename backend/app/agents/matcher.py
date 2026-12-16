import json
import re
from pathlib import Path
from typing import Any

from ..config import settings
from ..database import get_db


def load_resume_profile(resume_path: Path | None = None) -> dict[str, Any]:
    path = resume_path or settings.resume_master_path
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_min_years(exp_text: str) -> int | None:
    if not exp_text:
        return None
    m = re.search(r"(\d+)", exp_text)
    return int(m.group(1)) if m else None


def score_job(job: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    resume_skills = {s.lower() for s in profile.get("skills", [])}
    req_skills = [s.lower() for s in (job.get("required_skills") or [])]

    matched = sorted([s for s in req_skills if s in resume_skills])
    missing = sorted([s for s in req_skills if s not in resume_skills])

    # 1. Skill compatibility (up to 60 pts)
    if req_skills:
        skill_score = (len(matched) / len(req_skills)) * 60.0
    else:
        skill_score = 30.0

    # 2. Role seniority & title fit (up to 15 pts)
    title_lower = (job.get("title") or "").lower()
    if "senior data engineer" in title_lower or "data engineer" in title_lower:
        role_score = 15.0
    elif any(k in title_lower for k in ["big data", "etl", "analytics engineer", "lakehouse"]):
        role_score = 12.0
    else:
        role_score = 5.0

    # 3. Location & Work Arrangement (up to 15 pts)
    loc_lower = (job.get("location") or "").lower()
    arr_lower = (job.get("work_arrangement") or "").lower()
    if any(c in loc_lower for c in ["hyderabad", "bangalore", "bengaluru", "india"]) or arr_lower == "remote":
        loc_score = 15.0
    elif "remote" in loc_lower:
        loc_score = 15.0
    else:
        loc_score = 5.0

    # 4. Experience fit (candidate has 3+ years; up to 10 pts)
    min_yrs = _parse_min_years(job.get("experience_required") or "")
    exp_mismatch = None
    eligibility_concerns = []
    if min_yrs is None:
        exp_score = 8.0
        exp_status = "Not specified"
    elif min_yrs < 2:
        exp_score = 8.0
        exp_status = "Below target"
    elif min_yrs <= 4:
        exp_score = 10.0
        exp_status = "Suitable"
    elif min_yrs <= 6:
        exp_score = 6.0
        exp_status = "Above target"
        exp_mismatch = f"Requires {min_yrs}+ years (candidate target: 3-4 years)"
    else:
        exp_score = 2.0
        exp_status = "Above target"
        exp_mismatch = f"Requires {min_yrs}+ years (exceeds 3-4 years target)"
        eligibility_concerns.append(exp_mismatch)

    if loc_score < 10.0:
        eligibility_concerns.append(f"Location '{job.get('location')}' is outside Hyderabad/Bangalore/Remote")

    overall = round(min(100.0, skill_score + role_score + loc_score + exp_score), 1)
    reasons = [
        f"Matched {len(matched)}/{len(req_skills)} required skills",
        f"Role fit: {job.get('title')}",
        f"Experience: {exp_status}",
        f"Location/Arrangement: {job.get('location') or 'Unspecified'} ({job.get('work_arrangement')})",
    ]
    if exp_mismatch:
        reasons.append(exp_mismatch)

    return {
        "overall_match": overall,
        "skills_matched": matched,
        "skills_missing": missing,
        "experience_status": exp_status,
        "experience_mismatch": exp_mismatch,
        "eligibility_concerns": eligibility_concerns,
        "reasons": reasons,
    }


def match_all_jobs(db_path: Path | None = None, resume_path: Path | None = None) -> int:
    profile = load_resume_profile(resume_path)
    updated = 0
    with get_db(db_path) as conn:
        rows = conn.execute("SELECT * FROM jobs").fetchall()
        for r in rows:
            job = dict(r)
            job["required_skills"] = json.loads(job["required_skills"] or "[]")
            result = score_job(job, profile)
            conn.execute(
                "UPDATE jobs SET match_score = ?, match_details = ? WHERE id = ?",
                (result["overall_match"], json.dumps(result), job["id"]),
            )
            updated += 1
        conn.commit()
    return updated
