"""OpenBook multi-user learning workspace API."""

from __future__ import annotations

import hmac
import io
import ipaddress
import json
import mimetypes
import os
import socket
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated, Any, Iterator, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import HTTPRedirectHandler, Request as UrlRequest, build_opener
from xml.etree import ElementTree

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from context_model import ContextModelClient
from database import database_url, get_db, initialize_database
from learning_service import (
    OBJECTIVE_TYPES,
    generate_exam,
    generate_learning_map,
    generate_learning_plan,
    generate_learning_reflection,
    generate_remediation,
    grade_subjective,
    json_dumps,
    json_loads,
    score_objective,
)
from mineru_client import MinerUClient, markdown_quality_metrics
from models import (
    AuthSession,
    ChatMessage,
    Exam,
    ExamAnswer,
    KnowledgeBase,
    LearningMap,
    LearningReflection,
    LearningTopic,
    Mistake,
    Question,
    ReinforcementQuestion,
    Source,
    User,
    utcnow,
)
from security import (
    hash_password,
    needs_password_rehash,
    random_token,
    temporary_password,
    token_hash,
    verify_password,
)


ROOT = Path(__file__).resolve().parent
STATIC_ROOT = ROOT / "static"
UPLOAD_ROOT = Path(os.environ.get("OPENBOOK_UPLOAD_DIR", "").strip() or ROOT / "data" / "uploads")
MAX_SOURCE_BYTES = 5_000_000
MAX_MINERU_FILE_BYTES = 200_000_000
MAX_SOURCE_CHARS = 60_000
MAX_SOURCE_URLS = 5
MAX_MESSAGES = 100
SESSION_COOKIE = "openbook_session"
CSRF_COOKIE = "openbook_csrf"
SESSION_HOURS = max(1, int(os.environ.get("OPENBOOK_SESSION_HOURS", "12")))
COOKIE_SECURE = os.environ.get("OPENBOOK_COOKIE_SECURE", "false").lower() in {"1", "true", "yes", "on"}
LOGIN_FAILURES: dict[str, list[float]] = {}
LOGIN_FAILURE_LOCK = threading.Lock()


class VisibleTextParser(HTMLParser):
    """Extract readable text and a title from an HTML document."""

    hidden_tags = {"script", "style", "noscript", "svg", "template"}
    break_tags = {"p", "div", "section", "article", "main", "aside", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self.hidden_tags:
            self.hidden_depth += 1
        if tag == "title":
            self.in_title = True
        if tag in self.break_tags and not self.hidden_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        if tag in self.hidden_tags and self.hidden_depth:
            self.hidden_depth -= 1
        if tag in self.break_tags and not self.hidden_depth:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if self.in_title and text:
            self.title_parts.append(text)
        if not self.hidden_depth and not self.in_title and text:
            self.parts.append(text)

    def result(self) -> tuple[str, str]:
        lines = [" ".join(line.split()) for line in " ".join(self.parts).splitlines()]
        content = "\n".join(line for line in lines if line)
        return " ".join(self.title_parts).strip(), content[:MAX_SOURCE_CHARS]


def validate_public_url(value: str) -> str:
    """Validate an HTTP(S) URL and reject private or local destinations."""
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL must start with http:// or https://")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing credentials are not supported")
    if parsed.hostname.lower() == "localhost" or parsed.hostname.lower().endswith(".local"):
        raise ValueError("Local network URLs are not allowed")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ValueError(f"Could not resolve URL host: {error}") from error
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Private or reserved network URLs are not allowed")
    return parsed.geturl()


class SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url_source(value: str) -> dict[str, str]:
    """Fetch a public web page and return readable text."""
    url = validate_public_url(value)
    request = UrlRequest(url, headers={"User-Agent": "OpenBook/1.0", "Accept": "text/html,text/plain,application/json"})
    try:
        with build_opener(SafeRedirectHandler()).open(request, timeout=15) as response:
            final_url = validate_public_url(response.geturl())
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "text/plain", "application/json", "application/xhtml+xml"}:
                raise ValueError(f"Unsupported web content type: {content_type}")
            data = response.read(MAX_SOURCE_BYTES + 1)
            if len(data) > MAX_SOURCE_BYTES:
                raise ValueError("Web source is larger than 5 MB")
            charset = response.headers.get_content_charset() or "utf-8"
    except HTTPError as error:
        raise ValueError(f"Web source returned HTTP {error.code}") from error
    except URLError as error:
        raise ValueError(f"Could not fetch web source: {error.reason}") from error

    text = data.decode(charset, errors="replace")
    if content_type in {"text/html", "application/xhtml+xml"}:
        parser = VisibleTextParser()
        parser.feed(text)
        title, content = parser.result()
    else:
        title, content = "", text.strip()[:MAX_SOURCE_CHARS]
    if not content:
        raise ValueError("No readable text was found at this URL")
    return {"url": final_url, "title": title or urlparse(final_url).hostname or "Web source", "content": content}


def parse_source_file(name: str, data: bytes) -> str:
    """Extract text from the dependency-free file formats supported by the UI."""
    suffix = Path(name).suffix.lower()
    if suffix in {".txt", ".md"}:
        content = data.decode("utf-8-sig", errors="replace")
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                document_xml = archive.read("word/document.xml")
        except (zipfile.BadZipFile, KeyError) as error:
            raise ValueError("The DOCX file is invalid or damaged") from error
        root = ElementTree.fromstring(document_xml)
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = []
        for paragraph in root.iter(f"{namespace}p"):
            text = "".join(node.text or "" for node in paragraph.iter(f"{namespace}t")).strip()
            if text:
                paragraphs.append(text)
        content = "\n".join(paragraphs)
    else:
        raise ValueError("Supported file types are TXT, Markdown, and DOCX")
    content = content.strip()[:MAX_SOURCE_CHARS]
    if not content:
        raise ValueError("No readable text was found in this file")
    return content


def normalize_messages(value: object) -> list[dict]:
    """Validate browser messages and convert them to Gemini contents."""
    if not isinstance(value, list) or not value:
        raise ValueError("messages must be a non-empty list")
    if len(value) > MAX_MESSAGES:
        raise ValueError(f"messages cannot exceed {MAX_MESSAGES} items")
    contents: list[dict] = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("each message must be an object")
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant", "model"}:
            raise ValueError("message role must be user or assistant")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("message content must be non-empty text")
        contents.append({"role": "model" if role in {"assistant", "model"} else "user", "parts": [{"text": content.strip()}]})
    return contents


def resolve_static_path(url_path: str) -> Path | None:
    """Resolve a static URL while preventing traversal outside STATIC_ROOT."""
    relative = unquote(url_path.removeprefix("/static/")).lstrip("/")
    candidate = (STATIC_ROOT / relative).resolve()
    try:
        candidate.relative_to(STATIC_ROOT.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def iso(value: datetime | None) -> str | None:
    return f"{value.isoformat()}Z" if value else None


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "status": user.status,
        "must_change_password": user.must_change_password,
        "created_at": iso(user.created_at),
    }


def knowledge_base_payload(item: KnowledgeBase, source_count: int = 0, ready_count: int = 0) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "description": item.description,
        "active_step": item.active_step,
        "source_count": source_count,
        "ready_source_count": ready_count,
        "created_at": iso(item.created_at),
        "updated_at": iso(item.updated_at),
    }


def source_payload(item: Source) -> dict:
    return {
        "id": item.id,
        "knowledge_base_id": item.knowledge_base_id,
        "kind": item.kind,
        "title": item.title,
        "url": item.url,
        "status": item.status,
        "preview": (item.content or "")[:240],
        "original_name": item.original_name,
        "mime_type": item.mime_type,
        "error_message": item.error_message,
        "created_at": iso(item.created_at),
        "updated_at": iso(item.updated_at),
    }


def topic_payload(item: LearningTopic) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "summary": item.summary,
        "order_index": item.order_index,
        "status": item.status,
        "mastery_score": item.mastery_score,
        "source_titles": json_loads(item.source_titles_json, []),
        "updated_at": iso(item.updated_at),
    }


def learning_map_payload(item: LearningMap | None) -> dict | None:
    if not item:
        return None
    return {
        "id": item.id,
        "knowledge_base_id": item.knowledge_base_id,
        "summary": item.summary,
        "nodes": json_loads(item.nodes_json, []),
        "edges": json_loads(item.edges_json, []),
        "strategies": json_loads(item.strategies_json, []),
        "updated_at": iso(item.updated_at),
    }


def learning_reflection_payload(item: LearningReflection | None, exam_count: int, mistake_count: int) -> dict | None:
    if not item:
        return None
    return {
        "id": item.id,
        "knowledge_base_id": item.knowledge_base_id,
        "evidence": json_loads(item.evidence_json, []),
        "patterns": json_loads(item.patterns_json, []),
        "techniques": json_loads(item.techniques_json, []),
        "action_plan": json_loads(item.action_plan_json, []),
        "source_exam_count": item.source_exam_count,
        "source_mistake_count": item.source_mistake_count,
        "stale": item.source_exam_count != exam_count or item.source_mistake_count != mistake_count,
        "updated_at": iso(item.updated_at),
    }


def question_payload(item: Question, answer: ExamAnswer | None = None, reveal: bool = False) -> dict:
    payload = {
        "id": item.id,
        "order_index": item.order_index,
        "topic_id": item.topic_id,
        "topic_title": item.topic_title,
        "type": item.question_type,
        "difficulty": item.difficulty,
        "prompt": item.prompt,
        "options": json_loads(item.options_json, []),
        "points": item.points,
        "source_title": item.source_title,
        "response": json_loads(answer.response_json, None) if answer else None,
        "answered": answer is not None,
    }
    if reveal:
        payload.update({
            "answer": json_loads(item.answer_json, None),
            "rubric": json_loads(item.rubric_json, []),
            "explanation": item.explanation,
            "is_correct": answer.is_correct if answer else False,
            "score": answer.score if answer else 0,
            "feedback": answer.feedback if answer else "未作答",
        })
    return payload


def exam_payload(item: Exam, include_questions: bool = False) -> dict:
    payload = {
        "id": item.id,
        "knowledge_base_id": item.knowledge_base_id,
        "title": item.title,
        "status": item.status,
        "config": json_loads(item.config_json, {}),
        "total_points": item.total_points,
        "score": item.score,
        "duration_minutes": item.duration_minutes,
        "created_at": iso(item.created_at),
        "started_at": iso(item.started_at),
        "expires_at": iso(item.expires_at),
        "submitted_at": iso(item.submitted_at),
    }
    if include_questions:
        answers = {answer.question_id: answer for answer in item.answers}
        payload["questions"] = [question_payload(question, answers.get(question.id), item.status == "submitted") for question in item.questions]
        payload["answered_count"] = len(answers)
    return payload


def reinforcement_payload(item: ReinforcementQuestion, reveal: bool = False) -> dict:
    payload = {
        "id": item.id,
        "attempt_number": item.attempt_number,
        "type": item.question_type,
        "prompt": item.prompt,
        "options": json_loads(item.options_json, []),
        "difficulty": item.difficulty,
        "points": item.points,
        "status": item.status,
        "response": json_loads(item.user_answer_json, None),
        "score": item.score,
        "feedback": item.feedback,
    }
    if reveal:
        payload["answer"] = json_loads(item.answer_json, None)
        payload["rubric"] = json_loads(item.rubric_json, [])
    return payload


def mistake_payload(item: Mistake) -> dict:
    pending = next((value for value in reversed(item.reinforcements) if value.status == "pending"), None)
    return {
        "id": item.id,
        "knowledge_base_id": item.knowledge_base_id,
        "topic_title": item.topic_title,
        "prompt": item.prompt,
        "user_answer": json_loads(item.user_answer_json, None),
        "correct_answer": json_loads(item.correct_answer_json, None),
        "analysis": item.analysis,
        "solution_one": item.solution_one,
        "solution_two": item.solution_two,
        "status": item.status,
        "reinforcement_attempts": item.reinforcement_attempts,
        "reinforcement": reinforcement_payload(pending) if pending else None,
        "history": [reinforcement_payload(value, value.status != "pending") for value in item.reinforcements],
        "created_at": iso(item.created_at),
        "mastered_at": iso(item.mastered_at),
    }


@dataclass
class AuthContext:
    user: User
    auth_session: AuthSession
    db: Session


class LoginBody(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class PasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class UserCreateBody(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    role: Literal["admin", "learner"] = "learner"

    @field_validator("display_name")
    @classmethod
    def non_empty_display_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("display_name cannot be empty")
        return value


class UserStatusBody(BaseModel):
    status: Literal["active", "disabled"]


class KnowledgeBaseCreateBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)

    @field_validator("title")
    @classmethod
    def non_empty_create_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be empty")
        return value

    @field_validator("description")
    @classmethod
    def strip_create_description(cls, value: str) -> str:
        return value.strip()


class KnowledgeBaseUpdateBody(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    active_step: Literal["sources", "learn", "assess", "reinforce"] | None = None

    @field_validator("title")
    @classmethod
    def non_empty_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("title cannot be empty")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class TextSourceBody(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    content: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)

    @field_validator("title")
    @classmethod
    def normalize_optional_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("content")
    @classmethod
    def non_empty_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content cannot be empty")
        return value


class UrlSourcesBody(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=MAX_SOURCE_URLS)


class ChatBody(BaseModel):
    content: str = Field(min_length=1, max_length=24_000)

    @field_validator("content")
    @classmethod
    def non_empty_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content cannot be empty")
        return value


class TopicStatusBody(BaseModel):
    status: Literal["not_started", "learning"]


class ExamGenerateBody(BaseModel):
    mode: Literal["quick", "advanced"] = "quick"
    topic_ids: list[str] = Field(default_factory=list, max_length=20)
    question_types: list[Literal["single_choice", "multiple_choice", "true_false", "fill_blank", "short_answer", "essay"]] = Field(default_factory=list, max_length=6)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    count: int = Field(default=10, ge=1, le=30)
    duration_minutes: int = Field(default=20, ge=0, le=180)


class AnswerBody(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    response: Any


class ReinforcementAnswerBody(BaseModel):
    reinforcement_id: str = Field(min_length=1, max_length=36)
    response: Any


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.environ.get("OPENBOOK_AUTO_CREATE_DB", "true").lower() in {"1", "true", "yes", "on"}:
        initialize_database()
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="OpenBook", version="1.1.1", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce_login_limit(key: str) -> None:
    cutoff = time.monotonic() - 900
    with LOGIN_FAILURE_LOCK:
        recent = [attempt for attempt in LOGIN_FAILURES.get(key, []) if attempt >= cutoff]
        LOGIN_FAILURES[key] = recent
        if len(recent) >= 8:
            raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")


def record_login_failure(key: str) -> None:
    with LOGIN_FAILURE_LOCK:
        LOGIN_FAILURES.setdefault(key, []).append(time.monotonic())


def clear_login_failures(key: str) -> None:
    with LOGIN_FAILURE_LOCK:
        LOGIN_FAILURES.pop(key, None)


def set_auth_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    max_age = SESSION_HOURS * 3600
    response.set_cookie(SESSION_COOKIE, session_token, max_age=max_age, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, csrf_token, max_age=max_age, httponly=False, secure=COOKIE_SECURE, samesite="lax", path="/")


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def authenticated(request: Request, db: Annotated[Session, Depends(get_db)]) -> AuthContext:
    raw_token = request.cookies.get(SESSION_COOKIE, "")
    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required")
    auth_session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(raw_token)))
    if not auth_session or auth_session.revoked_at or auth_session.expires_at <= utcnow():
        raise HTTPException(status_code=401, detail="Session expired")
    user = db.get(User, auth_session.user_id)
    if not user or user.status != "active":
        raise HTTPException(status_code=403, detail="Account is disabled")
    if auth_session.last_seen_at < utcnow() - timedelta(minutes=5):
        auth_session.last_seen_at = utcnow()
        db.commit()
    return AuthContext(user=user, auth_session=auth_session, db=db)


def csrf_authenticated(
    request: Request,
    context: Annotated[AuthContext, Depends(authenticated)],
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> AuthContext:
    csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
    if not csrf_header or not csrf_cookie or not hmac.compare_digest(csrf_header, csrf_cookie):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
    if not hmac.compare_digest(token_hash(csrf_header), context.auth_session.csrf_token_hash):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
    return context


def ready_user(context: Annotated[AuthContext, Depends(authenticated)]) -> AuthContext:
    if context.user.must_change_password:
        raise HTTPException(status_code=403, detail="Password change required")
    return context


def ready_user_csrf(context: Annotated[AuthContext, Depends(csrf_authenticated)]) -> AuthContext:
    if context.user.must_change_password:
        raise HTTPException(status_code=403, detail="Password change required")
    return context


def admin_user(context: Annotated[AuthContext, Depends(ready_user)]) -> AuthContext:
    if context.user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return context


def admin_user_csrf(context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> AuthContext:
    if context.user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return context


def owned_knowledge_base(db: Session, user_id: str, knowledge_base_id: str) -> KnowledgeBase:
    item = db.scalar(select(KnowledgeBase).where(KnowledgeBase.id == knowledge_base_id, KnowledgeBase.user_id == user_id))
    if not item:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return item


def owned_source(db: Session, user_id: str, source_id: str) -> Source:
    item = db.scalar(
        select(Source).join(KnowledgeBase).where(Source.id == source_id, KnowledgeBase.user_id == user_id)
    )
    if not item:
        raise HTTPException(status_code=404, detail="Source not found")
    return item


def owned_exam(db: Session, user_id: str, exam_id: str) -> Exam:
    item = db.scalar(select(Exam).join(KnowledgeBase).where(Exam.id == exam_id, KnowledgeBase.user_id == user_id))
    if not item:
        raise HTTPException(status_code=404, detail="Exam not found")
    return item


def owned_mistake(db: Session, user_id: str, mistake_id: str) -> Mistake:
    item = db.scalar(select(Mistake).join(KnowledgeBase).where(Mistake.id == mistake_id, KnowledgeBase.user_id == user_id))
    if not item:
        raise HTTPException(status_code=404, detail="Mistake not found")
    return item


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/app", status_code=307)


@app.get("/chat", include_in_schema=False)
def old_chat() -> RedirectResponse:
    return RedirectResponse("/app", status_code=307)


@app.get("/login", include_in_schema=False)
def login_page() -> FileResponse:
    return FileResponse(STATIC_ROOT / "login.html")


@app.get("/app", include_in_schema=False)
def app_page() -> FileResponse:
    return FileResponse(STATIC_ROOT / "index.html")


@app.get("/admin", include_in_schema=False)
def admin_page(_context: Annotated[AuthContext, Depends(admin_user)]) -> FileResponse:
    return FileResponse(ROOT / "templates" / "admin.html")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "openbook", "version": "1.1.1"}


@app.post("/api/auth/login")
def login(body: LoginBody, request: Request, db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    key = client_key(request)
    enforce_login_limit(key)
    username = body.username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))
    if not user or user.status != "active" or not verify_password(user.password_hash, body.password):
        record_login_failure(key)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    clear_login_failures(key)
    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    session_token = random_token()
    csrf_token = random_token()
    auth_session = AuthSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=token_hash(session_token),
        csrf_token_hash=token_hash(csrf_token),
        expires_at=utcnow() + timedelta(hours=SESSION_HOURS),
    )
    db.add(auth_session)
    db.commit()
    response = JSONResponse({"user": user_payload(user), "csrf_token": csrf_token})
    set_auth_cookies(response, session_token, csrf_token)
    return response


@app.get("/api/me")
def me(context: Annotated[AuthContext, Depends(authenticated)]) -> dict:
    return {"user": user_payload(context.user)}


@app.post("/api/auth/logout")
def logout(context: Annotated[AuthContext, Depends(csrf_authenticated)]) -> JSONResponse:
    context.auth_session.revoked_at = utcnow()
    context.db.commit()
    response = JSONResponse({"ok": True})
    clear_auth_cookies(response)
    return response


@app.post("/api/auth/change-password")
def change_password(body: PasswordBody, context: Annotated[AuthContext, Depends(csrf_authenticated)]) -> dict:
    if not verify_password(context.user.password_hash, body.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if body.current_password == body.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")
    context.user.password_hash = hash_password(body.new_password)
    context.user.must_change_password = False
    context.user.updated_at = utcnow()
    context.db.execute(
        AuthSession.__table__.update()
        .where(AuthSession.user_id == context.user.id, AuthSession.id != context.auth_session.id)
        .values(revoked_at=utcnow())
    )
    context.db.commit()
    return {"user": user_payload(context.user)}


@app.get("/api/admin/users")
def list_users(context: Annotated[AuthContext, Depends(admin_user)]) -> dict:
    users = context.db.scalars(select(User).order_by(User.created_at.desc())).all()
    return {"users": [user_payload(user) for user in users]}


@app.get("/api/admin/system")
def admin_system(context: Annotated[AuthContext, Depends(admin_user)]) -> dict:
    """Return non-secret runtime configuration and admin dashboard metrics."""
    source_statuses = dict(
        context.db.execute(select(Source.status, func.count(Source.id)).group_by(Source.status)).all()
    )
    configured_database = database_url()
    database_engine = configured_database.split(":", 1)[0]
    return {
        "version": app.version,
        "metrics": {
            "users": context.db.scalar(select(func.count(User.id))) or 0,
            "active_users": context.db.scalar(select(func.count(User.id)).where(User.status == "active")) or 0,
            "knowledge_bases": context.db.scalar(select(func.count(KnowledgeBase.id))) or 0,
            "sources": context.db.scalar(select(func.count(Source.id))) or 0,
            "ready_sources": source_statuses.get("ready", 0),
            "processing_sources": source_statuses.get("processing", 0) + source_statuses.get("pending", 0),
            "failed_sources": source_statuses.get("failed", 0),
        },
        "model": {
            "provider": os.environ.get("CONTEXT_MODEL_PUBLISHER", "google"),
            "name": os.environ.get("CONTEXT_MODEL_NAME", "gemini-3.1-pro-preview"),
            "base_url": os.environ.get("CONTEXT_MODEL_BASE_URL", "https://external-api-platform.hkgai.net/v1"),
            "temperature": float(os.environ.get("CONTEXT_MODEL_TEMPERATURE", "0.7")),
            "top_p": float(os.environ.get("CONTEXT_MODEL_TOP_P", "1")),
            "configured": bool(os.environ.get("HKGAI_API_TOKEN", "").strip()),
        },
        "conversion": {
            "provider": "MinerU",
            "base_url": os.environ.get("MINERU_BASE_URL", "https://mineru.net/api/v4"),
            "model_version": os.environ.get("MINERU_MODEL_VERSION", "pipeline"),
            "force_ocr": os.environ.get("MINERU_FORCE_OCR", "true").lower() in {"1", "true", "yes", "on"},
            "configured": bool(os.environ.get("MINERU_API_TOKEN", "").strip()),
            "formula_recognition": True,
            "table_recognition": True,
        },
        "settings": {
            "session_hours": SESSION_HOURS,
            "secure_cookie": COOKIE_SECURE,
            "max_standard_file_mb": MAX_SOURCE_BYTES // 1_000_000,
            "max_pdf_file_mb": MAX_MINERU_FILE_BYTES // 1_000_000,
            "database_engine": database_engine,
            "storage": "自定义目录" if os.environ.get("OPENBOOK_UPLOAD_DIR", "").strip() else "本地 data/uploads",
        },
    }


@app.post("/api/admin/users", status_code=201)
def create_user(body: UserCreateBody, context: Annotated[AuthContext, Depends(admin_user_csrf)]) -> dict:
    username = body.username.strip().lower()
    if context.db.scalar(select(User).where(User.username == username)):
        raise HTTPException(status_code=409, detail="Username already exists")
    password = temporary_password()
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        display_name=body.display_name.strip(),
        password_hash=hash_password(password),
        role=body.role,
        status="active",
        must_change_password=True,
    )
    context.db.add(user)
    context.db.commit()
    return {"user": user_payload(user), "temporary_password": password}


@app.post("/api/admin/users/{user_id}/status")
def set_user_status(user_id: str, body: UserStatusBody, context: Annotated[AuthContext, Depends(admin_user_csrf)]) -> dict:
    user = context.db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == context.user.id and body.status == "disabled":
        raise HTTPException(status_code=400, detail="You cannot disable your own account")
    user.status = body.status
    user.updated_at = utcnow()
    if body.status == "disabled":
        context.db.execute(AuthSession.__table__.update().where(AuthSession.user_id == user.id).values(revoked_at=utcnow()))
    context.db.commit()
    return {"user": user_payload(user)}


@app.post("/api/admin/users/{user_id}/reset-password")
def reset_user_password(user_id: str, context: Annotated[AuthContext, Depends(admin_user_csrf)]) -> dict:
    user = context.db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == context.user.id:
        raise HTTPException(status_code=400, detail="Use the account password-change flow for your own account")
    password = temporary_password()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.updated_at = utcnow()
    context.db.execute(AuthSession.__table__.update().where(AuthSession.user_id == user.id).values(revoked_at=utcnow()))
    context.db.commit()
    return {"user": user_payload(user), "temporary_password": password}


@app.get("/api/knowledge-bases")
def list_knowledge_bases(context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    counts = (
        select(Source.knowledge_base_id, func.count(Source.id), func.sum(case((Source.status == "ready", 1), else_=0)))
        .group_by(Source.knowledge_base_id)
        .subquery()
    )
    rows = context.db.execute(
        select(KnowledgeBase, counts.c[1], counts.c[2])
        .outerjoin(counts, KnowledgeBase.id == counts.c.knowledge_base_id)
        .where(KnowledgeBase.user_id == context.user.id)
        .order_by(KnowledgeBase.updated_at.desc())
    ).all()
    return {
        "knowledge_bases": [
            knowledge_base_payload(item, int(total or 0), int(ready or 0)) for item, total, ready in rows
        ]
    }


@app.post("/api/knowledge-bases", status_code=201)
def create_knowledge_base(body: KnowledgeBaseCreateBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    item = KnowledgeBase(
        id=str(uuid.uuid4()),
        user_id=context.user.id,
        title=body.title,
        description=body.description,
        active_step="sources",
    )
    context.db.add(item)
    context.db.commit()
    return {"knowledge_base": knowledge_base_payload(item)}


@app.get("/api/knowledge-bases/{knowledge_base_id}")
def get_knowledge_base(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    item = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    sources = context.db.scalar(select(func.count(Source.id)).where(Source.knowledge_base_id == item.id)) or 0
    ready = context.db.scalar(select(func.count(Source.id)).where(Source.knowledge_base_id == item.id, Source.status == "ready")) or 0
    return {"knowledge_base": knowledge_base_payload(item, int(sources), int(ready))}


@app.patch("/api/knowledge-bases/{knowledge_base_id}")
def update_knowledge_base(knowledge_base_id: str, body: KnowledgeBaseUpdateBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    item = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    changes = body.model_dump(exclude_unset=True)
    if "title" in changes:
        item.title = changes["title"].strip()
    if "description" in changes:
        item.description = changes["description"].strip()
    if "active_step" in changes:
        item.active_step = changes["active_step"]
    item.updated_at = utcnow()
    context.db.commit()
    return {"knowledge_base": knowledge_base_payload(item)}


@app.get("/api/knowledge-bases/{knowledge_base_id}/sources")
def list_sources(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    items = context.db.scalars(select(Source).where(Source.knowledge_base_id == knowledge_base_id).order_by(Source.created_at.desc())).all()
    return {"sources": [source_payload(item) for item in items]}


@app.post("/api/knowledge-bases/{knowledge_base_id}/sources/text", status_code=201)
def add_text_source(knowledge_base_id: str, body: TextSourceBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    content = body.content.strip()
    title = (body.title or content.replace("\n", " ")[:40] or "文本来源").strip()
    item = Source(
        id=str(uuid.uuid4()), knowledge_base_id=knowledge_base.id, kind="text", title=title,
        status="ready", content=content,
    )
    context.db.add(item)
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    return {"source": source_payload(item)}


@app.post("/api/knowledge-bases/{knowledge_base_id}/sources/urls", status_code=201)
def add_url_sources(knowledge_base_id: str, body: UrlSourcesBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    created = []
    try:
        fetched = [fetch_url_source(value) for value in body.urls]
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    for source in fetched:
        item = Source(
            id=str(uuid.uuid4()), knowledge_base_id=knowledge_base.id, kind="url", title=source["title"],
            url=source["url"], status="ready", content=source["content"],
        )
        context.db.add(item)
        created.append(item)
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    return {"sources": [source_payload(item) for item in created]}


async def read_upload(upload: UploadFile, maximum: int) -> bytes:
    chunks = []
    size = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > maximum:
            raise HTTPException(status_code=413, detail="File is too large")
        chunks.append(chunk)
    if not chunks:
        raise HTTPException(status_code=400, detail="File is empty")
    return b"".join(chunks)


@app.post("/api/knowledge-bases/{knowledge_base_id}/sources/file", status_code=201)
async def add_file_source(
    knowledge_base_id: str,
    context: Annotated[AuthContext, Depends(ready_user_csrf)],
    upload: UploadFile = File(...),
) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    original_name = Path(upload.filename or "").name
    if not original_name or original_name != (upload.filename or ""):
        raise HTTPException(status_code=400, detail="File name is invalid")
    suffix = Path(original_name).suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt", ".md"}:
        raise HTTPException(status_code=400, detail="Supported file types are PDF, DOCX, TXT, and Markdown")
    maximum = MAX_MINERU_FILE_BYTES if suffix == ".pdf" else MAX_SOURCE_BYTES
    data = await read_upload(upload, maximum)
    source_id = str(uuid.uuid4())
    directory = UPLOAD_ROOT / context.user.id / knowledge_base.id
    directory.mkdir(parents=True, exist_ok=True)
    stored_path = directory / f"{source_id}{suffix}"
    stored_path.write_bytes(data)
    item = Source(
        id=source_id,
        knowledge_base_id=knowledge_base.id,
        kind="file",
        title=Path(original_name).stem[:160],
        status="processing" if suffix == ".pdf" else "ready",
        file_path=str(stored_path.relative_to(UPLOAD_ROOT)),
        original_name=original_name,
        mime_type=upload.content_type or mimetypes.guess_type(original_name)[0],
    )
    try:
        if suffix == ".pdf":
            client = MinerUClient()
            item.external_task_id = await run_in_threadpool(client.submit_file, original_name, data)
        else:
            item.content = await run_in_threadpool(parse_source_file, original_name, data)
    except (RuntimeError, ValueError, ElementTree.ParseError) as error:
        item.status = "failed"
        item.error_message = str(error)[:500]
    context.db.add(item)
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    return {"source": source_payload(item)}


@app.post("/api/sources/{source_id}/refresh")
def refresh_source(source_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    item = owned_source(context.db, context.user.id, source_id)
    if item.status != "processing" or not item.external_task_id:
        return {"source": source_payload(item)}
    try:
        client = MinerUClient()
        result = client.get_batch_result(item.external_task_id)
        state = result.get("state", "waiting-file")
        if state == "failed":
            item.status = "failed"
            item.error_message = str(result.get("err_msg") or "MinerU parsing failed")[:500]
        elif state == "done":
            result_url = result.get("full_zip_url")
            if not isinstance(result_url, str) or not result_url:
                raise RuntimeError("MinerU completed without a result archive")
            item.content = client.download_markdown(result_url)
            item.status = "ready"
            item.error_message = None
            metrics = markdown_quality_metrics(item.content)
            print(f"[openbook] event=mineru_result source_id={item.id} " + " ".join(f"{key}={value}" for key, value in metrics.items()))
        context.db.commit()
    except (RuntimeError, ValueError) as error:
        item.status = "failed"
        item.error_message = str(error)[:500]
        context.db.commit()
    return {"source": source_payload(item)}


@app.post("/api/sources/{source_id}/retry")
def retry_failed_source(source_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    item = owned_source(context.db, context.user.id, source_id)
    if item.status != "failed" or not item.file_path or not item.original_name:
        raise HTTPException(status_code=409, detail="Only failed uploaded files can be retried")
    if Path(item.original_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=409, detail="Only failed PDF parsing can be retried")
    path = (UPLOAD_ROOT / item.file_path).resolve()
    try:
        path.relative_to(UPLOAD_ROOT.resolve())
    except ValueError as error:
        raise HTTPException(status_code=404, detail="File not found") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        item.external_task_id = MinerUClient().submit_file(item.original_name, path.read_bytes())
        item.status = "processing"
        item.error_message = None
    except (RuntimeError, ValueError) as error:
        item.status = "failed"
        item.error_message = str(error)[:500]
    item.updated_at = utcnow()
    context.db.commit()
    return {"source": source_payload(item)}


@app.get("/api/sources/{source_id}/download")
def download_source(source_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> FileResponse:
    item = owned_source(context.db, context.user.id, source_id)
    if not item.file_path or not item.original_name:
        raise HTTPException(status_code=404, detail="Source has no original file")
    path = (UPLOAD_ROOT / item.file_path).resolve()
    try:
        path.relative_to(UPLOAD_ROOT.resolve())
    except ValueError as error:
        raise HTTPException(status_code=404, detail="File not found") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=item.original_name, media_type=item.mime_type)


@app.get("/api/sources/{source_id}/preview")
def preview_source(source_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> FileResponse:
    """Show the original PDF instead of visually reconstructing it from OCR Markdown."""
    item = owned_source(context.db, context.user.id, source_id)
    if not item.file_path or not item.original_name or Path(item.original_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=404, detail="Source has no previewable PDF")
    path = (UPLOAD_ROOT / item.file_path).resolve()
    try:
        path.relative_to(UPLOAD_ROOT.resolve())
    except ValueError as error:
        raise HTTPException(status_code=404, detail="File not found") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path,
        filename=item.original_name,
        media_type="application/pdf",
        content_disposition_type="inline",
    )


@app.delete("/api/sources/{source_id}", status_code=204)
def delete_source(source_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> Response:
    item = owned_source(context.db, context.user.id, source_id)
    file_path = item.file_path
    context.db.delete(item)
    context.db.commit()
    if file_path:
        path = (UPLOAD_ROOT / file_path).resolve()
        if path.is_file() and path.is_relative_to(UPLOAD_ROOT.resolve()):
            path.unlink(missing_ok=True)
    return Response(status_code=204)


def stored_question(item: Question) -> dict:
    return {
        "type": item.question_type,
        "topic": item.topic_title,
        "difficulty": item.difficulty,
        "prompt": item.prompt,
        "options": json_loads(item.options_json, []),
        "answer": json_loads(item.answer_json, None),
        "rubric": json_loads(item.rubric_json, []),
        "explanation": item.explanation,
        "source_title": item.source_title,
        "points": item.points,
    }


def ai_client_or_error() -> ContextModelClient:
    try:
        return ContextModelClient()
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/knowledge-bases/{knowledge_base_id}/topics")
def list_topics(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    topics = context.db.scalars(
        select(LearningTopic).where(LearningTopic.knowledge_base_id == knowledge_base_id).order_by(LearningTopic.order_index)
    ).all()
    return {"topics": [topic_payload(item) for item in topics]}


@app.post("/api/knowledge-bases/{knowledge_base_id}/topics/generate")
def create_learning_plan(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    existing = context.db.scalars(
        select(LearningTopic).where(LearningTopic.knowledge_base_id == knowledge_base_id).order_by(LearningTopic.order_index)
    ).all()
    if existing:
        return {"topics": [topic_payload(item) for item in existing], "generated": False}
    sources = context.db.scalars(
        select(Source).where(Source.knowledge_base_id == knowledge_base_id, Source.status == "ready").order_by(Source.created_at)
    ).all()
    if not sources:
        raise HTTPException(status_code=409, detail="Add at least one ready source before generating a learning plan")
    try:
        generated = generate_learning_plan(ai_client_or_error(), knowledge_base.title, sources)
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=f"Could not generate learning plan: {error}") from error
    topics = []
    for index, value in enumerate(generated, start=1):
        topic = LearningTopic(
            id=str(uuid.uuid4()), knowledge_base_id=knowledge_base.id, title=value["title"], summary=value["summary"],
            order_index=index, status="not_started", mastery_score=0,
            source_titles_json=json_dumps(value["source_titles"]),
        )
        context.db.add(topic)
        topics.append(topic)
    knowledge_base.active_step = "learn"
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    return {"topics": [topic_payload(item) for item in topics], "generated": True}


@app.patch("/api/knowledge-bases/{knowledge_base_id}/topics/{topic_id}")
def update_topic_status(
    knowledge_base_id: str,
    topic_id: str,
    body: TopicStatusBody,
    context: Annotated[AuthContext, Depends(ready_user_csrf)],
) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    topic = context.db.scalar(
        select(LearningTopic).where(LearningTopic.id == topic_id, LearningTopic.knowledge_base_id == knowledge_base_id)
    )
    if not topic:
        raise HTTPException(status_code=404, detail="Learning topic not found")
    topic.status = body.status
    topic.updated_at = utcnow()
    context.db.commit()
    return {"topic": topic_payload(topic)}


@app.get("/api/knowledge-bases/{knowledge_base_id}/learning-map")
def get_learning_map(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    item = context.db.scalar(select(LearningMap).where(LearningMap.knowledge_base_id == knowledge_base_id))
    return {"learning_map": learning_map_payload(item)}


@app.post("/api/knowledge-bases/{knowledge_base_id}/learning-map/generate")
def create_learning_map(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    sources = context.db.scalars(
        select(Source).where(Source.knowledge_base_id == knowledge_base_id, Source.status == "ready").order_by(Source.created_at)
    ).all()
    topics = context.db.scalars(
        select(LearningTopic).where(LearningTopic.knowledge_base_id == knowledge_base_id).order_by(LearningTopic.order_index)
    ).all()
    if not sources:
        raise HTTPException(status_code=409, detail="Add at least one ready source before generating a learning map")
    if not topics:
        raise HTTPException(status_code=409, detail="Generate the learning plan before creating a learning map")
    try:
        generated = generate_learning_map(ai_client_or_error(), knowledge_base.title, sources, topics)
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=f"Could not generate learning map: {error}") from error
    item = context.db.scalar(select(LearningMap).where(LearningMap.knowledge_base_id == knowledge_base_id))
    if not item:
        item = LearningMap(id=str(uuid.uuid4()), knowledge_base_id=knowledge_base_id, summary=generated["summary"])
        context.db.add(item)
    item.summary = generated["summary"]
    item.nodes_json = json_dumps(generated["nodes"])
    item.edges_json = json_dumps(generated["edges"])
    item.strategies_json = json_dumps(generated["strategies"])
    item.updated_at = utcnow()
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    return {"learning_map": learning_map_payload(item)}


@app.get("/api/knowledge-bases/{knowledge_base_id}/exams")
def list_exams(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    exams = context.db.scalars(
        select(Exam).where(Exam.knowledge_base_id == knowledge_base_id).order_by(Exam.created_at.desc())
    ).all()
    return {"exams": [exam_payload(item) for item in exams]}


@app.post("/api/knowledge-bases/{knowledge_base_id}/exams", status_code=201)
def create_exam(knowledge_base_id: str, body: ExamGenerateBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    sources = context.db.scalars(
        select(Source).where(Source.knowledge_base_id == knowledge_base_id, Source.status == "ready").order_by(Source.created_at)
    ).all()
    if not sources:
        raise HTTPException(status_code=409, detail="Add at least one ready source before generating an exam")
    all_topics = context.db.scalars(
        select(LearningTopic).where(LearningTopic.knowledge_base_id == knowledge_base_id).order_by(LearningTopic.order_index)
    ).all()
    if not all_topics:
        raise HTTPException(status_code=409, detail="Generate the learning plan before creating an exam")
    selected_topics = [item for item in all_topics if not body.topic_ids or item.id in set(body.topic_ids)]
    if not selected_topics:
        raise HTTPException(status_code=422, detail="No valid learning topics were selected")
    config = {
        "mode": body.mode,
        "topic_ids": [item.id for item in selected_topics],
        "question_types": list(body.question_types),
        "difficulty": body.difficulty,
        "count": body.count,
        "duration_minutes": body.duration_minutes,
    }
    if body.mode == "quick":
        config.update({"question_types": [], "difficulty": "medium", "count": 10, "duration_minutes": 20})
    try:
        generated = generate_exam(ai_client_or_error(), knowledge_base.title, sources, selected_topics, config)
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=f"Could not generate exam: {error}") from error
    now = utcnow()
    exam = Exam(
        id=str(uuid.uuid4()), knowledge_base_id=knowledge_base.id, title=generated["title"], status="in_progress",
        config_json=json_dumps(config), total_points=sum(value["points"] for value in generated["questions"]),
        duration_minutes=config["duration_minutes"], started_at=now,
        expires_at=now + timedelta(minutes=config["duration_minutes"]) if config["duration_minutes"] else None,
    )
    topic_by_title = {item.title.casefold(): item for item in all_topics}
    for index, value in enumerate(generated["questions"], start=1):
        matching = topic_by_title.get(value["topic"].casefold())
        exam.questions.append(Question(
            id=str(uuid.uuid4()), topic_id=matching.id if matching else None, topic_title=value["topic"],
            order_index=index, question_type=value["type"], difficulty=value["difficulty"], prompt=value["prompt"],
            options_json=json_dumps(value["options"]), answer_json=json_dumps(value["answer"]),
            rubric_json=json_dumps(value["rubric"]), explanation=value["explanation"],
            source_title=value["source_title"], points=value["points"],
        ))
    context.db.add(exam)
    knowledge_base.active_step = "assess"
    knowledge_base.updated_at = now
    context.db.commit()
    return {"exam": exam_payload(exam, include_questions=True)}


@app.get("/api/exams/{exam_id}")
def get_exam(exam_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    return {"exam": exam_payload(owned_exam(context.db, context.user.id, exam_id), include_questions=True)}


@app.put("/api/exams/{exam_id}/answer")
def save_exam_answer(exam_id: str, body: AnswerBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    exam = owned_exam(context.db, context.user.id, exam_id)
    if exam.status != "in_progress":
        raise HTTPException(status_code=409, detail="This exam has already been submitted")
    if exam.expires_at and exam.expires_at <= utcnow():
        raise HTTPException(status_code=409, detail="Exam time has expired; submit the saved answers")
    question = context.db.scalar(select(Question).where(Question.id == body.question_id, Question.exam_id == exam.id))
    if not question:
        raise HTTPException(status_code=404, detail="Question not found")
    answer = context.db.scalar(select(ExamAnswer).where(ExamAnswer.exam_id == exam.id, ExamAnswer.question_id == question.id))
    if not answer:
        answer = ExamAnswer(id=str(uuid.uuid4()), exam_id=exam.id, question_id=question.id, response_json=json_dumps(body.response))
        context.db.add(answer)
    else:
        answer.response_json = json_dumps(body.response)
        answer.updated_at = utcnow()
    context.db.commit()
    return {"answer": {"question_id": question.id, "response": body.response, "saved_at": iso(answer.updated_at)}}


@app.post("/api/exams/{exam_id}/submit")
def submit_exam(exam_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    exam = owned_exam(context.db, context.user.id, exam_id)
    if exam.status == "submitted":
        return {"exam": exam_payload(exam, include_questions=True)}
    answer_by_question = {item.question_id: item for item in exam.answers}
    client: ContextModelClient | None = None

    def get_client() -> ContextModelClient:
        nonlocal client
        client = client or ai_client_or_error()
        return client

    topic_totals: dict[str, list[float]] = {}
    try:
        for question in exam.questions:
            answer = answer_by_question.get(question.id)
            if not answer:
                answer = ExamAnswer(
                    id=str(uuid.uuid4()), exam_id=exam.id, question_id=question.id, response_json="null"
                )
                context.db.add(answer)
                answer_by_question[question.id] = answer
            response = json_loads(answer.response_json, None)
            question_data = stored_question(question)
            if question.question_type in OBJECTIVE_TYPES:
                grade = score_objective(question.question_type, question_data["answer"], response, question.points)
            elif response in (None, "", []):
                grade = {"is_correct": False, "score": 0.0, "feedback": "未作答"}
            else:
                grade = grade_subjective(get_client(), question_data, response, question.points)
            answer.is_correct = grade["is_correct"]
            answer.score = grade["score"]
            answer.feedback = grade["feedback"]
            answer.graded_at = utcnow()
            topic_key = question.topic_id or question.topic_title
            bucket = topic_totals.setdefault(topic_key, [0.0, 0.0])
            bucket[0] += float(grade["score"])
            bucket[1] += float(question.points)
            if not grade["is_correct"]:
                existing = context.db.scalar(select(Mistake).where(Mistake.question_id == question.id))
                if not existing:
                    remediation = generate_remediation(get_client(), question_data, response)
                    mistake = Mistake(
                        id=str(uuid.uuid4()), knowledge_base_id=exam.knowledge_base_id, question_id=question.id,
                        topic_title=question.topic_title, prompt=question.prompt, user_answer_json=json_dumps(response),
                        correct_answer_json=question.answer_json, analysis=remediation["analysis"],
                        solution_one=remediation["solution_one"], solution_two=remediation["solution_two"],
                        status="needs_review", reinforcement_attempts=0,
                    )
                    reinforcement = remediation["reinforcement"]
                    mistake.reinforcements.append(ReinforcementQuestion(
                        id=str(uuid.uuid4()), attempt_number=1, question_type=reinforcement["type"],
                        prompt=reinforcement["prompt"], options_json=json_dumps(reinforcement["options"]),
                        answer_json=json_dumps(reinforcement["answer"]), rubric_json=json_dumps(reinforcement["rubric"]),
                        difficulty="hard", points=reinforcement["points"], status="pending",
                    ))
                    context.db.add(mistake)
        exam.score = sum(float(item.score or 0) for item in answer_by_question.values())
        exam.status = "submitted"
        exam.submitted_at = utcnow()
        topics = context.db.scalars(select(LearningTopic).where(LearningTopic.knowledge_base_id == exam.knowledge_base_id)).all()
        for topic in topics:
            bucket = topic_totals.get(topic.id) or topic_totals.get(topic.title)
            if not bucket or not bucket[1]:
                continue
            percentage = round(bucket[0] / bucket[1] * 100)
            topic.mastery_score = max(0, min(100, percentage))
            topic.status = "mastered" if percentage >= 80 else "needs_review"
            topic.updated_at = utcnow()
        context.db.commit()
    except HTTPException:
        context.db.rollback()
        raise
    except (RuntimeError, ValueError, SQLAlchemyError) as error:
        context.db.rollback()
        raise HTTPException(status_code=502, detail=f"Could not grade exam: {error}") from error
    return {"exam": exam_payload(exam, include_questions=True)}


@app.get("/api/knowledge-bases/{knowledge_base_id}/mistakes")
def list_mistakes(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    items = context.db.scalars(
        select(Mistake).where(Mistake.knowledge_base_id == knowledge_base_id).order_by(Mistake.created_at.desc())
    ).unique().all()
    return {"mistakes": [mistake_payload(item) for item in items]}


def reflection_counts(db: Session, knowledge_base_id: str) -> tuple[int, int]:
    exam_count = db.scalar(
        select(func.count(Exam.id)).where(Exam.knowledge_base_id == knowledge_base_id, Exam.status == "submitted")
    ) or 0
    mistake_count = db.scalar(select(func.count(Mistake.id)).where(Mistake.knowledge_base_id == knowledge_base_id)) or 0
    return int(exam_count), int(mistake_count)


@app.get("/api/knowledge-bases/{knowledge_base_id}/learning-reflection")
def get_learning_reflection(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    exam_count, mistake_count = reflection_counts(context.db, knowledge_base_id)
    item = context.db.scalar(
        select(LearningReflection).where(LearningReflection.knowledge_base_id == knowledge_base_id)
    )
    return {
        "learning_reflection": learning_reflection_payload(item, exam_count, mistake_count),
        "eligible": exam_count > 0 and mistake_count > 0,
        "exam_count": exam_count,
        "mistake_count": mistake_count,
    }


@app.post("/api/knowledge-bases/{knowledge_base_id}/learning-reflection/generate")
def create_learning_reflection(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> dict:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    exams = context.db.scalars(
        select(Exam).where(Exam.knowledge_base_id == knowledge_base_id, Exam.status == "submitted").order_by(Exam.submitted_at)
    ).all()
    mistakes = context.db.scalars(
        select(Mistake).where(Mistake.knowledge_base_id == knowledge_base_id).order_by(Mistake.created_at)
    ).unique().all()
    if not exams:
        raise HTTPException(status_code=409, detail="Complete at least one exam before generating a learning reflection")
    if not mistakes:
        raise HTTPException(status_code=409, detail="No mistakes are available for an evidence-based reflection")
    try:
        generated = generate_learning_reflection(ai_client_or_error(), knowledge_base.title, exams, mistakes)
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=f"Could not generate learning reflection: {error}") from error
    item = context.db.scalar(
        select(LearningReflection).where(LearningReflection.knowledge_base_id == knowledge_base_id)
    )
    if not item:
        item = LearningReflection(id=str(uuid.uuid4()), knowledge_base_id=knowledge_base_id)
        context.db.add(item)
    item.evidence_json = json_dumps(generated["evidence"])
    item.patterns_json = json_dumps(generated["patterns"])
    item.techniques_json = json_dumps(generated["techniques"])
    item.action_plan_json = json_dumps(generated["action_plan"])
    item.source_exam_count = len(exams)
    item.source_mistake_count = len(mistakes)
    item.updated_at = utcnow()
    context.db.commit()
    return {"learning_reflection": learning_reflection_payload(item, len(exams), len(mistakes))}


@app.post("/api/mistakes/{mistake_id}/reinforcement")
def submit_reinforcement(
    mistake_id: str,
    body: ReinforcementAnswerBody,
    context: Annotated[AuthContext, Depends(ready_user_csrf)],
) -> dict:
    mistake = owned_mistake(context.db, context.user.id, mistake_id)
    if mistake.status == "mastered":
        return {"mistake": mistake_payload(mistake)}
    reinforcement = context.db.scalar(
        select(ReinforcementQuestion).where(
            ReinforcementQuestion.id == body.reinforcement_id,
            ReinforcementQuestion.mistake_id == mistake.id,
            ReinforcementQuestion.status == "pending",
        )
    )
    if not reinforcement:
        raise HTTPException(status_code=404, detail="Pending reinforcement question not found")
    question_data = {
        "type": reinforcement.question_type,
        "topic": mistake.topic_title,
        "difficulty": reinforcement.difficulty,
        "prompt": reinforcement.prompt,
        "options": json_loads(reinforcement.options_json, []),
        "answer": json_loads(reinforcement.answer_json, None),
        "rubric": json_loads(reinforcement.rubric_json, []),
        "explanation": "",
        "source_title": "",
        "points": reinforcement.points,
    }
    try:
        if reinforcement.question_type in OBJECTIVE_TYPES:
            grade = score_objective(reinforcement.question_type, question_data["answer"], body.response, reinforcement.points)
        else:
            grade = grade_subjective(ai_client_or_error(), question_data, body.response, reinforcement.points)
        reinforcement.user_answer_json = json_dumps(body.response)
        reinforcement.score = grade["score"]
        reinforcement.feedback = grade["feedback"]
        reinforcement.status = "correct" if grade["is_correct"] else "incorrect"
        reinforcement.answered_at = utcnow()
        mistake.reinforcement_attempts = reinforcement.attempt_number
        topic = context.db.scalar(
            select(LearningTopic).where(
                LearningTopic.knowledge_base_id == mistake.knowledge_base_id,
                LearningTopic.title == mistake.topic_title,
            )
        )
        if grade["is_correct"]:
            mistake.status = "mastered"
            mistake.mastered_at = utcnow()
            if topic:
                other_open = context.db.scalar(
                    select(func.count(Mistake.id)).where(
                        Mistake.knowledge_base_id == mistake.knowledge_base_id,
                        Mistake.topic_title == mistake.topic_title,
                        Mistake.status == "needs_review",
                        Mistake.id != mistake.id,
                    )
                ) or 0
                if not other_open:
                    topic.status = "mastered"
                    topic.mastery_score = 100
        elif reinforcement.attempt_number < 3:
            remediation = generate_remediation(ai_client_or_error(), question_data, body.response)
            next_question = remediation["reinforcement"]
            mistake.reinforcements.append(ReinforcementQuestion(
                id=str(uuid.uuid4()), attempt_number=reinforcement.attempt_number + 1,
                question_type=next_question["type"], prompt=next_question["prompt"],
                options_json=json_dumps(next_question["options"]), answer_json=json_dumps(next_question["answer"]),
                rubric_json=json_dumps(next_question["rubric"]), difficulty="hard",
                points=next_question["points"], status="pending",
            ))
        elif topic:
            topic.status = "learning"
            topic.mastery_score = min(topic.mastery_score, 59)
        context.db.commit()
    except HTTPException:
        context.db.rollback()
        raise
    except (RuntimeError, ValueError, SQLAlchemyError) as error:
        context.db.rollback()
        raise HTTPException(status_code=502, detail=f"Could not grade reinforcement: {error}") from error
    return {"mistake": mistake_payload(mistake)}


@app.get("/api/knowledge-bases/{knowledge_base_id}/messages")
def list_messages(knowledge_base_id: str, context: Annotated[AuthContext, Depends(ready_user)]) -> dict:
    owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    items = context.db.scalars(
        select(ChatMessage).where(ChatMessage.knowledge_base_id == knowledge_base_id).order_by(ChatMessage.created_at.asc()).limit(100)
    ).all()
    return {"messages": [{"id": item.id, "role": item.role, "content": item.content, "created_at": iso(item.created_at)} for item in items]}


@app.post("/api/knowledge-bases/{knowledge_base_id}/chat")
def chat(knowledge_base_id: str, body: ChatBody, context: Annotated[AuthContext, Depends(ready_user_csrf)]) -> StreamingResponse:
    knowledge_base = owned_knowledge_base(context.db, context.user.id, knowledge_base_id)
    sources = context.db.scalars(
        select(Source).where(Source.knowledge_base_id == knowledge_base.id, Source.status == "ready").order_by(Source.created_at.asc())
    ).all()
    if not sources:
        raise HTTPException(status_code=409, detail="Add at least one ready source before asking the tutor")
    history = context.db.scalars(
        select(ChatMessage).where(ChatMessage.knowledge_base_id == knowledge_base.id).order_by(ChatMessage.created_at.desc()).limit(30)
    ).all()[::-1]
    user_message_record = ChatMessage(id=str(uuid.uuid4()), knowledge_base_id=knowledge_base.id, role="user", content=body.content.strip())
    context.db.add(user_message_record)
    knowledge_base.updated_at = utcnow()
    context.db.commit()
    try:
        client = ContextModelClient()
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    remaining = 80_000
    source_sections = []
    for index, source in enumerate(sources):
        if remaining <= 0:
            break
        excerpt = (source.content or "")[: min(30_000, remaining)]
        remaining -= len(excerpt)
        source_sections.append(f"来源 {index + 1}（{source.title}）：\n{excerpt}")
    grounding = (
        f"你是 OpenBook 学习助教，当前知识库为《{knowledge_base.title}》。"
        "优先依据下面的资料回答，并在结论后用【来源：标题】标注依据。"
        "如果资料不足，请明确说明，不要编造来源。\n\n" + "\n\n---\n\n".join(source_sections)
    )
    contents = [{"role": "user", "parts": [{"text": grounding}]}]
    contents.extend({"role": "model" if item.role == "assistant" else "user", "parts": [{"text": item.content}]} for item in history)
    contents.append({"role": "user", "parts": [{"text": body.content.strip()}]})
    stream_session_factory = sessionmaker(bind=context.db.get_bind(), autoflush=False, expire_on_commit=False)

    def stream() -> Iterator[str]:
        answer_parts = []
        try:
            for chunk in client.stream_text(contents):
                answer_parts.append(chunk)
                yield json.dumps({"type": "delta", "text": chunk}, ensure_ascii=False) + "\n"
            answer = "".join(answer_parts).strip()
            if answer:
                with stream_session_factory() as db:
                    db.add(ChatMessage(id=str(uuid.uuid4()), knowledge_base_id=knowledge_base_id, role="assistant", content=answer))
                    db.commit()
            yield json.dumps({"type": "done"}, ensure_ascii=False) + "\n"
        except (RuntimeError, ValueError, json.JSONDecodeError, SQLAlchemyError) as error:
            yield json.dumps({"type": "error", "message": str(error)}, ensure_ascii=False) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def main() -> None:
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="Run OpenBook")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4173)
    args = parser.parse_args()
    uvicorn.run("app:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
