"""FastAPI dependencies: who is calling, and may they do this? (issue #21)

- ``verified_token``: a valid Supabase access token from ``Authorization: Bearer``.
- ``current_user``: that user's profile from ``public."user"``. The **role comes
  from the database row**, never from token claims or anything the client sends,
  so a student cannot make themselves a teacher (P0-03 A1, example 2).
- ``teacher_user``: ``current_user`` who is a teacher.

All credential failures return 401 ``not_authenticated`` with one fixed message,
whatever the reason, so responses reveal nothing about the token. The reason
code is logged with the request ID only.
"""

import logging
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth.tokens import (
    InvalidToken,
    TokenVerifier,
    VerifiedToken,
    VerifierUnavailable,
)
from app.db.models import User, UserRole
from app.db.session import get_db_session
from app.errors import AppError

logger = logging.getLogger("insync.auth")

BEARER = {"WWW-Authenticate": "Bearer"}
NOT_AUTHENTICATED = "Sign in to continue."
AUTH_UNAVAILABLE = "Sign-in is temporarily unavailable. Please try again shortly."


@dataclass(frozen=True)
class Principal:
    """The signed-in user, as recorded in the database."""

    user_id: UUID
    role: UserRole
    full_name: str
    email: str
    token_expires_at: int

    @property
    def is_teacher(self) -> bool:
        return self.role is UserRole.teacher


def _unauthenticated(request: Request, reason: str) -> AppError:
    logger.info(
        "auth_rejected request_id=%s reason=%s",
        getattr(request.state, "request_id", "-"),
        reason,
    )
    return AppError(401, "not_authenticated", NOT_AUTHENTICATED, BEARER)


def _bearer_token(request: Request) -> str:
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        raise _unauthenticated(request, "missing" if not values else "duplicate")
    scheme, _, token = values[0].partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or " " in token:
        raise _unauthenticated(request, "not_bearer")
    return token


async def verified_token(request: Request) -> VerifiedToken:
    verifier: TokenVerifier | None = getattr(request.app.state, "auth", None)
    if verifier is None:
        raise AppError(503, "auth_unavailable", AUTH_UNAVAILABLE)
    token = _bearer_token(request)
    try:
        return await verifier.verify(token)
    except InvalidToken as error:
        raise _unauthenticated(request, error.reason) from None
    except VerifierUnavailable:
        logger.warning(
            "auth_keys_unavailable request_id=%s",
            getattr(request.state, "request_id", "-"),
        )
        raise AppError(503, "auth_unavailable", AUTH_UNAVAILABLE) from None


def current_user(
    request: Request,
    token: Annotated[VerifiedToken, Depends(verified_token)],
    db: Annotated[Session, Depends(get_db_session)],
) -> Principal:
    profile = db.get(User, token.user_id)
    if profile is None:
        # A valid Supabase user without a profile row: the sign-up trigger did
        # not run (or the profile was removed). Never create one here.
        logger.warning(
            "auth_profile_missing request_id=%s",
            getattr(request.state, "request_id", "-"),
        )
        raise AppError(
            403,
            "profile_missing",
            "Your account is not set up yet. Please contact your teacher.",
        )
    return Principal(
        user_id=profile.user_id,
        role=profile.role,
        full_name=profile.full_name,
        email=profile.email,
        token_expires_at=token.expires_at,
    )


CurrentUser = Annotated[Principal, Depends(current_user)]


def teacher_user(user: CurrentUser) -> Principal:
    if not user.is_teacher:
        raise AppError(403, "teacher_only", "Only teachers can do this.")
    return user


TeacherUser = Annotated[Principal, Depends(teacher_user)]
