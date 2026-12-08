"""Create the profile row when someone signs up through Supabase Auth.

Revision ID: 0003_profile_from_signup
Revises: 0002_core_access_policies
Create Date: 2026-12-08
Issue: #21 (decision 8 Dec 2026: a database trigger creates the profile;
P0-03 A1: everyone who signs up is a student, teachers are seeded)

- AFTER INSERT on ``auth.users``: insert ``public."user"`` with role
  ``student``, ``full_name`` from the sign-up form's ``display_name``
  (``raw_user_meta_data``; the email's local part when blank) and the email.
  ``raw_app_meta_data`` is never read, so nothing the client sends can choose a
  role. Teachers are promoted afterwards by the seed-teacher command.
- A user without an email (phone sign-up, not offered in the pilot) or whose
  email already belongs to another profile gets no row; the API then answers
  403 ``profile_missing`` instead of the sign-up failing.
- AFTER UPDATE OF email on ``auth.users``: copy a confirmed email change.
- Existing ``auth.users`` rows are backfilled the same way.
- Deleting an auth user does nothing here: user deletion is not specified yet
  (see 0001).

The functions are SECURITY DEFINER in ``insync_private`` with an empty
``search_path``, executable by nobody else. The downgrade removes the triggers
and functions and keeps the profiles.
"""

from collections.abc import Sequence

from app.db.sql_script import execute_script

revision: str = "0003_profile_from_signup"
down_revision: str | None = "0002_core_access_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_SQL = """
CREATE FUNCTION insync_private.profile_name(p_email text, p_metadata jsonb)
RETURNS text
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
  SELECT coalesce(
    nullif(btrim(p_metadata ->> 'display_name'), ''),
    nullif(split_part(p_email, '@', 1), ''),
    'Student'
  );
$$;

CREATE FUNCTION insync_private.create_profile_for_auth_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NEW.email IS NOT NULL AND btrim(NEW.email) <> '' THEN
    INSERT INTO public."user" (user_id, full_name, email, role)
    VALUES (
      NEW.id,
      insync_private.profile_name(NEW.email, NEW.raw_user_meta_data),
      NEW.email,
      'student'
    )
    ON CONFLICT DO NOTHING;
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION insync_private.sync_profile_email()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NEW.email IS NOT NULL AND btrim(NEW.email) <> ''
     AND NOT EXISTS (
       SELECT 1 FROM public."user" u
       WHERE u.email = NEW.email AND u.user_id <> NEW.id
     ) THEN
    UPDATE public."user" SET email = NEW.email WHERE user_id = NEW.id;
  END IF;
  RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION
  insync_private.profile_name(text, jsonb),
  insync_private.create_profile_for_auth_user(),
  insync_private.sync_profile_email()
FROM PUBLIC;

CREATE TRIGGER insync_create_profile
  AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION insync_private.create_profile_for_auth_user();

CREATE TRIGGER insync_sync_profile_email
  AFTER UPDATE OF email ON auth.users
  FOR EACH ROW WHEN (OLD.email IS DISTINCT FROM NEW.email)
  EXECUTE FUNCTION insync_private.sync_profile_email();

INSERT INTO public."user" (user_id, full_name, email, role)
SELECT a.id, insync_private.profile_name(a.email, a.raw_user_meta_data), a.email,
       'student'
FROM auth.users a
WHERE a.email IS NOT NULL AND btrim(a.email) <> ''
ON CONFLICT DO NOTHING;
"""

DOWNGRADE_SQL = """
DROP TRIGGER insync_sync_profile_email ON auth.users;
DROP TRIGGER insync_create_profile ON auth.users;
DROP FUNCTION insync_private.sync_profile_email();
DROP FUNCTION insync_private.create_profile_for_auth_user();
DROP FUNCTION insync_private.profile_name(text, jsonb);
"""


def upgrade() -> None:
    execute_script(UPGRADE_SQL)


def downgrade() -> None:
    execute_script(DOWNGRADE_SQL)
