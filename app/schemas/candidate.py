from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class CandidateCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    target_role: str = Field(..., min_length=2, max_length=120)
    privacy_consent: bool = Field(default=True)

    @field_validator("name", "target_role", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("Must be a valid text string.")
        cleaned = " ".join(value.strip().split())
        return cleaned

    @field_validator("name")
    @classmethod
    def validate_name_length(cls, value: str) -> str:
        if len(value) < 2 or len(value) > 80:
            raise ValueError("Candidate name must be between 2 and 80 characters.")
        return value

    @field_validator("target_role")
    @classmethod
    def validate_role_length(cls, value: str) -> str:
        if len(value) < 2 or len(value) > 120:
            raise ValueError("Target role must be between 2 and 120 characters.")
        return value


class CandidateResponse(BaseModel):
    id: str
    name: str
    target_role: str
    privacy_consent: bool
    created_at: datetime

    model_config = {"from_attributes": True}
