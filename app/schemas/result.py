from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class CategoryScores(BaseModel):
    relevance: float = Field(..., ge=0, le=10)
    knowledge: float = Field(..., ge=0, le=10)
    clarity: float = Field(..., ge=0, le=10)
    evidence: float = Field(..., ge=0, le=10)
    completeness: float = Field(..., ge=0, le=10)


class QuestionFeedbackItem(BaseModel):
    question_id: str
    question_number: int = 1
    question_text: str = ""
    answer_excerpt: str = ""
    score: float = Field(..., ge=0, le=10)
    feedback: str
    suggested_improvement: str = ""
    evidence_note: str = ""


class EvaluationLLMOutput(BaseModel):
    category_scores: CategoryScores
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)
    question_feedback: List[QuestionFeedbackItem] = Field(default_factory=list)
    recommended_topics: List[str] = Field(default_factory=list)


class InterviewResultResponse(BaseModel):
    id: str
    session_id: str
    candidate_name: str
    target_role: str
    interview_mode: str
    difficulty: str
    interview_date: datetime
    overall_score: float
    category_scores: CategoryScores
    strengths: List[str]
    improvements: List[str]
    question_feedback: List[QuestionFeedbackItem]
    recommended_topics: List[str]
    model_id: Optional[str] = None
    prompt_version: Optional[str] = None
    practice_disclaimer: str = (
        "This score reflects practice performance in this session based on the transparent rubric, "
        "not an objective hiring decision or prediction of job success."
    )
    created_at: datetime
