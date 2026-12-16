import asyncio
import datetime
import json
import re
from pathlib import Path
from typing import Any

import pymupdf as fitz
from docx import Document
from playwright.async_api import async_playwright

from ..config import settings
from ..database import get_db
from .matcher import load_resume_profile, score_job

EXACT_PDF_FILENAME = "jayakrishna_surampudi_data_engineer_3yoe.pdf"


def _safe_slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_").lower()[:40]


def _prioritize_bullets(bullets: list[str], target_skills: list[str]) -> list[str]:
    def relevance(b: str) -> int:
        bl = b.lower()
        return sum(1 for s in target_skills if s in bl)

    return sorted(bullets, key=relevance, reverse=True)


def _reorder_skills(all_skills: list[str], matched_skills: list[str]) -> list[str]:
    matched_set = {s.lower() for s in matched_skills}
    prioritized = [s for s in all_skills if s.lower() in matched_set]
    rest = [s for s in all_skills if s.lower() not in matched_set]
    return prioritized + rest


def _build_tailored_html(
    profile: dict[str, Any],
    job: dict[str, Any],
    tailored_summary: str,
    matched_skills: list[str],
    ordered_skills: list[str],
) -> str:
    links = profile.get("links", {})
    exp_html = ""
    for e in profile["experience"]:
        client_str = f" | Client: {e['client']}" if e.get("client") else ""
        bullets = _prioritize_bullets(e["bullets"], matched_skills)
        bullets_html = "".join(f"<li>{b}</li>" for b in bullets)
        exp_html += f"""
        <div class="job">
            <div class="job-header">
                <span class="role">{e['role']}</span>
                <span class="dates">{e['dates']}</span>
            </div>
            <div class="company">{e['company']}{client_str} &mdash; {e['location']}</div>
            <ul>{bullets_html}</ul>
        </div>
        """

    certs_html = "".join(f"<li>{c}</li>" for c in profile.get("certificates", []))
    edu = profile["education"]
    top_skills_str = ", ".join(ordered_skills[:20])
    other_skills_str = ", ".join(ordered_skills[20:])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  @page {{ size: A4; margin: 14mm 15mm; }}
  body {{
    font-family: Arial, Helvetica, sans-serif;
    font-size: 10pt;
    line-height: 1.42;
    color: #1a1a1a;
    background: #ffffff;
    margin: 0;
  }}
  h1 {{ font-size: 18pt; margin: 0 0 2px 0; color: #0f172a; letter-spacing: 0.5px; }}
  .headline {{ font-size: 10.2pt; font-weight: bold; color: #334155; margin-bottom: 4px; }}
  .contact {{ font-size: 9.2pt; color: #334155; margin-bottom: 12px; border-bottom: 1.5px solid #0f172a; padding-bottom: 8px; }}
  h2 {{
    font-size: 11pt;
    text-transform: uppercase;
    color: #0f172a;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 2px;
    margin: 12px 0 6px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 0 0 6px 0; }}
  .job {{ margin-bottom: 10px; page-break-inside: avoid; }}
  .job-header {{ display: flex; justify-content: space-between; font-weight: bold; font-size: 10pt; }}
  .company {{ font-style: italic; color: #334155; font-size: 9.5pt; margin-bottom: 3px; }}
  ul {{ margin: 2px 0 0 0; padding-left: 16px; }}
  li {{ margin-bottom: 2.5px; }}
</style>
</head>
<body>
  <h1>{profile['name']}</h1>
  <div class="headline">Data Engineer | 3+ Years Experience | Target: {job['title']} ({job['company']})</div>
  <div class="contact">
    {profile['email']} | {profile['phone']} | {profile['location']} |
    LinkedIn: {links.get('linkedin', '')} | GitHub: {links.get('github', '')} | Portfolio: {links.get('portfolio', '')}
  </div>

  <h2>Professional Summary</h2>
  <p>{tailored_summary}</p>

  <h2>Technical Skills (Prioritized for {job['title']})</h2>
  <p><strong>Core &amp; Role-Aligned:</strong> {top_skills_str}</p>
  <p><strong>Additional Platforms &amp; Tools:</strong> {other_skills_str}</p>

  <h2>Professional Experience</h2>
  {exp_html}

  <h2>Education</h2>
  <p><strong>{edu['degree']}</strong> &mdash; {edu['institution']}, {edu['location']} ({edu['dates']})</p>

  <h2>Certifications</h2>
  <ul>{certs_html}</ul>
</body>
</html>"""


async def _render_pdf_from_html(html: str, pdf_path: Path) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html, wait_until="load")
        await page.pdf(path=str(pdf_path), format="A4", print_background=True)
        await browser.close()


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
    ordered_skills = _reorder_skills(profile["skills"], matched_skills)

    company_dir = _safe_slug(job["company"]).title() or "Company"
    job_dir = f"{_safe_slug(job['title'])}_{job_id}"
    out_root = (output_dir or settings.generated_resumes_dir) / company_dir / job_dir
    out_root.mkdir(parents=True, exist_ok=True)

    docx_path = out_root / "resume.docx"
    pdf_path = out_root / EXACT_PDF_FILENAME
    cover_pdf_path = out_root / "cover_letter.pdf"
    cover_path = out_root / "cover_letter.txt"
    metadata_path = out_root / "metadata.json"

    focus_skills = ", ".join(matched_skills[:6]) if matched_skills else "PySpark, SQL, AWS, and Data Warehousing"
    tailored_summary = (
        f"Data Engineer with 3+ years of hands-on experience targeting {job['title']} at {job['company']}, "
        f"specializing in {focus_skills}. Proven track record architecting Medallion Lakehouses (Bronze/Silver/Gold), "
        f"optimizing Spark and Snowflake batch runtimes by 60%+, and building automated PyTest and dbt data quality frameworks."
    )

    # 1. Generate ATS-friendly DOCX (internal editable copy)
    doc = Document()
    doc.add_heading(profile["name"], level=0)
    doc.add_paragraph(f"{profile['email']} | {profile['phone']} | {profile['location']}")
    doc.add_heading("PROFESSIONAL SUMMARY", level=1)
    doc.add_paragraph(tailored_summary)
    doc.add_heading("TECHNICAL SKILLS", level=1)
    doc.add_paragraph(", ".join(ordered_skills))
    doc.add_heading("PROFESSIONAL EXPERIENCE", level=1)
    for exp in profile["experience"]:
        doc.add_heading(f"{exp['role']} — {exp['company']} ({exp['dates']})", level=2)
        for b in _prioritize_bullets(exp["bullets"], matched_skills):
            doc.add_paragraph(b, style="List Bullet")
    doc.save(docx_path)

    # 2. Generate 2-page ATS-friendly PDF via Playwright
    html = _build_tailored_html(profile, job, tailored_summary, matched_skills, ordered_skills)
    asyncio.run(_render_pdf_from_html(html, pdf_path))

    pdf_doc = fitz.open(pdf_path)
    page_count = len(pdf_doc)
    pdf_valid = 2 <= page_count <= 3 and len("".join(p.get_text() for p in pdf_doc)) > 200
    pdf_doc.close()

    # 3. Generate Cover Letter (TXT + PDF)
    cover_text = (
        f"Dear Hiring Team at {job['company']},\n\n"
        f"I am writing to express my interest in the {job['title']} role at {job['company']}. "
        f"With 3+ years of experience as a Data Engineer specializing in {focus_skills}, "
        f"I have architected Medallion Lakehouse pipelines, reduced nightly batch runtimes by 60%+, "
        f"and built automated data quality frameworks.\n\n"
        f"I would welcome the opportunity to contribute to {job['company']}.\n\n"
        f"Sincerely,\n{profile['name']}\n{profile['email']} | {profile['phone']}\n"
    )
    cover_path.write_text(cover_text, encoding="utf-8")

    cpdf = fitz.open()
    cpage = cpdf.new_page()
    cpage.insert_text((50, 60), cover_text, fontsize=10)
    cpdf.save(cover_pdf_path)
    cpdf.close()

    # 4. Write metadata.json
    metadata = {
        "job_id": job_id,
        "company": job["company"],
        "title": job["title"],
        "pdf_filename": EXACT_PDF_FILENAME,
        "page_count": page_count,
        "pdf_valid": pdf_valid,
        "estimated_match_score": match["overall_match"],
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    # 5. Save version in SQLite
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
        "page_count": page_count,
        "pdf_valid": pdf_valid,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "cached": False,
    }
