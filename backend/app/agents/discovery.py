import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..database import get_db
from ..models.job import JobCreate

DEFAULT_SOURCES = [
    {"type": "greenhouse", "token": "databricks", "company": "Databricks"},
    {"type": "greenhouse", "token": "airbnb", "company": "Airbnb"},
    {"type": "greenhouse", "token": "stripe", "company": "Stripe"},
    {"type": "greenhouse", "token": "coinbase", "company": "Coinbase"},
    {"type": "greenhouse", "token": "groww", "company": "Groww"},
    {"type": "greenhouse", "token": "rubrik", "company": "Rubrik"},
    {"type": "greenhouse", "token": "fivetran", "company": "Fivetran"},
    {"type": "greenhouse", "token": "twilio", "company": "Twilio"},
    {"type": "greenhouse", "token": "okta", "company": "Okta"},
    {"type": "greenhouse", "token": "zscaler", "company": "Zscaler"},
    {"type": "lever", "token": "palantir", "company": "Palantir"},
    {"type": "lever", "token": "paytm", "company": "Paytm"},
    {"type": "lever", "token": "meesho", "company": "Meesho"},
]

TARGET_SKILLS = [
    "python", "sql", "pyspark", "apache spark", "spark sql", "aws glue",
    "aws s3", "aws lambda", "aws iam", "aws dms", "athena", "databricks",
    "delta lake", "snowflake", "dbt", "apache airflow", "airflow", "etl",
    "elt", "data pipelines", "data warehousing", "kafka", "kinesis", "redshift",
]

ROLE_KEYWORDS = [
    "data engineer", "senior data engineer", "cloud data engineer",
    "python data engineer", "pyspark", "spark engineer", "aws data engineer",
    "databricks engineer", "snowflake data engineer", "etl developer",
    "data platform engineer", "big data", "lakehouse",
]

EXCLUDED_ROLE_KEYWORDS = [
    "manager",
    "architect",
    "director",
    "vp",
    "vice president",
    "head of",
    "lead ",
    "principal",
    "staff ",
    "data analyst",
    "business analyst",
    "ml researcher",
    "frontend",
    "data scientist",
    "recruiter",
    "account executive",
    "sales",
]


def compute_dedup_hash(company: str, title: str, apply_url: str) -> str:
    raw = f"{company.strip().lower()}|{title.strip().lower()}|{apply_url.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clean_html(html_text: str) -> str:
    if not html_text:
        return ""
    soup = BeautifulSoup(html_text, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def infer_work_arrangement(location: str, text: str) -> str:
    combined = f"{location} {text}".lower()
    if "remote" in combined:
        return "Remote"
    if "hybrid" in combined:
        return "Hybrid"
    if any(city in combined for city in ["hyderabad", "bangalore", "bengaluru", "on-site", "onsite"]):
        return "On-site"
    return "Unknown"


def extract_skills(text: str) -> list[str]:
    lower = text.lower()
    found = []
    for skill in TARGET_SKILLS:
        pattern = r"\b" + re.escape(skill) + r"\b"
        if re.search(pattern, lower):
            found.append(skill)
    return sorted(set(found))


def extract_experience(text: str) -> str:
    match = re.search(r"(\d+\s*[-–+to]+\s*\d*\s*\+?\s*years?)", text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def is_relevant_role(title: str) -> bool:
    lower = title.lower()
    if any(ex in lower for ex in EXCLUDED_ROLE_KEYWORDS):
        return False
    return any(kw in lower for kw in ROLE_KEYWORDS)


def parse_greenhouse_jobs(company: str, payload: dict[str, Any]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload.get("jobs", []):
        title = item.get("title", "")
        if not is_relevant_role(title):
            continue
        loc = (item.get("location") or {}).get("name", "")
        desc = clean_html(item.get("content", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("id", "")),
                source="greenhouse",
                title=title,
                company=company,
                location=loc,
                work_arrangement=infer_work_arrangement(loc, desc),
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=item.get("absolute_url", ""),
                posted_date=item.get("updated_at"),
            )
        )
    return results


def parse_lever_jobs(company: str, payload: list[dict[str, Any]]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload:
        title = item.get("text", "")
        if not is_relevant_role(title):
            continue
        cats = item.get("categories") or {}
        loc = cats.get("location", "")
        desc = clean_html(item.get("description", "") + " " + item.get("additional", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("id", "")),
                source="lever",
                title=title,
                company=company,
                location=loc,
                work_arrangement=infer_work_arrangement(loc, desc),
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=item.get("hostedUrl", ""),
                posted_date=str(item.get("createdAt", "")) if item.get("createdAt") else None,
            )
        )
    return results


def _exceeds_max_experience(exp_text: str, description: str) -> bool:
    combined = f"{exp_text} {description}"
    for m in re.finditer(r"(\d+)\s*\+?\s*(?:[-–to]+\s*\d+\s*)?\+?\s*years?", combined, re.IGNORECASE):
        if int(m.group(1)) >= 6:
            return True
    return False


def save_jobs(jobs: list[JobCreate], db_path: Path | None = None) -> dict[str, int]:
    inserted = 0
    duplicates = 0
    skipped_invalid = 0
    with get_db(db_path) as conn:
        for job in jobs:
            if (
                not is_relevant_role(job.title)
                or _exceeds_max_experience(job.experience_required, job.description)
                or not job.apply_url
                or not job.apply_url.startswith("http")
                or not job.description.strip()
            ):
                skipped_invalid += 1
                continue
            d_hash = compute_dedup_hash(job.company, job.title, job.apply_url)
            try:
                conn.execute(
                    """
                    INSERT INTO jobs (
                        external_id, source, title, company, location,
                        work_arrangement, experience_required, required_skills,
                        preferred_skills, salary, description, apply_url,
                        posted_date, dedup_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job.external_id,
                        job.source,
                        job.title,
                        job.company,
                        job.location,
                        job.work_arrangement,
                        job.experience_required,
                        json.dumps(job.required_skills),
                        json.dumps(job.preferred_skills),
                        job.salary,
                        job.description,
                        job.apply_url,
                        job.posted_date,
                        d_hash,
                    ),
                )
                inserted += 1
            except Exception:
                duplicates += 1
        conn.commit()
    return {"inserted": inserted, "duplicates": duplicates, "skipped_invalid": skipped_invalid}


async def fetch_greenhouse_board(board_token: str, company_name: str) -> list[JobCreate]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return parse_greenhouse_jobs(company_name, resp.json())


async def fetch_lever_board(board_token: str, company_name: str) -> list[JobCreate]:
    url = f"https://api.lever.co/v0/postings/{board_token}?mode=json"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return parse_lever_jobs(company_name, resp.json())


def infer_country_eligibility(location: str, description: str = "") -> str:
    combined = f"{location} {description}".lower()
    if any(k in combined for k in ["hyderabad", "bangalore", "bengaluru", "india", "chennai", "pune", "mumbai", "gurgaon", "noida", "delhi"]):
        return "India"
    if any(k in combined for k in ["us only", "usa only", "united states only", "u.s. only", "must be located in the us", "authorized to work in the us", "eu only", "uk only", "canada only", "latam only", "emea only"]):
        return "Restricted-Non-India"
    if any(k in combined for k in ["worldwide", "anywhere", "global", "apac", "asia"]):
        return "Worldwide-India-Eligible"
    return "Unknown"


def parse_remoteok_jobs(payload: list[dict[str, Any]]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("position"):
            continue
        title = item.get("position", "")
        if not is_relevant_role(title):
            continue
        loc = item.get("location", "Remote")
        desc = clean_html(item.get("description", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("id", "")),
                source="remoteok",
                title=title,
                company=item.get("company", "Unknown"),
                location=loc,
                work_arrangement="Remote",
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc + " " + " ".join(item.get("tags") or [])),
                description=desc,
                apply_url=item.get("url", ""),
                posted_date=item.get("date"),
            )
        )
    return results


def parse_remotive_jobs(payload: dict[str, Any]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload.get("jobs", []):
        title = item.get("title", "")
        if not is_relevant_role(title):
            continue
        loc = item.get("candidate_required_location", "Remote")
        desc = clean_html(item.get("description", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("id", "")),
                source="remotive",
                title=title,
                company=item.get("company_name", "Unknown"),
                location=loc,
                work_arrangement="Remote",
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=item.get("url", ""),
                posted_date=item.get("publication_date"),
            )
        )
    return results


def parse_workingnomads_jobs(payload: list[dict[str, Any]]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload:
        title = item.get("title", "")
        if not is_relevant_role(title):
            continue
        loc = item.get("location", "Remote")
        desc = clean_html(item.get("description", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("id", item.get("url", ""))),
                source="workingnomads",
                title=title,
                company=item.get("company_name", "Unknown"),
                location=loc,
                work_arrangement="Remote",
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=item.get("url", ""),
                posted_date=item.get("pub_date"),
            )
        )
    return results


def parse_himalayas_jobs(payload: dict[str, Any]) -> list[JobCreate]:
    results: list[JobCreate] = []
    for item in payload.get("jobs", []):
        title = item.get("title", "")
        if not is_relevant_role(title):
            continue
        loc = ", ".join(item.get("locationRestrictions") or []) or "Remote"
        desc = clean_html(item.get("description", ""))
        results.append(
            JobCreate(
                external_id=str(item.get("guid", "")),
                source="himalayas",
                title=title,
                company=item.get("companyName", "Unknown"),
                location=loc,
                work_arrangement="Remote",
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=item.get("applicationLink") or item.get("guid", ""),
                posted_date=str(item.get("pubDate", "")) if item.get("pubDate") else None,
            )
        )
    return results


def parse_wwr_rss(xml_text: str) -> list[JobCreate]:
    results: list[JobCreate] = []
    root = ET.fromstring(xml_text)
    for item in root.findall("./channel/item"):
        raw_title = item.findtext("title") or ""
        company, title = (raw_title.split(":", 1) + [""])[:2] if ":" in raw_title else ("WeWorkRemotely", raw_title)
        title = title.strip()
        if not is_relevant_role(title):
            continue
        desc = clean_html(item.findtext("description") or "")
        link = item.findtext("link") or ""
        results.append(
            JobCreate(
                external_id=link,
                source="weworkremotely",
                title=title,
                company=company.strip(),
                location=item.findtext("region") or "Remote",
                work_arrangement="Remote",
                experience_required=extract_experience(desc),
                required_skills=extract_skills(desc),
                description=desc,
                apply_url=link,
                posted_date=item.findtext("pubDate"),
            )
        )
    return results


async def fetch_all_remote_portals() -> tuple[list[JobCreate], list[dict[str, str]]]:
    jobs: list[JobCreate] = []
    errors: list[dict[str, str]] = []
    headers = {"User-Agent": "SmartHuntAI/1.0"}
    async with httpx.AsyncClient(timeout=15.0, headers=headers, follow_redirects=True) as client:
        endpoints = [
            ("remoteok", "https://remoteok.com/api", lambda r: parse_remoteok_jobs(r.json())),
            ("remotive", "https://remotive.com/api/remote-jobs?search=data%20engineer", lambda r: parse_remotive_jobs(r.json())),
            ("workingnomads", "https://www.workingnomads.com/api/exposed_jobs/", lambda r: parse_workingnomads_jobs(r.json())),
            ("himalayas", "https://himalayas.app/jobs/api?limit=50", lambda r: parse_himalayas_jobs(r.json())),
            ("weworkremotely", "https://weworkremotely.com/categories/remote-programming-jobs.rss", lambda r: parse_wwr_rss(r.text)),
            ("jobspresso", "https://jobspresso.co/feed/", lambda r: [JobCreate(**{**j.model_dump(), "source": "jobspresso"}) for j in parse_wwr_rss(r.text)]),
        ]
        for name, url, parser in endpoints:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                jobs.extend(parser(resp))
            except Exception as exc:
                errors.append({"source": name, "error": str(exc)})
    return jobs, errors
