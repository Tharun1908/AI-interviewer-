import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.security import sanitize_untrusted_text
from app.models.entities import InterviewResult, InterviewSession
from app.repositories.interview_repository import InterviewRepository
from app.schemas.result import (
    CategoryScores,
    InterviewResultResponse,
    QuestionFeedbackItem,
)
from app.services.llm_service import GroqLLMService


def calculate_weighted_score(scores: CategoryScores) -> float:
    """
    Calculate the weighted overall score out of 100 using the exact PRD Section 4.6 formula:
    Overall Score = (Relevance * 0.25 + Knowledge * 0.25 + Clarity * 0.20 + Evidence * 0.20 + Completeness * 0.10) * 10
    """
    weighted = (
        scores.relevance * 0.25
        + scores.knowledge * 0.25
        + scores.clarity * 0.20
        + scores.evidence * 0.20
        + scores.completeness * 0.10
    ) * 10.0
    return round(weighted, 1)


class EvaluationService:
    """Handles transcript evaluation against the transparent rubric and result persistence."""

    def __init__(self, repo: InterviewRepository, llm_service: GroqLLMService) -> None:
        self.repo = repo
        self.llm_service = llm_service
        self.settings = get_settings()

    def finish_and_evaluate(self, session: InterviewSession) -> InterviewResultResponse:
        existing = self.repo.get_result_by_session(session.id)
        if existing:
            return self._to_response(session, existing)

        turns = self.repo.get_session_turns(session.id)
        answered_turns = [t for t in turns if t.answered_at is not None]
        if not answered_turns:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please answer or skip at least one question before finishing the interview.",
            )

        previous_status = session.status
        session.status = "evaluating"
        self.repo.update_session(session)

        transcript: List[Dict[str, Any]] = []
        for idx, turn in enumerate(turns, start=1):
            if turn.answered_at is None:
                continue
            transcript.append(
                {
                    "question_id": f"q_{idx}",
                    "question_number": turn.question_number,
                    "is_followup": turn.is_followup,
                    "category": turn.question_category,
                    "question_text": turn.question_text,
                    "skipped": turn.skipped,
                    "candidate_answer": sanitize_untrusted_text(turn.answer_text or "", max_chars=4000),
                }
            )

        try:
            llm_eval = self.llm_service.evaluate_interview(
                target_role=session.target_role,
                difficulty=session.difficulty,  # type: ignore[arg-type]
                transcript=transcript,
            )
        except Exception:
            # Preserve transcript and allow evaluation retry on failure (PRD Section 11)
            session.status = "failed" if previous_status == "failed" else "in_progress"
            self.repo.update_session(session)
            raise

        # Independently compute weighted score in backend rather than trusting model total
        overall_score = calculate_weighted_score(llm_eval.category_scores)

        # Ensure question_feedback aligns cleanly with answered turns if LLM omitted any fields
        feedback_items: List[QuestionFeedbackItem] = []
        for i, item in enumerate(llm_eval.question_feedback):
            if i < len(transcript) and not item.question_text:
                item.question_text = transcript[i]["question_text"]
            if i < len(transcript) and not item.answer_excerpt:
                ans = transcript[i]["candidate_answer"]
                item.answer_excerpt = (ans[:140] + "...") if len(ans) > 140 else ans
            feedback_items.append(item)

        result = self.repo.create_result(
            session_id=session.id,
            overall_score=overall_score,
            category_scores_json=llm_eval.category_scores.model_dump_json(),
            strengths_json=json.dumps(llm_eval.strengths or ["Completed practice responses."]),
            improvements_json=json.dumps(llm_eval.improvements or ["Include concrete examples to strengthen answers."]),
            feedback_json=json.dumps([item.model_dump() for item in feedback_items]),
            recommended_topics_json=json.dumps(llm_eval.recommended_topics or [session.target_role]),
            model_id=self.llm_service.model_id,
            prompt_version=self.settings.PROMPT_VERSION,
        )

        session.status = "completed"
        session.completed_at = datetime.now(timezone.utc)
        self.repo.update_session(session)

        return self._to_response(session, result)

    def get_result(self, session: InterviewSession) -> InterviewResultResponse:
        existing = self.repo.get_result_by_session(session.id)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evaluation report is not ready yet for this session.",
            )
        return self._to_response(session, existing)

    def _to_response(
        self,
        session: InterviewSession,
        result: InterviewResult,
    ) -> InterviewResultResponse:
        candidate = self.repo.get_candidate(session.candidate_id)
        category_scores = CategoryScores.model_validate(json.loads(result.category_scores_json))
        strengths = json.loads(result.strengths_json)
        improvements = json.loads(result.improvements_json)
        raw_feedback = json.loads(result.feedback_json)
        question_feedback = [QuestionFeedbackItem.model_validate(item) for item in raw_feedback]
        recommended_topics = json.loads(result.recommended_topics_json)

        return InterviewResultResponse(
            id=result.id,
            session_id=session.id,
            candidate_name=candidate.name if candidate else "Candidate",
            target_role=session.target_role,
            interview_mode=session.interview_mode,
            difficulty=session.difficulty,
            interview_date=session.created_at,
            overall_score=result.overall_score,
            category_scores=category_scores,
            strengths=strengths,
            improvements=improvements,
            question_feedback=question_feedback,
            recommended_topics=recommended_topics,
            model_id=result.model_id,
            prompt_version=result.prompt_version,
            created_at=result.created_at,
        )
