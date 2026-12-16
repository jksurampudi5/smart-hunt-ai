import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from backend.app.agents.application import bulk_decide_applications, list_bulk_review_items
from backend.app.agents.browser_prep import build_batch_snapshot, run_browser_application_prep
from backend.app.config import settings
from backend.app.database import init_db


def generate_private_preview(db_path: Path | None = None, out_dir: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    items = list_bulk_review_items(db_path=db_path)
    snap = build_batch_snapshot(db_path=db_path)
    target_dir = out_dir or settings.db_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Private Batch Review & Authorization",
        "",
        f"- **Current Ready-to-Submit Snapshot Hash:** `{snap['snapshot_hash']}`",
        f"- **Ready Count:** {snap['ready_count']} | **Excluded Count:** {snap['excluded_count']}",
        "",
        "| Job ID | Company | Title | Match | Status | Verification | PDF Path |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for it in items:
        lines.append(
            f"| {it['job_id']} | {it['company']} | {it['title']} | {it.get('match_score', 0)}% | {it['app_status']} | {it.get('verification_status') or 'UNVERIFIED'} | `{it['pdf_path']}` |"
        )

    (target_dir / "batch_preview.md").write_text("\n".join(lines), encoding="utf-8")
    (target_dir / "batch_snapshot.json").write_text(json.dumps(snap, indent=2), encoding="utf-8")
    return {"items_count": len(items), "snapshot_hash": snap["snapshot_hash"]}


async def execute_cloud_batch(
    job_ids: list[int],
    snapshot_hash: str,
    dry_run: bool = True,
    confirm_batch: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    init_db(db_path)
    if not dry_run and confirm_batch != "AUTHORIZE_BATCH":
        raise ValueError("Live batch submission requires confirm_batch == 'AUTHORIZE_BATCH'")

    bulk_decide_applications(job_ids, "approve", "Approved via cloud batch workflow", db_path=db_path)
    snap = build_batch_snapshot(db_path=db_path)
    if not dry_run and snapshot_hash != snap["snapshot_hash"]:
        raise ValueError(
            f"Snapshot mismatch: expected {snap['snapshot_hash']}, got {snapshot_hash}"
        )

    results = []
    for item in snap["ready_items"]:
        if item["job_id"] in job_ids:
            results.append(await run_browser_application_prep(item["job_id"], db_path=db_path, dry_run=dry_run))
    return {
        "processed": len(results),
        "dry_run": dry_run,
        "snapshot_hash": snap["snapshot_hash"],
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Hunt AI Cloud Batch Runner")
    parser.add_argument("--mode", choices=["preview", "submit"], required=True)
    parser.add_argument("--job-ids", default="")
    parser.add_argument("--snapshot-hash", default="")
    parser.add_argument("--dry-run", default="true")
    parser.add_argument("--confirm-batch", default="")
    args = parser.parse_args()

    if args.mode == "preview":
        print(json.dumps(generate_private_preview(), indent=2))
        return

    ids = [int(x.strip()) for x in args.job_ids.split(",") if x.strip().isdigit()]
    if not ids:
        raise SystemExit("No valid --job-ids provided.")
    dry_run = args.dry_run.lower() != "false"
    res = asyncio.run(
        execute_cloud_batch(
            job_ids=ids,
            snapshot_hash=args.snapshot_hash.strip(),
            dry_run=dry_run,
            confirm_batch=args.confirm_batch.strip(),
        )
    )
    print(json.dumps({"processed": res["processed"], "dry_run": res["dry_run"], "snapshot_hash": res["snapshot_hash"]}, indent=2))


if __name__ == "__main__":
    main()
