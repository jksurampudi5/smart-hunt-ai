import asyncio
from pathlib import Path
import pytest

from backend.app.agents.browser_prep import PLAYWRIGHT_AVAILABLE, fill_form_on_page


@pytest.mark.skipif(not PLAYWRIGHT_AVAILABLE, reason="Playwright not installed")
def test_mock_application_form_fill_and_upload(tmp_path):
    from playwright.async_api import async_playwright

    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4 mock resume")
    cover_pdf = tmp_path / "cover_letter.pdf"
    cover_pdf.write_bytes(b"%PDF-1.4 mock cover letter")

    html = """
    <html><body>
      <form onsubmit="event.preventDefault(); document.body.innerHTML='Application Confirmed: REF-12345';">
        <input name="full_name" type="text" />
        <input name="email" type="email" />
        <input name="phone" type="tel" />
        <input name="resume" type="file" />
        <input name="cover_letter" type="file" />
        <button type="submit">Submit</button>
      </form>
    </body></html>
    """

    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            res = await fill_form_on_page(
                page,
                {"full_name": "Jayakrishna Surampudi", "email": "test@example.com", "phone": "+91 7569714454"},
                resume_pdf,
                cover_pdf,
                submit=True,
            )
            await browser.close()
            return res

    res = asyncio.run(_run())
    assert res["status"] == "Submitted"
    assert "resume_upload" in res["fields_completed"]
    assert "cover_letter_upload" in res["fields_completed"]
    assert "REF-12345" in (res["confirmation"] or "")


@pytest.mark.skipif(not PLAYWRIGHT_AVAILABLE, reason="Playwright not installed")
def test_captcha_detection_blocks_submission(tmp_path):
    from playwright.async_api import async_playwright

    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4 mock")
    html = '<html><body><div class="g-recaptcha"></div><form><input name="email"/></form></body></html>'

    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            res = await fill_form_on_page(page, {"email": "a@b.com"}, resume_pdf, submit=True)
            await browser.close()
            return res

    res = asyncio.run(_run())
    assert res["status"] == "Manual Action Required"
    assert "CAPTCHA" in res["reason"]


def test_path_traversal_blocked_on_safe_data_file():
    from fastapi import HTTPException
    from backend.app.main import _safe_data_file

    with pytest.raises(HTTPException) as exc:
        _safe_data_file("/etc/passwd")
    assert exc.value.status_code == 404


def test_live_submit_requires_explicit_confirmation():
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.post("/api/applications/1/automate?dry_run=false")
    assert resp.status_code == 400
    assert "confirm_submit=true" in resp.json()["detail"]
