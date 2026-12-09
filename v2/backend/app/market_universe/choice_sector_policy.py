"""Deterministic policy for Choice sector member responses.

The fixed Choice catalog is an identity scope.  This module classifies one
sector/date observation without deciding that an empty response is a source
failure.  It deliberately never fabricates members from a parent sector or a
neighboring date.
"""

from __future__ import annotations

import re
from typing import Any


NO_OBSERVATION_ERROR_CODES = frozenset({10000009})
_STOCK_CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_RETRYABLE_ERROR_TERMS = (
    "timeout",
    "timed out",
    "rate limit",
    "too many",
    "temporarily",
    "gateway",
    "connection",
    "network",
    "service unavailable",
    "bad gateway",
)
_TIMEOUT_ERROR_TERMS = (
    "timeout",
    "timed out",
    "request timeout",
    "network connection timeout",
)


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def normalize_choice_stock_code(value: Any) -> str | None:
    match = _STOCK_CODE_RE.search(_text(value).upper())
    return match.group(1) if match else None


def is_project_a_share_code(stock_code: str) -> bool:
    """Keep the project's A-share scope and exclude Shanghai/Shenzhen B shares."""

    return not stock_code.startswith(("200", "201", "900"))


def is_no_observation_response(error_code: int, error_message: str | None) -> bool:
    if int(error_code or 0) in NO_OBSERVATION_ERROR_CODES:
        return True
    message = _text(error_message).casefold()
    return any(term in message for term in ("no data", "no rows", "empty response"))


def is_retryable_response(error_code: int, error_message: str | None) -> bool:
    if int(error_code or 0) == 0:
        return False
    message = _text(error_message).casefold()
    return any(term in message for term in _RETRYABLE_ERROR_TERMS)


def is_timeout_response(error_code: int, error_message: str | None) -> bool:
    """Identify a provider-reported timeout without inventing a client result."""

    if int(error_code or 0) == 0:
        return False
    message = _text(error_message).casefold()
    return any(term in message for term in _TIMEOUT_ERROR_TERMS)


def _parse_member_pairs(raw_members: list[Any]) -> tuple[list[dict[str, str]], int]:
    values = list(raw_members or [])
    pairs: list[dict[str, str]] = []
    malformed_count = len(values) % 2
    for index in range(0, len(values) - 1, 2):
        raw_code = values[index]
        raw_name = values[index + 1]
        if normalize_choice_stock_code(raw_code) is None:
            malformed_count += 1
            continue
        pairs.append(
            {
                "choice_code": _text(raw_code),
                "choice_name": _text(raw_name),
            }
        )
    return pairs, malformed_count


def classify_choice_response(
    *,
    raw_members: list[Any],
    error_code: int = 0,
    error_message: str | None = None,
    stock_master: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify one Choice ``sector`` response for a board/date tuple."""

    code = int(error_code or 0)
    message = _text(error_message) or None
    values = list(raw_members or [])
    pairs, malformed_count = _parse_member_pairs(values)
    master = stock_master or {}
    normalized_codes = [normalize_choice_stock_code(pair["choice_code"]) for pair in pairs]
    unique_codes = sorted({code for code in normalized_codes if code})
    excluded_codes = sorted(code for code in unique_codes if not is_project_a_share_code(code))
    eligible_codes = sorted(
        code for code in unique_codes if is_project_a_share_code(code)
    )
    unmatched_codes = sorted(code for code in eligible_codes if code not in master)
    usable_codes = sorted(code for code in eligible_codes if code in master)
    duplicate_count = max(0, len([code for code in normalized_codes if code]) - len(unique_codes))
    if code and is_no_observation_response(code, message):
        source_status = "no_observation"
        observation_state = "empty_pending_check"
        verification_required = True
        # Choice uses 10000009 for both a legitimate empty board and a
        # transient no-data response. Keep the semantic state as
        # ``no_observation`` but retry before confirming an empty result.
        retryable = True
    elif code:
        retryable = is_retryable_response(code, message)
        source_status = "retryable_error" if retryable else "source_failed"
        observation_state = source_status
        verification_required = False
    elif not values:
        source_status = "no_observation"
        observation_state = "empty_pending_check"
        verification_required = True
        retryable = True
    elif not pairs:
        source_status = "response_invalid"
        observation_state = "response_invalid"
        verification_required = False
        retryable = False
    else:
        source_status = "ok"
        observation_state = "members_observed"
        verification_required = False
        retryable = False

    if source_status == "ok":
        if usable_codes and (unmatched_codes or malformed_count or duplicate_count or excluded_codes):
            mapping_status = "partial"
        elif usable_codes:
            mapping_status = "complete"
        elif unmatched_codes:
            mapping_status = "unmatched"
        else:
            mapping_status = "not_applicable"
        materialization_status = "partial" if usable_codes and mapping_status != "complete" else (
            "ready" if usable_codes else "not_ready"
        )
    else:
        mapping_status = "not_applicable" if source_status == "no_observation" else "unresolved"
        materialization_status = "not_ready"

    return {
        "source_status": source_status,
        "observation_state": observation_state,
        "verification_required": verification_required,
        "verification_state": "pending" if verification_required else "not_required",
        "retryable": retryable,
        "timeout_observed": is_timeout_response(code, message),
        "mapping_status": mapping_status,
        "materialization_status": materialization_status,
        "raw_member_count": len(values) // 2,
        "parsed_member_count": len(pairs),
        "valid_code_count": len([code for code in normalized_codes if code]),
        "unique_code_count": len(unique_codes),
        "eligible_member_count": len(eligible_codes),
        "usable_member_count": len(usable_codes),
        "malformed_count": malformed_count,
        "duplicate_count": duplicate_count,
        "unmatched_codes": unmatched_codes,
        "excluded_codes": excluded_codes,
        "member_name_by_code": {
            normalize_choice_stock_code(pair["choice_code"]): pair["choice_name"]
            for pair in pairs
            if normalize_choice_stock_code(pair["choice_code"])
        },
    }


def legacy_fact_status(classification: dict[str, Any]) -> str:
    """Map the new decision into the existing import result vocabulary."""

    source_status = str(classification.get("source_status") or "")
    if source_status == "no_observation":
        return "empty"
    if source_status in {"retryable_error", "source_failed", "response_invalid"}:
        return "failed"
    if classification.get("materialization_status") == "partial":
        return "partial"
    return "verified"
