"""The signed-in user's own profile (issue #21)."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.auth.dependencies import CurrentUser

router = APIRouter(tags=["identity"])


class MeResponse(BaseModel):
    user_id: UUID
    role: Literal["student", "teacher"]
    full_name: str
    email: str


@router.get("/me", response_model=MeResponse)
def me(user: CurrentUser, response: Response) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return MeResponse(
        user_id=user.user_id,
        role=user.role.value,
        full_name=user.full_name,
        email=user.email,
    )
