"""Local account authentication endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.auth import admin_user, bearer_token, current_user
from open_notebook.auth_service import (
    AuthUser,
    auth_enabled,
    authenticate_credentials,
    change_password,
    create_session,
    create_user,
    ensure_bootstrap_admin,
    list_users,
    reset_user_password,
    revoke_session,
    set_user_status,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=512)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=512)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=512)
    role: Literal["admin", "learner"] = "learner"


class UserStatusRequest(BaseModel):
    status: Literal["active", "disabled"]


class PasswordResetRequest(BaseModel):
    password: str = Field(min_length=8, max_length=512)


@router.get("/status")
async def get_auth_status():
    enabled = await auth_enabled()
    if enabled:
        await ensure_bootstrap_admin()
    return {"auth_enabled": enabled, "mode": "accounts" if enabled else "disabled"}


@router.post("/login")
async def login(payload: LoginRequest):
    user = await authenticate_credentials(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return {"token": await create_session(user), "user": user.model_dump()}


@router.get("/me")
async def me(user: Annotated[AuthUser, Depends(current_user)]):
    return user.model_dump()


@router.post("/logout", status_code=204)
async def logout(request: Request):
    token = bearer_token(request)
    if token:
        await revoke_session(token)


@router.post("/change-password", status_code=204)
async def update_password(
    payload: ChangePasswordRequest,
    user: Annotated[AuthUser, Depends(current_user)],
):
    if not await change_password(user.id, payload.current_password, payload.new_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")


@router.get("/users")
async def users(_admin: Annotated[AuthUser, Depends(admin_user)]):
    return [user.model_dump() for user in await list_users()]


@router.post("/users", status_code=201)
async def add_user(
    payload: UserCreateRequest,
    _admin: Annotated[AuthUser, Depends(admin_user)],
):
    try:
        user = await create_user(
            payload.username,
            payload.display_name,
            payload.password,
            payload.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return user.model_dump()


@router.patch("/users/{user_id}/status", status_code=204)
async def update_user_status(
    user_id: str,
    payload: UserStatusRequest,
    admin: Annotated[AuthUser, Depends(admin_user)],
):
    if user_id == admin.id and payload.status == "disabled":
        raise HTTPException(status_code=400, detail="You cannot disable your own account")
    await set_user_status(user_id, payload.status)


@router.post("/users/{user_id}/reset-password", status_code=204)
async def admin_reset_password(
    user_id: str,
    payload: PasswordResetRequest,
    _admin: Annotated[AuthUser, Depends(admin_user)],
):
    await reset_user_password(user_id, payload.password)
