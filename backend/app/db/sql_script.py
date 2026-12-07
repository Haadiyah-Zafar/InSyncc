"""Split a SQL script into single statements for Alembic revisions.

psycopg 3 sends parameterized queries with the extended protocol, which accepts
only one statement per call, and SQLAlchemy always passes a parameter set. Revisions
therefore keep readable SQL scripts and run them with :func:`execute_script`.

The splitter understands single-quoted strings, double-quoted identifiers,
dollar-quoted bodies (``$$``/``$tag$``), ``--`` line comments and ``/* */`` block
comments. It does not support psql meta-commands. Text with a colon followed by a
letter (``:name``) would be read by SQLAlchemy as a bind parameter, so write
PostgreSQL casts with ``CAST(... AS ...)`` or ``::type`` (two colons are safe).
"""

import re

_DOLLAR_TAG = re.compile(r"\$[A-Za-z_]?[A-Za-z0-9_]*\$")


def split_sql(script: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    i = 0
    length = len(script)
    while i < length:
        char = script[i]
        if script.startswith("--", i):
            end = script.find("\n", i)
            end = length if end == -1 else end
            current.append(script[i:end])
            i = end
        elif script.startswith("/*", i):
            end = script.find("*/", i + 2)
            if end == -1:
                raise ValueError("Unterminated block comment in SQL script")
            current.append(script[i : end + 2])
            i = end + 2
        elif char in ("'", '"'):
            end = i + 1
            while True:
                end = script.find(char, end)
                if end == -1:
                    raise ValueError("Unterminated quoted text in SQL script")
                if script.startswith(char * 2, end):
                    end += 2  # doubled quote is an escaped quote
                    continue
                break
            current.append(script[i : end + 1])
            i = end + 1
        elif char == "$" and (match := _DOLLAR_TAG.match(script, i)):
            tag = match.group(0)
            end = script.find(tag, match.end())
            if end == -1:
                raise ValueError("Unterminated dollar-quoted body in SQL script")
            current.append(script[i : end + len(tag)])
            i = end + len(tag)
        elif char == ";":
            _flush(current, statements)
            current = []
            i += 1
        else:
            current.append(char)
            i += 1
    _flush(current, statements)
    return statements


def _flush(parts: list[str], statements: list[str]) -> None:
    statement = "".join(parts).strip()
    if _has_code(statement):
        statements.append(statement)


def _has_code(statement: str) -> bool:
    without_comments = re.sub(r"--[^\n]*|/\*.*?\*/", "", statement, flags=re.S)
    return bool(without_comments.strip())


def execute_script(script: str) -> None:
    """Run each statement of ``script`` with ``op.execute`` (inside a revision)."""
    from alembic import op

    for statement in split_sql(script):
        op.execute(statement)
