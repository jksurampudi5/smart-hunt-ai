import pytest

from backend.app.agents.application import (
    get_dashboard_metrics,
    prepare_application,
    update_application_status,
)
from backend.app.agents.discovery import parse_greenhouse_jobs, save_jobs
from backend.app.agents.interview import generate_interview_prep
from backend.app.database import init_db


def test_application_workflow_and_interview_prep(tmp_path):
    db_file = tmp_path / "test_app.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Snowflake",
        {
            "jobs": [
                {
                    "id": 777,
                    "title": "Senior Data Engineer",
                    "location": {"name": "Hyderabad, India"},
                    "content": "<p>Python, PySpark, Snowflake, AWS Glue.</p>",
                    "absolute_url": "https://boards.greenhouse.io/snowflake/jobs/777",
                }
            ]
        },
    )
    save_jobs(jobs, db_file)

    prep_app = prepare_application(1, db_path=db_file, output_dir=tmp_path / "res")
    assert prep_app["status"] == "Ready for Approval"

    updated = update_application_status(1, "Applied", "Submitted manually", db_path=db_file)
    assert updated["status"] == "Applied"

    with pytest.raises(ValueError):
        update_application_status(1, "InvalidStatus", db_path=db_file)

    metrics = get_dashboard_metrics(db_path=db_file)
    assert metrics["applications_submitted"] == 1

    prep = generate_interview_prep(1, db_path=db_file)
    assert "snowflake" in prep["sections"]
    assert "aws" in prep["sections"]


def test_bulk_decision_and_batch_submit_gate(tmp_path):
    from fastapi.testclient import TestClient
    from backend.app.agents.application import bulk_decide_applications
    from backend.app.main import app

    db_file = tmp_path / "test_bulk.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 888,
                    "title": "Data Engineer",
                    "location": {"name": "Bangalore, India"},
                    "content": "<p>Python, PySpark, Databricks.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/888",
                }
            ]
        },
    )
    save_jobs(jobs, db_file)
    res = bulk_decide_applications([1], "approve", "Approved in bulk", db_path=db_file)
    assert res["status"] == "Ready to Submit"
    assert res["updated"] == 1

    client = TestClient(app)
    assert client.get("/api/resumes/bulk-review").status_code == 200
    resp = client.post("/api/applications/batch-submit?dry_run=false")
    assert resp.status_code == 400
    assert "confirm_batch=true" in resp.json()["detail"]
