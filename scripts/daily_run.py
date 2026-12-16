import asyncio
import datetime
import json
from pathlib import Path

from backend.app.agents.discovery import (
    DEFAULT_SOURCES,
    fetch_greenhouse_board,
    fetch_lever_board,
    save_jobs,
)
from backend.app.agents.matcher import match_all_jobs
from backend.app.config import settings
from backend.app.database import get_db, init_db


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
        total_db = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        hyd_count = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE LOWER(location) LIKE '%hyderabad%'"
        ).fetchone()[0]
        blr_count = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE LOWER(location) LIKE '%bangalore%' OR LOWER(location) LIKE '%bengaluru%'"
        ).fetchone()[0]
        rem_count = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE work_arrangement = 'Remote' OR LOWER(location) LIKE '%remote%'"
        ).fetchone()[0]
        top_jobs = conn.execute(
            """
            SELECT title, company, location, work_arrangement, match_score, match_details, apply_url
            FROM jobs
            ORDER BY match_score DESC
            LIMIT 20
            """
        ).fetchall()

    lines = [
        f"# SMART HUNT AI - Daily Report ({today})",
        "",
        f"- **Discovered This Run:** {len(all_jobs)} | **Added:** {stats['inserted']} | **Duplicates:** {stats['duplicates']}",
        f"- **Total Relevant Jobs in DB:** {total_db}",
        f"- **Hyderabad:** {hyd_count} | **Bangalore:** {blr_count} | **Remote:** {rem_count}",
        "",
        "## Top 20 Matching Opportunities",
    ]
    for idx, j in enumerate(top_jobs, 1):
        details = json.loads(j["match_details"] or "{}")
        missing = ", ".join(details.get("skills_missing", [])) or "None"
        exp_status = details.get("experience_status", "Not specified")
        lines.append(
            f"{idx}. **{j['title']}** at **{j['company']}** ({j['location'] or 'Unspecified'}, {j['work_arrangement']}) — **{j['match_score']}%** | Exp: {exp_status} | Missing: {missing} | {j['apply_url']}"
        )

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
            (today, stats["inserted"], len([j for j in top_jobs if (j["match_score"] or 0) >= 70]), report_md),
        )
        conn.commit()

    print(f"[OK] Discovered={len(all_jobs)}, Added={stats['inserted']}, Hyd={hyd_count}, Blr={blr_count}, Remote={rem_count}")
    print(f"[OK] Report saved to {report_path}")
    return report_path


if __name__ == "__main__":
    asyncio.run(run_daily_workflow())
