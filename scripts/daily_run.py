import asyncio
import datetime
import json
from pathlib import Path

from backend.app.agents.discovery import fetch_greenhouse_board, fetch_lever_board, save_jobs
from backend.app.agents.matcher import match_all_jobs
from backend.app.config import settings
from backend.app.database import get_db, init_db
from backend.app.main import DEFAULT_SOURCES


async def run_daily_workflow() -> Path:
    init_db()
    all_jobs = []
    for src in DEFAULT_SOURCES:
        try:
            if src["type"] == "greenhouse":
                all_jobs.extend(await fetch_greenhouse_board(src["token"], src["company"]))
            elif src["type"] == "lever":
                all_jobs.extend(await fetch_lever_board(src["token"], src["company"]))
        except Exception as exc:
            print(f"[WARN] Source {src['company']} failed: {exc}")

    stats = save_jobs(all_jobs)
    match_all_jobs()

    today = datetime.date.today().isoformat()
    with get_db() as conn:
        top_jobs = conn.execute(
            "SELECT title, company, location, match_score, apply_url FROM jobs WHERE match_score >= 70 ORDER BY match_score DESC LIMIT 10"
        ).fetchall()

    lines = [
        f"# SMART HUNT AI - Daily Report ({today})",
        "",
        f"- **Discovered:** {len(all_jobs)} | **New:** {stats['inserted']} | **Duplicates:** {stats['duplicates']}",
        f"- **High-Priority Matches (>=70%):** {len(top_jobs)}",
        "",
        "## Top Matches",
    ]
    for j in top_jobs:
        lines.append(f"- **{j['title']}** at {j['company']} ({j['location']}) — **{j['match_score']}%** | {j['apply_url']}")

    report_md = "\n".join(lines)
    settings.reports_output_dir.mkdir(parents=True, exist_ok=True)
    report_path = settings.reports_output_dir / f"report_{today}.md"
    report_path.write_text(report_md, encoding="utf-8")

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO daily_reports (report_date, jobs_discovered, high_matches, report_markdown)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(report_date) DO UPDATE SET
                jobs_discovered = excluded.jobs_discovered,
                high_matches = excluded.high_matches,
                report_markdown = excluded.report_markdown
            """,
            (today, stats["inserted"], len(top_jobs), report_md),
        )
        conn.commit()

    print(f"[OK] Daily report saved to {report_path}")
    return report_path


if __name__ == "__main__":
    asyncio.run(run_daily_workflow())
