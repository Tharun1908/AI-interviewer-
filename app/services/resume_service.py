import io
import json
import logging
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, status
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import get_settings
from app.core.security import (
    generate_private_storage_key,
    safe_private_path,
    validate_pdf_upload,
)
from app.repositories.interview_repository import InterviewRepository
from app.schemas.resume import ParsedResumeProfile, ResumeResponse
from app.services.llm_service import GroqLLMService

logger = logging.getLogger(__name__)

MIN_EXTRACTED_ALNUM_CHARS = 40


class ResumeService:
    """Handles PDF validation, text extraction, temporary cleanup, and LLM structuring."""

    def __init__(self, repo: InterviewRepository, llm_service: GroqLLMService) -> None:
        self.repo = repo
        self.llm_service = llm_service
        self.settings = get_settings()

    def extract_text_from_pdf_bytes(self, content: bytes) -> str:
        try:
            reader = PdfReader(io.BytesIO(content))
        except PdfReadError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not read this PDF file. It may be corrupted or malformed.",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to open the uploaded PDF. Please upload a valid PDF file.",
            ) from exc

        if reader.is_encrypted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Encrypted or password-protected PDFs are not supported. Please upload an unprotected PDF.",
            )

        pages_text = []
        for page in reader.pages:
            try:
                page_txt = page.extract_text() or ""
            except Exception:
                page_txt = ""
            if page_txt.strip():
                pages_text.append(page_txt.strip())

        full_text = "\n\n".join(pages_text).strip()
        alnum_count = sum(1 for ch in full_text if ch.isalnum())
        if alnum_count < MIN_EXTRACTED_ALNUM_CHARS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "No readable text could be extracted from this PDF. It appears to be empty or a scanned image. "
                    "OCR is not supported in this release — please upload a text-based PDF or continue without a resume."
                ),
            )
        return full_text

    def process_upload(
        self,
        candidate_id: str,
        filename: Optional[str],
        content_type: Optional[str],
        content: bytes,
    ) -> ResumeResponse:
        candidate = self.repo.get_candidate(candidate_id)
        if not candidate:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate profile not found.",
            )

        validate_pdf_upload(
            filename=filename,
            content_type=content_type,
            content=content,
            max_bytes=self.settings.max_upload_bytes,
        )

        storage_key = generate_private_storage_key()
        private_file_path: Path = safe_private_path(storage_key, self.settings.upload_path)
        private_file_path.write_bytes(content)

        try:
            extracted_text = self.extract_text_from_pdf_bytes(content)
            profile = self.llm_service.extract_resume_profile(
                extracted_text=extracted_text,
                target_role=candidate.target_role,
            )
        finally:
            # PRD Section 8.2: Delete temporary uploads after parsing if original file is not required.
            if private_file_path.exists():
                try:
                    private_file_path.unlink()
                except OSError:
                    logger.warning("Failed to remove temporary upload %s", storage_key)

        resume = self.repo.create_resume(
            candidate_id=candidate.id,
            original_filename=Path(filename or "resume.pdf").name[:255],
            storage_key=storage_key,
            extracted_text=extracted_text,
            parsed_profile_json=profile.model_dump_json(),
            parse_status="parsed",
        )

        return ResumeResponse(
            id=resume.id,
            candidate_id=resume.candidate_id,
            original_filename=resume.original_filename,
            parse_status=resume.parse_status,
            profile=profile,
            created_at=resume.created_at,
        )

    def get_resume_response(self, resume_id: str) -> ResumeResponse:
        resume = self.repo.get_resume(resume_id)
        if not resume:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resume not found.",
            )
        profile = None
        if resume.parsed_profile_json:
            profile = ParsedResumeProfile.model_validate(json.loads(resume.parsed_profile_json))
        return ResumeResponse(
            id=resume.id,
            candidate_id=resume.candidate_id,
            original_filename=resume.original_filename,
            parse_status=resume.parse_status,
            profile=profile,
            created_at=resume.created_at,
        )
