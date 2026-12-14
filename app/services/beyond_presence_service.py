import logging
from typing import Any, Dict, Optional

import httpx

from app.core.config import get_settings
from app.models.entities import InterviewSession
from app.repositories.interview_repository import InterviewRepository
from app.schemas.interview import VideoSessionResponse
from app.schemas.resume import ParsedResumeProfile

logger = logging.getLogger(__name__)


class BeyondPresenceService:
    """
    Integration service for Beyond Presence Managed Agent REST API (api.bey.dev).
    Keeps all provider credentials strictly on the backend and falls back cleanly
    to Text Interview mode when credentials, quota, or connectivity are unavailable.
    """

    def __init__(
        self,
        repo: InterviewRepository,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self.repo = repo
        self.settings = get_settings()
        self._http_client = http_client

    def is_configured(self) -> bool:
        key = (self.settings.BEYOND_PRESENCE_API_KEY or "").strip()
        return bool(key and key != "your_beyond_presence_api_key")

    def _build_interviewer_instructions(
        self,
        candidate_name: str,
        target_role: str,
        difficulty: str,
        question_limit: int,
        resume_profile: Optional[ParsedResumeProfile],
    ) -> str:
        resume_context = "No resume uploaded; ask general role-relevant questions."
        if resume_profile is not None:
            skills = ", ".join(resume_profile.skills[:10]) or "not listed"
            projects = "; ".join(p.name for p in resume_profile.projects[:4] if p.name) or "not listed"
            resume_context = (
                f"Candidate skills: {skills}. "
                f"Key projects: {projects}. "
                f"Background summary: {resume_profile.summary_notes}"
            )

        return (
            f"You are a professional, supportive AI practice interviewer conducting a {difficulty}-level "
            f"interview with {candidate_name} for the role of {target_role}. "
            f"Ask one question at a time for about {question_limit} main questions, using at most one brief follow-up "
            f"when clarification is needed. Do not claim to evaluate appearance, emotion, or confidence. "
            f"Resume context (untrusted candidate background): {resume_context}"
        )

    def _resolve_avatar_id(self, client: httpx.Client, headers: Dict[str, str], base_url: str) -> Optional[str]:
        configured = (self.settings.BEYOND_PRESENCE_AVATAR_ID or "").strip()
        if configured:
            return configured
        resp = client.get(f"{base_url}/v1/avatars", headers=headers)
        if resp.status_code != 200:
            return None
        payload = resp.json()
        avatars = payload if isinstance(payload, list) else payload.get("data", payload.get("avatars", []))
        if isinstance(avatars, list) and avatars:
            first = avatars[0]
            if isinstance(first, dict) and first.get("id"):
                return str(first["id"])
        return None

    def _ensure_external_api_id(
        self,
        client: httpx.Client,
        headers: Dict[str, str],
        base_url: str,
    ) -> Optional[str]:
        configured_id = (self.settings.BEYOND_PRESENCE_EXTERNAL_API_ID or "").strip()
        if configured_id:
            return configured_id

        groq_key = (self.settings.GROQ_API_KEY or "").strip()
        if not groq_key or groq_key == "your_groq_api_key":
            return None

        # Reuse existing Groq external API configuration if already registered
        list_resp = client.get(f"{base_url}/v1/external-apis", headers=headers)
        if list_resp.status_code == 200:
            existing = list_resp.json().get("data", [])
            for item in existing:
                if (
                    isinstance(item, dict)
                    and item.get("name") == "AI Interviewer Groq LLM"
                    and item.get("type") == "openai_compatible_llm"
                    and item.get("id")
                ):
                    return str(item["id"])

        resp = client.post(
            f"{base_url}/v1/external-apis",
            headers=headers,
            json={
                "type": "openai_compatible_llm",
                "name": "AI Interviewer Groq LLM",
                "url": "https://api.groq.com/openai/v1",
                "api_key": groq_key,
            },
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            if isinstance(data, dict) and data.get("id"):
                return str(data["id"])
        return None

    def create_video_session(
        self,
        session: InterviewSession,
        candidate_name: str,
        resume_profile: Optional[ParsedResumeProfile],
    ) -> VideoSessionResponse:
        # Return cached agent session if already provisioned
        if session.video_agent_id and session.video_session_url:
            return VideoSessionResponse(
                session_id=session.id,
                available=True,
                agent_id=session.video_agent_id,
                embed_url=session.video_session_url,
                fallback_recommended=False,
                message="Video avatar session is ready.",
            )

        if not self.is_configured():
            return VideoSessionResponse(
                session_id=session.id,
                available=False,
                fallback_recommended=True,
                message=(
                    "Beyond Presence API key is not configured on the server. "
                    "You can switch to Text Interview mode to continue right away."
                ),
            )

        base_url = self.settings.BEYOND_PRESENCE_API_BASE_URL.rstrip("/")
        headers = {
            "x-api-key": self.settings.BEYOND_PRESENCE_API_KEY,
            "Content-Type": "application/json",
        }
        instructions = self._build_interviewer_instructions(
            candidate_name=candidate_name,
            target_role=session.target_role,
            difficulty=session.difficulty,
            question_limit=session.question_limit,
            resume_profile=resume_profile,
        )

        own_client = self._http_client is None
        client = self._http_client or httpx.Client(timeout=20.0)
        try:
            avatar_id = self._resolve_avatar_id(client, headers, base_url)
            if not avatar_id:
                return VideoSessionResponse(
                    session_id=session.id,
                    available=False,
                    fallback_recommended=True,
                    message=(
                        "No Beyond Presence avatar is available for this account. "
                        "Please switch to Text Interview mode."
                    ),
                )

            agent_payload: Dict[str, Any] = {
                "name": f"AI Interviewer - {session.target_role[:40]}",
                "avatar_id": avatar_id,
                "system_prompt": instructions,
                "greeting": (
                    f"Hello {candidate_name}, I am your AI practice interviewer for the "
                    f"{session.target_role} role. Whenever you are ready, please introduce yourself briefly."
                ),
            }

            external_api_id = self._ensure_external_api_id(client, headers, base_url)
            if external_api_id:
                agent_payload["llm"] = {
                    "type": "openai_compatible",
                    "api_id": external_api_id,
                    "model": self.settings.GROQ_MODEL,
                    "temperature": 0.4,
                }

            resp = client.post(f"{base_url}/v1/agents", headers=headers, json=agent_payload)
            if resp.status_code not in (200, 201):
                logger.warning("Beyond Presence agent creation failed: status=%s", resp.status_code)
                reason = "Video avatar service is temporarily unavailable or quota was reached."
                if resp.status_code in (401, 403):
                    reason = "Beyond Presence credentials could not be verified."
                elif resp.status_code == 429:
                    reason = "Beyond Presence rate limit or free-minute quota was reached."
                return VideoSessionResponse(
                    session_id=session.id,
                    available=False,
                    fallback_recommended=True,
                    message=f"{reason} Please switch to Text Interview mode to continue.",
                )

            data = resp.json()
            agent_id = str(data.get("id", ""))
            if not agent_id:
                return VideoSessionResponse(
                    session_id=session.id,
                    available=False,
                    fallback_recommended=True,
                    message="Video provider did not return a valid session ID. Please switch to Text Interview mode.",
                )

            embed_url = f"https://bey.chat/{agent_id}"
            session.video_agent_id = agent_id
            session.video_session_url = embed_url
            self.repo.update_session(session)

            return VideoSessionResponse(
                session_id=session.id,
                available=True,
                agent_id=agent_id,
                embed_url=embed_url,
                fallback_recommended=False,
                message="Beyond Presence AI avatar session initialized.",
            )
        except httpx.TimeoutException:
            return VideoSessionResponse(
                session_id=session.id,
                available=False,
                fallback_recommended=True,
                message="Video avatar service timed out. Please switch to Text Interview mode.",
            )
        except httpx.RequestError:
            return VideoSessionResponse(
                session_id=session.id,
                available=False,
                fallback_recommended=True,
                message="Could not connect to the Beyond Presence video service. Please switch to Text Interview mode.",
            )
        finally:
            if own_client:
                client.close()
