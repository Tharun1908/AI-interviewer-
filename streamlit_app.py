import html
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import streamlit as st
import streamlit.components.v1 as components
from fastapi import HTTPException

st.set_page_config(
    page_title="AI Interviewer — Practice Studio",
    page_icon="🎙️",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _load_streamlit_secrets_into_env() -> None:
    """Copy Streamlit Cloud secrets into os.environ before loading app Settings."""
    secret_keys = [
        "APP_ENV",
        "SECRET_KEY",
        "DATABASE_URL",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "GROQ_TIMEOUT_SECONDS",
        "BEYOND_PRESENCE_API_KEY",
        "BEYOND_PRESENCE_MODE",
        "BEYOND_PRESENCE_API_BASE_URL",
        "BEYOND_PRESENCE_AVATAR_ID",
        "BEYOND_PRESENCE_EXTERNAL_API_ID",
        "MAX_UPLOAD_MB",
    ]
    try:
        available = st.secrets
        for key in secret_keys:
            if key in available and str(available[key]).strip():
                os.environ[key] = str(available[key])
    except Exception:
        # Local execution without .streamlit/secrets.toml falls back to .env cleanly.
        pass


_load_streamlit_secrets_into_env()

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal, init_db  # noqa: E402
from app.repositories.interview_repository import InterviewRepository  # noqa: E402
from app.schemas.candidate import CandidateCreate  # noqa: E402
from app.schemas.interview import AnswerSubmit, InterviewCreate  # noqa: E402
from app.schemas.resume import (  # noqa: E402
    EducationItem,
    ExperienceItem,
    ParsedResumeProfile,
    ProjectItem,
)
from app.schemas.result import CategoryScores, QuestionFeedbackItem  # noqa: E402
from app.services.beyond_presence_service import BeyondPresenceService  # noqa: E402
from app.services.evaluation_service import (  # noqa: E402
    EvaluationService,
    calculate_weighted_score,
)
from app.services.interview_service import InterviewService  # noqa: E402
from app.services.llm_service import GroqLLMService, LLMServiceError  # noqa: E402
from app.services.resume_service import ResumeService  # noqa: E402

get_settings.cache_clear()


@st.cache_resource
def _ensure_database_initialized() -> bool:
    init_db()
    return True


_ensure_database_initialized()

LOGO_PATH = Path(__file__).resolve().parent / "static" / "images" / "logo.svg"


def _inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: linear-gradient(180deg, #e8f0fe 0%, #f7faff 48%, #eef4ff 100%);
            color: #0b1f44;
        }
        .hero-box {
            background: linear-gradient(135deg, #0f2d6b 0%, #1d4ed8 65%, #2563eb 100%);
            color: #ffffff;
            padding: 1.4rem 1.6rem;
            border-radius: 14px;
            margin-bottom: 1.2rem;
            box-shadow: 0 10px 26px rgba(29, 78, 216, 0.22);
        }
        .hero-box h1, .hero-box h2 {
            color: #ffffff !important;
            margin: 0.25rem 0;
        }
        .hero-box p {
            color: #dbeafe;
            margin: 0;
        }
        .stat-pill {
            background: rgba(255, 255, 255, 0.16);
            border: 1px solid rgba(255, 255, 255, 0.28);
            border-radius: 10px;
            padding: 0.65rem 0.9rem;
            text-align: center;
        }
        .stat-pill .lbl { font-size: 0.78rem; color: #dbeafe; display: block; }
        .stat-pill .val { font-size: 1.35rem; font-weight: 800; color: #ffffff; }
        .white-card {
            background: #ffffff;
            border: 1px solid #d0e0fa;
            border-radius: 14px;
            padding: 1.2rem 1.35rem;
            margin-bottom: 1rem;
            box-shadow: 0 6px 20px rgba(15, 45, 107, 0.06);
        }
        .wa-banner {
            background: linear-gradient(135deg, #0f2d6b 0%, #1d4ed8 100%);
            color: #ffffff;
            padding: 0.9rem 1.2rem;
            border-radius: 12px;
            margin-bottom: 0.9rem;
        }
        .wa-banner h3 { color: #ffffff !important; margin: 0; font-size: 1.1rem; }
        .wa-banner p { color: #dbeafe; margin: 0.2rem 0 0; font-size: 0.86rem; }
        .wa-bubble-ai {
            background: #ffffff;
            border: 1px solid #dbeafe;
            border-radius: 14px 14px 14px 4px;
            padding: 0.85rem 1rem;
            margin: 0.4rem 0;
            max-width: 85%;
            box-shadow: 0 2px 8px rgba(15, 45, 107, 0.07);
        }
        .wa-bubble-user {
            background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 100%);
            color: #ffffff;
            border-radius: 14px 14px 4px 14px;
            padding: 0.85rem 1rem;
            margin: 0.4rem 0 0.4rem auto;
            max-width: 85%;
            box-shadow: 0 2px 8px rgba(29, 78, 216, 0.2);
        }
        .wa-meta { font-size: 0.74rem; opacity: 0.8; margin-top: 0.3rem; display: block; }
        .score-hero {
            background: linear-gradient(165deg, #0f2d6b 0%, #1d4ed8 100%);
            color: #ffffff;
            border-radius: 14px;
            padding: 1.5rem;
            text-align: center;
        }
        .score-hero .big-num { font-size: 2.8rem; font-weight: 800; line-height: 1.1; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_session_state() -> None:
    defaults: Dict[str, Any] = {
        "owner_token": secrets.token_urlsafe(24),
        "page": "dashboard",
        "current_user": None,
        "candidate_id": None,
        "resume_id": None,
        "resume_profile": None,
        "session_id": None,
        "interviewer_name": "Rihana",
        "confirm_finish": False,
        "confirm_delete": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _seed_demo_report(repo: InterviewRepository) -> str:
    owner_token = st.session_state.owner_token
    settings = get_settings()
    existing = repo.get_sessions_by_owner(owner_token, limit=10)
    demo_session = next(
        (
            s
            for s in existing
            if s.status == "completed" and s.candidate and s.candidate.name == "Priya Sharma (Demo)"
        ),
        None,
    )
    if demo_session is not None:
        return demo_session.id

    candidate = repo.create_candidate(
        owner_token=owner_token,
        name="Priya Sharma (Demo)",
        target_role="Python Backend Developer",
        privacy_consent=True,
    )
    demo_profile = ParsedResumeProfile(
        detected_name="Priya Sharma",
        education=[EducationItem(degree="B.Tech Computer Science", institution="State Engineering College", year="2026")],
        skills=["Python", "FastAPI", "SQLAlchemy", "PostgreSQL", "Docker", "Pytest"],
        experience=[
            ExperienceItem(
                title="Backend Engineering Intern",
                organization="CloudScale Labs",
                duration="4 months",
                highlights=["Built REST APIs with FastAPI and automated pytest suites"],
            )
        ],
        projects=[
            ProjectItem(
                name="TaskFlow API",
                description="Multi-user task orchestration service using FastAPI, SQLite, and JWT auth",
                technologies=["Python", "FastAPI", "SQLite"],
            )
        ],
        certifications=["AWS Cloud Practitioner"],
        technologies=["Python", "FastAPI", "SQLAlchemy"],
        role_relevant_topics=["REST API Design", "Database Modeling", "Testing"],
        summary_notes="Final-year CS student with Python FastAPI internship and database project experience.",
    )
    resume = repo.create_resume(
        candidate_id=candidate.id,
        original_filename="priya_sharma_demo_resume.pdf",
        storage_key="demo_seed_not_stored.pdf",
        extracted_text="Demo resume profile.",
        parsed_profile_json=demo_profile.model_dump_json(),
        parse_status="parsed",
    )
    plan_json = json.dumps(
        {
            "target_role": "Python Backend Developer",
            "difficulty": "intermediate",
            "slots": [
                {"slot_number": 1, "category": "introduction", "focus_topic": "Background", "rationale": "Warm-up"},
                {"slot_number": 2, "category": "resume_project", "focus_topic": "TaskFlow API", "rationale": "Project"},
                {"slot_number": 3, "category": "role_knowledge", "focus_topic": "FastAPI & SQLAlchemy", "rationale": "Core"},
                {"slot_number": 4, "category": "problem_solving", "focus_topic": "Timeouts & Reliability", "rationale": "Design"},
            ],
        }
    )
    demo_session = repo.create_session(
        candidate_id=candidate.id,
        resume_id=resume.id,
        target_role="Python Backend Developer",
        interview_mode="text",
        difficulty="intermediate",
        question_limit=6,
        plan_json=plan_json,
        model_id=settings.GROQ_MODEL,
        prompt_version=settings.PROMPT_VERSION,
    )
    demo_turns = [
        (
            1,
            False,
            "introduction",
            "Tell me briefly about your Python backend experience and why you are interested in this role.",
            "I am a final-year CS student who interned at CloudScale Labs building FastAPI microservices and automated pytest suites.",
        ),
        (
            2,
            False,
            "resume_project",
            "Walk me through the architecture of your TaskFlow API project and why you chose SQLite and SQLAlchemy.",
            "TaskFlow API uses FastAPI routers, a service layer, and SQLAlchemy ORM models. SQLite kept local setup zero-config while staying PostgreSQL-ready.",
        ),
        (
            3,
            False,
            "role_knowledge",
            "How do you validate incoming API payloads and prevent SQL injection or XSS in Python web apps?",
            "I validate all request payloads with Pydantic schemas, use parameterized SQLAlchemy ORM queries, and escape untrusted text before rendering.",
        ),
        (
            4,
            False,
            "problem_solving",
            "If an external LLM API times out mid-interview, how should the backend keep the user session safe?",
            "Persist each answered turn before calling the next LLM step, return a safe error without stack traces, and allow retrying the next step.",
        ),
    ]
    for q_num, is_fu, cat, q_txt, a_txt in demo_turns:
        turn = repo.create_turn(
            session_id=demo_session.id,
            question_number=q_num,
            is_followup=is_fu,
            question_category=cat,
            question_text=q_txt,
            expected_topics_json=json.dumps(["clarity", "architecture", "reliability"]),
            reason="Demo showcase turn",
        )
        repo.save_turn_answer(turn=turn, answer_text=a_txt, skipped=False)

    scores = CategoryScores(relevance=9.0, knowledge=9.0, clarity=8.0, evidence=8.0, completeness=8.0)
    overall = calculate_weighted_score(scores)  # 85.0
    feedback_items = [
        QuestionFeedbackItem(
            question_id=f"q_{q_num}",
            question_number=q_num,
            question_text=q_txt,
            answer_excerpt=a_txt[:120],
            score=8.5,
            feedback="Clear, structured response referencing concrete tools and engineering rationale.",
            suggested_improvement="Mention measurable latency or throughput targets where applicable.",
            evidence_note="Referenced CloudScale Labs internship and TaskFlow API architecture.",
        )
        for q_num, _, _, q_txt, a_txt in demo_turns
    ]
    repo.create_result(
        session_id=demo_session.id,
        overall_score=overall,
        category_scores_json=scores.model_dump_json(),
        strengths_json=json.dumps(
            [
                "Clearly explained layered FastAPI architecture and database trade-offs.",
                "Demonstrated strong awareness of input validation, persistence, and API timeout recovery.",
            ]
        ),
        improvements_json=json.dumps(
            ["Include concrete performance metrics (e.g., p95 latency or test coverage %) in project stories."]
        ),
        feedback_json=json.dumps([item.model_dump() for item in feedback_items]),
        recommended_topics_json=json.dumps(["PostgreSQL Indexing", "Async Concurrency", "Structured Logging"]),
        model_id=settings.GROQ_MODEL,
        prompt_version=settings.PROMPT_VERSION,
    )
    demo_session.status = "completed"
    demo_session.current_main_index = 4
    demo_session.completed_at = datetime.now(timezone.utc)
    repo.update_session(demo_session)
    return demo_session.id


def _render_header() -> None:
    cols = st.columns([0.8, 3.2, 1.1, 1.1, 1.3])
    with cols[0]:
        if LOGO_PATH.exists():
            st.image(str(LOGO_PATH), width=44)
    with cols[1]:
        st.markdown("**AI Interviewer**  \n<small style='color:#4b648a'>Resume-Aware Practice Studio · Android · Windows · Mac</small>", unsafe_allow_html=True)
    with cols[2]:
        if st.button("🏠 Home", use_container_width=True):
            st.session_state.page = "dashboard"
            st.rerun()
    with cols[3]:
        if st.session_state.current_user:
            if st.button("Log Out", use_container_width=True):
                st.session_state.current_user = None
                st.session_state.page = "login"
                st.rerun()
        else:
            if st.button("Login", use_container_width=True):
                st.session_state.page = "login"
                st.rerun()
    with cols[4]:
        if not st.session_state.current_user:
            if st.button("✨ Demo", type="primary", use_container_width=True):
                with SessionLocal() as db:
                    repo = InterviewRepository(db)
                    demo_id = _seed_demo_report(repo)
                st.session_state.current_user = {"name": "Demo User", "role": "demo"}
                st.session_state.session_id = demo_id
                st.session_state.page = "dashboard"
                st.rerun()
        else:
            st.caption(f"Signed in: **{st.session_state.current_user['name']}**")
    st.divider()


def _render_login_page(repo: InterviewRepository) -> None:
    st.markdown(
        """
        <div class="hero-box">
            <h1>Welcome to AI Interviewer</h1>
            <p>Sign in with your details or launch the 1-Click Demo to explore a live scored report and dashboard immediately.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    left, right = st.columns([1.2, 1])
    with left:
        st.subheader("Account Sign In")
        with st.form("st_login_form"):
            name = st.text_input("Your Name *", placeholder="e.g., Priya Sharma")
            email = st.text_input("Email Address (optional)", placeholder="priya@example.com")
            role = st.selectbox("Account Role", ["Candidate / Student", "Reviewer / Recruiter"])
            submitted = st.form_submit_button("Sign In & Open Dashboard →", type="primary", use_container_width=True)
            if submitted:
                clean_name = " ".join(name.strip().split())
                if len(clean_name) < 2 or len(clean_name) > 80:
                    st.error("Please enter a name between 2 and 80 characters.")
                else:
                    st.session_state.current_user = {
                        "name": clean_name,
                        "email": email.strip(),
                        "role": "candidate" if role.startswith("Candidate") else "hr",
                    }
                    st.session_state.page = "dashboard"
                    st.rerun()

    with right:
        st.subheader("Quick Demo")
        st.info("Launch an instant demo profile with a pre-scored **Python Backend Developer** report (**85.0 / 100**) plus full dashboard access.")
        if st.button("Open Demo Report →", type="primary", use_container_width=True):
            demo_id = _seed_demo_report(repo)
            st.session_state.current_user = {"name": "Demo User", "role": "demo"}
            st.session_state.session_id = demo_id
            st.session_state.page = "results"
            st.rerun()
        if st.button("Open Demo Dashboard", use_container_width=True):
            demo_id = _seed_demo_report(repo)
            st.session_state.current_user = {"name": "Demo User", "role": "demo"}
            st.session_state.session_id = demo_id
            st.session_state.page = "dashboard"
            st.rerun()


def _render_dashboard_page(repo: InterviewRepository) -> None:
    sessions = repo.get_sessions_by_owner(st.session_state.owner_token, limit=8)
    completed_scores = []
    session_rows = []
    for s in sessions:
        res = repo.get_result_by_session(s.id)
        sc = round(res.overall_score, 1) if res else None
        if sc is not None:
            completed_scores.append(sc)
        session_rows.append((s, sc))

    avg_txt = f"{round(sum(completed_scores) / len(completed_scores), 1)}%" if completed_scores else "—"
    best_txt = f"{max(completed_scores)}%" if completed_scores else "—"

    st.markdown(
        f"""
        <div class="hero-box">
            <h2>Prepare smarter with resume-aware AI interviews</h2>
            <p>Start a text or video avatar practice session, track your recent scores, and get transparent rubric feedback.</p>
            <br/>
            <div style="display:grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.7rem;">
                <div class="stat-pill"><span class="lbl">Sessions</span><span class="val">{len(session_rows)}</span></div>
                <div class="stat-pill"><span class="lbl">Completed</span><span class="val">{len(completed_scores)}</span></div>
                <div class="stat-pill"><span class="lbl">Avg Score</span><span class="val">{avg_txt}</span></div>
                <div class="stat-pill"><span class="lbl">Best Score</span><span class="val">{best_txt}</span></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns([1.3, 1])
    with left:
        st.subheader("Step 1 · Start a Practice Interview")
        preset_roles = ["Python Developer", "Full Stack Engineer", "Data Analyst", "Machine Learning Engineer", "Software Engineer Intern"]
        quick_role = st.radio("Quick Role Fill (optional)", ["Custom"] + preset_roles, horizontal=True)
        default_role = "" if quick_role == "Custom" else quick_role
        default_name = (
            st.session_state.current_user["name"]
            if st.session_state.current_user and st.session_state.current_user.get("role") != "demo"
            else ""
        )

        with st.form("st_candidate_form"):
            name_val = st.text_input("Full Name * (2–80 chars)", value=default_name, placeholder="e.g., Priya Sharma")
            role_val = st.text_input("Target Job Role * (2–120 chars)", value=default_role, placeholder="e.g., Python Backend Developer")
            consent = st.checkbox(
                "Privacy & AI Processing Consent: I understand my extracted resume text and practice answers are sent to Groq (and Beyond Presence in Video Mode) solely for practice feedback."
            )
            submit = st.form_submit_button("Continue to Resume Upload →", type="primary", use_container_width=True)
            if submit:
                if not consent:
                    st.error("Please confirm the privacy & AI processing consent checkbox before continuing.")
                else:
                    try:
                        validated = CandidateCreate(name=name_val, target_role=role_val, privacy_consent=consent)
                        candidate = repo.create_candidate(
                            owner_token=st.session_state.owner_token,
                            name=validated.name,
                            target_role=validated.target_role,
                            privacy_consent=True,
                        )
                        st.session_state.candidate_id = candidate.id
                        st.session_state.resume_id = None
                        st.session_state.resume_profile = None
                        st.session_state.page = "resume"
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Validation error: {exc}")

    with right:
        st.subheader("Recent Practice Sessions")
        if not session_rows:
            st.info("No practice interviews recorded in this session yet. Start one on the left or click ✨ Demo above.")
        else:
            for s, sc in session_rows:
                with st.container(border=True):
                    c1, c2 = st.columns([2, 1])
                    c1.markdown(f"**{s.target_role}**  \n<small>{s.candidate.name if s.candidate else 'Candidate'} · {s.interview_mode.capitalize()} · {s.difficulty.capitalize()}</small>", unsafe_allow_html=True)
                    if s.status == "completed" and sc is not None:
                        c2.markdown(f"**{sc}/100**")
                        if c2.button("View Report", key=f"rep_{s.id}", use_container_width=True):
                            st.session_state.session_id = s.id
                            st.session_state.page = "results"
                            st.rerun()
                    else:
                        if c2.button("Resume", key=f"res_{s.id}", type="primary", use_container_width=True):
                            st.session_state.session_id = s.id
                            st.session_state.page = "interview"
                            st.rerun()

        st.subheader("Evaluation Rubric (100 Points)")
        st.markdown(
            "- **Relevance:** 25%\n"
            "- **Technical / Role Knowledge:** 25%\n"
            "- **Clarity & Structure:** 20%\n"
            "- **Examples & Evidence:** 20%\n"
            "- **Completeness:** 10%"
        )


def _render_resume_page(repo: InterviewRepository, llm: GroqLLMService) -> None:
    candidate = repo.get_candidate(st.session_state.candidate_id) if st.session_state.candidate_id else None
    if not candidate:
        st.session_state.page = "dashboard"
        st.rerun()
        return

    st.subheader("Step 2 of 5 · Upload PDF Resume")
    st.caption(f"Candidate: **{candidate.name}** · Target Role: **{candidate.target_role}**")

    uploaded = st.file_uploader(
        "Select a text-based PDF resume (max 5 MB). Temporary files are deleted immediately after parsing.",
        type=["pdf"],
    )

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Upload & Extract Summary", type="primary", use_container_width=True, disabled=(uploaded is None)):
            if uploaded is not None:
                resume_svc = ResumeService(repo=repo, llm_service=llm)
                try:
                    with st.spinner("Extracting PDF text and structuring resume profile..."):
                        res = resume_svc.process_upload(
                            candidate_id=candidate.id,
                            filename=uploaded.name,
                            content_type=uploaded.type or "application/pdf",
                            content=uploaded.getvalue(),
                        )
                    st.session_state.resume_id = res.id
                    st.session_state.resume_profile = res.profile.model_dump() if res.profile else None
                    st.success("Resume parsed successfully!")
                except HTTPException as exc:
                    st.error(exc.detail)
                except LLMServiceError as exc:
                    st.error(str(exc))
    with c2:
        if st.button("Continue Without Resume (General Interview)", use_container_width=True):
            st.session_state.resume_id = None
            st.session_state.resume_profile = None
            st.session_state.page = "mode"
            st.rerun()

    if st.session_state.resume_profile:
        p = st.session_state.resume_profile
        seen = set()
        merged_skills = []
        for item in [*(p.get("skills") or []), *(p.get("technologies") or [])]:
            key = str(item).strip().lower()
            if key and key not in seen:
                seen.add(key)
                merged_skills.append(item)

        with st.container(border=True):
            st.markdown("### Extracted Resume Summary")
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("**Skills & Technologies**")
                st.write(", ".join(merged_skills[:12]) or "Not listed")
                st.markdown("**Education**")
                for ed in p.get("education") or []:
                    st.write(f"- {ed.get('degree', '')} — {ed.get('institution', '')} ({ed.get('year', '')})")
            with col_b:
                st.markdown("**Projects**")
                for proj in p.get("projects") or []:
                    st.write(f"- **{proj.get('name', '')}**: {proj.get('description', '')}")
                st.markdown("**Experience / Internships**")
                for exp in p.get("experience") or []:
                    st.write(f"- {exp.get('title', '')} · {exp.get('organization', '')} ({exp.get('duration', '')})")
            if p.get("summary_notes"):
                st.info(p["summary_notes"])

        if st.button("Confirm & Choose Interview Mode →", type="primary", use_container_width=True):
            st.session_state.page = "mode"
            st.rerun()


def _render_mode_page(repo: InterviewRepository, llm: GroqLLMService) -> None:
    candidate = repo.get_candidate(st.session_state.candidate_id) if st.session_state.candidate_id else None
    if not candidate:
        st.session_state.page = "dashboard"
        st.rerun()
        return

    st.subheader("Step 3 of 5 · Configure & Choose Interview Mode")
    resume_status = "Loaded" if st.session_state.resume_id else "General role-based mode (no resume)"
    st.caption(f"**{candidate.name}** · Role: **{candidate.target_role}** · Resume Context: **{resume_status}**")

    c1, c2, c3 = st.columns(3)
    with c1:
        difficulty = st.selectbox("Difficulty Level", ["beginner", "intermediate", "advanced"], index=1)
    with c2:
        question_limit = st.selectbox("Main Question Count", [6, 7, 8], index=0)
    with c3:
        persona = st.selectbox("AI Interviewer", ["Rihana (Female)", "Tharun (Male)"], index=0)
        ai_name = "Tharun" if persona.startswith("Tharun") else "Rihana"

    mode_choice = st.radio(
        "Select Interview Mode",
        ["Text Interview (WhatsApp-Style Chat)", "Video Avatar Interview (Beyond Presence)"],
        index=0,
    )
    interview_mode = "video" if mode_choice.startswith("Video") else "text"

    b1, b2 = st.columns(2)
    with b1:
        if st.button("← Back to Resume", use_container_width=True):
            st.session_state.page = "resume"
            st.rerun()
    with b2:
        if st.button("Start Interview →", type="primary", use_container_width=True):
            interview_svc = InterviewService(repo=repo, llm_service=llm)
            try:
                with st.spinner("Creating your personalized interview plan and first question..."):
                    session_resp = interview_svc.start_interview(
                        InterviewCreate(
                            candidate_id=candidate.id,
                            resume_id=st.session_state.resume_id,
                            interview_mode=interview_mode,
                            difficulty=difficulty,  # type: ignore[arg-type]
                            question_limit=question_limit,
                        )
                    )
                st.session_state.interviewer_name = ai_name
                st.session_state.session_id = session_resp.id
                st.session_state.confirm_finish = False
                st.session_state.page = "interview"
                st.rerun()
            except HTTPException as exc:
                st.error(exc.detail)
            except LLMServiceError as exc:
                st.error(str(exc))


def _render_interview_page(repo: InterviewRepository, llm: GroqLLMService) -> None:
    session_obj = repo.get_session(st.session_state.session_id) if st.session_state.session_id else None
    if not session_obj:
        st.session_state.page = "dashboard"
        st.rerun()
        return
    if session_obj.status == "completed":
        st.session_state.page = "results"
        st.rerun()
        return

    interview_svc = InterviewService(repo=repo, llm_service=llm)
    eval_svc = EvaluationService(repo=repo, llm_service=llm)
    bp_svc = BeyondPresenceService(repo=repo)
    session_data = interview_svc.build_session_response(session_obj)

    ai_name = st.session_state.get("interviewer_name", "Rihana")

    # Top WhatsApp-style Header Banner + Persona Switcher + Finish Action
    top_l, top_m, top_r = st.columns([2.5, 1, 1])
    with top_l:
        mode_lbl = "Video Avatar Mode" if session_data.interview_mode == "video" else "Text Mode"
        st.markdown(
            f"""
            <div class="wa-banner">
                <h3>{html.escape(session_data.target_role)} Interview · {mode_lbl}</h3>
                <p>Question {session_data.current_main_index} of {session_data.question_limit} · {session_data.difficulty.capitalize()} · {html.escape(ai_name)} (Online)</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with top_m:
        chosen_p = st.selectbox(
            "Interviewer",
            ["Rihana (Female)", "Tharun (Male)"],
            index=1 if ai_name == "Tharun" else 0,
            label_visibility="collapsed",
        )
        new_name = "Tharun" if chosen_p.startswith("Tharun") else "Rihana"
        if new_name != ai_name:
            st.session_state.interviewer_name = new_name
            st.rerun()
        if session_data.interview_mode == "video":
            if st.button("Switch to Text Mode", use_container_width=True):
                interview_svc.switch_mode(session_obj, "text")
                st.rerun()
    with top_r:
        if st.button("Finish Interview", use_container_width=True):
            st.session_state.confirm_finish = True

    st.progress(min(1.0, session_data.current_main_index / max(1, session_data.question_limit)))

    if st.session_state.confirm_finish:
        with st.container(border=True):
            st.warning("Finish interview now and submit your completed answers for rubric evaluation?")
            fc1, fc2 = st.columns(2)
            with fc1:
                if st.button("Continue Interview", use_container_width=True):
                    st.session_state.confirm_finish = False
                    st.rerun()
            with fc2:
                if st.button("Finish & Evaluate →", type="primary", use_container_width=True):
                    try:
                        with st.spinner(f"{ai_name} is Typing..."):
                            eval_svc.finish_and_evaluate(session_obj)
                        st.session_state.confirm_finish = False
                        st.session_state.page = "results"
                        st.rerun()
                    except (HTTPException, LLMServiceError) as exc:
                        st.error(getattr(exc, "detail", str(exc)))

    # Video Mode Panel
    if session_data.interview_mode == "video":
        with st.container(border=True):
            st.info(
                "**Beyond Presence AI Avatar Disclosure:** You will speak with an AI-generated visual avatar. "
                "Video and audio are not recorded or stored by this application by default."
            )
            if session_data.video_session_url:
                components.iframe(session_data.video_session_url, height=420)
            else:
                vc1, vc2 = st.columns(2)
                with vc1:
                    if st.button("Connect Beyond Presence Avatar", type="primary", use_container_width=True):
                        resp = bp_svc.create_video_session(
                            session=session_obj,
                            candidate_name=session_data.candidate_name,
                            resume_profile=interview_svc._load_resume_profile(session_obj.resume_id),
                        )
                        if resp.available and resp.embed_url:
                            st.rerun()
                        else:
                            st.warning(resp.message)
                with vc2:
                    if st.button("Use Text Mode Instead", use_container_width=True):
                        interview_svc.switch_mode(session_obj, "text")
                        st.rerun()

    # WhatsApp-Style Chat Thread
    for t in session_data.turns:
        if t.answered_at is None:
            continue
        q_label = f"Q{t.question_number} Follow-up" if t.is_followup else f"Q{t.question_number}"
        st.markdown(
            f"""
            <div class="wa-bubble-ai">
                <small style="color:#1d4ed8; font-weight:700;">{q_label} · {html.escape(t.question_category.replace('_', ' '))}</small><br/>
                {html.escape(t.question_text)}
                <span class="wa-meta">{html.escape(ai_name)}</span>
            </div>
            <div class="wa-bubble-user">
                {html.escape(t.answer_text or '')}
                <span class="wa-meta">You ✓✓</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if session_data.current_turn:
        ct = session_data.current_turn
        fu_tag = " · Follow-up" if ct.is_followup else ""
        st.markdown(
            f"""
            <div class="wa-bubble-ai">
                <small style="color:#1d4ed8; font-weight:700;">Q{ct.question_number}{fu_tag} · {html.escape(ct.question_category.replace('_', ' '))}</small><br/>
                <strong>{html.escape(ct.question_text)}</strong>
                <span class="wa-meta">{html.escape(ai_name)} · Now</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        ans_text = st.chat_input(f"Type your answer to {ai_name}...")
        if ans_text is not None:
            if not ans_text.strip():
                st.warning("Please enter an answer or click Skip Question below.")
            else:
                try:
                    with st.spinner(f"{ai_name} is Typing..."):
                        interview_svc.submit_answer(
                            session_obj,
                            AnswerSubmit(turn_id=ct.id, answer_text=ans_text.strip(), skip=False),
                        )
                    st.rerun()
                except (HTTPException, LLMServiceError) as exc:
                    st.error(getattr(exc, "detail", str(exc)))

        if st.button("Skip Question"):
            try:
                with st.spinner(f"{ai_name} is Typing..."):
                    interview_svc.submit_answer(
                        session_obj,
                        AnswerSubmit(turn_id=ct.id, answer_text="", skip=True),
                    )
                st.rerun()
            except (HTTPException, LLMServiceError) as exc:
                st.error(getattr(exc, "detail", str(exc)))

    elif session_data.current_main_index < session_data.question_limit:
        st.warning("Your previous answer was saved, but the next question failed to load.")
        if st.button("Retry Next Question", type="primary"):
            try:
                with st.spinner(f"{ai_name} is Typing..."):
                    interview_svc.recover_next_question(session_obj)
                st.rerun()
            except (HTTPException, LLMServiceError) as exc:
                st.error(getattr(exc, "detail", str(exc)))
    else:
        st.success("All planned questions have been completed!")
        if st.button("Generate Evaluation Report →", type="primary", use_container_width=True):
            try:
                with st.spinner(f"{ai_name} is Typing..."):
                    eval_svc.finish_and_evaluate(session_obj)
                st.session_state.page = "results"
                st.rerun()
            except (HTTPException, LLMServiceError) as exc:
                st.error(getattr(exc, "detail", str(exc)))


def _render_results_page(repo: InterviewRepository, llm: GroqLLMService) -> None:
    session_obj = repo.get_session(st.session_state.session_id) if st.session_state.session_id else None
    if not session_obj:
        st.session_state.page = "dashboard"
        st.rerun()
        return

    eval_svc = EvaluationService(repo=repo, llm_service=llm)
    try:
        result = eval_svc.get_result(session_obj)
    except HTTPException:
        st.session_state.page = "interview"
        st.rerun()
        return

    st.subheader("Step 5 of 5 · Practice Interview Report")
    st.caption(
        f"**{result.candidate_name}** · Role: **{result.target_role}** · "
        f"Mode: **{result.interview_mode.capitalize()}** · Difficulty: **{result.difficulty.capitalize()}**"
    )
    st.info(f"**Important Scope Notice:** {result.practice_disclaimer}")

    c_score, c_bars = st.columns([1, 2])
    with c_score:
        st.markdown(
            f"""
            <div class="score-hero">
                <span>Overall Weighted Score</span>
                <div class="big-num">{result.overall_score:.1f}<span style="font-size:1.1rem; color:#bfdbfe">/100</span></div>
                <p style="color:#dbeafe; font-size:0.84rem; margin-top:0.5rem;">Calculated deterministically from the 5 rubric categories.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_bars:
        categories = [
            ("Relevance (25%)", result.category_scores.relevance),
            ("Technical / Role Knowledge (25%)", result.category_scores.knowledge),
            ("Clarity & Structure (20%)", result.category_scores.clarity),
            ("Examples & Evidence (20%)", result.category_scores.evidence),
            ("Completeness (10%)", result.category_scores.completeness),
        ]
        for lbl, val in categories:
            st.markdown(f"**{lbl}** — `{val:.1f} / 10`")
            st.progress(min(1.0, val / 10.0))
        st.caption("Formula: `(Relevance×0.25 + Knowledge×0.25 + Clarity×0.20 + Evidence×0.20 + Completeness×0.10) × 10`")

    col1, col2 = st.columns(2)
    with col1:
        with st.container(border=True):
            st.markdown("### Strengths")
            for item in result.strengths:
                st.write(f"- {item}")
    with col2:
        with st.container(border=True):
            st.markdown("### Areas to Improve")
            for item in result.improvements:
                st.write(f"- {item}")

    st.markdown("### Recommended Practice Topics")
    st.write(" · ".join(f"`{t}`" for t in result.recommended_topics))

    st.markdown("### Question-by-Question Feedback")
    for item in result.question_feedback:
        with st.container(border=True):
            st.markdown(f"**Question {item.question_number}** — Score: **{item.score:.1f} / 10**")
            if item.question_text:
                st.write(item.question_text)
            if item.answer_excerpt:
                st.caption(f"Your Answer: {item.answer_excerpt}")
            st.write(f"**Evaluation:** {item.feedback}")
            if item.evidence_note:
                st.caption(f"Evidence Observed: {item.evidence_note}")
            if item.suggested_improvement:
                st.write(f"**Suggested Improvement:** {item.suggested_improvement}")

    report_md = (
        f"# AI Interviewer Report\n\n"
        f"- Candidate: {result.candidate_name}\n"
        f"- Role: {result.target_role}\n"
        f"- Overall Score: {result.overall_score:.1f}/100\n\n"
        f"## Strengths\n" + "\n".join(f"- {x}" for x in result.strengths) + "\n\n"
        f"## Improvements\n" + "\n".join(f"- {x}" for x in result.improvements)
    )

    a1, a2, a3 = st.columns(3)
    with a1:
        st.download_button(
            "Download Report (.md)",
            data=report_md,
            file_name=f"interview_report_{session_obj.id[:8]}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with a2:
        if st.button("Start New Interview", type="primary", use_container_width=True):
            st.session_state.page = "dashboard"
            st.rerun()
    with a3:
        if st.button("Delete Session Data", use_container_width=True):
            repo.delete_session(session_obj)
            st.session_state.session_id = None
            st.session_state.page = "dashboard"
            st.rerun()


def main() -> None:
    _inject_custom_css()
    _init_session_state()
    _render_header()

    llm = GroqLLMService()
    with SessionLocal() as db:
        repo = InterviewRepository(db)
        page = st.session_state.page
        if page == "login":
            _render_login_page(repo)
        elif page == "resume":
            _render_resume_page(repo, llm)
        elif page == "mode":
            _render_mode_page(repo, llm)
        elif page == "interview":
            _render_interview_page(repo, llm)
        elif page == "results":
            _render_results_page(repo, llm)
        else:
            _render_dashboard_page(repo)


if __name__ == "__main__":
    main()
