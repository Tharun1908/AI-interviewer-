import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import (
    enforce_rate_limit,
    get_beyond_presence_service,
    get_owned_session,
    get_repository,
)
from app.schemas.interview import VideoSessionCreate, VideoSessionResponse
from app.schemas.resume import ParsedResumeProfile
from app.services.beyond_presence_service import BeyondPresenceService

router = APIRouter(prefix="/api/v1/video", tags=["Video"])


@router.post(
    "/sessions",
    response_model=VideoSessionResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
def create_video_session(
    payload: VideoSessionCreate,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    bp_service: BeyondPresenceService = Depends(get_beyond_presence_service),
) -> VideoSessionResponse:
    if not payload.consent_acknowledged:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please confirm AI avatar disclosure and camera/microphone notice before starting video mode.",
        )

    session = get_owned_session(payload.session_id, request, repo)
    candidate = repo.get_candidate(session.candidate_id)
    candidate_name = candidate.name if candidate else "Candidate"

    resume_profile: Optional[ParsedResumeProfile] = None
    if session.resume_id:
        resume = repo.get_resume(session.resume_id)
        if resume and resume.parsed_profile_json:
            resume_profile = ParsedResumeProfile.model_validate(json.loads(resume.parsed_profile_json))

    return bp_service.create_video_session(
        session=session,
        candidate_name=candidate_name,
        resume_profile=resume_profile,
    )
