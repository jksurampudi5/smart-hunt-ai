import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import settings


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    work_arrangement TEXT,
    experience_required TEXT,
    required_skills TEXT,
    preferred_skills TEXT,
    salary TEXT,
    description TEXT,
    apply_url TEXT NOT NULL,
    posted_date TEXT,
    is_expired INTEGER DEFAULT 0,
    dedup_hash TEXT UNIQUE NOT NULL,
    match_score REAL,
    match_details TEXT,
    verification_status TEXT,
    last_verified_at TEXT,
    discovered_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'Discovered',
    resume_version_id INTEGER,
    cover_letter_path TEXT,
    notes TEXT,
    applied_at TEXT,
    updated_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS resume_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    version_name TEXT NOT NULL,
    pdf_path TEXT,
    docx_path TEXT,
    tailored_summary TEXT,
    missing_skills TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS interview_prep (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    prep_json TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS daily_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_date TEXT NOT NULL UNIQUE,
    jobs_discovered INTEGER DEFAULT 0,
    high_matches INTEGER DEFAULT 0,
    report_markdown TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS scheduler_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_seconds REAL DEFAULT 0.0,
    status TEXT NOT NULL,
    jobs_discovered INTEGER DEFAULT 0,
    resumes_generated INTEGER DEFAULT 0,
    applications_processed INTEGER DEFAULT 0,
    errors_json TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS scheduler_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    paused INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT (datetime('now'))
);
"""


def init_db(db_path: Path | None = None) -> None:
    target = db_path or settings.db_path
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or settings.db_path
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
