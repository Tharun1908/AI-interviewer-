# AI Interviewer — Resume-Aware Text & Video Interview Platform

A Python + FastAPI web application that helps students and job seekers practise role-specific interviews using an AI interviewer powered by **Groq** (LLM inference) and **Beyond Presence** (optional real-time visual avatar).

> **Important Scope Boundary:** This is an interview-practice and learning tool. Its scores estimate performance in a practice session against a transparent rubric and are not hiring decisions or predictions of job success.

## Architecture Overview

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Pydantic, SQLite (local MVP; PostgreSQL-ready via `DATABASE_URL`)
- **Frontend:** Server-rendered Jinja2 templates + vanilla JavaScript calling `/api/v1/*`
- **LLM Provider:** Groq API (`openai/gpt-oss-120b` default, configurable via `GROQ_MODEL`)
- **PDF Parsing:** `pypdf` (with file signature, size, encrypted/corrupted, and scanned-PDF checks; temporary uploads deleted immediately after extraction)
- **Video Avatar:** Beyond Presence Managed Agent REST API (`api.bey.dev/v1/agents` + `bey.chat` embed) with graceful fallback to Text Mode
- **Security:** HMAC-signed HTTP-only session cookies for session ownership checks, private upload storage outside `/static`, prompt-injection delimiters for untrusted resume text, and in-memory rate limiting

## Project Structure

```text
ai-interviewer/
├── app/
│   ├── main.py
│   ├── core/               # config, database, security
│   ├── routers/            # API v1 + Jinja2 page routes
│   ├── services/           # resume, llm, interview, evaluation, beyond_presence
│   ├── models/             # SQLAlchemy models
│   ├── schemas/            # Pydantic validation schemas
│   ├── repositories/       # database access layer
│   ├── prompts/            # versioned prompt templates
│   └── templates/          # Jinja2 HTML views
├── static/                 # CSS & JS assets
├── uploads/                # private temporary upload folder (not served publicly)
├── tests/                  # unit, integration, and E2E tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Setup & Local Development

1. **Activate virtual environment & install dependencies**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. **Configure environment variables**

Copy `.env.example` to `.env` and set your keys:

```env
APP_ENV=development
SECRET_KEY=replace_with_a_random_secret
DATABASE_URL=sqlite:///./ai_interviewer.db

GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
GROQ_TIMEOUT_SECONDS=45

BEYOND_PRESENCE_API_KEY=your_beyond_presence_api_key
BEYOND_PRESENCE_MODE=managed_agent
BEYOND_PRESENCE_API_BASE_URL=https://api.bey.dev
BEYOND_PRESENCE_AVATAR_ID=
BEYOND_PRESENCE_EXTERNAL_API_ID=

MAX_UPLOAD_MB=5
```

3. **Run the application**

```powershell
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser. Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

## Running Tests

```powershell
pytest -v
```

## Scoring Rubric

Category scores (0–10 each) are evaluated from the session transcript and combined deterministically on the backend:

`Overall Score = (Relevance × 0.25 + Knowledge × 0.25 + Clarity × 0.20 + Evidence × 0.20 + Completeness × 0.10) × 10`

## Known MVP Limitations

- Text-based PDFs only; scanned/image-only PDFs require OCR (not included in MVP).
- Video avatar mode depends on Beyond Presence API credentials, account avatar availability, and free-tier minute limits; Text Mode always works independently.
- Video/audio recordings are not stored by default.
