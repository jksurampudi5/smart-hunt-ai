import json
from backend.app.agents.application import update_application_status
from backend.app.agents.browser_prep import classify_application_readiness, passes_standing_authorization
from backend.app.agents.discovery import parse_greenhouse_jobs, save_jobs
from backend.app.agents.matcher import match_all_jobs
from backend.app.agents.resume_ai import generate_tailored_resume
from backend.app.database import get_db, init_db


def test_standing_authorization_rules_and_url_dedup(tmp_path):
    db_file = tmp_path / "overnight.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 1,
                    "title": "Senior Data Engineer",
                    "location": {"name": "Hyderabad, India"},
                    "content": "<p>3-4 years experience in Python, PySpark, Databricks, Delta Lake, AWS Glue, SQL.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/1",
                },
                {
                    "id": 2,
                    "title": "Senior Data Engineer",
                    "location": {"name": "Remote - USA"},
                    "content": "<p>3-4 years experience in Python, PySpark, Databricks, Delta Lake, AWS Glue, SQL.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/2",
                },
                {
                    "id": 3,
                    "title": "Data Engineer",
                    "location": {"name": "Bangalore, India"},
                    "content": "<p>Python, PySpark.</p>",  # Unspecified experience -> UNKNOWN
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/3",
                },
            ]
        },
    )
    save_jobs(jobs, db_file)
    match_all_jobs(db_file)
    for jid in (1, 2, 3):
        generate_tailored_resume(jid, db_path=db_file, output_dir=tmp_path / "gen")

    with get_db(db_file) as conn:
        rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM jobs").fetchall()}

    # Job 1: Hyderabad + 3-4 yrs + >=75% -> PASSES standing authorization
    r1 = classify_application_readiness(1, db_path=db_file)
    ok1, reason1 = passes_standing_authorization(rows[1], r1)
    assert ok1 is True, reason1

    # Job 2: Remote - USA -> BLOCKED (outside Hyderabad/Bangalore/India-Remote)
    r2 = classify_application_readiness(2, db_path=db_file)
    ok2, reason2 = passes_standing_authorization(rows[2], r2)
    assert ok2 is False
    assert "Location" in reason2

    # Job 3: Unspecified experience -> BLOCKED for unattended submission
    r3 = classify_application_readiness(3, db_path=db_file)
    ok3, reason3 = passes_standing_authorization(rows[3], r3)
    assert ok3 is False
    assert "Experience" in reason3

    # Canonical apply_url duplicate check: mark Job 1 Submitted -> blocks any retry
    update_application_status(1, "Submitted", db_path=db_file)
    r1_after = classify_application_readiness(1, db_path=db_file)
    assert r1_after["classification"] == "Duplicate Application"
