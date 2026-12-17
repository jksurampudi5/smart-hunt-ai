from backend.app.agents.discovery import (
    infer_country_eligibility,
    parse_himalayas_jobs,
    parse_remoteok_jobs,
    parse_remotive_jobs,
    parse_workingnomads_jobs,
    parse_wwr_rss,
)
from backend.app.agents.matcher import load_resume_profile, score_job


def test_remote_portal_parsers():
    rok = parse_remoteok_jobs([{"legal": "notice"}, {"id": 1, "position": "Data Engineer", "company": "Acme", "location": "Worldwide", "description": "Python PySpark SQL", "url": "https://remoteok.com/1", "tags": ["python"]}])
    assert len(rok) == 1 and rok[0].source == "remoteok"

    rem = parse_remotive_jobs({"jobs": [{"id": 2, "title": "AWS Data Engineer", "company_name": "Beta", "candidate_required_location": "Anywhere", "description": "AWS Glue S3", "url": "https://remotive.com/2"}]})
    assert len(rem) == 1 and rem[0].source == "remotive"

    wn = parse_workingnomads_jobs([{"id": 3, "title": "Python Data Engineer", "company_name": "Gamma", "location": "Remote", "description": "Airflow dbt", "url": "https://workingnomads.com/3"}])
    assert len(wn) == 1 and wn[0].source == "workingnomads"

    him = parse_himalayas_jobs({"jobs": [{"guid": "h4", "title": "Cloud Data Engineer", "companyName": "Delta", "locationRestrictions": ["India"], "description": "Snowflake", "applicationLink": "https://himalayas.app/4"}]})
    assert len(him) == 1 and him[0].source == "himalayas"

    wwr = parse_wwr_rss("<rss><channel><item><title>Epsilon: PySpark Data Engineer</title><description>Databricks Delta Lake</description><link>https://weworkremotely.com/5</link></item></channel></rss>")
    assert len(wwr) == 1 and wwr[0].source == "weworkremotely"


def test_country_eligibility_and_lead_architect_exclusions():
    profile = load_resume_profile()
    assert infer_country_eligibility("Hyderabad, India") == "India"
    assert infer_country_eligibility("Worldwide") == "Worldwide-India-Eligible"
    assert infer_country_eligibility("US Only") == "Restricted-Non-India"

    restricted = score_job({"title": "Data Engineer", "location": "US Only", "work_arrangement": "Remote", "experience_required": "3 years", "required_skills": ["python", "sql"]}, profile)
    assert restricted["eligibility_status"] == "Excluded: Country restriction"
    assert restricted["overall_match"] == 0.0

    lead = score_job({"title": "Lead Data Engineer", "location": "Hyderabad, India", "work_arrangement": "Hybrid", "experience_required": "3 years", "required_skills": ["python", "sql"]}, profile)
    assert lead["eligibility_status"] == "Excluded: Managerial seniority"
    assert lead["overall_match"] == 0.0


def test_extended_dashboard_metrics(tmp_path):
    from backend.app.agents.application import get_dashboard_metrics
    from backend.app.agents.discovery import parse_greenhouse_jobs, save_jobs
    from backend.app.agents.matcher import match_all_jobs
    from backend.app.database import init_db

    db_file = tmp_path / "metrics.db"
    init_db(db_file)
    jobs = parse_greenhouse_jobs(
        "Databricks",
        {
            "jobs": [
                {
                    "id": 7001,
                    "title": "Data Engineer",
                    "location": {"name": "Remote, India"},
                    "content": "<p>3 years experience in Python, PySpark, SQL.</p>",
                    "absolute_url": "https://boards.greenhouse.io/databricks/jobs/7001",
                }
            ]
        },
    )
    save_jobs(jobs, db_file)
    match_all_jobs(db_file)
    m = get_dashboard_metrics(db_file)
    assert m["indian_jobs"] == 1
    assert m["remote_india_jobs"] == 1
    assert m["jobs_2_5_yoe"] == 1
