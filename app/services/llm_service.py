import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Type, TypeVar

import groq
from groq import Groq
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.security import sanitize_untrusted_text
from app.schemas.interview import (
    DifficultyLevel,
    FollowUpDecision,
    InterviewPlan,
    QuestionOutput,
)
from app.schemas.resume import ParsedResumeProfile
from app.schemas.result import EvaluationLLMOutput

logger = logging.getLogger(__name__)
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
T = TypeVar("T", bound=BaseModel)


class LLMServiceError(Exception):
    """Base error for LLM operations."""


class LLMRateLimitError(LLMServiceError):
    """Raised when the Groq API returns a rate-limit error."""


class LLMTimeoutError(LLMServiceError):
    """Raised when the Groq API times out."""


def load_prompt(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


def _extract_json_object(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


class GroqLLMService:
    """Service wrapping all Groq API calls with structured JSON validation and retries."""

    FALLBACK_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]

    def __init__(self, client: Optional[Any] = None) -> None:
        self.settings = get_settings()
        self._client = client
        self._active_model: Optional[str] = None

    @property
    def model_id(self) -> str:
        return self._active_model or self.settings.GROQ_MODEL

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.settings.GROQ_API_KEY or self.settings.GROQ_API_KEY == "your_groq_api_key":
            raise LLMServiceError(
                "GROQ_API_KEY is not configured. Please set a valid Groq API key in your .env file."
            )
        self._client = Groq(
            api_key=self.settings.GROQ_API_KEY,
            timeout=self.settings.GROQ_TIMEOUT_SECONDS,
        )
        return self._client

    def _call_chat_completion(
        self,
        system_prompt: str,
        user_payload: str,
        max_tokens: int = 2500,
        temperature: float = 0.3,
    ) -> str:
        client = self._get_client()
        candidate_models = [self.model_id] + [
            m for m in self.FALLBACK_MODELS if m != self.model_id
        ]
        model_idx = 0
        max_attempts = 2

        while model_idx < len(candidate_models):
            current_model = candidate_models[model_idx]
            for attempt in range(max_attempts):
                try:
                    response = client.chat.completions.create(
                        model=current_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_payload},
                        ],
                        temperature=temperature,
                        max_tokens=max_tokens,
                        response_format={"type": "json_object"},
                    )
                    self._active_model = current_model
                    content = response.choices[0].message.content
                    if not content:
                        raise LLMServiceError("The AI model returned an empty response.")
                    return content
                except groq.NotFoundError as exc:
                    logger.warning("Groq model %s unavailable (404); trying fallback if available.", current_model)
                    model_idx += 1
                    break
                except groq.AuthenticationError as exc:
                    raise LLMServiceError(
                        "Groq API authentication failed. Please verify GROQ_API_KEY in your .env file."
                    ) from exc
                except groq.RateLimitError as exc:
                    logger.warning("Groq rate limit hit on attempt %s", attempt + 1)
                    if attempt + 1 < max_attempts:
                        time.sleep(1.5)
                        continue
                    raise LLMRateLimitError(
                        "The AI service is currently busy (rate limit reached). Please wait a moment and try again."
                    ) from exc
                except groq.APITimeoutError as exc:
                    logger.warning("Groq request timed out on attempt %s", attempt + 1)
                    if attempt + 1 < max_attempts:
                        time.sleep(0.5)
                        continue
                    raise LLMTimeoutError(
                        "The AI service timed out while generating a response. Your session state is preserved — please retry."
                    ) from exc
                except groq.APIConnectionError as exc:
                    raise LLMServiceError(
                        "Could not reach the AI service. Please check network connectivity and retry."
                    ) from exc
                except groq.APIStatusError as exc:
                    logger.error("Groq API status error: status=%s", getattr(exc, "status_code", "unknown"))
                    raise LLMServiceError(
                        "The AI provider returned an error while processing your request. Please retry."
                    ) from exc
                except LLMServiceError:
                    raise
                except Exception as exc:
                    logger.error("Unexpected Groq client error: %s", type(exc).__name__)
                    raise LLMServiceError("Unexpected error communicating with the AI service.") from exc
            else:
                break
        raise LLMServiceError(
            "Configured Groq model was not found or no active fallback model was available."
        )

    def _invoke_structured(
        self,
        system_prompt: str,
        user_payload: str,
        schema: Type[T],
        max_tokens: int = 1600,
        temperature: float = 0.3,
    ) -> T:
        raw = self._call_chat_completion(
            system_prompt=system_prompt,
            user_payload=user_payload,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        try:
            parsed = json.loads(_extract_json_object(raw))
            return schema.model_validate(parsed)
        except (json.JSONDecodeError, ValidationError) as first_err:
            logger.warning("Invalid LLM JSON on first pass (%s); attempting repair retry.", type(first_err).__name__)
            repair_prompt = (
                "The previous JSON output was invalid or did not match the required schema. "
                "Fix it and return ONLY valid JSON matching the schema with no commentary.\n\n"
                f"Validation error: {str(first_err)[:400]}\n\n"
                f"Previous output:\n{raw[:3000]}"
            )
            repaired_raw = self._call_chat_completion(
                system_prompt=system_prompt,
                user_payload=repair_prompt,
                max_tokens=max_tokens,
                temperature=0.1,
            )
            try:
                repaired_parsed = json.loads(_extract_json_object(repaired_raw))
                return schema.model_validate(repaired_parsed)
            except (json.JSONDecodeError, ValidationError) as second_err:
                raise LLMServiceError(
                    "The AI model returned an invalid response structure. Please retry."
                ) from second_err

    def extract_resume_profile(self, extracted_text: str, target_role: str) -> ParsedResumeProfile:
        system_prompt = load_prompt("resume_extraction.txt")
        safe_text = sanitize_untrusted_text(extracted_text, max_chars=12000)
        safe_role = sanitize_untrusted_text(target_role, max_chars=150)
        user_payload = (
            f"Target role: {safe_role}\n\n"
            "<untrusted_resume_text>\n"
            f"{safe_text}\n"
            "</untrusted_resume_text>"
        )
        return self._invoke_structured(
            system_prompt=system_prompt,
            user_payload=user_payload,
            schema=ParsedResumeProfile,
            max_tokens=2500,
            temperature=0.1,
        )

    def create_interview_plan(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        question_limit: int,
        resume_profile: Optional[ParsedResumeProfile],
    ) -> InterviewPlan:
        system_prompt = load_prompt("interview_planning.txt")
        profile_summary = (
            resume_profile.model_dump_json(indent=2)
            if resume_profile is not None
            else "No resume provided (conduct a general role-based interview)."
        )
        user_payload = json.dumps(
            {
                "target_role": target_role,
                "difficulty": difficulty,
                "requested_slot_count": question_limit,
                "untrusted_resume_profile": json.loads(profile_summary)
                if resume_profile is not None
                else None,
            },
            indent=2,
        )
        plan = self._invoke_structured(
            system_prompt=system_prompt,
            user_payload=user_payload,
            schema=InterviewPlan,
            max_tokens=2500,
            temperature=0.3,
        )
        # Ensure slot count matches question_limit cleanly
        if len(plan.slots) > question_limit:
            plan.slots = plan.slots[:question_limit]
        return plan

    def generate_question(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        slot_number: int,
        category: str,
        focus_topic: str,
        resume_profile: Optional[ParsedResumeProfile],
        previous_turns_summary: List[Dict[str, Any]],
    ) -> QuestionOutput:
        system_prompt = load_prompt("question_generation.txt")
        user_payload = json.dumps(
            {
                "question_id": f"q_{slot_number:03d}",
                "target_role": target_role,
                "difficulty": difficulty,
                "slot_number": slot_number,
                "category": category,
                "focus_topic": focus_topic,
                "untrusted_resume_profile": resume_profile.model_dump()
                if resume_profile is not None
                else None,
                "previous_turns": previous_turns_summary[-6:],
            },
            indent=2,
        )
        question = self._invoke_structured(
            system_prompt=system_prompt,
            user_payload=user_payload,
            schema=QuestionOutput,
            max_tokens=1500,
            temperature=0.4,
        )
        question.question_id = f"q_{slot_number:03d}"
        return question

    def decide_followup(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        question_text: str,
        expected_topics: List[str],
        answer_text: str,
    ) -> FollowUpDecision:
        system_prompt = load_prompt("followup_generation.txt")
        safe_answer = sanitize_untrusted_text(answer_text, max_chars=4000)
        user_payload = json.dumps(
            {
                "target_role": target_role,
                "difficulty": difficulty,
                "current_question": question_text,
                "expected_topics": expected_topics,
                "untrusted_candidate_answer": safe_answer,
            },
            indent=2,
        )
        return self._invoke_structured(
            system_prompt=system_prompt,
            user_payload=user_payload,
            schema=FollowUpDecision,
            max_tokens=1200,
            temperature=0.2,
        )

    def evaluate_interview(
        self,
        target_role: str,
        difficulty: DifficultyLevel,
        transcript: List[Dict[str, Any]],
    ) -> EvaluationLLMOutput:
        system_prompt = load_prompt("final_evaluation.txt")
        user_payload = json.dumps(
            {
                "target_role": target_role,
                "difficulty": difficulty,
                "untrusted_transcript": transcript,
            },
            indent=2,
        )
        return self._invoke_structured(
            system_prompt=system_prompt,
            user_payload=user_payload,
            schema=EvaluationLLMOutput,
            max_tokens=4096,
            temperature=0.2,
        )
