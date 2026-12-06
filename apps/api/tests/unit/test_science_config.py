from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.science_config import parse_science_defaults


def _entry(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "value": 10,
        "unit": "percent",
        "evidence_grade": "C",
        "source": "Science spec §2.2",
        "reviewed_by": None,
        "reviewed_at": None,
    }
    return base | over


def _doc(**entry_over: Any) -> dict[str, Any]:
    return {"schema_version": 1, "safety_rails": {"x": _entry(**entry_over)}}


def test_valid_document_parses() -> None:
    defaults = parse_science_defaults(_doc())
    assert defaults.rail("x") == 10.0
    assert defaults.unreviewed() == ["x"]


@pytest.mark.parametrize("grade", ["A", "B", "C", "A/B", "B/C"])
def test_grades_from_the_science_spec_are_accepted(grade: str) -> None:
    assert parse_science_defaults(_doc(evidence_grade=grade))


@pytest.mark.parametrize("grade", ["D", "", "a", "A/B/C", "proven"])
def test_other_grades_are_rejected(grade: str) -> None:
    with pytest.raises(ValidationError):
        parse_science_defaults(_doc(evidence_grade=grade))


@pytest.mark.parametrize("missing", ["value", "unit", "evidence_grade", "source"])
def test_every_field_is_required(missing: str) -> None:
    entry = _entry()
    del entry[missing]
    with pytest.raises(ValidationError):
        parse_science_defaults({"schema_version": 1, "safety_rails": {"x": entry}})


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_science_defaults(_doc(comment="looks fine"))


def test_review_fields_must_travel_together() -> None:
    with pytest.raises(ValidationError):
        parse_science_defaults(_doc(reviewed_by="Dr A"))
    reviewed = parse_science_defaults(_doc(reviewed_by="Dr A", reviewed_at="2026-12-01"))
    assert reviewed.unreviewed() == []


def test_unknown_rail_fails_loudly() -> None:
    with pytest.raises(KeyError, match="unknown safety rail"):
        parse_science_defaults(_doc()).rail("nope")


def test_non_numeric_rail_is_a_type_error() -> None:
    with pytest.raises(TypeError):
        parse_science_defaults(_doc(value="soon")).rail("x")


def test_unsupported_schema_version_is_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_science_defaults({"schema_version": 2, "safety_rails": {"x": _entry()}})


def test_empty_rails_are_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_science_defaults({"schema_version": 1, "safety_rails": {}})


def test_assessment_defaults_are_read_by_key_and_fail_loudly() -> None:
    doc = _doc() | {"assessment": {"k": _entry(value=1.5), "coefficients": _entry(value=[1, 2.5])}}
    defaults = parse_science_defaults(doc)
    assert defaults.assessment_number("k") == 1.5
    assert defaults.assessment_numbers("coefficients") == (1.0, 2.5)
    assert defaults.unreviewed_assessment() == ["coefficients", "k"]
    with pytest.raises(KeyError, match="unknown assessment default"):
        defaults.assessment_number("nope")
    with pytest.raises(KeyError, match="unknown assessment default"):
        defaults.assessment_numbers("nope")
    with pytest.raises(TypeError):
        defaults.assessment_numbers("k")


def test_shipped_assessment_defaults_claim_no_review() -> None:
    from app.science import get_science_defaults

    defaults = get_science_defaults()
    assert len(defaults.assessment) >= 25
    assert defaults.unreviewed_assessment() == sorted(defaults.assessment)
