"""Public FR17 metadata, shared by extraction and report snapshots."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ItemMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    assertion: Literal["present", "negated", "uncertain", "conflicting"]
    subject: str | None = Field(default=None, exclude_if=lambda v: v is None)
    time: str | None = Field(default=None, exclude_if=lambda v: v is None)
    warning_codes: list[
        Literal[
            "CHECK_ORDER_SOURCE",
            "CHECK_TIME_LINK",
            "CHECK_DOSE_LINK",
            "CHECK_ROW",
            "CHECK_CONFLICT",
            "ATTRIBUTE_UNSUPPORTED",
        ]
    ]
    status: (
        Literal[
            "home_current", "ordered", "administered", "stopped", "planned", "unknown"
        ]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)
    formulation: str | None = Field(default=None, exclude_if=lambda v: v is None)
    dose: str | None = Field(default=None, exclude_if=lambda v: v is None)
    frequency: str | None = Field(default=None, exclude_if=lambda v: v is None)
    route: str | None = Field(default=None, exclude_if=lambda v: v is None)
    event: Literal["order", "collection", "result", "unknown"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    test_name: str | None = Field(default=None, exclude_if=lambda v: v is None)
    reaction: str | None = Field(default=None, exclude_if=lambda v: v is None)


class PageIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    page: int = Field(ge=1)
    quality: Literal["degraded", "unreadable"]
    reason: Literal[
        "RESOURCE_OR_VIEWPORT",
        "PAGE_DECODE",
        "OCR_DISABLED",
        "OCR_BUDGET",
        "OCR_FAILED",
        "TEXT_BUDGET",
        "MIXED",
        "LAYOUT",
    ]
