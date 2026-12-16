from fastapi.testclient import TestClient

from backend.app.database import get_db, init_db
from backend.app.main import app


def test_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["app"] == "SMART HUNT AI"


def test_init_db_creates_tables(tmp_path):
    db_file = tmp_path / "test_smarthunt.db"
    init_db(db_file)
    with get_db(db_file) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    expected = {
        "jobs",
        "applications",
        "resume_versions",
        "interview_prep",
        "daily_reports",
    }
    assert expected.issubset(tables)
