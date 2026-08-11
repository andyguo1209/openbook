"""Local user accounts and revocable bearer sessions."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from loguru import logger
from pydantic import BaseModel

from open_notebook.database.repository import ensure_record_id, repo_create, repo_query
from open_notebook.utils.encryption import get_secret_from_env

PASSWORD_SCHEME = "scrypt-v1"
SESSION_DAYS = 30
_legacy_claim_complete = False
_environment_get = os.environ.get


class AuthUser(BaseModel):
    id: str
    username: str
    display_name: str
    role: Literal["admin", "learner"]
    status: Literal["active", "disabled"]
    must_change_password: bool = False


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return ":".join(
        (
            PASSWORD_SCHEME,
            base64.urlsafe_b64encode(salt).decode("ascii"),
            base64.urlsafe_b64encode(digest).decode("ascii"),
        )
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, salt_text, expected_text = encoded.split(":", 2)
        if scheme != PASSWORD_SCHEME:
            return False
        candidate = hash_password(password, base64.urlsafe_b64decode(salt_text))
        return hmac.compare_digest(candidate, encoded)
    except (ValueError, TypeError):
        return False


def _user_from_row(row: dict) -> AuthUser:
    return AuthUser(
        id=str(row["id"]),
        username=row["username"],
        display_name=row.get("display_name") or row["username"],
        role=row.get("role", "learner"),
        status=row.get("status", "active"),
        must_change_password=row.get("must_change_password", False),
    )


async def _claim_legacy_records(user_id: str) -> None:
    """Assign pre-account records to the bootstrap administrator once."""
    global _legacy_claim_complete
    if _legacy_claim_complete:
        return
    owner = ensure_record_id(user_id)
    for table in (
        "notebook",
        "source",
        "note",
        "chat_session",
        "learning_topic",
        "learning_map",
        "learning_exam",
        "learning_question",
        "learning_answer",
        "learning_mistake",
        "reinforcement_attempt",
        "learning_reflection",
    ):
        await repo_query(
            f"UPDATE {table} SET owner = $owner WHERE owner = NONE OR owner = NULL",
            {"owner": owner},
        )
    _legacy_claim_complete = True


async def find_user(username: str) -> tuple[AuthUser, str] | None:
    rows = await repo_query(
        "SELECT * FROM app_user WHERE string::lowercase(username) = $username LIMIT 1",
        {"username": username.strip().lower()},
    )
    if not rows:
        return None
    return _user_from_row(rows[0]), rows[0]["password_hash"]


async def has_users() -> bool:
    rows = await repo_query("SELECT count() AS count FROM app_user GROUP ALL")
    return bool(rows and rows[0].get("count", 0))


async def ensure_bootstrap_admin() -> AuthUser | None:
    """Migrate the former deployment password to the initial admin account."""
    existing = await find_user("admin")
    if existing:
        await _claim_legacy_records(existing[0].id)
        return existing[0]
    if await has_users():
        return None
    password = get_secret_from_env("OPEN_NOTEBOOK_PASSWORD")
    if not password:
        return None
    created = await repo_create(
        "app_user",
        {
            "username": "admin",
            "display_name": "Administrator",
            "password_hash": hash_password(password),
            "role": "admin",
            "status": "active",
            "must_change_password": False,
        },
    )
    row = created[0] if isinstance(created, list) else created
    user = _user_from_row(row)
    await _claim_legacy_records(user.id)
    return user


async def auth_enabled() -> bool:
    mode = (_environment_get("OPEN_NOTEBOOK_AUTH_MODE") or "").strip().lower()
    if mode == "disabled":
        return False
    if mode == "accounts" or get_secret_from_env("OPEN_NOTEBOOK_PASSWORD"):
        return True
    return await has_users()


async def authenticate_credentials(username: str, password: str) -> AuthUser | None:
    await ensure_bootstrap_admin()
    found = await find_user(username)
    if not found:
        return None
    user, password_hash = found
    if user.status != "active" or not verify_password(password, password_hash):
        return None
    return user


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_session(user: AuthUser) -> str:
    token = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    await repo_create(
        "auth_session",
        {
            "owner": ensure_record_id(user.id),
            "token_hash": _token_hash(token),
            "csrf_token_hash": "",
            "expires_at": now + timedelta(days=SESSION_DAYS),
            "last_seen_at": now,
            "revoked_at": None,
        },
    )
    return token


async def authenticate_token(token: str) -> AuthUser | None:
    rows = await repo_query(
        """
        SELECT * FROM auth_session
        WHERE token_hash = $token_hash
          AND revoked_at = NONE
          AND expires_at > time::now()
        LIMIT 1 FETCH owner
        """,
        {"token_hash": _token_hash(token)},
    )
    if not rows:
        return None
    owner = rows[0].get("owner")
    if not isinstance(owner, dict) or owner.get("status") != "active":
        return None
    try:
        await repo_query(
            "UPDATE $session_record SET last_seen_at = time::now()",
            {"session_record": ensure_record_id(str(rows[0]["id"]))},
        )
    except RuntimeError as error:
        # Many dashboard requests authenticate in parallel. A last-seen
        # telemetry write can conflict in SurrealDB and must not fail the
        # authenticated request itself.
        logger.debug(f"Skipped conflicting session last-seen update: {error}")
    return _user_from_row(owner)


async def revoke_session(token: str) -> None:
    await repo_query(
        "UPDATE auth_session SET revoked_at = time::now() WHERE token_hash = $token_hash",
        {"token_hash": _token_hash(token)},
    )


async def change_password(user_id: str, current_password: str, new_password: str) -> bool:
    rows = await repo_query(
        "SELECT * FROM $user LIMIT 1", {"user": ensure_record_id(user_id)}
    )
    if not rows or not verify_password(current_password, rows[0]["password_hash"]):
        return False
    await repo_query(
        "UPDATE $user SET password_hash = $password_hash, must_change_password = false, updated = time::now()",
        {"user": ensure_record_id(user_id), "password_hash": hash_password(new_password)},
    )
    return True


async def list_users() -> list[AuthUser]:
    rows = await repo_query("SELECT * FROM app_user ORDER BY created ASC")
    return [_user_from_row(row) for row in rows]


async def create_user(
    username: str,
    display_name: str,
    password: str,
    role: Literal["admin", "learner"] = "learner",
) -> AuthUser:
    normalized = username.strip().lower()
    if not normalized or await find_user(normalized):
        raise ValueError("Username is unavailable")
    created = await repo_create(
        "app_user",
        {
            "username": normalized,
            "display_name": display_name.strip() or normalized,
            "password_hash": hash_password(password),
            "role": role,
            "status": "active",
            "must_change_password": True,
        },
    )
    row = created[0] if isinstance(created, list) else created
    return _user_from_row(row)


async def set_user_status(user_id: str, status: Literal["active", "disabled"]) -> None:
    await repo_query(
        "UPDATE $user SET status = $status, updated = time::now()",
        {"user": ensure_record_id(user_id), "status": status},
    )
    if status == "disabled":
        await repo_query(
            "UPDATE auth_session SET revoked_at = time::now() WHERE owner = $user AND revoked_at = NONE",
            {"user": ensure_record_id(user_id)},
        )


async def reset_user_password(user_id: str, password: str) -> None:
    await repo_query(
        "UPDATE $user SET password_hash = $password_hash, must_change_password = true, updated = time::now()",
        {"user": ensure_record_id(user_id), "password_hash": hash_password(password)},
    )
    await repo_query(
        "UPDATE auth_session SET revoked_at = time::now() WHERE owner = $user AND revoked_at = NONE",
        {"user": ensure_record_id(user_id)},
    )
