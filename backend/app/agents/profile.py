import json
from pathlib import Path
from typing import Any

from ..config import settings

MANDATORY_FIELDS = [
    "full_name",
    "email",
    "phone",
    "current_location",
]

OPTIONAL_FIELDS = [
    "linkedin_url",
    "portfolio_url",
    "notice_period",
    "current_ctc",
    "expected_ctc",
    "work_authorization",
    "employment_status",
]

REQUIRED_FORM_FIELDS = MANDATORY_FIELDS + OPTIONAL_FIELDS


def get_candidate_profile(
    resume_path: Path | None = None,
    profile_path: Path | None = None,
) -> dict[str, Any]:
    r_path = resume_path or settings.resume_master_path
    p_path = profile_path or settings.candidate_profile_path

    master = json.loads(r_path.read_text(encoding="utf-8"))
    extra: dict[str, Any] = {}
    if p_path.exists():
        extra = json.loads(p_path.read_text(encoding="utf-8"))

    merged = {
        "full_name": extra.get("full_name") or master.get("name", ""),
        "email": extra.get("email") or master.get("email", ""),
        "phone": extra.get("phone") or master.get("phone", ""),
        "current_location": extra.get("current_location") or master.get("location", ""),
        "linkedin_url": extra.get("linkedin_url") or master.get("links", {}).get("linkedin", ""),
        "portfolio_url": extra.get("portfolio_url") or master.get("links", {}).get("portfolio", ""),
        "notice_period": extra.get("notice_period", ""),
        "current_ctc": extra.get("current_ctc", ""),
        "expected_ctc": extra.get("expected_ctc", ""),
        "work_authorization": extra.get("work_authorization", ""),
        "employment_status": extra.get("employment_status", ""),
    }
    mandatory_missing = [k for k in MANDATORY_FIELDS if not str(merged.get(k, "")).strip()]
    optional_missing = [k for k in OPTIONAL_FIELDS if not str(merged.get(k, "")).strip()]
    return {
        "profile": merged,
        "missing_fields": mandatory_missing,
        "optional_missing_fields": optional_missing,
    }


def update_candidate_profile(
    updates: dict[str, Any],
    profile_path: Path | None = None,
    resume_path: Path | None = None,
) -> dict[str, Any]:
    p_path = profile_path or settings.candidate_profile_path
    p_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if p_path.exists():
        existing = json.loads(p_path.read_text(encoding="utf-8"))

    for k, v in updates.items():
        if k in REQUIRED_FORM_FIELDS and v is not None:
            existing[k] = str(v).strip()

    p_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return get_candidate_profile(resume_path=resume_path, profile_path=p_path)
