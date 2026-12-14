import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.routers.deps import get_beyond_presence_service, get_repository
from app.services.beyond_presence_service import BeyondPresenceService
from app.services.evaluation_service import calculate_weighted_score
from app.schemas.result import CategoryScores
from tests.conftest import build_sample_pdf_bytes


def test_e2e_text_interview_with_valid_resume_and_cleanup(client: TestClient):
    # 1. Screen 1 Dashboard & Brand Logo render
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "Interview Practice Dashboard" in home_resp.text
    assert 'href="/"' in home_resp.text
    assert client.get("/static/images/logo.svg").status_code == 200

    # 2. Create candidate (sets signed session cookie)
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Priya Sharma", "target_role": "Python Developer", "privacy_consent": True},
    )
    assert cand_resp.status_code == 201
    candidate_id = cand_resp.json()["id"]

    # 3. Upload valid PDF resume & ensure temporary file in uploads/ is cleaned up
    pdf_bytes = build_sample_pdf_bytes(
        "Priya Sharma B.Tech Computer Science Skills Python FastAPI SQLite Project Smart Task API"
    )
    upload_dir = get_settings().upload_path
    before_files = set(p.name for p in upload_dir.iterdir())

    res_resp = client.post(
        "/api/v1/resumes/upload",
        data={"candidate_id": candidate_id},
        files={"file": ("priya_resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_resp.status_code == 201
    resume_data = res_resp.json()
    assert resume_data["parse_status"] == "parsed"
    assert "Python" in resume_data["profile"]["skills"]

    after_files = set(p.name for p in upload_dir.iterdir())
    assert after_files == before_files  # Temp PDF removed after parsing

    # 4. Start interview session
    start_resp = client.post(
        "/api/v1/interviews",
        json={
            "candidate_id": candidate_id,
            "resume_id": resume_data["id"],
            "interview_mode": "text",
            "difficulty": "intermediate",
            "question_limit": 6,
        },
    )
    assert start_resp.status_code == 201
    session = start_resp.json()
    session_id = session["id"]
    assert session["current_turn"] is not None
    assert session["current_main_index"] == 1

    # Verify interview HTML page renders & state restores on refresh
    assert client.get(f"/interview/{session_id}").status_code == 200

    # 5. Walk through all questions (including 1 follow-up triggered by fake LLM)
    current_turn = session["current_turn"]
    turns_answered = 0
    while current_turn is not None:
        ans_resp = client.post(
            f"/api/v1/interviews/{session_id}/answer",
            json={
                "turn_id": current_turn["id"],
                "answer_text": "I built a FastAPI backend using SQLAlchemy and tested all endpoints with pytest.",
                "skip": False,
            },
        )
        assert ans_resp.status_code == 200
        ans_data = ans_resp.json()
        turns_answered += 1

        # Duplicate submission of same turn_id must not create duplicate turns
        dup_resp = client.post(
            f"/api/v1/interviews/{session_id}/answer",
            json={
                "turn_id": current_turn["id"],
                "answer_text": "Duplicate submit attempt",
                "skip": False,
            },
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["message"] == "Answer was already recorded."

        if ans_data["is_finished"]:
            current_turn = None
        else:
            current_turn = ans_data["next_turn"]

    assert turns_answered == 7  # 6 main questions + 1 follow-up

    # 6. Finish and evaluate
    finish_resp = client.post(f"/api/v1/interviews/{session_id}/finish")
    assert finish_resp.status_code == 200
    report = finish_resp.json()

    expected_score = calculate_weighted_score(CategoryScores(**report["category_scores"]))
    assert report["overall_score"] == expected_score
    assert report["overall_score"] == 77.5
    assert len(report["strengths"]) >= 1
    assert len(report["question_feedback"]) == 7

    # 7. Results page renders & Dashboard shows completed session score
    assert client.get(f"/results/{session_id}").status_code == 200
    dash_after = client.get("/")
    assert dash_after.status_code == 200
    assert "77.5/100" in dash_after.text

    # 8. Delete session data
    del_resp = client.delete(f"/api/v1/interviews/{session_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/interviews/{session_id}").status_code == 404


def test_e2e_text_interview_without_resume_fallback(client: TestClient):
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Arun Kumar", "target_role": "Data Analyst", "privacy_consent": True},
    )
    assert cand_resp.status_code == 201
    candidate_id = cand_resp.json()["id"]

    start_resp = client.post(
        "/api/v1/interviews",
        json={
            "candidate_id": candidate_id,
            "resume_id": None,
            "interview_mode": "text",
            "difficulty": "beginner",
            "question_limit": 6,
        },
    )
    assert start_resp.status_code == 201
    session = start_resp.json()
    assert session["resume_id"] is None

    # Answer first question, skip second, then finish early
    t1 = session["current_turn"]
    r1 = client.post(
        f"/api/v1/interviews/{session['id']}/answer",
        json={"turn_id": t1["id"], "answer_text": "I enjoy analyzing datasets with SQL and Python."},
    )
    assert r1.status_code == 200

    finish_resp = client.post(f"/api/v1/interviews/{session['id']}/finish")
    assert finish_resp.status_code == 200
    assert finish_resp.json()["overall_score"] == 77.5


def test_invalid_resume_upload_error_handling(client: TestClient):
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Test User", "target_role": "Backend Engineer", "privacy_consent": True},
    )
    candidate_id = cand_resp.json()["id"]

    bad_ext = client.post(
        "/api/v1/resumes/upload",
        data={"candidate_id": candidate_id},
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert "PDF" in bad_ext.json()["detail"]

    fake_pdf = client.post(
        "/api/v1/resumes/upload",
        data={"candidate_id": candidate_id},
        files={"file": ("fake.pdf", b"not really a pdf", "application/pdf")},
    )
    assert fake_pdf.status_code == 400


def test_groq_timeout_preserves_session_and_allows_retry(client: TestClient, fake_llm):
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Meera Nair", "target_role": "QA Engineer", "privacy_consent": True},
    )
    candidate_id = cand_resp.json()["id"]

    start_resp = client.post(
        "/api/v1/interviews",
        json={"candidate_id": candidate_id, "interview_mode": "text", "question_limit": 6},
    )
    session = start_resp.json()
    first_turn = session["current_turn"]

    # Disable follow-up so answer tries to generate question 2, then simulate timeout
    fake_llm.trigger_followup_once = False
    fake_llm.fail_on_next_question = True

    timeout_resp = client.post(
        f"/api/v1/interviews/{session['id']}/answer",
        json={"turn_id": first_turn["id"], "answer_text": "I write automated regression suites."},
    )
    assert timeout_resp.status_code == 504
    assert "timeout" in timeout_resp.json()["detail"].lower()

    # Session state and answered first turn are preserved
    state_resp = client.get(f"/api/v1/interviews/{session['id']}")
    assert state_resp.status_code == 200
    assert state_resp.json()["turns"][0]["answer_text"] == "I write automated regression suites."

    # Retry next question succeeds seamlessly without losing progress
    retry_resp = client.post(f"/api/v1/interviews/{session['id']}/next")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["current_main_index"] == 2
    assert retry_resp.json()["current_turn"] is not None


def test_beyond_presence_stub_and_failure_fallback_to_text(client: TestClient):
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Vikram S", "target_role": "Full Stack Developer", "privacy_consent": True},
    )
    candidate_id = cand_resp.json()["id"]

    start_resp = client.post(
        "/api/v1/interviews",
        json={"candidate_id": candidate_id, "interview_mode": "video", "question_limit": 6},
    )
    session_id = start_resp.json()["id"]

    # 1. Unconfigured key -> graceful fallback_recommended=True
    settings = get_settings()
    orig_key = settings.BEYOND_PRESENCE_API_KEY
    settings.BEYOND_PRESENCE_API_KEY = ""
    try:
        video_resp = client.post(
            "/api/v1/video/sessions",
            json={"session_id": session_id, "consent_acknowledged": True},
        )
        assert video_resp.status_code == 200
        assert video_resp.json()["available"] is False
        assert video_resp.json()["fallback_recommended"] is True
    finally:
        settings.BEYOND_PRESENCE_API_KEY = orig_key

    # 2. Switch to text mode cleanly preserves session
    switch_resp = client.post(
        f"/api/v1/interviews/{session_id}/switch-mode",
        json={"target_mode": "text"},
    )
    assert switch_resp.status_code == 200
    assert switch_resp.json()["interview_mode"] == "text"

    # 3. Mocked Beyond Presence API success using httpx.MockTransport
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/avatars":
            return httpx.Response(200, json={"data": [{"id": "av_test_123"}]})
        if request.url.path == "/v1/external-apis" and request.method == "GET":
            return httpx.Response(200, json={"data": []})
        if request.url.path == "/v1/external-apis" and request.method == "POST":
            return httpx.Response(201, json={"id": "ext_test_456"})
        if request.url.path == "/v1/agents":
            return httpx.Response(201, json={"id": "ag_test_789"})
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(mock_handler))
    settings.BEYOND_PRESENCE_API_KEY = "sk-test-bp-key"

    try:
        from fastapi import Depends

        def override_bp(repo=Depends(get_repository)):
            return BeyondPresenceService(repo=repo, http_client=mock_http)

        app.dependency_overrides[get_beyond_presence_service] = override_bp
        ok_video = client.post(
            "/api/v1/video/sessions",
            json={"session_id": session_id, "consent_acknowledged": True},
        )
        assert ok_video.status_code == 200
        body = ok_video.json()
        assert body["available"] is True
        assert body["agent_id"] == "ag_test_789"
        assert body["embed_url"] == "https://bey.chat/ag_test_789"
    finally:
        settings.BEYOND_PRESENCE_API_KEY = orig_key
        app.dependency_overrides.pop(get_beyond_presence_service, None)
        mock_http.close()


def test_session_ownership_isolation(client: TestClient):
    cand_resp = client.post(
        "/api/v1/candidates",
        json={"name": "Owner User", "target_role": "Software Engineer", "privacy_consent": True},
    )
    candidate_id = cand_resp.json()["id"]
    start_resp = client.post(
        "/api/v1/interviews",
        json={"candidate_id": candidate_id, "interview_mode": "text", "question_limit": 6},
    )
    session_id = start_resp.json()["id"]

    # Another client without the signed cookie must be rejected with 403
    with TestClient(app) as other_client:
        forbidden_resp = other_client.get(f"/api/v1/interviews/{session_id}")
        assert forbidden_resp.status_code == 403


def test_login_page_and_quick_demo_flow(client: TestClient):
    # 1. Login page & PWA manifest render
    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert "Quick Demo" in login_page.text
    assert client.get("/static/manifest.json").status_code == 200

    # 2. Standard login sets user session cookie
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"name": "Riya Sharma", "email": "riya@example.com", "account_type": "candidate"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["authenticated"] is True
    assert client.get("/api/v1/auth/me").json()["name"] == "Riya Sharma"

    # 3. 1-click Demo seeds a completed report (85.0/100) and redirects cleanly
    demo_resp = client.post("/api/v1/auth/demo")
    assert demo_resp.status_code == 200
    demo_data = demo_resp.json()
    demo_session_id = demo_data["demo_session_id"]
    assert demo_session_id is not None

    # Idempotent second call reuses the same seeded demo session
    demo_resp_2 = client.post("/api/v1/auth/demo")
    assert demo_resp_2.json()["demo_session_id"] == demo_session_id

    # Demo report & Dashboard render cleanly
    report_page = client.get(f"/results/{demo_session_id}")
    assert report_page.status_code == 200
    assert "85.0" in report_page.text

    dash_page = client.get("/")
    assert dash_page.status_code == 200
    assert "85.0/100" in dash_page.text

    # 4. Logout clears identity cookie
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me").json()["authenticated"] is False
