from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import (
    Candidate,
    InterviewResult,
    InterviewSession,
    InterviewTurn,
    Resume,
)


class InterviewRepository:
    """Database access layer for candidates, resumes, sessions, turns, and results."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Candidates ---
    def create_candidate(
        self,
        owner_token: str,
        name: str,
        target_role: str,
        privacy_consent: bool,
    ) -> Candidate:
        candidate = Candidate(
            owner_token=owner_token,
            name=name,
            target_role=target_role,
            privacy_consent=privacy_consent,
        )
        self.db.add(candidate)
        self.db.commit()
        self.db.refresh(candidate)
        return candidate

    def get_candidate(self, candidate_id: str) -> Optional[Candidate]:
        return self.db.get(Candidate, candidate_id)

    # --- Resumes ---
    def create_resume(
        self,
        candidate_id: str,
        original_filename: str,
        storage_key: str,
        extracted_text: Optional[str],
        parsed_profile_json: Optional[str],
        parse_status: str,
    ) -> Resume:
        resume = Resume(
            candidate_id=candidate_id,
            original_filename=original_filename,
            storage_key=storage_key,
            extracted_text=extracted_text,
            parsed_profile_json=parsed_profile_json,
            parse_status=parse_status,
        )
        self.db.add(resume)
        self.db.commit()
        self.db.refresh(resume)
        return resume

    def get_resume(self, resume_id: str) -> Optional[Resume]:
        return self.db.get(Resume, resume_id)

    # --- Sessions ---
    def create_session(
        self,
        candidate_id: str,
        resume_id: Optional[str],
        target_role: str,
        interview_mode: str,
        difficulty: str,
        question_limit: int,
        plan_json: str,
        model_id: str,
        prompt_version: str,
    ) -> InterviewSession:
        session = InterviewSession(
            candidate_id=candidate_id,
            resume_id=resume_id,
            target_role=target_role,
            interview_mode=interview_mode,
            status="in_progress",
            difficulty=difficulty,
            question_limit=question_limit,
            current_main_index=1,
            followup_used_for_current=False,
            plan_json=plan_json,
            model_id=model_id,
            prompt_version=prompt_version,
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def get_session(self, session_id: str) -> Optional[InterviewSession]:
        return self.db.get(InterviewSession, session_id)

    def get_sessions_by_owner(self, owner_token: str, limit: int = 8) -> List[InterviewSession]:
        stmt = (
            select(InterviewSession)
            .join(Candidate, InterviewSession.candidate_id == Candidate.id)
            .where(Candidate.owner_token == owner_token)
            .order_by(InterviewSession.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def update_session(self, session: InterviewSession) -> InterviewSession:
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def delete_session(self, session: InterviewSession) -> None:
        self.db.delete(session)
        self.db.commit()

    # --- Turns ---
    def create_turn(
        self,
        session_id: str,
        question_number: int,
        is_followup: bool,
        question_category: str,
        question_text: str,
        expected_topics_json: str,
        reason: Optional[str],
    ) -> InterviewTurn:
        turn = InterviewTurn(
            session_id=session_id,
            question_number=question_number,
            is_followup=is_followup,
            question_category=question_category,
            question_text=question_text,
            expected_topics_json=expected_topics_json,
            reason=reason,
        )
        self.db.add(turn)
        self.db.commit()
        self.db.refresh(turn)
        return turn

    def get_turn(self, turn_id: int) -> Optional[InterviewTurn]:
        return self.db.get(InterviewTurn, turn_id)

    def get_session_turns(self, session_id: str) -> List[InterviewTurn]:
        stmt = (
            select(InterviewTurn)
            .where(InterviewTurn.session_id == session_id)
            .order_by(InterviewTurn.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def save_turn_answer(
        self,
        turn: InterviewTurn,
        answer_text: str,
        skipped: bool,
    ) -> InterviewTurn:
        turn.answer_text = answer_text
        turn.skipped = skipped
        turn.answered_at = datetime.now(timezone.utc)
        self.db.add(turn)
        self.db.commit()
        self.db.refresh(turn)
        return turn

    # --- Results ---
    def get_result_by_session(self, session_id: str) -> Optional[InterviewResult]:
        stmt = select(InterviewResult).where(InterviewResult.session_id == session_id)
        return self.db.scalar(stmt)

    def create_result(
        self,
        session_id: str,
        overall_score: float,
        category_scores_json: str,
        strengths_json: str,
        improvements_json: str,
        feedback_json: str,
        recommended_topics_json: str,
        model_id: str,
        prompt_version: str,
    ) -> InterviewResult:
        result = InterviewResult(
            session_id=session_id,
            overall_score=overall_score,
            category_scores_json=category_scores_json,
            strengths_json=strengths_json,
            improvements_json=improvements_json,
            feedback_json=feedback_json,
            recommended_topics_json=recommended_topics_json,
            model_id=model_id,
            prompt_version=prompt_version,
        )
        self.db.add(result)
        self.db.commit()
        self.db.refresh(result)
        return result
