import json
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import rate_limiter
from app.main import app
from app.routers.deps import get_beyond_presence_service, get_llm_service, get_repository
from app.schemas.interview import (
    DifficultyLevel,
    FollowUpDecision,
    InterviewPlan,
    PlannedQuestionSlot,
    QuestionOutput,
)
from app.schemas.resume import (
    EducationItem,
    ExperienceItem,
    ParsedResumeProfile,
    ProjectItem,
)
from app.schemas.result import (
    CategoryScores,
    EvaluationLLMOutput,
    QuestionFeedbackItem,
)
from app.services.beyond_presence_service import BeyondPresenceService
from app.services.llm_service import LLMTimeoutError


def build_sample_pdf_bytes(text: str) -> bytes:
    """Construct a minimal, valid text-based PDF byte payload readable by pypdf."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream_data = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
            + stream_data
            + b"\nendstream\nendobj\n"
        ),
    ]

    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(output))
        output.extend(obj)

    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    output.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        output.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(output)


class FakeGroqLLMService:
    """Deterministic fake LLM service for integration and end-to-end tests."""

    def __init__(self) -> None:
        self.model_id = "llama-3.3-70b-versatile"
        self.fail_on_next_question = False
        self.trigger_followup_once = True

    def extract_resume_profile(self, extracted_text: str, target_role: str) -> ParsedResumeProfile:
        return ParsedResumeProfile(
            detected_name="Priya Sharma",
            education=[EducationItem(degree="B.Tech CSE", institution="Anna University", year="2026")],
            skills=["Python", "FastAPI", "SQL", "REST APIs"],
            experience=[
                ExperienceItem(
                    title="Backend Intern",
                    organization="Acme Tech",
                    duration="3 months",
                    highlights=["Built REST endpoints in FastAPI"],
                )
            ],
            projects=[
                ProjectItem(
                    name="Smart Task API",
                    description="Built a Python FastAPI service with SQLite persistence",
                    technologies=["Python", "FastAPI", "SQLite"],
                )
            ],
            certifications=["AWS Cloud Practitioner"],
            technologies=["Python", "FastAPI", "SQLAlchemy"],
            role_relevant_topics=["API design", "Database modeling"],
            summary_notes="Computer science graduate with Python and FastAPI project experience.",
        )

    def create_interview_plan(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        question_limit: int,
        resume_profile: Optional[ParsedResumeProfile],
    ) -> InterviewPlan:
        categories = [
            "introduction",
            "resume_project",
            "role_knowledge",
            "problem_solving",
            "behavioural",
            "closing_question",
            "role_knowledge",
            "problem_solving",
        ]
        slots = [
            PlannedQuestionSlot(
                slot_number=i + 1,
                category=categories[i % len(categories)],
                focus_topic=f"{target_role} topic {i + 1}",
                rationale="Planned for balanced rubric coverage",
            )
            for i in range(question_limit)
        ]
        return InterviewPlan(target_role=target_role, difficulty=difficulty, slots=slots)

    def generate_question(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        slot_number: int,
        category: str,
        focus_topic: str,
        resume_profile: Optional[ParsedResumeProfile],
        previous_turns_summary: List[Dict[str, Any]],
    ) -> QuestionOutput:
        if self.fail_on_next_question:
            self.fail_on_next_question = False
            raise LLMTimeoutError("Simulated Groq timeout for recovery testing.")
        project_ref = (
            f" referencing your {resume_profile.projects[0].name} project"
            if resume_profile and resume_profile.projects and slot_number == 2
            else ""
        )
        return QuestionOutput(
            question_id=f"q_{slot_number:03d}",
            category=category,
            question=f"Question {slot_number} ({category}) for {target_role}{project_ref}: Please explain {focus_topic}.",
            reason="Relevant to target role and resume",
            expected_topics=["clarity", "examples"],
            difficulty=difficulty,
        )

    def decide_followup(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        question_text: str,
        expected_topics: List[str],
        answer_text: str,
    ) -> FollowUpDecision:
        if self.trigger_followup_once:
            self.trigger_followup_once = False
            return FollowUpDecision(
                needs_followup=True,
                followup_question="Could you share one concrete technical challenge you solved there?",
                reason="Clarify specific contribution",
            )
        return FollowUpDecision(needs_followup=False, followup_question="", reason="Sufficient detail")

    def evaluate_interview(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        transcript: List[Dict[str, Any]],
    ) -> EvaluationLLMOutput:
        feedback = [
            QuestionFeedbackItem(
                question_id=item["question_id"],
                question_number=item["question_number"],
                question_text=item["question_text"],
                answer_excerpt=item["candidate_answer"][:80],
                score=8.0,
                feedback="Clear explanation grounded in the prompt.",
                suggested_improvement="Add quantitative impact metrics where possible.",
                evidence_note="Candidate described specific implementation details.",
            )
            for item in transcript
        ]
        return EvaluationLLMOutput(
            category_scores=CategoryScores(
                relevance=8.0,
                knowledge=7.0,
                clarity=8.0,
                evidence=8.0,
                completeness=8.0,
            ),
            strengths=["Structured answers covering key FastAPI concepts."],
            improvements=["Discuss trade-offs between SQLite and PostgreSQL in more detail."],
            question_feedback=feedback,
            recommended_topics=["Database indexing", "API error handling"],
        )


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    yield TestingSessionLocal
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def fake_llm():
    return FakeGroqLLMService()


@pytest.fixture()
def client(db_session_factory, fake_llm):
    rate_limiter.reset()

    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm_service] = lambda: fake_llm

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
