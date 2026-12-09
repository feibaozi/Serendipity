"""Fixed-catalog Choice traversal with bounded, deterministic resolution."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.market_universe.choice_sector_import import build_choice_sector_facts
from app.market_universe.choice_sector_policy import is_timeout_response


FetchResult = tuple[list[Any], int, str | None]
DEFAULT_RETRY_DELAY_SECONDS = 0.15
MAX_RETRIES = 3


def select_control_records(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Select one deterministic control board for each catalog kind."""

    selected: list[dict[str, Any]] = []
    kinds: set[str] = set()
    for record in sorted(records, key=lambda item: str(item.get("board_code") or "")):
        kind = str(record.get("kind") or "unknown")
        if kind in kinds:
            continue
        selected.append(record)
        kinds.add(kind)
    return selected


def _fetch_fact(
    record: dict[str, Any],
    trade_date: str,
    fetch: Callable[[dict[str, Any], str], FetchResult],
    stock_master: dict[str, dict[str, Any]],
    *,
    max_retries: int,
    retry_delay_seconds: float,
) -> dict[str, Any]:
    attempts = 0
    fact: dict[str, Any] | None = None
    while attempts <= max_retries:
        attempts += 1
        try:
            raw_members, error_code, error_message = fetch(record, trade_date)
        except Exception as exc:  # isolate one board/date from the whole run
            raw_members, error_code, error_message = [], 599, f"connection exception: {exc}"
        fact = build_choice_sector_facts(
            record,
            trade_date=trade_date,
            raw_members=list(raw_members or []),
            error_code=int(error_code or 0),
            error_message=error_message,
            stock_master=stock_master,
        )
        fact["attempt_count"] = attempts
        fact["timeout_observed"] = is_timeout_response(error_code, error_message)
        if not fact["retryable"]:
            break
        if attempts <= max_retries and retry_delay_seconds > 0:
            time.sleep(min(1.5, retry_delay_seconds * (2 ** (attempts - 1))))
    if fact is None:  # pragma: no cover - loop always executes once
        raise RuntimeError("Choice fact creation failed")
    return fact


def run_choice_sector_traversal(
    records: list[dict[str, Any]],
    dates: list[str],
    *,
    fetch: Callable[[dict[str, Any], str], FetchResult],
    stock_master: dict[str, dict[str, Any]],
    max_retries: int = 2,
    request_workers: int = 1,
    retry_delay_seconds: float = DEFAULT_RETRY_DELAY_SECONDS,
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], str], dict[str, Any]]:
    """Traverse the fixed catalog and return facts, empty confirmations and a summary.

    A valid member response from any board establishes that Choice is
    responding for the target date.  The control boards are fetched first as a
    fast probe, but they are not treated as the only source of truth: a control
    board can legitimately be empty while another fixed-catalog board returns
    members. Explicit no-observation codes are then accepted as confirmed empty
    observations; ambiguous empty success responses are retried first.
    """

    if not records:
        raise ValueError("Choice traversal requires at least one catalog record")
    if not dates:
        raise ValueError("Choice traversal requires at least one trading date")
    if max_retries < 0 or max_retries > MAX_RETRIES:
        raise ValueError(f"max_retries must be between 0 and {MAX_RETRIES}")
    if request_workers not in {1, 2}:
        raise ValueError("request_workers must be 1 or 2")
    if retry_delay_seconds < 0:
        raise ValueError("retry_delay_seconds must be non-negative")

    controls = select_control_records(records)
    facts: list[dict[str, Any]] = []
    verification_overrides: dict[tuple[str, str], str] = {}
    cache: dict[tuple[str, str], dict[str, Any]] = {}
    control_health_by_date: dict[str, bool] = {}
    executor = ThreadPoolExecutor(max_workers=request_workers) if request_workers == 2 else None

    def resolve_facts(
        records_to_fetch: list[dict[str, Any]],
        trade_date: str,
    ) -> list[dict[str, Any]]:
        def resolve(record: dict[str, Any]) -> dict[str, Any]:
            return _fetch_fact(
                record,
                trade_date,
                fetch,
                stock_master,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
            )

        if executor is None:
            return [resolve(record) for record in records_to_fetch]
        return list(executor.map(resolve, records_to_fetch))

    try:
        for trade_date in dates:
            control_facts = resolve_facts(controls, trade_date)
            control_health_by_date[trade_date] = any(
                fact["source_status"] == "ok" for fact in control_facts
            )
            for fact in control_facts:
                cache[(str(fact["sector_code"]), str(fact["as_of_date"]))] = fact

            uncached_records = [
                record
                for record in records
                if (str(record.get("board_code") or ""), trade_date) not in cache
            ]
            for record, fact in zip(
                uncached_records,
                resolve_facts(uncached_records, trade_date),
                strict=True,
            ):
                cache[(str(record.get("board_code") or ""), trade_date)] = fact

            date_facts = []
            for record in records:
                key = (str(record.get("board_code") or ""), trade_date)
                fact = cache.get(key)
                if fact is None:
                    raise RuntimeError(f"Choice traversal missing fact for {key}")
                date_facts.append(fact)
            facts.extend(date_facts)

            date_source_health = any(fact["source_status"] == "ok" for fact in date_facts)
            for fact in date_facts:
                key = (str(fact.get("sector_code")), str(fact.get("as_of_date")))
                if (
                    fact["source_status"] == "no_observation"
                    and date_source_health
                    and (
                        not fact["retryable"]
                        or int(fact.get("attempt_count") or 1) > max_retries
                    )
                ):
                    verification_overrides[key] = "confirmed"
    finally:
        if executor is not None:
            executor.shutdown(wait=True)

    source_status_counts: dict[str, int] = {}
    observation_counts: dict[str, int] = {}
    materialization_counts: dict[str, int] = {}
    for fact in facts:
        for bucket, field in (
            (source_status_counts, "source_status"),
            (observation_counts, "observation_state"),
            (materialization_counts, "materialization_status"),
        ):
            value = str(fact.get(field) or "unknown")
            bucket[value] = bucket.get(value, 0) + 1
    confirmed_empty_count = len(verification_overrides)
    unresolved_empty_count = sum(
        1
        for fact in facts
        if fact.get("source_status") == "no_observation"
        and (str(fact.get("sector_code")), str(fact.get("as_of_date")))
        not in verification_overrides
    )
    unresolved_failure_count = sum(
        1
        for fact in facts
        if fact.get("source_status") in {"retryable_error", "source_failed", "response_invalid"}
    )
    timeout_count = sum(1 for fact in facts if fact.get("timeout_observed"))
    all_dates_have_source_health = all(
        any(
            fact["source_status"] == "ok"
            for fact in facts
            if str(fact.get("as_of_date")) == trade_date
        )
        for trade_date in dates
    )
    if not all_dates_have_source_health:
        overall_status = "blocked"
    elif unresolved_failure_count or unresolved_empty_count:
        overall_status = "degraded"
    else:
        overall_status = "passed"
    summary = {
        "catalog_count": len(records),
        "date_count": len(dates),
        "request_count": len(facts),
        "control_count": len(controls),
        "control_health_by_date": control_health_by_date,
        "source_status_counts": source_status_counts,
        "observation_state_counts": observation_counts,
        "materialization_status_counts": materialization_counts,
        "confirmed_empty_count": confirmed_empty_count,
        "unresolved_empty_count": unresolved_empty_count,
        "unresolved_failure_count": unresolved_failure_count,
        "timeout_count": timeout_count,
        "max_retries": max_retries,
        "max_attempts_per_request": max_retries + 1,
        "overall_status": overall_status,
    }
    return facts, verification_overrides, summary
