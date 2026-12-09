"""Consume object-level work; freeze valid decisions, never provider failures."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.evidence.repository import EVIDENCE_RELATION_TYPES
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router
from app.news_policy.evidence_source import find_news_evidence_id, upsert_news_evidence
from app.news_policy.confirmation import confirmation_reason
from app.news_policy.matching_queue import iter_matching_work
from app.news_policy.matching_repository import MATCH_RESULTS, claim_match, complete_scope, record_match


MAX_ATTEMPTS = 3
TARGETS_PER_REQUEST = 20
SCREEN_TARGETS_PER_REQUEST = 40
STOP_ERRORS = {"rate_limited", "account_unavailable", "authentication_failed"}
DECISION_FIELDS = {"target_type", "target_id", "result", "reason", "quote", "relation_type", "confidence"}


def validate_decisions(
    content: str, *, targets: list[dict[str, Any]], article_text: str, truncated: bool = False,
    screening: bool = False,
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[tuple[str, str], str]]:
    """A missing target is a failed answer, not an implicit negative decision."""
    expected = {(obj["target_type"], obj["target_id"]) for obj in targets}
    # Strip presentation only; never extract JSON from prose or repair decisions.
    if isinstance(content, str):
        fenced = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n```\s*", content, flags=re.DOTALL)
        if fenced:
            content = fenced.group(1)
    try:
        payload = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return {}, dict.fromkeys(expected, "json_invalid")
    if not isinstance(payload, dict) or set(payload) != {"decisions"} or not isinstance(payload["decisions"], list):
        return {}, dict.fromkeys(expected, "decisions_shape_invalid")
    raw_by_target: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in payload["decisions"]:
        if not isinstance(item, dict) or not isinstance(item.get("target_type"), str) or not isinstance(item.get("target_id"), str):
            return {}, dict.fromkeys(expected, "target_invalid")
        key = item["target_type"], item["target_id"]
        if key not in expected:
            return {}, dict.fromkeys(expected, "target_invalid")
        raw_by_target.setdefault(key, []).append(item)
    valid, errors = {}, {}
    for key in expected:
        answers = raw_by_target.get(key, [])
        if len(answers) != 1:
            errors[key] = "target_missing" if not answers else "target_duplicated"
            continue
        answer = answers[0]
        result, confidence = answer.get("result"), answer.get("confidence")
        allowed_results = {"no_relation", "needs_detail"} if screening else MATCH_RESULTS
        if set(answer) != DECISION_FIELDS or not isinstance(result, str) or result not in allowed_results:
            errors[key] = "decision_shape_invalid"
        elif not isinstance(answer.get("reason"), str) or not answer["reason"].strip():
            errors[key] = "reason_missing"
        elif isinstance(confidence, bool) or not isinstance(confidence, (float, int)) or not 0 <= confidence <= 1 or not math.isfinite(confidence):
            errors[key] = "confidence_invalid"
        elif result in {"no_relation", "insufficient_text", "needs_detail"}:
            if answer.get("quote") is not None or answer.get("relation_type") is not None:
                errors[key] = "negative_relation_fields_invalid"
            elif result == "no_relation" and truncated:
                errors[key] = "negative_on_truncated_text"
            else:
                valid[key] = answer
        else:
            quote, kind = answer.get("quote"), answer.get("relation_type")
            if not isinstance(quote, str) or not quote.strip() or len(quote) > 160 or quote not in article_text:
                errors[key] = "quote_invalid"
            elif not isinstance(kind, str) or kind not in EVIDENCE_RELATION_TYPES:
                errors[key] = "relation_type_invalid"
            else:
                valid[key] = answer
    return valid, errors


def process_matching_work(
    *, scopes: dict[str, list[dict[str, Any]]], cutoff_at: str, source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    """Backend entry point with grounded confirmation and frozen decisions.

    Large pending sets receive cheap explicit screening, then grounded detail
    only for undecided objects. There is no daily total cap. Both phases share
    one owned attempt; successful objects are excluded before model calls.
    """
    scopes = deepcopy(scopes)
    work = iter_matching_work(scopes=scopes, cutoff_at=cutoff_at, source_cutoff_at=source_cutoff_at)
    contract = get_prompt_contract("news_object_match_v1")
    counts: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    router = None
    stop_reason = ""
    owner = uuid4().hex

    def request(payload: dict[str, Any], targets: list[dict[str, Any]], phase: str):
        nonlocal router, stop_reason
        target_keys = {(obj["target_type"], obj["target_id"]) for obj in targets}
        domain_context = {}
        for objects in scopes.values():
            if any((obj["target_type"], obj["target_id"]) in target_keys for obj in objects):
                for obj in objects:
                    if obj["target_type"] == "domain":
                        domain_context[obj["target_id"]] = obj
        payload = {**payload, "targets": targets, "phase": phase,
                   "domain_context": list(domain_context.values()),
                   "attempt": [item for item in payload["attempt"]
                               if (item["target_type"], item["target_id"]) in target_keys]}
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        input_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        Task, build_router, _ = load_shared_router()
        task = Task(task_type=contract.task_type, messages=[
            {"role": "system", "content": contract.system_prompt}, {"role": "user", "content": encoded}],
            temperature=contract.model["temperature"], max_tokens=contract.model["max_tokens"],
            prompt_version=contract.prompt_version, schema_version=contract.schema_version,
            metadata={"surface": "news_object_matching", "response_format": {"type": "json_object"}})
        counts["llm_call_count"] += 1
        try:
            if router is None:
                router = build_router()
            response = router.run_task(task)
        except Exception as exc:
            response = {"status": "failed", "error_category": "provider_error", "error_text": str(exc)}
        run_id = response.get("run_id")
        if response.get("status") == "success" and isinstance(run_id, int) and not isinstance(run_id, bool) and run_id > 0:
            valid, errors = validate_decisions(response.get("content"), targets=targets,
                article_text=payload["evidence"]["text"], truncated=payload["evidence"]["text_truncated"],
                screening=phase == "screen")
        else:
            category = str(response.get("error_category") or "task_run_missing")
            valid, errors = {}, {(obj["target_type"], obj["target_id"]): category for obj in targets}
            if category in STOP_ERRORS:
                stop_reason = category
        return valid, errors, response, input_hash

    for job in work:
        article = job["article"]
        counts["source_record_count"] += 1
        full_text = "\n".join(str(article.get(key) or "").strip() for key in ("title", "summary", "content"))
        text = full_text[:contract.max_text_chars]
        truncated = len(full_text) > len(text)
        text_level = "full_text" if article.get("content") else "summary" if article.get("summary") else "title"
        pending = sorted(job["pending_targets"], key=lambda obj: obj["target_type"] != "domain")
        batch_size = SCREEN_TARGETS_PER_REQUEST if len(pending) > TARGETS_PER_REQUEST else TARGETS_PER_REQUEST
        for start in range(0, len(pending), batch_size):
            targets, attempts = [], {}
            for obj in pending[start:start + batch_size]:
                key = obj["target_type"], obj["target_id"]
                claim_hash = hashlib.sha256(json.dumps(
                    {"text": full_text, "object": obj}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                claim = claim_match(news_id=article["news_id"], target_type=key[0], target_id=key[1],
                                    owner=owner, input_hash=claim_hash, text_level=text_level,
                                    prompt_version=contract.prompt_version, schema_version=contract.schema_version,
                                    max_attempts=MAX_ATTEMPTS)
                if claim["changed"]:
                    counts["match_write_count"] += 1
                if not claim["claimed"]:
                    counts[claim["reason"] + "_count"] += 1
                    continue
                targets.append(obj)
                attempts[key] = int(claim["match"]["attempt_count"])
            if not targets:
                continue
            payload = {
                "evidence": {"news_id": article["news_id"], "text": text, "text_level": text_level,
                             "text_truncated": truncated, "published_at": article.get("published_at"),
                             "first_seen_at": article["first_seen_at"]},
                "targets": targets, "cutoff_at": job["cutoff_at"],
                "source_cutoff_at": job["source_cutoff_at"],
                # Change failed request payloads so an invalid cached answer is not replayed forever.
                "attempt": [{"target_type": obj["target_type"], "target_id": obj["target_id"],
                             "number": attempts[(obj["target_type"], obj["target_id"])]} for obj in targets],
            }
            screen = len(targets) > TARGETS_PER_REQUEST
            valid, errors, response, input_hash = request(payload, targets, "screen" if screen else "detail")
            provenance = {(obj["target_type"], obj["target_id"]): (response, input_hash) for obj in targets}
            if screen:
                detail_targets = [obj for obj in targets
                                  if valid.get((obj["target_type"], obj["target_id"]), {}).get("result") == "needs_detail"]
                valid = {key: item for key, item in valid.items() if item["result"] == "no_relation"}
                counts["screened_negative_count"] += len(valid)
                counts["deep_target_count"] += len(detail_targets)
                for offset in range(0, len(detail_targets), TARGETS_PER_REQUEST):
                    group = detail_targets[offset:offset + TARGETS_PER_REQUEST]
                    if stop_reason:
                        errors.update({(obj["target_type"], obj["target_id"]): stop_reason for obj in group})
                        continue
                    deep_valid, deep_errors, deep_response, deep_hash = request(payload, group, "detail")
                    valid.update(deep_valid)
                    errors.update(deep_errors)
                    provenance.update({(obj["target_type"], obj["target_id"]): (deep_response, deep_hash) for obj in group})
            for obj in targets:
                key = obj["target_type"], obj["target_id"]
                response, input_hash = provenance[key]
                run_id = response.get("run_id")
                decision = valid.get(key)
                relation_data = None
                if decision and decision["result"] in {"direct", "indirect", "background"}:
                    try:
                        relation_date = job["cutoff_at"][:10]
                        evidence_id = find_news_evidence_id(article) or upsert_news_evidence(
                            article, relation_date=relation_date)
                        relation_data = dict(
                            evidence_id=evidence_id, target_type=key[0], target_id=key[1],
                            relation_type=decision["relation_type"], match_method="llm_proposal",
                            matched_terms=[decision["quote"]], confidence=decision["confidence"],
                            valid_from=relation_date, task_run_id=run_id)
                    except (ValueError, OSError, TypeError, sqlite3.Error) as exc:
                        errors[key] = f"relation_write_rejected:{exc}"
                        decision = None
                error = errors.get(key)
                values = dict(news_id=article["news_id"], target_type=key[0], target_id=key[1],
                              input_hash=input_hash, text_level=text_level, model=str(response.get("model") or ""),
                              prompt_version=contract.prompt_version, schema_version=contract.schema_version,
                              task_id=str(run_id) if run_id else None, claim_owner=owner)
                try:
                    confirmed_reason = confirmation_reason(
                        decision, obj, text_level=text_level, truncated=truncated,
                        published_at=article.get("published_at"),
                    ) if decision and relation_data else None
                    saved = record_match(**values, error=error,
                                 match_result=decision["result"] if decision else None,
                                 relation_data=relation_data,
                                 confirmation_reason=confirmed_reason,
                                 decided_at=datetime.now(timezone.utc).isoformat() if decision else None)
                    if relation_data:
                        counts["auto_confirmed_count" if saved["auto_confirmed"] else "candidate_relation_count"] += 1
                except (ValueError, OSError, TypeError, sqlite3.Error) as exc:
                    if str(exc) == "Matching claim is no longer owned":
                        counts["claim_lost_count"] += 1
                        continue
                    error = f"relation_write_rejected:{exc}"
                    try:
                        record_match(**values, error=error)
                    except ValueError as claim_error:
                        if str(claim_error) != "Matching claim is no longer owned":
                            raise
                        counts["claim_lost_count"] += 1
                        continue
                if error:
                    failures[error.split(":", 1)[0]] += 1
                    counts["failed_decision_count"] += 1
                else:
                    counts["successful_decision_count"] += 1
                    counts[decision["result"] + "_count"] += 1
            if stop_reason:
                break
        for scope_id in job["pending_scopes"]:
            targets = [(obj["target_type"], obj["target_id"]) for obj in scopes[scope_id]]
            try:
                complete_scope(news_id=article["news_id"], scope_id=scope_id, targets=targets,
                               screening_method="explicit_llm_object_decisions", screening_version=contract.schema_version)
                counts["completed_scope_count"] += 1
            except ValueError:
                counts["incomplete_scope_count"] += 1
        if stop_reason:
            break
    partial = bool(counts["failed_decision_count"] or counts["retry_exhausted_count"] or
                   counts["incomplete_scope_count"] or counts["in_progress_count"] or
                   counts["claim_lost_count"] or stop_reason)
    return {"status": "partial" if partial else "succeeded", "quality_status": "partial" if partial else "passed",
            "cutoff_at": cutoff_at, "source_cutoff_at": source_cutoff_at or cutoff_at,
            "counts": dict(counts), "failure_reasons": dict(failures),
            "batch_stop_reason": stop_reason,
            "writes_performed": bool(counts["match_write_count"] or counts["completed_scope_count"]),
            "formal_score_impact": False}
