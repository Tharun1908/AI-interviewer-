from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status

from app.repositories.interview_repository import InterviewRepository
from app.routers.deps import (
    enforce_rate_limit,
    get_owned_candidate,
    get_owned_resume,
    get_repository,
    get_resume_service,
)
from app.schemas.resume import ResumeResponse
from app.services.resume_service import ResumeService

router = APIRouter(prefix="/api/v1/resumes", tags=["Resumes"])


@router.post(
    "/upload",
    response_model=ResumeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
)
async def upload_resume(
    request: Request,
    candidate_id: str = Form(...),
    file: UploadFile = File(...),
    repo: InterviewRepository = Depends(get_repository),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ResumeResponse:
    get_owned_candidate(candidate_id, request, repo)
    content = await file.read()
    return resume_service.process_upload(
        candidate_id=candidate_id,
        filename=file.filename,
        content_type=file.content_type,
        content=content,
    )


@router.get("/{resume_id}", response_model=ResumeResponse)
def get_resume(
    resume_id: str,
    request: Request,
    repo: InterviewRepository = Depends(get_repository),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ResumeResponse:
    get_owned_resume(resume_id, request, repo)
    return resume_service.get_resume_response(resume_id)
