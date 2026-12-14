import json
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.models.entities import InterviewSession, InterviewTurn
from app.repositories.interview_repository import InterviewRepository
from app.schemas.interview import (
    AnswerResponse,
    AnswerSubmit,
    InterviewCreate,
    InterviewPlan,
    InterviewSessionResponse,
    PlannedQuestionSlot,
    TurnResponse,
)
from app.schemas.resume import ParsedResumeProfile
from app.services.llm_service import GroqLLMService

DEFAULT_SLOT_CATEGORIES = [
    ("introduction", "Candidate background and motivation for the role"),
    ("resume_project", "Key academic or work project architecture and contribution"),
    ("role_knowledge", "Core concepts and best practices for the target role"),
    ("problem_solving", "Debugging, trade-offs, or scenario-based technical reasoning"),
    ("behavioural", "Team collaboration, challenge resolution, or ownership"),
    ("role_knowledge", "Practical tools, testing, or system reliability"),
    ("problem_solving", "Design or optimization approach for a realistic task"),
    ("closing_question", "Candidate reflection and questions about the role"),
]


class InterviewService:
    """Orchestrates interview planning, turn progression, follow-ups, and state persistence."""

    def __init__(self, repo: InterviewRepository, llm_service: GroqLLMService) -> None:
        self.repo = repo
        self.llm_service = llm_service
        self.settings = get_settings()

    @staticmethod
    def _turn_to_schema(turn: InterviewTurn) -> TurnResponse:
        expected_topics: List[str] = []
        if turn.expected_topics_json:
            try:
                expected_topics = json.loads(turn.expected_topics_json)
            except json.JSONDecodeError:
                expected_topics = []
        return TurnResponse(
            id=turn.id,
            question_number=turn.question_number,
            is_followup=turn.is_followup,
            question_category=turn.question_category,
            question_text=turn.question_text,
            expected_topics=expected_topics,
            reason=turn.reason,
            answer_text=turn.answer_text,
            skipped=turn.skipped,
            created_at=turn.created_at,
            answered_at=turn.answered_at,
        )

    def _load_resume_profile(self, resume_id: Optional[str]) -> Optional[ParsedResumeProfile]:
        if not resume_id:
            return None
        resume = self.repo.get_resume(resume_id)
        if not resume or not resume.parsed_profile_json:
            return None
        return ParsedResumeProfile.model_validate(json.loads(resume.parsed_profile_json))

    def _normalize_plan(self, plan: InterviewPlan, question_limit: int) -> InterviewPlan:
        slots = list(plan.slots[:question_limit])
        while len(slots) < question_limit:
            idx = len(slots)
            cat, topic = DEFAULT_SLOT_CATEGORIES[idx % len(DEFAULT_SLOT_CATEGORIES)]
            slots.append(
                PlannedQuestionSlot(
                    slot_number=idx + 1,
                    category=cat,
                    focus_topic=topic,
                    rationale="Standard balanced interview coverage",
                )
            )
        for i, slot in enumerate(slots, start=1):
            slot.slot_number = i
        plan.slots = slots
        return plan

    def start_interview(self, payload: InterviewCreate) -> InterviewSessionResponse:
        candidate = self.repo.get_candidate(payload.candidate_id)
        if not candidate:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate profile not found.",
            )

        resume_profile: Optional[ParsedResumeProfile] = None
        if payload.resume_id:
            resume = self.repo.get_resume(payload.resume_id)
            if not resume or resume.candidate_id != candidate.id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Uploaded resume not found for this candidate.",
                )
            resume_profile = self._load_resume_profile(resume.id)

        raw_plan = self.llm_service.create_interview_plan(
            target_role=candidate.target_role,
            difficulty=payload.difficulty,
            question_limit=payload.question_limit,
            resume_profile=resume_profile,
        )
        plan = self._normalize_plan(raw_plan, payload.question_limit)

        first_slot = plan.slots[0]
        first_question = self.llm_service.generate_question(
            target_role=candidate.target_role,
            difficulty=payload.difficulty,
            slot_number=1,
            category=first_slot.category,
            focus_topic=first_slot.focus_topic,
            resume_profile=resume_profile,
            previous_turns_summary=[],
        )

        session = self.repo.create_session(
            candidate_id=candidate.id,
            resume_id=payload.resume_id,
            target_role=candidate.target_role,
            interview_mode=payload.interview_mode,
            difficulty=payload.difficulty,
            question_limit=payload.question_limit,
            plan_json=plan.model_dump_json(),
            model_id=self.llm_service.model_id,
            prompt_version=self.settings.PROMPT_VERSION,
        )

        first_turn = self.repo.create_turn(
            session_id=session.id,
            question_number=1,
            is_followup=False,
            question_category=first_question.category,
            question_text=first_question.question,
            expected_topics_json=json.dumps(first_question.expected_topics),
            reason=first_question.reason,
        )

        return self.build_session_response(session, [first_turn])

    def build_session_response(
        self,
        session: InterviewSession,
        turns: Optional[List[InterviewTurn]] = None,
    ) -> InterviewSessionResponse:
        if turns is None:
            turns = self.repo.get_session_turns(session.id)
        candidate = self.repo.get_candidate(session.candidate_id)
        turn_schemas = [self._turn_to_schema(t) for t in turns]
        current_turn = next((t for t in reversed(turn_schemas) if t.answered_at is None), None)
        return InterviewSessionResponse(
            id=session.id,
            candidate_id=session.candidate_id,
            candidate_name=candidate.name if candidate else "Candidate",
            resume_id=session.resume_id,
            target_role=session.target_role,
            interview_mode=session.interview_mode,  # type: ignore[arg-type]
            status=session.status,  # type: ignore[arg-type]
            difficulty=session.difficulty,  # type: ignore[arg-type]
            question_limit=session.question_limit,
            current_main_index=session.current_main_index,
            followup_used_for_current=session.followup_used_for_current,
            current_turn=current_turn,
            turns=turn_schemas,
            video_agent_id=session.video_agent_id,
            video_session_url=session.video_session_url,
            created_at=session.created_at,
            completed_at=session.completed_at,
        )

    def submit_answer(self, session: InterviewSession, payload: AnswerSubmit) -> AnswerResponse:
        if session.status in ("completed", "evaluating"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This interview session has already finished.",
            )

        turn = self.repo.get_turn(payload.turn_id)
        if not turn or turn.session_id != session.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Interview question turn not found.",
            )

        # Prevent duplicate answer submissions on refresh / double click
        if turn.answered_at is not None:
            turns = self.repo.get_session_turns(session.id)
            unanswered = next((t for t in reversed(turns) if t.answered_at is None), None)
            return AnswerResponse(
                session_id=session.id,
                status=session.status,  # type: ignore[arg-type]
                current_main_index=session.current_main_index,
                question_limit=session.question_limit,
                is_finished=(unanswered is None and session.current_main_index >= session.question_limit),
                next_turn=self._turn_to_schema(unanswered) if unanswered else None,
                message="Answer was already recorded.",
            )

        if not payload.skip and not payload.answer_text:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Please enter an answer or click Skip Question before submitting.",
            )

        stored_answer = "[Skipped by candidate]" if payload.skip else payload.answer_text
        self.repo.save_turn_answer(turn=turn, answer_text=stored_answer, skipped=payload.skip)

        expected_topics: List[str] = []
        if turn.expected_topics_json:
            try:
                expected_topics = json.loads(turn.expected_topics_json)
            except json.JSONDecodeError:
                expected_topics = []

        # Decide if one follow-up should be asked
        if (
            not payload.skip
            and not turn.is_followup
            and not session.followup_used_for_current
            and session.current_main_index < session.question_limit
        ):
            decision = self.llm_service.decide_followup(
                target_role=session.target_role,
                difficulty=session.difficulty,  # type: ignore[arg-type]
                question_text=turn.question_text,
                expected_topics=expected_topics,
                answer_text=stored_answer,
            )
            if decision.needs_followup and decision.followup_question.strip():
                session.followup_used_for_current = True
                self.repo.update_session(session)
                followup_turn = self.repo.create_turn(
                    session_id=session.id,
                    question_number=session.current_main_index,
                    is_followup=True,
                    question_category=turn.question_category,
                    question_text=decision.followup_question.strip(),
                    expected_topics_json=json.dumps(expected_topics),
                    reason=decision.reason,
                )
                return AnswerResponse(
                    session_id=session.id,
                    status=session.status,  # type: ignore[arg-type]
                    current_main_index=session.current_main_index,
                    question_limit=session.question_limit,
                    is_finished=False,
                    next_turn=self._turn_to_schema(followup_turn),
                    message="Follow-up question generated.",
                )

        # Move to next main question or complete interview
        if session.current_main_index >= session.question_limit:
            return AnswerResponse(
                session_id=session.id,
                status=session.status,  # type: ignore[arg-type]
                current_main_index=session.current_main_index,
                question_limit=session.question_limit,
                is_finished=True,
                next_turn=None,
                message="All planned questions have been answered. Ready to generate evaluation.",
            )

        next_turn = self._generate_and_save_next_main_question(session)
        return AnswerResponse(
            session_id=session.id,
            status=session.status,  # type: ignore[arg-type]
            current_main_index=session.current_main_index,
            question_limit=session.question_limit,
            is_finished=False,
            next_turn=self._turn_to_schema(next_turn),
            message="Next question ready.",
        )

    def _generate_and_save_next_main_question(self, session: InterviewSession) -> InterviewTurn:
        next_index = session.current_main_index + 1
        plan = InterviewPlan.model_validate(json.loads(session.plan_json)) if session.plan_json else None
        if plan and next_index <= len(plan.slots):
            slot = plan.slots[next_index - 1]
            category = slot.category
            focus_topic = slot.focus_topic
        else:
            category, focus_topic = DEFAULT_SLOT_CATEGORIES[(next_index - 1) % len(DEFAULT_SLOT_CATEGORIES)]

        turns = self.repo.get_session_turns(session.id)
        previous_summary: List[Dict[str, Any]] = [
            {
                "question_number": t.question_number,
                "is_followup": t.is_followup,
                "category": t.question_category,
                "question": t.question_text,
                "answered": t.answered_at is not None,
            }
            for t in turns
        ]
        resume_profile = self._load_resume_profile(session.resume_id)

        next_q = self.llm_service.generate_question(
            target_role=session.target_role,
            difficulty=session.difficulty,  # type: ignore[arg-type]
            slot_number=next_index,
            category=category,
            focus_topic=focus_topic,
            resume_profile=resume_profile,
            previous_turns_summary=previous_summary,
        )

        session.current_main_index = next_index
        session.followup_used_for_current = False
        self.repo.update_session(session)

        return self.repo.create_turn(
            session_id=session.id,
            question_number=next_index,
            is_followup=False,
            question_category=next_q.category,
            question_text=next_q.question,
            expected_topics_json=json.dumps(next_q.expected_topics),
            reason=next_q.reason,
        )

    def recover_next_question(self, session: InterviewSession) -> InterviewSessionResponse:
        """Recover cleanly if a previous LLM failure left all current turns answered before question_limit."""
        turns = self.repo.get_session_turns(session.id)
        has_unanswered = any(t.answered_at is None for t in turns)
        if (
            not has_unanswered
            and session.status == "in_progress"
            and session.current_main_index < session.question_limit
        ):
            self._generate_and_save_next_main_question(session)
        return self.build_session_response(session)

    def switch_mode(self, session: InterviewSession, target_mode: str) -> InterviewSessionResponse:
        if session.status == "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot switch mode on a completed interview.",
            )
        session.interview_mode = target_mode
        self.repo.update_session(session)
        return self.build_session_response(session)
