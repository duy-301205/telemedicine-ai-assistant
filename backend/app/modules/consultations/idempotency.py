"""Canonical request fingerprint and receipt identity helpers for T003–T010."""

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping
from uuid import UUID

from pydantic import BaseModel, TypeAdapter
from starlette.exceptions import HTTPException

_OPERATIONS = frozenset(
    {
        "SAVE_DRAFT",
        "CONFIRM_REPORT",
        "EXPORT_REPORT",
        "CREATE_CONSULTATION",
        "UPDATE_PREPARATION",
        "START_CONSULTATION",
        "SAVE_OUTCOME",
        "COMPLETE_CONSULTATION",
    }
)
_IDEMPOTENCY_KEY = re.compile(r"^[!-~]{1,128}$")


@dataclass(frozen=True, slots=True)
class MutationReceiptKey:
    actor_user_id: UUID
    case_id: UUID
    operation: str
    target_key: str
    idempotency_key: str


def canonical_request_digest(payload: BaseModel | Mapping[str, Any]) -> str:
    """SHA-256 of deterministic JSON; caller includes revisions/preconditions."""
    if isinstance(payload, BaseModel):
        value = payload.model_dump(
            mode="json", by_alias=True, exclude_none=False, exclude_unset=True
        )
    elif isinstance(payload, Mapping):
        value = TypeAdapter(Any).dump_python(payload, mode="json")
    else:
        raise TypeError("Mutation payload must be a Pydantic model or mapping.")
    if not isinstance(value, dict):
        raise TypeError("Mutation payload must encode as a JSON object.")
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(b"feature006-mutation-v1\n" + canonical).hexdigest()


def mutation_receipt_key(
    *,
    actor_user_id: UUID,
    case_id: UUID,
    operation: str,
    target_key: str,
    idempotency_key: str,
) -> MutationReceiptKey:
    """Build the DB key only after validating the operation/key scope."""
    if (
        operation not in _OPERATIONS
        or not target_key.strip()
        or len(target_key) > 128
        or _IDEMPOTENCY_KEY.fullmatch(idempotency_key) is None
    ):
        raise HTTPException(422, detail="VALIDATION_ERROR")
    return MutationReceiptKey(
        actor_user_id=actor_user_id,
        case_id=case_id,
        operation=operation,
        target_key=target_key,
        idempotency_key=idempotency_key,
    )


__all__ = [
    "MutationReceiptKey",
    "canonical_request_digest",
    "mutation_receipt_key",
]
