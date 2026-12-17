import datetime
import hashlib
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

CONFIRMATION_PHRASES = [
    "thank you for applying",
    "thanks for applying",
    "application submitted",
    "application confirmed",
    "application has been submitted",
    "successfully submitted",
    "we have received your application",
    "received your application",
]

ERROR_INDICATORS = [
    "validation error",
    "is required",
    "please fix",
    "submission failed",
    "error occurred",
    "could not submit",
    "invalid input",
]

SECURITY_CHALLENGE_PHRASES = [
    "captcha",
    "recaptcha",
    "hcaptcha",
    "turnstile",
    "two-factor",
    "2fa",
    "verification code",
    "sign in to continue",
]


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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
        has_captcha = any(k in content for k in SECURITY_CHALLENGE_PHRASES)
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
    on_before_submit: Any = None,
) -> dict[str, Any]:
    content = (await page.content()).lower()
    for challenge in SECURITY_CHALLENGE_PHRASES:
        if challenge in content:
            return {
                "status": "Manual Action Required",
                "fields_completed": [],
                "confirmation": None,
                "reason": f"Security challenge detected ({challenge})",
            }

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
        if await loc.count() > 0 and await loc.is_visible():
            await loc.fill(value, timeout=3000)
            completed.append(selector)

    resume_input = page.locator("input[type='file'][name*='resume' i], input[type='file']").first
    if await resume_input.count() > 0 and resume_pdf.exists():
        await resume_input.set_input_files(str(resume_pdf), timeout=3000)
        completed.append("resume_upload")

    if cover_letter_pdf and cover_letter_pdf.exists():
        cl_input = page.locator("input[type='file'][name*='cover' i]").first
        if await cl_input.count() > 0:
            await cl_input.set_input_files(str(cover_letter_pdf), timeout=3000)
            completed.append("cover_letter_upload")

    # Check for any unfilled required text/select/textarea fields
    unfilled_required = await page.eval_on_selector_all(
        "input[required]:not([type='file']):not([type='hidden']), select[required], textarea[required]",
        "els => els.filter(e => !e.value || !e.value.trim()).map(e => e.name || e.id || e.tagName)",
    )
    if unfilled_required:
        return {
            "status": "Pending Candidate Information",
            "fields_completed": completed,
            "confirmation": None,
            "reason": f"Missing required form fields: {', '.join(unfilled_required)}",
        }

    if submit:
        btn = page.locator("button[type='submit'], input[type='submit']").first
        if await btn.count() == 0:
            return {
                "status": "Manual Action Required",
                "fields_completed": completed,
                "confirmation": None,
                "reason": "Submit button not found",
            }
        if on_before_submit:
            on_before_submit()
        await btn.click()
        await page.wait_for_timeout(400)
        body_text = (await page.locator("body").inner_text()).strip()
        body_lower = body_text.lower()
        final_url = page.url
        page_title = await page.title()

        if any(err in body_lower for err in ERROR_INDICATORS):
            return {
                "status": "Submission Failed",
                "fields_completed": completed,
                "confirmation": None,
                "final_url": final_url,
                "page_title": page_title,
                "reason": f"Portal validation/error detected: {body_text[:150]}",
            }
        if any(phrase in body_lower for phrase in CONFIRMATION_PHRASES):
            return {
                "status": "Submitted",
                "fields_completed": completed,
                "confirmation": body_text[:250],
                "final_url": final_url,
                "page_title": page_title,
            }
        return {
            "status": "Submission Failed",
            "fields_completed": completed,
            "confirmation": None,
            "final_url": final_url,
            "page_title": page_title,
            "reason": f"No employer confirmation detected: {body_text[:150]}",
        }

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

    ver_status = (job["verification_status"] if "verification_status" in job.keys() else None) or ""
    blocked_statuses = {
        "Submitted",
        "Applied",
        "Submission In Progress",
        "Submission Outcome Unknown",
    }
    with get_db(db_path) as conn:
        url_dup = conn.execute(
            """
            SELECT a.status FROM applications a
            JOIN jobs j ON a.job_id = j.id
            WHERE j.apply_url = ? AND a.status IN ('Submitted', 'Applied', 'Submission In Progress', 'Submission Outcome Unknown')
            LIMIT 1
            """,
            (job["apply_url"],),
        ).fetchone()
    if (app_row and app_row["status"] in blocked_statuses) or url_dup:
        classification = "Duplicate Application"
    elif job["is_expired"] or ver_status in {"CLOSED", "EXPIRED", "URL_ERROR"}:
        classification = "Expired Job" if ver_status != "URL_ERROR" else "URL_ERROR"
    elif job["source"] not in {"greenhouse", "lever"}:
        classification = "Unsupported Application Portal"
    elif not res_row or not res_row["pdf_path"] or not Path(res_row["pdf_path"]).exists():
        classification = "Manual Action Required"
    elif Path(res_row["pdf_path"]).name != "jayakrishna_surampudi_data_engineer_3yoe.pdf":
        classification = "Manual Action Required"
    elif app_row and app_row["resume_version_id"] and app_row["resume_version_id"] != res_row["id"]:
        classification = "Manual Action Required"
    elif prof["missing_fields"]:
        classification = "Pending Candidate Information"
    else:
        classification = "Ready to Submit"

    pdf_sha256 = (
        compute_file_sha256(Path(res_row["pdf_path"]))
        if res_row and res_row["pdf_path"] and Path(res_row["pdf_path"]).exists()
        else None
    )
    cl_path = Path(res_row["pdf_path"]).parent / "cover_letter.pdf" if res_row and res_row["pdf_path"] else None
    cover_letter_sha256 = compute_file_sha256(cl_path) if cl_path and cl_path.exists() else None

    return {
        "job_id": job_id,
        "company": job["company"],
        "title": job["title"],
        "apply_url": job["apply_url"],
        "verification_status": ver_status or "UNVERIFIED",
        "resume_version_id": res_row["id"] if res_row else None,
        "pdf_path": res_row["pdf_path"] if res_row else None,
        "pdf_sha256": pdf_sha256,
        "cover_letter_sha256": cover_letter_sha256,
        "classification": classification,
        "missing_fields": prof["missing_fields"],
        "optional_missing_fields": prof.get("optional_missing_fields", []),
        "playwright_available": PLAYWRIGHT_AVAILABLE,
    }


def passes_standing_authorization(
    job: dict[str, Any],
    readiness: dict[str, Any],
) -> tuple[bool, str]:
    if readiness["classification"] != "Ready to Submit":
        return False, f"Readiness is {readiness['classification']}"

    details = json.loads(job.get("match_details") or "{}")
    if details.get("eligibility_status") != "Eligible":
        return False, f"Eligibility is {details.get('eligibility_status', 'Unknown')}"
    if details.get("experience_status") != "Suitable":
        return False, f"Experience status is {details.get('experience_status', 'Unknown')} (requires 2-4 yrs)"
    if float(job.get("match_score") or 0) < 75.0:
        return False, f"Match score {job.get('match_score')}% < 75%"

    loc = (job.get("location") or "").lower()
    arr = (job.get("work_arrangement") or "").lower()
    is_india_target = (
        "hyderabad" in loc
        or "bangalore" in loc
        or "bengaluru" in loc
        or ("india" in loc and ("remote" in loc or arr == "remote"))
    )
    if not is_india_target:
        return False, f"Location '{job.get('location')}' outside Hyderabad/Bangalore/India-Remote"

    desc_lower = (job.get("description") or "").lower()
    if any(k in desc_lower for k in ["application fee", "payment required", "pay a fee"]):
        return False, "Payment/fee mentioned in job description"

    return True, "Passes all 10 standing authorization rules"


def build_batch_snapshot(
    db_path: Path | None = None,
    resume_path: Path | None = None,
    profile_path: Path | None = None,
) -> dict[str, Any]:
    prof = get_candidate_profile(resume_path=resume_path, profile_path=profile_path)
    profile_sha256 = hashlib.sha256(
        json.dumps(prof["profile"], sort_keys=True).encode("utf-8")
    ).hexdigest()
    with get_db(db_path) as conn:
        rows = conn.execute(
            "SELECT job_id FROM applications WHERE status = 'Ready to Submit' ORDER BY job_id ASC"
        ).fetchall()
    ready_items = []
    excluded_items = []
    hash_parts = [f"profile:{profile_sha256}"]
    for r in rows:
        info = classify_application_readiness(
            r["job_id"], db_path=db_path, resume_path=resume_path, profile_path=profile_path
        )
        if info["classification"] == "Ready to Submit":
            ready_items.append(info)
            hash_parts.append(
                f"{info['job_id']}:{info['apply_url']}:{info['resume_version_id']}:{info['pdf_sha256']}:{info['cover_letter_sha256']}"
            )
        else:
            excluded_items.append(info)

    snapshot_hash = hashlib.sha256("|".join(hash_parts).encode("utf-8")).hexdigest()
    return {
        "snapshot_hash": snapshot_hash,
        "profile_sha256": profile_sha256,
        "ready_count": len(ready_items),
        "excluded_count": len(excluded_items),
        "ready_items": ready_items,
        "excluded_items": excluded_items,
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
    pdf_path = Path(readiness["pdf_path"])
    cl_pdf_path = pdf_path.parent / "cover_letter.pdf"
    res_version_id = readiness["resume_version_id"]

    submit_clicked = False

    def _mark_in_progress() -> None:
        nonlocal submit_clicked
        submit_clicked = True
        with get_db(db_path) as conn:
            conn.execute(
                "UPDATE applications SET status = 'Submission In Progress', updated_at = datetime('now') WHERE job_id = ?",
                (job_id,),
            )
            conn.commit()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(readiness["apply_url"], wait_until="domcontentloaded", timeout=15000)
            result = await fill_form_on_page(
                page,
                prof["profile"],
                pdf_path,
                cl_pdf_path,
                submit=not dry_run,
                on_before_submit=None if dry_run else _mark_in_progress,
            )
        except Exception as exc:
            status = "Submission Outcome Unknown" if submit_clicked else "Manual Action Required"
            result = {"status": status, "fields_completed": [], "confirmation": None, "reason": str(exc)}
        finally:
            await browser.close()

    audit = {
        "job_id": job_id,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "resume_version_id": res_version_id,
        "pdf_sha256": readiness["pdf_sha256"],
        "resume_file": str(pdf_path),
        "cover_letter_file": str(cl_pdf_path),
        **result,
    }
    applied_sql = ", applied_at = datetime('now')" if result["status"] == "Submitted" else ""
    with get_db(db_path) as conn:
        conn.execute(
            f"""
            INSERT INTO applications (job_id, status, resume_version_id, notes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                notes = excluded.notes,
                updated_at = datetime('now')
                {applied_sql}
            """,
            (job_id, result["status"], res_version_id, json.dumps(audit)),
        )
        conn.commit()
    return audit
