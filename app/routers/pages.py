import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import get_settings
from app.core.security import get_owner_token, get_user_session_cookie
from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import (
    get_beyond_presence_service,
    get_evaluation_service,
    get_interview_service,
    get_owned_candidate,
    get_owned_resume,
    get_owned_session,
    get_repository,
)
from app.schemas.resume import ParsedResumeProfile
from app.services.beyond_presence_service import BeyondPresenceService
from app.services.evaluation_service import EvaluationService
from app.services.interview_service import InterviewService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["Pages"])


@router.get("/login", response_class=HTMLResponse)
def page_login(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "step": 0,
            "current_user": get_user_session_cookie(request),
        },
    )


@router.get("/", response_class=HTMLResponse)
def page_welcome(
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
) -> HTMLResponse:
    owner_token = get_owner_token(request)
    recent_sessions = []
    completed_scores = []

    if owner_token:
        sessions = repo.get_sessions_by_owner(owner_token, limit=8)
        for s in sessions:
            result = repo.get_result_by_session(s.id)
            score = round(result.overall_score, 1) if result else None
            if score is not None:
                completed_scores.append(score)
            recent_sessions.append(
                {
                    "id": s.id,
                    "candidate_name": s.candidate.name if s.candidate else "Candidate",
                    "target_role": s.target_role,
                    "interview_mode": s.interview_mode,
                    "difficulty": s.difficulty,
                    "status": s.status,
                    "score": score,
                    "created_at": s.created_at,
                }
            )

    stats = {
        "total": len(recent_sessions),
        "completed": len(completed_scores),
        "avg_score": round(sum(completed_scores) / len(completed_scores), 1) if completed_scores else None,
        "best_score": max(completed_scores) if completed_scores else None,
    }

    return templates.TemplateResponse(
        request=request,
        name="welcome.html",
        context={
            "step": 1,
            "current_user": get_user_session_cookie(request),
            "recent_sessions": recent_sessions,
            "stats": stats,
        },
    )


@router.get("/resume", response_class=HTMLResponse)
def page_resume(
    request: Request,
    candidate_id: Optional[str] = None,
    repo: InterviewRepository = Depends(get_repository),
):
    if not candidate_id:
        return RedirectResponse(url="/", status_code=302)
    try:
        candidate = get_owned_candidate(candidate_id, request, repo)
    except HTTPException:
        return RedirectResponse(url="/", status_code=302)

    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="resume.html",
        context={
            "step": 2,
            "current_user": get_user_session_cookie(request),
            "candidate": candidate,
            "max_upload_mb": settings.MAX_UPLOAD_MB,
        },
    )


@router.get("/mode", response_class=HTMLResponse)
def page_mode(
    request: Request,
    candidate_id: Optional[str] = None,
    resume_id: Optional[str] = None,
    repo: InterviewRepository = Depends(get_repository),
    bp_service: BeyondPresenceService = Depends(get_beyond_presence_service),
):
    if not candidate_id:
        return RedirectResponse(url="/", status_code=302)
    try:
        candidate = get_owned_candidate(candidate_id, request, repo)
    except HTTPException:
        return RedirectResponse(url="/", status_code=302)

    resume_profile = None
    valid_resume_id = None
    if resume_id:
        try:
            resume = get_owned_resume(resume_id, request, repo)
            valid_resume_id = resume.id
            if resume.parsed_profile_json:
                resume_profile = ParsedResumeProfile.model_validate(json.loads(resume.parsed_profile_json))
        except HTTPException:
            valid_resume_id = None

    return templates.TemplateResponse(
        request=request,
        name="mode.html",
        context={
            "step": 3,
            "current_user": get_user_session_cookie(request),
            "candidate": candidate,
            "resume_id": valid_resume_id,
            "resume_profile": resume_profile,
            "video_configured": bp_service.is_configured(),
        },
    )


@router.get("/interview/{session_id}", response_class=HTMLResponse)
def page_interview(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
    bp_service: BeyondPresenceService = Depends(get_beyond_presence_service),
):
    try:
        session = get_owned_session(session_id, request, repo)
    except HTTPException:
        return RedirectResponse(url="/", status_code=302)

    if session.status == "completed":
        return RedirectResponse(url=f"/results/{session.id}", status_code=302)

    session_data = interview_service.build_session_response(session)
    return templates.TemplateResponse(
        request=request,
        name="interview.html",
        context={
            "step": 4,
            "current_user": get_user_session_cookie(request),
            "session": session_data,
            "session_json": session_data.model_dump_json(),
            "video_configured": bp_service.is_configured(),
        },
    )


@router.get("/results/{session_id}", response_class=HTMLResponse)
def page_results(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    evaluation_service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        session = get_owned_session(session_id, request, repo)
    except HTTPException:
        return RedirectResponse(url="/", status_code=302)

    try:
        result_data = evaluation_service.get_result(session)
    except HTTPException:
        return RedirectResponse(url=f"/interview/{session.id}", status_code=302)

    return templates.TemplateResponse(
        request=request,
        name="results.html",
        context={
            "step": 5,
            "current_user": get_user_session_cookie(request),
            "result": result_data,
            "session": session,
        },
    )
