from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


InterviewMode = Literal["text", "video"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
SessionStatus = Literal["created", "in_progress", "evaluating", "completed", "failed"]


class PlannedQuestionSlot(BaseModel):
    slot_number: int
    category: str
    focus_topic: str
    rationale: str = ""


class InterviewPlan(BaseModel):
    target_role: str
    difficulty: DifficultyLevel
    slots: List[PlannedQuestionSlot] = Field(default_factory=list)


class QuestionOutput(BaseModel):
    question_id: str
    category: str
    question: str
    reason: str = ""
    expected_topics: List[str] = Field(default_factory=list)
    difficulty: str = "intermediate"


class FollowUpDecision(BaseModel):
    needs_followup: bool = False
    followup_question: str = ""
    reason: str = ""


class InterviewCreate(BaseModel):
    candidate_id: str
    resume_id: Optional[str] = None
    interview_mode: InterviewMode = "text"
    difficulty: DifficultyLevel = "intermediate"
    question_limit: int = Field(default=6, ge=6, le=8)


class TurnResponse(BaseModel):
    id: int
    question_number: int
    is_followup: bool
    question_category: str
    question_text: str
    expected_topics: List[str] = Field(default_factory=list)
    reason: Optional[str] = None
    answer_text: Optional[str] = None
    skipped: bool = False
    created_at: datetime
    answered_at: Optional[datetime] = None


class InterviewSessionResponse(BaseModel):
    id: str
    candidate_id: str
    candidate_name: str
    resume_id: Optional[str] = None
    target_role: str
    interview_mode: InterviewMode
    status: SessionStatus
    difficulty: DifficultyLevel
    question_limit: int
    current_main_index: int
    followup_used_for_current: bool
    current_turn: Optional[TurnResponse] = None
    turns: List[TurnResponse] = Field(default_factory=list)
    video_agent_id: Optional[str] = None
    video_session_url: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class AnswerSubmit(BaseModel):
    turn_id: int
    answer_text: str = ""
    skip: bool = False

    @field_validator("answer_text", mode="before")
    @classmethod
    def clean_answer(cls, v: str) -> str:
        if v is None:
            return ""
        return v.strip()


class AnswerResponse(BaseModel):
    session_id: str
    status: SessionStatus
    current_main_index: int
    question_limit: int
    is_finished: bool
    next_turn: Optional[TurnResponse] = None
    message: str = ""


class VideoSessionCreate(BaseModel):
    session_id: str
    consent_acknowledged: bool = True


class VideoSessionResponse(BaseModel):
    session_id: str
    available: bool
    provider: str = "beyond_presence"
    agent_id: Optional[str] = None
    embed_url: Optional[str] = None
    fallback_recommended: bool = False
    message: str = ""


class SwitchModeRequest(BaseModel):
    target_mode: InterviewMode = "text"
