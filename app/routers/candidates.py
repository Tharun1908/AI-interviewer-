from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.core.security import get_or_create_owner_token
from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import enforce_rate_limit, get_owned_candidate, get_repository
from app.schemas.candidate import CandidateCreate, CandidateResponse

router = APIRouter(prefix="/api/v1/candidates", tags=["Candidates"])


@router.post(
    "",
    response_model=CandidateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
)
def create_candidate(
    payload: CandidateCreate,
    request: Request,
    response: Response,
    repo: InterviewRepository = Depends(get_repository),
) -> CandidateResponse:
    if not payload.privacy_consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please acknowledge the AI processing privacy notice before continuing.",
        )
    owner_token = get_or_create_owner_token(request, response)
    candidate = repo.create_candidate(
        owner_token=owner_token,
        name=payload.name,
        target_role=payload.target_role,
        privacy_consent=payload.privacy_consent,
    )
    return CandidateResponse.model_validate(candidate)


@router.get("/{candidate_id}", response_model=CandidateResponse)
def get_candidate(
    candidate_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
) -> CandidateResponse:
    candidate = get_owned_candidate(candidate_id, request, repo)
    return CandidateResponse.model_validate(candidate)
