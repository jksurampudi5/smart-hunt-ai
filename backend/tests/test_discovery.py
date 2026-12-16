from backend.app.agents.discovery import (
    parse_greenhouse_jobs,
    parse_lever_jobs,
    save_jobs,
)
from backend.app.database import get_db, init_db


def test_parse_greenhouse_and_deduplicate(tmp_path):
    db_file = tmp_path / "test_disc.db"
    init_db(db_file)

    payload = {
        "jobs": [
            {
                "id": 101,
                "title": "Senior Data Engineer",
                "location": {"name": "Hyderabad, India (Hybrid)"},
                "content": "<p>3-4 years experience in Python, PySpark, AWS Glue, and Snowflake.</p>",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
                "updated_at": "2026-12-16T08:00:00Z",
            },
            {
                "id": 102,
                "title": "Office Manager",
                "location": {"name": "Hyderabad, India"},
                "content": "<p>Manage office supplies.</p>",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/102",
            },
        ]
    }

    jobs = parse_greenhouse_jobs("Acme Corp", payload)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.title == "Senior Data Engineer"
    assert job.work_arrangement == "Hybrid"
    assert "pyspark" in job.required_skills
    assert "snowflake" in job.required_skills

    first_save = save_jobs(jobs, db_file)
    assert first_save == {"inserted": 1, "duplicates": 0, "skipped_invalid": 0}

    second_save = save_jobs(jobs, db_file)
    assert second_save == {"inserted": 0, "duplicates": 1, "skipped_invalid": 0}

    with get_db(db_file) as conn:
        count = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    assert count == 1


def test_parse_lever_jobs():
    payload = [
        {
            "id": "lev-1",
            "text": "Data Engineer - Remote",
            "categories": {"location": "Remote, India"},
            "description": "Build ETL data pipelines with Apache Airflow, dbt, and AWS S3.",
            "additional": "3+ years experience.",
            "hostedUrl": "https://jobs.lever.co/example/lev-1",
            "createdAt": 1700000000,
        }
    ]
    jobs = parse_lever_jobs("Example Inc", payload)
    assert len(jobs) == 1
    assert jobs[0].work_arrangement == "Remote"
    assert "dbt" in jobs[0].required_skills
    assert "aws s3" in jobs[0].required_skills
