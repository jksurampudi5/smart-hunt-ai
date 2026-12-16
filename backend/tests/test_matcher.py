from backend.app.agents.matcher import load_resume_profile, score_job


def test_score_job_high_match():
    profile = load_resume_profile()
    job = {
        "title": "Senior Data Engineer",
        "location": "Hyderabad, India",
        "work_arrangement": "Hybrid",
        "experience_required": "3-4 years",
        "required_skills": ["python", "sql", "pyspark", "aws glue", "snowflake"],
    }
    res = score_job(job, profile)
    assert res["overall_match"] >= 90.0
    assert "pyspark" in res["skills_matched"]
    assert res["skills_missing"] == []
    assert res["eligibility_concerns"] == []


def test_score_job_missing_skills_and_exp_mismatch():
    profile = load_resume_profile()
    job = {
        "title": "Data Engineer",
        "location": "London, UK",
        "work_arrangement": "On-site",
        "experience_required": "8+ years",
        "required_skills": ["python", "rust", "scala"],
    }
    res = score_job(job, profile)
    assert res["overall_match"] < 60.0
    assert "rust" in res["skills_missing"]
    assert res["experience_mismatch"] is not None
    assert len(res["eligibility_concerns"]) >= 1
