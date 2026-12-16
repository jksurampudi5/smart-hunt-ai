from typing import Optional
from pydantic import BaseModel


class JobCreate(BaseModel):
    external_id: Optional[str] = None
    source: str
    title: str
    company: str
    location: str = ""
    work_arrangement: str = "Unknown"
    experience_required: str = ""
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    salary: Optional[str] = None
    description: str = ""
    apply_url: str
    posted_date: Optional[str] = None
