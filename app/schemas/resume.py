from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class ExperienceItem(BaseModel):
    title: str = ""
    organization: str = ""
    duration: str = ""
    highlights: List[str] = Field(default_factory=list)


class ProjectItem(BaseModel):
    name: str = ""
    description: str = ""
    technologies: List[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    degree: str = ""
    institution: str = ""
    year: str = ""


class ParsedResumeProfile(BaseModel):
    detected_name: Optional[str] = None
    education: List[EducationItem] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)
    role_relevant_topics: List[str] = Field(default_factory=list)
    summary_notes: str = ""


class ResumeResponse(BaseModel):
    id: str
    candidate_id: str
    original_filename: str
    parse_status: str
    profile: Optional[ParsedResumeProfile] = None
    created_at: datetime
