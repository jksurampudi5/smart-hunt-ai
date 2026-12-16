from pathlib import Path

from backend.app.agents.discovery import parse_greenhouse_jobs, save_jobs
from backend.app.agents.resume_ai import generate_tailored_resume
from backend.app.database import init_db


def test_generate_tailored_resume(tmp_path):
    db_file = tmp_path / "test_resume.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 999,
                    "title": "Senior Data Engineer",
                    "location": {"name": "Bangalore, India"},
                    "content": "<p>Requires Python, PySpark, Delta Lake, Databricks, and Rust.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/999",
                }
            ]
        },
    )
    save_jobs(jobs, db_file)

    res = generate_tailored_resume(
        job_id=1, db_path=db_file, output_dir=tmp_path / "out"
    )
    assert Path(res["docx_path"]).exists()
    assert Path(res["pdf_path"]).exists()
    assert Path(res["cover_letter_pdf_path"]).exists()
    assert Path(res["cover_letter_path"]).exists()
    assert isinstance(res["missing_skills"], list)
    assert "pyspark" in res["matched_skills"]

    # Idempotency check
    res2 = generate_tailored_resume(
        job_id=1, db_path=db_file, output_dir=tmp_path / "out"
    )
    assert res2["cached"] is True
