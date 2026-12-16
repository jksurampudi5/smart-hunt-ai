import datetime
import json
import re
from pathlib import Path
from typing import Any

import pymupdf as fitz
from docx import Document

from ..config import settings
from ..database import get_db
from .matcher import load_resume_profile, score_job


def _safe_slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_").lower()[:40]


def _prioritize_bullets(bullets: list[str], target_skills: list[str]) -> list[str]:
    def relevance(b: str) -> int:
        bl = b.lower()
        return sum(1 for s in target_skills if s in bl)

    return sorted(bullets, key=relevance, reverse=True)


def generate_tailored_resume(
    job_id: int,
    db_path: Path | None = None,
    resume_path: Path | None = None,
    output_dir: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    profile = load_resume_profile(resume_path)
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise ValueError(f"Job {job_id} not found")
        job = dict(row)
        job["required_skills"] = json.loads(job["required_skills"] or "[]")

        if not force:
            existing = conn.execute(
                "SELECT * FROM resume_versions WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
            if existing and existing["pdf_path"] and Path(existing["pdf_path"]).exists():
                ex_dir = Path(existing["pdf_path"]).parent
                return {
                    "resume_version_id": existing["id"],
                    "docx_path": existing["docx_path"],
                    "pdf_path": existing["pdf_path"],
                    "cover_letter_pdf_path": str(ex_dir / "cover_letter.pdf"),
                    "cover_letter_path": str(ex_dir / "cover_letter.txt"),
                    "matched_skills": [],
                    "missing_skills": json.loads(existing["missing_skills"] or "[]"),
                    "cached": True,
                }

    match = score_job(job, profile)
    matched_skills = match["skills_matched"]
    missing_skills = match["skills_missing"]

    company_dir = _safe_slug(job["company"]).title() or "Company"
    job_dir = f"{_safe_slug(job['title'])}_{job_id}"
    out_root = (output_dir or settings.generated_resumes_dir) / company_dir / job_dir
    out_root.mkdir(parents=True, exist_ok=True)

    docx_path = out_root / "resume.docx"
    pdf_path = out_root / "resume.pdf"
    cover_pdf_path = out_root / "cover_letter.pdf"
    cover_path = out_root / "cover_letter.txt"
    metadata_path = out_root / "metadata.json"

    tailored_summary = (
        f"Data Engineer with 3+ years of hands-on experience in "
        f"{', '.join(matched_skills[:6]) if matched_skills else 'PySpark, SQL, AWS, and Data Warehousing'}. "
        f"Proven track record building scalable Medallion Lakehouses, optimizing Spark/Snowflake runtimes by 60%+, "
        f"and delivering automated data quality frameworks."
    )

    # 1. Generate ATS-friendly DOCX
    doc = Document()
    doc.add_heading(profile["name"], level=0)
    doc.add_paragraph(
        f"{profile['email']} | {profile['phone']} | {profile['location']}"
    )
    doc.add_heading("PROFESSIONAL SUMMARY", level=1)
    doc.add_paragraph(tailored_summary)

    doc.add_heading("TECHNICAL SKILLS", level=1)
    doc.add_paragraph(", ".join(profile["skills"]))

    doc.add_heading("PROFESSIONAL EXPERIENCE", level=1)
    for exp in profile["experience"]:
        header = f"{exp['role']} — {exp['company']} ({exp['dates']})"
        doc.add_heading(header, level=2)
        for b in _prioritize_bullets(exp["bullets"], matched_skills):
            doc.add_paragraph(b, style="List Bullet")

    doc.add_heading("EDUCATION & CERTIFICATES", level=1)
    edu = profile["education"]
    doc.add_paragraph(f"{edu['degree']}, {edu['institution']} ({edu['dates']})")
    for cert in profile.get("certificates", []):
        doc.add_paragraph(cert, style="List Bullet")

    doc.save(docx_path)

    # 2. Generate clean PDF via PyMuPDF
    pdf = fitz.open()
    page = pdf.new_page()
    lines = [
        profile["name"],
        f"{profile['email']} | {profile['phone']} | {profile['location']}",
        "",
        "PROFESSIONAL SUMMARY",
        tailored_summary,
        "",
        "TECHNICAL SKILLS",
        ", ".join(profile["skills"][:25]),
        "",
        "PROFESSIONAL EXPERIENCE",
    ]
    for exp in profile["experience"][:4]:
        lines.append(f"{exp['role']} - {exp['company']} ({exp['dates']})")
        for b in _prioritize_bullets(exp["bullets"], matched_skills)[:3]:
            lines.append(f"  * {b}")
    page.insert_text((40, 50), "\n".join(lines), fontsize=9)
    pdf.save(pdf_path)
    pdf.close()

    # 3. Generate Cover Letter
    cover_text = (
        f"Dear Hiring Team at {job['company']},\n\n"
        f"I am writing to express my interest in the {job['title']} role. "
        f"With 3+ years of experience as a Data Engineer specializing in {', '.join(matched_skills[:5]) or 'PySpark, SQL, and AWS'}, "
        f"I have architected Medallion Lakehouse pipelines, reduced nightly batch runtimes by 60%+, "
        f"and built automated data quality frameworks.\n\n"
        f"I would welcome the opportunity to contribute to {job['company']}.\n\n"
        f"Sincerely,\n{profile['name']}\n{profile['email']} | {profile['phone']}\n"
    )
    cover_path.write_text(cover_text, encoding="utf-8")

    # 3b. Generate Cover Letter PDF
    cpdf = fitz.open()
    cpage = cpdf.new_page()
    cpage.insert_text((50, 60), cover_text, fontsize=10)
    cpdf.save(cover_pdf_path)
    cpdf.close()

    # 3c. Write metadata.json
    metadata = {
        "job_id": job_id,
        "company": job["company"],
        "title": job["title"],
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    # 4. Save version in SQLite
    with get_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO resume_versions (job_id, version_name, pdf_path, docx_path, tailored_summary, missing_skills)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                f"{job['company']} - {job['title']}",
                str(pdf_path),
                str(docx_path),
                tailored_summary,
                json.dumps(missing_skills),
            ),
        )
        version_id = cur.lastrowid
        conn.commit()

    return {
        "resume_version_id": version_id,
        "docx_path": str(docx_path),
        "pdf_path": str(pdf_path),
        "cover_letter_pdf_path": str(cover_pdf_path),
        "cover_letter_path": str(cover_path),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "cached": False,
    }
