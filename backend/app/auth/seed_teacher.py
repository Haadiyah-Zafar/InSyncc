"""Create or promote a teacher account (P0-03 A1: teachers are seeded, issue #21).

    npm run auth:seed-teacher -- --email teacher@example.test --name "Ms Example"

Steps:

1. Supabase Admin API (service-role key, server-side only): create the user with a
   confirmed email, ``user_metadata.display_name`` and ``app_metadata.role =
   teacher``; if the email already exists, set ``app_metadata.role`` on it. The
   frontend reads ``app_metadata.role`` to pick screens; only this key can write it.
2. Database: set ``public."user".role`` to ``teacher``. That row is what the API
   trusts. The sign-up trigger (0003) normally created it as a student; the
   database refuses the change while the user still has a class membership.

No password is set unless ``--password-prompt`` is given (hidden input, never on
the command line). Otherwise the teacher uses "Forgot password" to choose one.
The command prints the email and user ID only, never a key or token.
"""

import argparse
import getpass
import re
import sys
import uuid
from dataclasses import dataclass

import httpx
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from app.config import ConfigurationError, Settings, load_settings
from app.db.session import to_sqlalchemy_url

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_NAME = 200


class SeedError(RuntimeError):
    """Safe to print: never contains keys, tokens or response bodies."""


@dataclass(frozen=True)
class SeededTeacher:
    user_id: uuid.UUID
    email: str
    created: bool


def _admin(settings: Settings) -> tuple[str, dict[str, str]]:
    if not settings.supabase_url or settings.supabase_service_role_key is None:
        raise SeedError(
            "Set INSYNC_SUPABASE_URL and INSYNC_SUPABASE_SERVICE_ROLE_KEY in "
            "backend/.env (server-side only)."
        )
    key = settings.supabase_service_role_key.get_secret_value()
    base = settings.supabase_url.rstrip("/") + "/auth/v1/admin/users"
    return base, {"apikey": key, "Authorization": f"Bearer {key}"}


def _existing_auth_user(db: Connection, email: str) -> uuid.UUID | None:
    return db.execute(
        text("SELECT id FROM auth.users WHERE lower(email) = :email"),
        {"email": email},
    ).scalar_one_or_none()


def seed_teacher(
    db: Connection,
    http: httpx.Client,
    settings: Settings,
    *,
    email: str,
    name: str,
    password: str | None = None,
) -> SeededTeacher:
    email = email.strip().lower()
    name = name.strip()
    if not EMAIL.match(email):
        raise SeedError("Enter a valid email address.")
    if not name or len(name) > MAX_NAME:
        raise SeedError(f"Enter a name of 1 to {MAX_NAME} characters.")
    if password is not None and len(password) < 8:
        raise SeedError("The password must have at least 8 characters.")
    url, headers = _admin(settings)

    body: dict[str, object] = {
        "email": email,
        "email_confirm": True,
        "user_metadata": {"display_name": name},
        "app_metadata": {"role": "teacher"},
    }
    if password is not None:
        body["password"] = password
    try:
        response = http.post(url, headers=headers, json=body, timeout=15.0)
        created = response.is_success
        if created:
            user_id = uuid.UUID(str(response.json()["id"]))
        elif response.status_code == 422:
            # Already registered (GoTrue "email_exists"): promote that account.
            existing = _existing_auth_user(db, email)
            if existing is None:
                raise SeedError("Supabase refused the new account (HTTP 422).")
            user_id = existing
            update: dict[str, object] = {"app_metadata": {"role": "teacher"}}
            if password is not None:
                update["password"] = password
            response = http.put(
                f"{url}/{user_id}", headers=headers, json=update, timeout=15.0
            )
            if not response.is_success:
                raise SeedError(
                    f"Supabase refused the role update (HTTP {response.status_code})."
                )
        else:
            raise SeedError(
                f"Supabase refused the new account (HTTP {response.status_code})."
            )
    except httpx.HTTPError:
        raise SeedError("Could not reach Supabase Auth.") from None
    except (ValueError, KeyError, TypeError):
        raise SeedError("Supabase returned an unexpected response.") from None

    try:
        with db.begin_nested():
            updated = db.execute(
                text(
                    "UPDATE public.\"user\" SET role = 'teacher', full_name = :name "
                    "WHERE user_id = :user_id"
                ),
                {"user_id": user_id, "name": name},
            ).rowcount
            if updated == 0:
                # No profile yet (the trigger is not installed or skipped the row).
                db.execute(
                    text(
                        'INSERT INTO public."user" (user_id, full_name, email, role) '
                        "VALUES (:user_id, :name, :email, 'teacher')"
                    ),
                    {"user_id": user_id, "name": name, "email": email},
                )
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == "23514":
            raise SeedError(
                "This account has a class membership as a student, so it cannot "
                "become a teacher."
            ) from None
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise SeedError("Another profile already uses this email.") from None
        raise SeedError("The database refused the teacher role.") from None
    return SeededTeacher(user_id, email, created)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="auth:seed-teacher", description="Create or promote a teacher account."
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True, help="Name shown to students.")
    parser.add_argument(
        "--password-prompt",
        action="store_true",
        help="Ask for a password (hidden). Without it, use 'Forgot password'.",
    )
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 2
    if settings.database_url is None:
        print("Set INSYNC_DATABASE_URL in backend/.env.", file=sys.stderr)
        return 2
    password = getpass.getpass("Password: ") if args.password_prompt else None

    engine = create_engine(to_sqlalchemy_url(settings.database_url.get_secret_value()))
    try:
        with httpx.Client() as http, engine.begin() as db:
            teacher = seed_teacher(
                db, http, settings, email=args.email, name=args.name, password=password
            )
    except SeedError as error:
        print(f"Not done: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    verb = "Created" if teacher.created else "Promoted"
    print(f"{verb} teacher {teacher.email} ({teacher.user_id}).")
    if password is None and teacher.created:
        print("They can set a password with 'Forgot password' on the sign-in page.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
