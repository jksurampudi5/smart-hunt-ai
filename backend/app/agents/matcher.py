import json
import re
from pathlib import Path
from typing import Any

from ..config import settings
from ..database import get_db
from .discovery import infer_country_eligibility


MANAGERIAL_EXCLUDES = [
    "data engineering manager",
    "senior manager",
    "engineering manager",
    "technical manager",
    "data architect",
    "cloud architect",
    "solution architect",
    "technical architect",
    "principal architect",
    "enterprise architect",
    "lead data engineer",
    "principal data engineer",
    "staff data engineer",
    "director",
    "vp",
    "vice president",
    "head of",
]


def load_resume_profile(resume_path: Path | None = None) -> dict[str, Any]:
    path = resume_path or settings.resume_master_path
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_experience_range(exp_text: str, description: str = "") -> tuple[int | None, int | None]:
    combined = f"{exp_text} {description}"
    m_range = re.search(r"(\d+)\s*[-–to]+\s*(\d+)\s*\+?\s*years?", combined, re.IGNORECASE)
    if m_range:
        return int(m_range.group(1)), int(m_range.group(2))
    m_single = re.search(r"(\d+)\s*\+?\s*years?", combined, re.IGNORECASE)
    if m_single:
        yrs = int(m_single.group(1))
        return yrs, None
    return None, None


def score_job(job: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    title_lower = (job.get("title") or "").lower()
    min_yrs, max_yrs = _parse_experience_range(
        job.get("experience_required") or "", job.get("description") or ""
    )

    # Hard eligibility filter 1: Managerial / Executive / Architect seniority
    for kw in MANAGERIAL_EXCLUDES:
        if kw in title_lower:
            return {
                "overall_match": 0.0,
                "eligibility_status": "Excluded: Managerial seniority",
                "exclusion_reason": f"Title '{job.get('title')}' matches excluded seniority '{kw}'",
                "skills_matched": [],
                "skills_missing": [],
                "experience_status": "Excluded",
                "experience_mismatch": None,
                "eligibility_concerns": [f"Excluded managerial/architect seniority: {kw}"],
                "reasons": [f"Excluded: Managerial seniority ({kw})"],
            }

    # Hard eligibility filter 2: Minimum experience > 5 years (acceptable: 2-5 years)
    if min_yrs is not None and min_yrs > 5:
        reason = f"Requires {min_yrs}+ years (acceptable range: 2-5 years)"
        return {
            "overall_match": 0.0,
            "eligibility_status": "Excluded: Experience mismatch",
            "exclusion_reason": reason,
            "skills_matched": [],
            "skills_missing": [],
            "experience_status": "Above target",
            "experience_mismatch": reason,
            "eligibility_concerns": [reason],
            "reasons": [f"Excluded: {reason}"],
        }

    # Hard eligibility filter 3: Country restriction (must allow India)
    country_elig = infer_country_eligibility(job.get("location") or "", job.get("description") or "")
    if country_elig == "Restricted-Non-India":
        reason = f"Country restricted ({job.get('location') or 'Non-India'})"
        return {
            "overall_match": 0.0,
            "eligibility_status": "Excluded: Country restriction",
            "exclusion_reason": reason,
            "country_eligibility": country_elig,
            "skills_matched": [],
            "skills_missing": [],
            "experience_status": "Excluded",
            "experience_mismatch": None,
            "eligibility_concerns": [reason],
            "reasons": [f"Excluded: {reason}"],
        }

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

    # 4. Experience fit (2-5 years acceptable; up to 10 pts)
    exp_mismatch = None
    eligibility_concerns = []
    if min_yrs is None:
        exp_score = 8.0
        exp_status = "UNKNOWN"
        eligibility_status = "Experience unknown"
    elif min_yrs < 2:
        exp_score = 8.0
        exp_status = "Below target"
        eligibility_status = "Eligible"
    else:
        exp_score = 10.0
        exp_status = "Suitable"
        eligibility_status = "Eligible"

    if loc_score < 10.0:
        eligibility_concerns.append(f"Location '{job.get('location')}' is outside Hyderabad/Bangalore/Remote")

    overall = round(min(100.0, skill_score + role_score + loc_score + exp_score), 1)
    if overall >= 85:
        match_category = "Excellent match"
    elif overall >= 70:
        match_category = "Good match"
    elif overall >= 55:
        match_category = "Moderate match"
    else:
        match_category = "Low match"

    reasons = [
        f"Eligibility: {eligibility_status}",
        f"Category: {match_category}",
        f"Country Eligibility: {country_elig}",
        f"Matched {len(matched)}/{len(req_skills)} required skills",
        f"Role fit: {job.get('title')}",
        f"Experience: {exp_status}",
        f"Location/Arrangement: {job.get('location') or 'Unspecified'} ({job.get('work_arrangement')})",
    ]

    return {
        "overall_match": overall,
        "match_category": match_category,
        "country_eligibility": country_elig,
        "eligibility_status": eligibility_status,
        "exclusion_reason": None,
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
