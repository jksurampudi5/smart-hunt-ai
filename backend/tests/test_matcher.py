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
    assert res["overall_match"] == 0.0
    assert res["eligibility_status"] == "Excluded: Experience mismatch"
    assert res["experience_mismatch"] is not None
    assert len(res["eligibility_concerns"]) >= 1


def test_eligibility_and_seniority_filters():
    profile = load_resume_profile()
    base = {
        "location": "Hyderabad, India",
        "work_arrangement": "Hybrid",
        "required_skills": ["python", "sql", "pyspark", "aws glue"],
    }

    # 1. Senior Manager requiring 12+ years -> EXCLUDED
    r1 = score_job({**base, "title": "Senior Manager, Data Engineering", "experience_required": "12+ years"}, profile)
    assert r1["eligibility_status"] == "Excluded: Managerial seniority"
    assert r1["overall_match"] == 0.0

    # 2. Data Engineer requiring 3 years -> ELIGIBLE
    r2 = score_job({**base, "title": "Data Engineer", "experience_required": "3 years"}, profile)
    assert r2["eligibility_status"] == "Eligible"
    assert r2["overall_match"] >= 90.0

    # 3. Senior Data Engineer requiring 4 years -> ELIGIBLE
    r3 = score_job({**base, "title": "Senior Data Engineer", "experience_required": "4 years"}, profile)
    assert r3["eligibility_status"] == "Eligible"
    assert r3["overall_match"] >= 90.0

    # 4. Engineering Manager requiring 5 years -> EXCLUDED
    r4 = score_job({**base, "title": "Engineering Manager", "experience_required": "5 years"}, profile)
    assert r4["eligibility_status"] == "Excluded: Managerial seniority"
    assert r4["overall_match"] == 0.0

    # 5. Data Engineer with unspecified experience -> UNKNOWN, not excluded
    r5 = score_job({**base, "title": "Data Engineer", "experience_required": ""}, profile)
    assert r5["eligibility_status"] == "Experience unknown"
    assert r5["experience_status"] == "UNKNOWN"
    assert r5["overall_match"] > 0.0

    # 6. Principal Architect requiring 10 years -> EXCLUDED
    r6 = score_job({**base, "title": "Principal Architect", "experience_required": "10 years"}, profile)
    assert r6["eligibility_status"] == "Excluded: Managerial seniority"
    assert r6["overall_match"] == 0.0
