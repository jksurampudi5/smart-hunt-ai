from pathlib import Path
from typing import Any

from ..database import get_db
from .resume_ai import generate_tailored_resume

ALLOWED_STATUSES = {
    "Discovered",
    "Matched",
    "Analyzed",
    "Shortlisted",
    "Resume Generated",
    "Application Prepared",
    "Ready for Approval",
    "Pending Candidate Information",
    "Ready to Submit",
    "Submitted",
    "Applied",
    "Submission Failed",
    "Manual Action Required",
    "Assessment",
    "Interview",
    "Rejected",
    "Offer",
    "Not Interested",
}


def prepare_application(
    job_id: int,
    db_path: Path | None = None,
    resume_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    res_info = generate_tailored_resume(
        job_id=job_id, db_path=db_path, resume_path=resume_path, output_dir=output_dir
    )
    with get_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO applications (job_id, status, resume_version_id, cover_letter_path)
            VALUES (?, 'Ready for Approval', ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = 'Ready for Approval',
                resume_version_id = excluded.resume_version_id,
                cover_letter_path = excluded.cover_letter_path,
                updated_at = datetime('now')
            """,
            (job_id, res_info["resume_version_id"], res_info["cover_letter_path"]),
        )
        conn.commit()
    return {"job_id": job_id, "status": "Ready for Approval", **res_info}


def update_application_status(
    job_id: int, status: str, notes: str = "", db_path: Path | None = None
) -> dict[str, Any]:
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {sorted(ALLOWED_STATUSES)}")
    with get_db(db_path) as conn:
        applied_clause = ", applied_at = datetime('now')" if status == "Applied" else ""
        conn.execute(
            f"""
            INSERT INTO applications (job_id, status, notes)
            VALUES (?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                notes = excluded.notes,
                updated_at = datetime('now')
                {applied_clause}
            """,
            (job_id, status, notes),
        )
        conn.commit()
    return {"job_id": job_id, "status": status, "notes": notes}


def get_dashboard_metrics(db_path: Path | None = None) -> dict[str, Any]:
    with get_db(db_path) as conn:
        total_jobs = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        jobs_today = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE date(discovered_at) = date('now')"
        ).fetchone()[0]
        high_matches = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_score >= 75"
        ).fetchone()[0]
        eligible_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"eligibility_status\": \"Eligible\"%'"
        ).fetchone()[0]
        excluded_experience = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"eligibility_status\": \"Excluded: Experience mismatch\"%'"
        ).fetchone()[0]
        excluded_managerial = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"eligibility_status\": \"Excluded: Managerial seniority\"%'"
        ).fetchone()[0]
        experience_unknown = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"eligibility_status\": \"Experience unknown\"%'"
        ).fetchone()[0]
        prepared = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status IN ('Resume Generated', 'Ready for Approval')"
        ).fetchone()[0]
        submitted = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status IN ('Applied', 'Assessment', 'Interview', 'Rejected', 'Offer')"
        ).fetchone()[0]
        interviews = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status = 'Interview'"
        ).fetchone()[0]
        rejections = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status = 'Rejected'"
        ).fetchone()[0]

    response_rate = round((interviews / submitted) * 100, 1) if submitted > 0 else 0.0
    return {
        "total_jobs": total_jobs,
        "jobs_today": jobs_today,
        "high_matches": high_matches,
        "eligible_jobs": eligible_jobs,
        "excluded_experience": excluded_experience,
        "excluded_managerial": excluded_managerial,
        "experience_unknown": experience_unknown,
        "applications_prepared": prepared,
        "applications_submitted": submitted,
        "interviews": interviews,
        "rejections": rejections,
        "response_rate": response_rate,
    }


def list_applications(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*, j.company, j.title, j.location, j.apply_url, j.match_score,
                   r.pdf_path, r.docx_path
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            LEFT JOIN resume_versions r ON a.resume_version_id = r.id
            ORDER BY a.updated_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]
