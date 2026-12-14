import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional
from uuid import uuid4

from fastapi import HTTPException, Request, Response, status

from app.core.config import get_settings

SESSION_COOKIE_NAME = "ai_interviewer_session"
USER_COOKIE_NAME = "ai_interviewer_user"
ALLOWED_PDF_MIME_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
}


def _sign_value(value: str, secret_key: str) -> str:
    mac = hmac.new(
        secret_key.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{value}.{mac}"


def _verify_signed_value(signed: str, secret_key: str) -> Optional[str]:
    if not signed or "." not in signed:
        return None
    value, provided_mac = signed.rsplit(".", 1)
    expected_mac = hmac.new(
        secret_key.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if hmac.compare_digest(provided_mac, expected_mac):
        return value
    return None


def get_owner_token(request: Request) -> Optional[str]:
    """Read and verify the signed owner token from the HTTP-only cookie."""
    settings = get_settings()
    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_cookie:
        return None
    return _verify_signed_value(raw_cookie, settings.SECRET_KEY)


def get_or_create_owner_token(request: Request, response: Response) -> str:
    """Return existing verified owner token or issue a new signed HTTP-only cookie."""
    existing = get_owner_token(request)
    if existing:
        return existing

    settings = get_settings()
    token = secrets.token_urlsafe(24)
    signed = _sign_value(token, settings.SECRET_KEY)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=signed,
        httponly=True,
        samesite="lax",
        secure=(settings.APP_ENV == "production"),
        max_age=settings.RETENTION_HOURS * 3600,
    )
    return token


def require_owner_token(request: Request) -> str:
    """Require a valid signed session cookie for protected session lookups."""
    token = get_owner_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid session context. Please start a new session.",
        )
    return token


def verify_ownership(expected_owner_token: str, request: Request) -> None:
    """Verify the current browser session owns the requested resource."""
    token = require_owner_token(request)
    if not hmac.compare_digest(token, expected_owner_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this interview session.",
        )


def set_user_session_cookie(response: Response, user_data: Dict[str, Any]) -> None:
    """Store signed lightweight login/demo identity in an HTTP-only cookie."""
    settings = get_settings()
    encoded = base64.urlsafe_b64encode(json.dumps(user_data).encode("utf-8")).decode("ascii")
    signed = _sign_value(encoded, settings.SECRET_KEY)
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=signed,
        httponly=True,
        samesite="lax",
        secure=(settings.APP_ENV == "production"),
        max_age=settings.RETENTION_HOURS * 3600,
    )


def get_user_session_cookie(request: Request) -> Optional[Dict[str, Any]]:
    """Read and verify the signed login/demo user identity cookie."""
    settings = get_settings()
    raw = request.cookies.get(USER_COOKIE_NAME)
    if not raw:
        return None
    verified = _verify_signed_value(raw, settings.SECRET_KEY)
    if not verified:
        return None
    try:
        decoded = base64.urlsafe_b64decode(verified.encode("ascii")).decode("utf-8")
        data = json.loads(decoded)
        if isinstance(data, dict) and data.get("name"):
            return data
    except Exception:
        return None
    return None


def clear_user_session_cookie(response: Response) -> None:
    response.delete_cookie(key=USER_COOKIE_NAME, samesite="lax")


def validate_pdf_upload(
    filename: Optional[str],
    content_type: Optional[str],
    content: bytes,
    max_bytes: int,
) -> None:
    """Validate uploaded PDF extension, MIME type, size, and magic signature."""
    if not filename or not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Please upload a PDF (.pdf) file.",
        )

    if content_type and content_type.lower() not in ALLOWED_PDF_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file MIME type. Only PDF files are accepted.",
        )

    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded PDF file is empty.",
        )

    if len(content) > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {max_mb} MB.",
        )

    # Check %PDF- magic header within the first 1024 bytes (some PDFs have leading whitespace/BOM)
    header_slice = content[:1024]
    if b"%PDF-" not in header_slice:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF signature. The file does not appear to be a genuine PDF.",
        )


def generate_private_storage_key() -> str:
    """Generate a random server-side storage filename outside public static directories."""
    return f"{uuid4().hex}.pdf"


def safe_private_path(storage_key: str, upload_dir: Path) -> Path:
    """Resolve a storage key strictly inside the private upload directory."""
    resolved = (upload_dir / Path(storage_key).name).resolve()
    upload_root = upload_dir.resolve()
    if upload_root not in resolved.parents:
        raise ValueError("Invalid storage key path.")
    return resolved


def sanitize_untrusted_text(text: str, max_chars: int = 16000) -> str:
    """Normalize untrusted user/resume text before passing it in delimited LLM data blocks."""
    cleaned = "".join(
        ch for ch in text if ch == "\n" or ch == "\t" or (ord(ch) >= 32 and ord(ch) != 127)
    )
    cleaned = cleaned.replace("</untrusted_resume_text>", "[removed-tag]")
    cleaned = cleaned.replace("<untrusted_resume_text>", "[removed-tag]")
    return cleaned.strip()[:max_chars]


class InMemoryRateLimiter:
    """Simple sliding-window in-memory rate limiter for MVP endpoint protection."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait a moment before trying again.",
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)
