from fastapi import APIRouter, Depends, Request, Response, status

from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import (
    enforce_rate_limit,
    get_evaluation_service,
    get_interview_service,
    get_owned_candidate,
    get_owned_resume,
    get_owned_session,
    get_repository,
)
from app.schemas.interview import (
    AnswerResponse,
    AnswerSubmit,
    InterviewCreate,
    InterviewSessionResponse,
    SwitchModeRequest,
)
from app.schemas.result import InterviewResultResponse
from app.services.evaluation_service import EvaluationService
from app.services.interview_service import InterviewService

router = APIRouter(prefix="/api/v1/interviews", tags=["Interviews"])


@router.post(
    "",
    response_model=InterviewSessionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
)
def create_interview(
    payload: InterviewCreate,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
) -> InterviewSessionResponse:
    get_owned_candidate(payload.candidate_id, request, repo)
    if payload.resume_id:
        get_owned_resume(payload.resume_id, request, repo)
    return interview_service.start_interview(payload)


@router.get("/{session_id}", response_model=InterviewSessionResponse)
def get_interview(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
) -> InterviewSessionResponse:
    session = get_owned_session(session_id, request, repo)
    return interview_service.build_session_response(session)


@router.post(
    "/{session_id}/answer",
    response_model=AnswerResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
def submit_answer(
    session_id: str,
    payload: AnswerSubmit,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
) -> AnswerResponse:
    session = get_owned_session(session_id, request, repo)
    return interview_service.submit_answer(session, payload)


@router.post(
    "/{session_id}/finish",
    response_model=InterviewResultResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
def finish_interview(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    evaluation_service: EvaluationService = Depends(get_evaluation_service),
) -> InterviewResultResponse:
    session = get_owned_session(session_id, request, repo)
    return evaluation_service.finish_and_evaluate(session)


@router.post("/{session_id}/next", response_model=InterviewSessionResponse)
def retry_next_question(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
) -> InterviewSessionResponse:
    session = get_owned_session(session_id, request, repo)
    return interview_service.recover_next_question(session)


@router.post("/{session_id}/switch-mode", response_model=InterviewSessionResponse)
def switch_interview_mode(
    session_id: str,
    payload: SwitchModeRequest,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    interview_service: InterviewService = Depends(get_interview_service),
) -> InterviewSessionResponse:
    session = get_owned_session(session_id, request, repo)
    return interview_service.switch_mode(session, payload.target_mode)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview_session(
    session_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
) -> Response:
    session = get_owned_session(session_id, request, repo)
    repo.delete_session(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
