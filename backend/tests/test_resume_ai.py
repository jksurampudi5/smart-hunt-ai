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
    assert Path(res["pdf_path"]).name == "jayakrishna_surampudi_data_engineer_3yoe.pdf"
    assert 2 <= res["page_count"] <= 3
    assert res["pdf_valid"] is True


def test_two_jds_produce_different_tailored_resumes(tmp_path):
    import pymupdf
    from backend.app.agents.browser_prep import classify_application_readiness

    db_file = tmp_path / "test_two.db"
    init_db(db_file)
    j1 = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 1001,
                    "title": "Databricks Engineer",
                    "location": {"name": "Bangalore, India"},
                    "content": "<p>Requires PySpark, Databricks, Delta Lake.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/1001",
                }
            ]
        },
    )
    j2 = parse_greenhouse_jobs(
        "Snowflake",
        {
            "jobs": [
                {
                    "id": 1002,
                    "title": "Snowflake Data Engineer",
                    "location": {"name": "Hyderabad, India"},
                    "content": "<p>Requires Snowflake, dbt, SQL, AWS Glue.</p>",
                    "absolute_url": "https://boards.greenhouse.io/snowflake/jobs/1002",
                }
            ]
        },
    )
    save_jobs(j1 + j2, db_file)

    r1 = generate_tailored_resume(1, db_path=db_file, output_dir=tmp_path / "out")
    r2 = generate_tailored_resume(2, db_path=db_file, output_dir=tmp_path / "out")

    t1 = "".join(p.get_text() for p in pymupdf.open(r1["pdf_path"]))
    t2 = "".join(p.get_text() for p in pymupdf.open(r2["pdf_path"]))
    assert "Databricks" in t1 and "Snowflake Data Engineer" in t2
    assert t1 != t2

    # Missing tailored PDF blocks browser readiness
    Path(r2["pdf_path"]).unlink()
    readiness = classify_application_readiness(2, db_path=db_file)
    assert readiness["classification"] == "Manual Action Required"
