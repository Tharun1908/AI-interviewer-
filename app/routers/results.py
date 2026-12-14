from fastapi import APIRouter, Depends, Request

from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import get_evaluation_service, get_owned_session, get_repository
from app.schemas.result import InterviewResultResponse
from app.services.evaluation_service import EvaluationService

router = APIRouter(prefix="/api/v1/interviews", tags=["Results"])


@router.get("/{session_id}/result", response_model=InterviewResultResponse)
def get_interview_result(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    evaluation_service: EvaluationService = Depends(get_evaluation_service),
) -> InterviewResultResponse:
    session = get_owned_session(session_id, request, repo)
    return evaluation_service.get_result(session)
