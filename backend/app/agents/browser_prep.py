from pathlib import Path
from typing import Any

from ..database import get_db
from .profile import get_candidate_profile

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


async def inspect_application_form(
    url: str,
) -> dict[str, Any]:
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

    if app_row and app_row["status"] in {"Submitted", "Applied"}:
        classification = "Duplicate Application"
    elif job["is_expired"]:
        classification = "Expired Job"
    elif job["source"] not in {"greenhouse", "lever"}:
        classification = "Unsupported Application Portal"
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
        "playwright_available": PLAYWRIGHT_AVAILABLE,
    }
