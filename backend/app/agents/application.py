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
    "Submission In Progress",
    "Submission Outcome Unknown",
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
        indian_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"country_eligibility\": \"India\"%'"
        ).fetchone()[0]
        remote_india_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE work_arrangement = 'Remote' AND match_details LIKE '%\"country_eligibility\": \"India\"%'"
        ).fetchone()[0]
        worldwide_remote_india_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE work_arrangement = 'Remote' AND match_details LIKE '%\"country_eligibility\": \"Worldwide-India-Eligible\"%'"
        ).fetchone()[0]
        hybrid_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE work_arrangement = 'Hybrid'"
        ).fetchone()[0]
        onsite_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE work_arrangement = 'On-site'"
        ).fetchone()[0]
        jobs_2_5_yoe = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_details LIKE '%\"experience_status\": \"Suitable\"%'"
        ).fetchone()[0]
        action_required = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status IN ('Manual Action Required', 'Pending Candidate Information', 'Submission Outcome Unknown')"
        ).fetchone()[0]
        failed_applications = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status = 'Submission Failed'"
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
        "indian_jobs": indian_jobs,
        "remote_india_jobs": remote_india_jobs,
        "worldwide_remote_india_jobs": worldwide_remote_india_jobs,
        "hybrid_jobs": hybrid_jobs,
        "onsite_jobs": onsite_jobs,
        "jobs_2_5_yoe": jobs_2_5_yoe,
        "action_required": action_required,
        "failed_applications": failed_applications,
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


def list_bulk_review_items(db_path: Path | None = None) -> list[dict[str, Any]]:
    import json

    with get_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT r.id AS resume_id, r.job_id, r.pdf_path, r.docx_path, r.tailored_summary,
                   r.missing_skills, r.created_at,
                   j.company, j.title, j.location, j.experience_required, j.match_score,
                   j.description, j.apply_url, j.verification_status, j.match_details,
                   COALESCE(a.status, 'Resume Generated') AS app_status
            FROM resume_versions r
            JOIN jobs j ON r.job_id = j.id
            LEFT JOIN applications a ON a.job_id = j.id
            WHERE r.id IN (SELECT MAX(id) FROM resume_versions GROUP BY job_id)
              AND (j.match_score IS NULL OR j.match_score > 0)
            ORDER BY j.match_score DESC
            """
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        meta_path = Path(item["pdf_path"]).parent / "metadata.json" if item["pdf_path"] else None
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path and meta_path.exists() else {}
        item["page_count"] = meta.get("page_count", 2)
        item["pdf_valid"] = meta.get("pdf_valid", True)
        item["missing_skills"] = json.loads(item["missing_skills"] or "[]")
        item["match_details"] = json.loads(item["match_details"] or "{}")
        items.append(item)
    return items


def bulk_decide_applications(
    job_ids: list[int], action: str, notes: str = "", db_path: Path | None = None
) -> dict[str, Any]:
    action_map = {
        "approve": "Ready to Submit",
        "reject": "Not Interested",
        "request_changes": "Manual Action Required",
    }
    if action not in action_map:
        raise ValueError(f"Invalid action '{action}'. Must be approve, reject, or request_changes.")
    target_status = action_map[action]
    updated = 0
    with get_db(db_path) as conn:
        for jid in job_ids:
            res_row = conn.execute(
                "SELECT id FROM resume_versions WHERE job_id = ? ORDER BY id DESC LIMIT 1", (jid,)
            ).fetchone()
            rid = res_row["id"] if res_row else None
            conn.execute(
                """
                INSERT INTO applications (job_id, status, resume_version_id, notes)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    resume_version_id = COALESCE(excluded.resume_version_id, applications.resume_version_id),
                    notes = excluded.notes,
                    updated_at = datetime('now')
                """,
                (jid, target_status, rid, notes),
            )
            updated += 1
        conn.commit()
    return {"updated": updated, "status": target_status, "job_ids": job_ids}
