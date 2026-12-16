import datetime
import json
from pathlib import Path
from typing import Any

from ..config import settings
from ..database import get_db
from .profile import get_candidate_profile

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


async def inspect_application_form(url: str) -> dict[str, Any]:
    if not PLAYWRIGHT_AVAILABLE:
        return {
            "playwright_available": False,
            "fields_detected": [],
            "has_captcha": False,
            "note": "Playwright not installed in .venv",
        }
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=15000)
        inputs = await page.eval_on_selector_all(
            "input, select, textarea",
            "els => els.map(e => ({tag: e.tagName, name: e.name || e.id || '', type: e.type || ''}))",
        )
        content = (await page.content()).lower()
        has_captcha = any(k in content for k in ["captcha", "recaptcha", "hcaptcha", "turnstile"])
        await browser.close()
        return {
            "playwright_available": True,
            "fields_detected": inputs[:30],
            "has_captcha": has_captcha,
        }


async def fill_form_on_page(
    page: Any,
    profile: dict[str, str],
    resume_pdf: Path,
    cover_letter_pdf: Path | None = None,
    submit: bool = False,
) -> dict[str, Any]:
    content = (await page.content()).lower()
    has_captcha = any(k in content for k in ["captcha", "recaptcha", "hcaptcha", "turnstile"])
    if has_captcha:
        return {"status": "Manual Action Required", "fields_completed": [], "confirmation": None, "reason": "CAPTCHA detected"}

    field_map = {
        "input[name*='name' i], input[id*='name' i]": profile.get("full_name", ""),
        "input[name*='email' i], input[id*='email' i], input[type='email']": profile.get("email", ""),
        "input[name*='phone' i], input[id*='phone' i], input[type='tel']": profile.get("phone", ""),
        "input[name*='linkedin' i], input[id*='linkedin' i]": profile.get("linkedin_url", ""),
        "input[name*='location' i], input[id*='location' i]": profile.get("current_location", ""),
    }
    completed: list[str] = []
    for selector, value in field_map.items():
        if not value:
            continue
        loc = page.locator(selector).first
        if await loc.count() > 0:
            await loc.fill(value)
            completed.append(selector)

    resume_input = page.locator("input[type='file'][name*='resume' i], input[type='file']").first
    if await resume_input.count() > 0 and resume_pdf.exists():
        await resume_input.set_input_files(str(resume_pdf))
        completed.append("resume_upload")

    if cover_letter_pdf and cover_letter_pdf.exists():
        cl_input = page.locator("input[type='file'][name*='cover' i]").first
        if await cl_input.count() > 0:
            await cl_input.set_input_files(str(cover_letter_pdf))
            completed.append("cover_letter_upload")

    confirmation = None
    if submit:
        btn = page.locator("button[type='submit'], input[type='submit']").first
        if await btn.count() > 0:
            await btn.click()
            await page.wait_for_timeout(300)
            confirmation = await page.locator("body").inner_text()
            return {"status": "Submitted", "fields_completed": completed, "confirmation": confirmation[:200]}

    return {"status": "Application Prepared", "fields_completed": completed, "confirmation": None}


def classify_application_readiness(
    job_id: int,
    db_path: Path | None = None,
    resume_path: Path | None = None,
    profile_path: Path | None = None,
) -> dict[str, Any]:
    prof = get_candidate_profile(resume_path=resume_path, profile_path=profile_path)
    with get_db(db_path) as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not job:
            raise ValueError(f"Job {job_id} not found")
        app_row = conn.execute(
            "SELECT * FROM applications WHERE job_id = ?", (job_id,)
        ).fetchone()
        res_row = conn.execute(
            "SELECT * FROM resume_versions WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,)
        ).fetchone()

    if app_row and app_row["status"] in {"Submitted", "Applied"}:
        classification = "Duplicate Application"
    elif job["is_expired"]:
        classification = "Expired Job"
    elif job["source"] not in {"greenhouse", "lever"}:
        classification = "Unsupported Application Portal"
    elif not res_row or not res_row["pdf_path"] or not Path(res_row["pdf_path"]).exists():
        classification = "Manual Action Required"
    elif Path(res_row["pdf_path"]).name != "jayakrishna_surampudi_data_engineer_3yoe.pdf":
        classification = "Manual Action Required"
    elif prof["missing_fields"]:
        classification = "Pending Candidate Information"
    else:
        classification = "Ready to Submit"

    return {
        "job_id": job_id,
        "company": job["company"],
        "title": job["title"],
        "apply_url": job["apply_url"],
        "classification": classification,
        "missing_fields": prof["missing_fields"],
        "optional_missing_fields": prof.get("optional_missing_fields", []),
        "playwright_available": PLAYWRIGHT_AVAILABLE,
    }


async def run_browser_application_prep(
    job_id: int,
    db_path: Path | None = None,
    resume_path: Path | None = None,
    profile_path: Path | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    readiness = classify_application_readiness(
        job_id, db_path=db_path, resume_path=resume_path, profile_path=profile_path
    )
    if readiness["classification"] != "Ready to Submit":
        return readiness

    if not PLAYWRIGHT_AVAILABLE:
        return {**readiness, "status": "Manual Action Required", "reason": "Playwright not installed"}

    prof = get_candidate_profile(resume_path=resume_path, profile_path=profile_path)
    with get_db(db_path) as conn:
        res_row = conn.execute(
            "SELECT * FROM resume_versions WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,)
        ).fetchone()
    pdf_path = Path(res_row["pdf_path"])
    cl_pdf_path = pdf_path.parent / "cover_letter.pdf"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(readiness["apply_url"], wait_until="domcontentloaded", timeout=15000)
            result = await fill_form_on_page(
                page, prof["profile"], pdf_path, cl_pdf_path, submit=not dry_run
            )
        except Exception as exc:
            result = {"status": "Manual Action Required", "fields_completed": [], "confirmation": None, "reason": str(exc)}
        finally:
            await browser.close()

    audit = {
        "job_id": job_id,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "resume_file": str(pdf_path),
        "cover_letter_file": str(cl_pdf_path),
        **result,
    }
    with get_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO applications (job_id, status, resume_version_id, notes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                notes = excluded.notes,
                updated_at = datetime('now')
            """,
            (job_id, result["status"], res_row["id"], json.dumps(audit)),
        )
        conn.commit()
    return audit
