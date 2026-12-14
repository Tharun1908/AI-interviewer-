from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import rate_limiter, verify_ownership
from app.models.entities import Candidate, InterviewSession, Resume
from app.repositories.interview_repository import InterviewRepository
from app.services.beyond_presence_service import BeyondPresenceService
from app.services.evaluation_service import EvaluationService
from app.services.interview_service import InterviewService
from app.services.llm_service import GroqLLMService
from app.services.resume_service import ResumeService


def enforce_rate_limit(request: Request) -> None:
    client_host = request.client.host if request.client else "unknown"
    rate_limiter.check(client_host)


def get_repository(db: Session = Depends(get_db)) -> InterviewRepository:
    return InterviewRepository(db)


def get_llm_service() -> GroqLLMService:
    return GroqLLMService()


def get_resume_service(
    repo: InterviewRepository = Depends(get_repository),
    llm_service: GroqLLMService = Depends(get_llm_service),
) -> ResumeService:
    return ResumeService(repo=repo, llm_service=llm_service)


def get_interview_service(
    repo: InterviewRepository = Depends(get_repository),
    llm_service: GroqLLMService = Depends(get_llm_service),
) -> InterviewService:
    return InterviewService(repo=repo, llm_service=llm_service)


def get_evaluation_service(
    repo: InterviewRepository = Depends(get_repository),
    llm_service: GroqLLMService = Depends(get_llm_service),
) -> EvaluationService:
    return EvaluationService(repo=repo, llm_service=llm_service)


def get_beyond_presence_service(
    repo: InterviewRepository = Depends(get_repository),
) -> BeyondPresenceService:
    return BeyondPresenceService(repo=repo)


def get_owned_candidate(
    candidate_id: str,
    request: Request,
    repo: InterviewRepository,
) -> Candidate:
    candidate = repo.get_candidate(candidate_id)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found.",
        )
    verify_ownership(candidate.owner_token, request)
    return candidate


def get_owned_resume(
    resume_id: str,
    request: Request,
    repo: InterviewRepository,
) -> Resume:
    resume = repo.get_resume(resume_id)
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )
    candidate = repo.get_candidate(resume.candidate_id)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume owner not found.",
        )
    verify_ownership(candidate.owner_token, request)
    return resume


def get_owned_session(
    session_id: str,
    request: Request,
    repo: InterviewRepository,
) -> InterviewSession:
    session = repo.get_session(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview session not found.",
        )
    candidate = repo.get_candidate(session.candidate_id)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session owner not found.",
        )
    verify_ownership(candidate.owner_token, request)
    return session
