import json
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator

from app.core.config import get_settings
from app.core.security import (
    clear_user_session_cookie,
    get_or_create_owner_token,
    get_user_session_cookie,
    set_user_session_cookie,
)
from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import enforce_rate_limit, get_repository
from app.schemas.resume import (
    EducationItem,
    ExperienceItem,
    ParsedResumeProfile,
    ProjectItem,
)
from app.schemas.result import CategoryScores, QuestionFeedbackItem
from app.services.evaluation_service import calculate_weighted_score

router = APIRouter(prefix="/api/v1/auth", tags=["Auth & Demo"])


class LoginRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(default="", max_length=120)
    account_type: Literal["candidate", "hr"] = "candidate"

    @field_validator("name", "email", mode="before")
    @classmethod
    def clean_str(cls, v: Optional[str]) -> str:
        return " ".join((v or "").strip().split())


class AuthResponse(BaseModel):
    authenticated: bool
    name: str
    email: str = ""
    role: str
    demo_session_id: Optional[str] = None
    redirect_url: str = "/"


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    get_or_create_owner_token(request, response)
    user_data = {
        "name": payload.name,
        "email": payload.email,
        "role": payload.account_type,
    }
    set_user_session_cookie(response, user_data)
    return AuthResponse(
        authenticated=True,
        name=payload.name,
        email=payload.email,
        role=payload.account_type,
        redirect_url="/",
    )


@router.post(
    "/demo",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(enforce_rate_limit)],
)
def quick_demo(
    request: Request,
    response: Response,
    repo: InterviewRepository = Depends(get_repository),
) -> AuthResponse:
    """
    One-click Demo login that seeds a realistic completed interview report
    (if not already seeded for this browser session) so visitors can inspect
    the Dashboard, Rubric Report, and Interview flow immediately.
    """
    owner_token = get_or_create_owner_token(request, response)
    settings = get_settings()

    user_data = {
        "name": "Demo User",
        "email": "demo@ai-interviewer.local",
        "role": "demo",
    }
    set_user_session_cookie(response, user_data)

    # Reuse existing completed demo session if present for this browser
    existing_sessions = repo.get_sessions_by_owner(owner_token, limit=10)
    demo_session = next(
        (s for s in existing_sessions if s.status == "completed" and s.candidate and s.candidate.name == "Priya Sharma (Demo)"),
        None,
    )

    if demo_session is None:
        candidate = repo.create_candidate(
            owner_token=owner_token,
            name="Priya Sharma (Demo)",
            target_role="Python Backend Developer",
            privacy_consent=True,
        )
        demo_profile = ParsedResumeProfile(
            detected_name="Priya Sharma",
            education=[EducationItem(degree="B.Tech Computer Science", institution="State Engineering College", year="2026")],
            skills=["Python", "FastAPI", "SQLAlchemy", "PostgreSQL", "Docker", "Pytest"],
            experience=[
                ExperienceItem(
                    title="Backend Engineering Intern",
                    organization="CloudScale Labs",
                    duration="4 months",
                    highlights=["Built REST APIs with FastAPI and automated pytest suites"],
                )
            ],
            projects=[
                ProjectItem(
                    name="TaskFlow API",
                    description="Multi-user task orchestration service using FastAPI, SQLite, and JWT auth",
                    technologies=["Python", "FastAPI", "SQLite"],
                )
            ],
            certifications=["AWS Cloud Practitioner"],
            technologies=["Python", "FastAPI", "SQLAlchemy"],
            role_relevant_topics=["REST API Design", "Database Modeling", "Testing"],
            summary_notes="Final-year CS student with Python FastAPI internship and database project experience.",
        )
        resume = repo.create_resume(
            candidate_id=candidate.id,
            original_filename="priya_sharma_demo_resume.pdf",
            storage_key="demo_seed_not_stored.pdf",
            extracted_text="Demo resume profile.",
            parsed_profile_json=demo_profile.model_dump_json(),
            parse_status="parsed",
        )
        plan_json = json.dumps(
            {
                "target_role": "Python Backend Developer",
                "difficulty": "intermediate",
                "slots": [
                    {"slot_number": 1, "category": "introduction", "focus_topic": "Background", "rationale": "Warm-up"},
                    {"slot_number": 2, "category": "resume_project", "focus_topic": "TaskFlow API", "rationale": "Resume project"},
                    {"slot_number": 3, "category": "role_knowledge", "focus_topic": "FastAPI & SQLAlchemy", "rationale": "Core stack"},
                    {"slot_number": 4, "category": "problem_solving", "focus_topic": "Rate limiting & timeouts", "rationale": "Reliability"},
                ],
            }
        )
        demo_session = repo.create_session(
            candidate_id=candidate.id,
            resume_id=resume.id,
            target_role="Python Backend Developer",
            interview_mode="text",
            difficulty="intermediate",
            question_limit=6,
            plan_json=plan_json,
            model_id=settings.GROQ_MODEL,
            prompt_version=settings.PROMPT_VERSION,
        )

        demo_turns = [
            (
                1,
                False,
                "introduction",
                "Tell me briefly about your Python backend experience and why you are interested in this role.",
                "I am a final-year CS student who interned at CloudScale Labs building FastAPI microservices and automated pytest suites.",
            ),
            (
                2,
                False,
                "resume_project",
                "Walk me through the architecture of your TaskFlow API project and why you chose SQLite and SQLAlchemy.",
                "TaskFlow API uses FastAPI routers, a service layer, and SQLAlchemy ORM models. SQLite kept local setup zero-config while staying PostgreSQL-ready.",
            ),
            (
                3,
                False,
                "role_knowledge",
                "How do you validate incoming API payloads and prevent SQL injection or XSS in Python web apps?",
                "I validate all request payloads with Pydantic schemas, use parameterized SQLAlchemy ORM queries, and escape untrusted text before rendering.",
            ),
            (
                4,
                False,
                "problem_solving",
                "If an external LLM API times out mid-interview, how should the backend keep the user session safe?",
                "Persist each answered turn before calling the next LLM step, return a safe 504 message without stack traces, and allow retrying the next step.",
            ),
        ]

        for q_num, is_fu, cat, q_txt, a_txt in demo_turns:
            turn = repo.create_turn(
                session_id=demo_session.id,
                question_number=q_num,
                is_followup=is_fu,
                question_category=cat,
                question_text=q_txt,
                expected_topics_json=json.dumps(["clarity", "architecture", "reliability"]),
                reason="Demo showcase turn",
            )
            repo.save_turn_answer(turn=turn, answer_text=a_txt, skipped=False)

        scores = CategoryScores(
            relevance=9.0,
            knowledge=9.0,
            clarity=8.0,
            evidence=8.0,
            completeness=8.0,
        )
        overall = calculate_weighted_score(scores)  # 85.0
        feedback_items = [
            QuestionFeedbackItem(
                question_id=f"q_{q_num}",
                question_number=q_num,
                question_text=q_txt,
                answer_excerpt=a_txt[:120],
                score=8.5,
                feedback="Clear, structured response referencing concrete tools and engineering rationale.",
                suggested_improvement="Mention measurable latency or throughput targets where applicable.",
                evidence_note="Referenced CloudScale Labs internship and TaskFlow API architecture.",
            )
            for q_num, _, _, q_txt, a_txt in demo_turns
        ]

        repo.create_result(
            session_id=demo_session.id,
            overall_score=overall,
            category_scores_json=scores.model_dump_json(),
            strengths_json=json.dumps([
                "Clearly explained layered FastAPI architecture and database trade-offs.",
                "Demonstrated strong awareness of input validation, persistence, and API timeout recovery.",
            ]),
            improvements_json=json.dumps([
                "Include concrete performance metrics (e.g., p95 latency or test coverage %) in project stories.",
            ]),
            feedback_json=json.dumps([item.model_dump() for item in feedback_items]),
            recommended_topics_json=json.dumps(["PostgreSQL Indexing", "Async Concurrency", "Structured Logging"]),
            model_id=settings.GROQ_MODEL,
            prompt_version=settings.PROMPT_VERSION,
        )
        demo_session.status = "completed"
        demo_session.current_main_index = 4
        demo_session.completed_at = datetime.now(timezone.utc)
        repo.update_session(demo_session)

    return AuthResponse(
        authenticated=True,
        name=user_data["name"],
        email=user_data["email"],
        role="demo",
        demo_session_id=demo_session.id,
        redirect_url=f"/results/{demo_session.id}",
    )


@router.post("/logout")
def logout_user(response: Response):
    clear_user_session_cookie(response)
    return {"authenticated": False, "redirect_url": "/login"}


@router.get("/me")
def current_user(request: Request):
    user = get_user_session_cookie(request)
    if not user:
        return {"authenticated": False}
    return {"authenticated": True, **user}
