import json
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.core.extraction_config import reject_duplicate_keys


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Blank extraction field")
    return value


Text = Annotated[str, AfterValidator(_nonblank)]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Evidence(_Strict):
    block_id: Text
    quote: Text


class Context(_Strict):
    subject: Text | None
    time: Text | None
    dose: Text | None


class Item(_Strict):
    value: Text
    assertion: Literal["present", "negated", "uncertain", "conflicting"]
    context: Context
    evidence: list[Evidence] = Field(min_length=1)


class Group(_Strict):
    status: Literal["documented", "not_mentioned"]
    items: list[Item]

    @model_validator(mode="after")
    def status_matches_items(self):
        if (self.status == "documented") != bool(self.items):
            raise ValueError("Group status does not match items")
        return self


class Groups(_Strict):
    symptoms: Group
    medical_history: Group
    medications: Group
    allergies: Group
    test_times: Group


class RawExtractionResult(_Strict):
    groups: Groups


def _reject_constant(_: str):
    raise ValueError("Non-JSON numeric constant")


def parse_extraction_json(raw: str) -> RawExtractionResult:
    return RawExtractionResult.model_validate(
        json.loads(
            raw,
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    )
