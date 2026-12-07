"""Strict output parsing (issue #18)."""

import pytest
from app.llm.errors import OutputRejected
from app.llm.output import parse_output
from pydantic import BaseModel, ConfigDict, Field


class Hint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hint: str = Field(min_length=1, max_length=200)
    level: int = Field(ge=1, le=3)


@pytest.mark.parametrize(
    "text",
    [
        '{"hint": "Check the loop bound.", "level": 1}',
        '  {"hint": "Check the loop bound.", "level": 1}\n',
        '```json\n{"hint": "Check the loop bound.", "level": 1}\n```',
        '```\n{"hint": "Check the loop bound.", "level": 1}\n```',
        '<think>The bound is off by one.</think>\n{"hint": "Check the loop bound.", '
        '"level": 1}',
    ],
)
def test_accepted_wrappers(text):
    assert parse_output(text, Hint) == Hint(hint="Check the loop bound.", level=1)


@pytest.mark.parametrize(
    "text,reason",
    [
        ("Check the loop bound.", "not_json_object"),
        ('["a"]', "not_json_object"),
        ('{"hint": "x", "level": 1', "not_json"),
        # A repeated object (seen from flint-v1.0 on 3 Nov) is not accepted.
        ('{"hint": "x", "level": 1}{"hint": "x", "level": 1}', "not_json"),
        ('{"hint": "x"}', "schema_mismatch"),
        ('{"hint": "x", "level": 7}', "schema_mismatch"),
        ('{"hint": "x", "level": 1, "answer": "B"}', "schema_mismatch"),
        ('Sure! {"hint": "x", "level": 1}', "not_json_object"),
    ],
)
def test_rejected_outputs(text, reason):
    with pytest.raises(OutputRejected) as caught:
        parse_output(text, Hint)
    assert caught.value.reason == reason


def test_operation_validator_runs_after_the_schema():
    def level_one_only(hint: Hint) -> None:
        if hint.level != 1:
            raise OutputRejected("level_not_allowed")

    with pytest.raises(OutputRejected, match="level_not_allowed"):
        parse_output('{"hint": "x", "level": 2}', Hint, level_one_only)
