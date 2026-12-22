from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.llm.runtime import friendly_error, load_shared_router
from app.market_discovery.candidate_chain_builder import assess_candidate_chain
from app.market_discovery.candidates import get_candidate_draft
from app.market_discovery.candidate_validation import validate_candidate, validate_candidate_payload


COLLABORATION_RULE_VERSION = "candidate_collaboration_rule_v1"
MAX_USER_MESSAGE_CHARS = 32000
MAX_CONVERSATION_MESSAGES = 30
MAX_CONVERSATION_CHARS = 160000
GOVERNANCE_ACTIONS = {"approve", "reject", "keep"}
EDITABLE_STATUSES = {"draft", "in_review"}
IMMUTABLE_CANDIDATE_KEYS = {
    "source_snapshot_ids",
    "source_sectors",
    "scores",
    "diffusion_view",
    "related_stock_codes",
    "stock_intersection_codes",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "") if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _candidate_payload(candidate: dict[str, Any]) -> dict[str, Any]:
    value = candidate.get("candidate")
    return value if isinstance(value, dict) else {}


def _candidate_status(candidate: dict[str, Any]) -> str:
    return _text(candidate.get("status")) or "draft"


def _candidate_requires_chain_repair(candidate: dict[str, Any]) -> bool:
    payload = _candidate_payload(candidate)
    proposed_chain = payload.get("proposed_chain")
    return not isinstance(proposed_chain, dict) or not isinstance(proposed_chain.get("layers"), list)


def _load_messages(candidate_id: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT message_id, candidate_id, turn_no, role, content, created_at
            FROM market_discovery_candidate_message_v2
            WHERE candidate_id=?
            ORDER BY turn_no
            """,
            (candidate_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _load_revisions(candidate_id: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT revision_id, candidate_id, revision_no, source,
                   candidate_json, validation_json, created_at
            FROM market_discovery_candidate_revision_v2
            WHERE candidate_id=?
            ORDER BY revision_no DESC
            """,
            (candidate_id,),
        ).fetchall()
    finally:
        conn.close()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["candidate"] = _json_load(item.pop("candidate_json", "{}"), {})
        item["validation"] = _json_load(item.pop("validation_json", "{}"), {})
        result.append(item)
    return result


def _load_governance_events(candidate_id: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT event_id, candidate_id, action, from_status,
                   to_status, revision_id, reason, created_at
            FROM candidate_governance_event_v2
            WHERE candidate_id=?
            ORDER BY created_at DESC
            """,
            (candidate_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def get_candidate_collaboration(candidate_id: str) -> dict[str, Any] | None:
    candidate = get_candidate_draft(candidate_id)
    if candidate is None:
        return None
    validation = validate_candidate(candidate_id)
    revision_diffs = validation.get("revision_diffs", []) if isinstance(validation, dict) else []
    if isinstance(validation, dict):
        validation = {key: value for key, value in validation.items() if key != "revision_diffs"}
    return {
        "candidate": candidate,
        "messages": _load_messages(candidate_id),
        "revisions": _load_revisions(candidate_id),
        "governance_events": _load_governance_events(candidate_id),
        "validation": validation,
        "revision_diffs": revision_diffs,
        "collaboration_rule_version": COLLABORATION_RULE_VERSION,
    }


def _conversation_for_llm(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    remaining = MAX_CONVERSATION_CHARS
    for item in messages[-MAX_CONVERSATION_MESSAGES:]:
        role = _text(item.get("role")).lower()
        content = _text(item.get("content"))
        if role not in {"user", "assistant"} or not content or remaining <= 0:
            continue
        content = content[:remaining]
        result.append({"role": role, "content": content})
        remaining -= len(content)
    return result


def _load_json_extractor():
    from pathlib import Path

    project_root = Path(__file__).resolve().parents[4]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response

    return extract_json_from_response


def _build_llm_messages(candidate: dict[str, Any], history: list[dict[str, str]], user_message: str) -> list[dict[str, str]]:
    payload = _candidate_payload(candidate)
    evidence = candidate.get("evidence") if isinstance(candidate.get("evidence"), dict) else {}
    validation = candidate.get("validation") if isinstance(candidate.get("validation"), dict) else {}
    system = """你是 Serendipity V2 的反向发现候选协同助手。
你的任务是根据已有市场异动候选、点时证据和用户意见，提出可审阅的候选结构修订。
严格规则：
1. 只修改候选结构表达，不创建正式领域、题材、研究事件，不声称已经保存。
2. 不得编造股票、价格、资金、新闻、政策或产业事实；无法确认的内容放入 unknowns 或 proposed_hypotheses。
3. 必须保留 source_snapshot_ids、source_sectors、scores、diffusion_view、related_stock_codes 和 stock_intersection_codes 原值。
4. future_data_used 必须为 false。
5. 只输出一个 JSON 对象，不要 Markdown 解释，不要输出买卖、目标价或仓位建议。
6. 如果当前候选缺少 proposed_chain.layers，或用户要求进入正式配置，必须补充完整的 proposed_chain；它必须包含 chain_name、root_product 和 layers。layers 只能是层级对象数组，每项包含整数 layer、name、nodes，节点只能放在对应 nodes 数组中，禁止扁平节点数组和顶层 nodes；至少包含 layer 0 全局主线、layer 1 一级子产业链、layer 2 关键细分环节。每个节点必须有稳定 id、name 和合法 parent；细分环节必须声明 mapping_scope。
7. mapping_scope 只能是 a_share、overseas_reference、non_a_share_reference 三个值之一。a_share 节点的 stocks.a_share 与 a_share_tickers 必须是等长数组；参考节点不得填写 A 股数组，参考证据写入 international_mapping、stocks.overseas、stocks.non_a_share 或 key_suppliers。
8. A 股代码和公司名只能使用已有证据；无法确认的节点保留合法 mapping_scope 并写入 unknowns，不得猜测、估算或填写 reference_only 等非标准值。正式配置门槛由系统根据真实数据再次计算。只输出一个 JSON 对象，不要 Markdown 解释。
JSON 至少包含 candidate_type、candidate_name、source_snapshot_ids、unknowns 和 proposed_chain。"""
    context = (
        "当前候选结构：\n"
        f"{_json(payload)}\n"
        "已有证据：\n"
        f"{_json(evidence)}\n"
        "当前校验：\n"
        f"{_json(validation)}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "system", "content": context},
        *history,
        {"role": "user", "content": user_message},
    ]


def _validate_revision(
    candidate: dict[str, Any],
    proposed: Any,
) -> tuple[dict[str, Any] | None, dict[str, Any], str | None]:
    if not isinstance(proposed, dict):
        return None, {"status": "blocked", "reason": "llm_output_not_object"}, "LLM 返回必须是 JSON 对象。"
    original = _candidate_payload(candidate)
    source_ids = sorted({_text(item) for item in original.get("source_snapshot_ids") or [] if _text(item)})
    proposed_ids = sorted({_text(item) for item in proposed.get("source_snapshot_ids") or [] if _text(item)})
    candidate_type = _text(proposed.get("candidate_type"))
    candidate_name = _text(proposed.get("candidate_name"))
    if candidate_type not in {"candidate_theme", "candidate_chain", "candidate_domain"}:
        return None, {"status": "blocked", "reason": "candidate_type_invalid"}, "LLM 返回的 candidate_type 不合法。"
    if not candidate_name:
        return None, {"status": "blocked", "reason": "candidate_name_missing"}, "LLM 返回缺少 candidate_name。"
    if proposed_ids != source_ids:
        return None, {"status": "blocked", "reason": "source_snapshot_ids_changed"}, "LLM 不得修改来源快照 ID。"
    if bool(proposed.get("future_data_used")):
        return None, {"status": "blocked", "reason": "future_data_used"}, "LLM 返回声明使用未来数据，拒绝保存。"
    revised = dict(proposed)
    for key in IMMUTABLE_CANDIDATE_KEYS:
        if key in original:
            revised[key] = original[key]
        else:
            revised.pop(key, None)
    revised["source_snapshot_ids"] = source_ids
    revised["future_data_used"] = False
    revised["revision_source"] = "llm"
    proposed_chain = revised.get("proposed_chain")
    if isinstance(proposed_chain, dict):
        revised["proposed_chain"] = dict(proposed_chain)
        revised["proposed_chain"]["domain_id"] = f"reverse_{re.sub(r'[^a-z0-9]+', '_', _text(candidate.get('candidate_id')).lower()).strip('_')}"[:64]
        revised["proposed_chain"]["chain_id"] = revised["proposed_chain"]["domain_id"]
    validation = {
        "status": "passed",
        "rule_version": COLLABORATION_RULE_VERSION,
        "source_snapshot_ids_preserved": True,
        "computed_evidence_preserved": True,
        "future_data_used": False,
    }
    return revised, validation, None


def _record_message(conn: Any, candidate_id: str, role: str, content: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT COALESCE(MAX(turn_no), 0) + 1 AS next_turn FROM market_discovery_candidate_message_v2 WHERE candidate_id=?",
        (candidate_id,),
    ).fetchone()
    turn_no = int(row["next_turn"])
    message_id = f"mcm-{uuid.uuid4().hex}"
    created_at = _now()
    conn.execute(
        """
        INSERT INTO market_discovery_candidate_message_v2
            (message_id, candidate_id, turn_no, role, content, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (message_id, candidate_id, turn_no, role, content, created_at),
    )
    return {
        "message_id": message_id,
        "candidate_id": candidate_id,
        "turn_no": turn_no,
        "role": role,
        "content": content,
        "created_at": created_at,
    }


def _record_initial_revision(conn: Any, candidate: dict[str, Any]) -> None:
    candidate_id = _text(candidate.get("candidate_id"))
    existing = conn.execute(
        "SELECT 1 FROM market_discovery_candidate_revision_v2 WHERE candidate_id=? AND revision_no=0",
        (candidate_id,),
    ).fetchone()
    if existing:
        return
    payload = _candidate_payload(candidate)
    revision_id = f"mcr-{hashlib.sha256(f'{candidate_id}|0|{_json(payload)}'.encode('utf-8')).hexdigest()[:24]}"
    created_at = _now()
    validation = {
        "status": "baseline",
        "rule_version": COLLABORATION_RULE_VERSION,
        "source": "system_initial",
    }
    conn.execute(
        """
        INSERT INTO market_discovery_candidate_revision_v2
            (revision_id, candidate_id, revision_no, source, candidate_json, validation_json, created_at)
        VALUES (?, ?, 0, 'system_initial', ?, ?, ?)
        """,
        (revision_id, candidate_id, _json(payload), _json(validation), created_at),
    )


def _record_revision(conn: Any, candidate: dict[str, Any], revised: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
    candidate_id = _text(candidate.get("candidate_id"))
    _record_initial_revision(conn, candidate)
    row = conn.execute(
        "SELECT COALESCE(MAX(revision_no), 0) + 1 AS next_revision FROM market_discovery_candidate_revision_v2 WHERE candidate_id=?",
        (candidate_id,),
    ).fetchone()
    revision_no = int(row["next_revision"])
    revision_id = f"mcr-{hashlib.sha256(f'{candidate_id}|{revision_no}|{_json(revised)}'.encode('utf-8')).hexdigest()[:24]}"
    created_at = _now()
    conn.execute(
        """
        INSERT INTO market_discovery_candidate_revision_v2
            (revision_id, candidate_id, revision_no, source, candidate_json, validation_json, created_at)
        VALUES (?, ?, ?, 'llm', ?, ?, ?)
        """,
        (revision_id, candidate_id, revision_no, _json(revised), _json(validation), created_at),
    )
    next_status = "in_review" if _candidate_status(candidate) in {"draft", "approved"} else _candidate_status(candidate)
    conn.execute(
        """
        UPDATE market_discovery_candidate_v2
        SET candidate_name=?, candidate_type=?, status=?, candidate_version=?, candidate_json=?, validation_json=?, updated_at=?
        WHERE candidate_id=?
        """,
        (
            _text(revised.get("candidate_name")),
            _text(revised.get("candidate_type")),
            next_status,
            revision_no + 1,
            _json(revised),
            _json(validation),
            created_at,
            candidate_id,
        ),
    )
    return {
        "revision_id": revision_id,
        "candidate_id": candidate_id,
        "revision_no": revision_no,
        "source": "llm",
        "candidate": revised,
        "validation": validation,
        "created_at": created_at,
    }


def run_candidate_chat(candidate_id: str, user_message: str) -> dict[str, Any]:
    candidate = get_candidate_draft(candidate_id)
    if candidate is None:
        raise ValueError("candidate not found")
    candidate_status = _candidate_status(candidate)
    repairable_approved = candidate_status == "approved" and _candidate_requires_chain_repair(candidate)
    if candidate_status not in EDITABLE_STATUSES and not repairable_approved:
        return {
            "status": "blocked",
            "message": "当前候选已完成治理，不能继续修改；请从候选详情进入下一步流程。",
            "writes_performed": False,
        }
    normalized_message = _text(user_message)[:MAX_USER_MESSAGE_CHARS]
    if not normalized_message:
        raise ValueError("user_message is required")
    messages = _load_messages(candidate_id)
    try:
        LLMTask, build_router, _ = load_shared_router()
        extract_json = _load_json_extractor()
    except Exception:
        category = "provider_error"
        return {"status": "error", "error_category": category, "message": friendly_error(category), "writes_performed": False}

    init_db()
    conn = get_conn()
    try:
        user_record = _record_message(conn, candidate_id, "user", normalized_message)
        conn.commit()
    finally:
        conn.close()

    result = build_router().run_task(
        LLMTask(
            task_type="L0a_domain_wizard",
            domain_id=_text(candidate.get("domain_id")) or "__system__",
            messages=_build_llm_messages(candidate, _conversation_for_llm(messages), normalized_message),
            max_tokens=8000,
            metadata={"surface": "v2_market_discovery_candidate", "candidate_id": candidate_id},
        )
    )
    if result.get("status") != "success":
        category = str(result.get("error_category") or "provider_error")
        return {
            "status": "error",
            "error_category": category,
            "message": friendly_error(category),
            "user_message": user_record,
            "writes_performed": True,
        }
    content = _text(result.get("content"))
    if not content:
        return {
            "status": "error",
            "error_category": "empty_response",
            "message": friendly_error("empty_response"),
            "user_message": user_record,
            "writes_performed": True,
        }
    proposed = None
    raw_candidates = [content]
    raw_candidates.extend(re.findall(r"```(?:json|JSON)?\s*\n?(.*?)```", content, re.DOTALL))
    for raw_candidate in raw_candidates:
        try:
            parsed = json.loads(raw_candidate.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and _text(parsed.get("candidate_type")) and isinstance(parsed.get("proposed_chain"), dict):
            proposed = parsed
            break
    if proposed is None:
        try:
            proposed = json.loads(extract_json(content) or "")
        except json.JSONDecodeError:
            proposed = None
        if isinstance(proposed, dict) and isinstance(proposed.get("layers"), list):
            proposed = {
                **_candidate_payload(candidate),
                "proposed_chain": proposed,
            }
    revised, validation, validation_error = _validate_revision(candidate, proposed)
    if revised is None:
        return {
            "status": "blocked",
            "message": validation_error or "LLM 返回未通过结构校验。",
            "validation": validation,
            "user_message": user_record,
            "writes_performed": True,
        }
    structure_validation = validate_candidate_payload(candidate, revised)
    if structure_validation["status"] != "passed":
        return {
            "status": "blocked",
            "message": "LLM 返回未通过候选结构校验。",
            "validation": structure_validation,
            "user_message": user_record,
            "writes_performed": True,
        }
    original_chain_generation = _candidate_payload(candidate).get("chain_generation")
    source_refs = []
    evidence = candidate.get("evidence") if isinstance(candidate.get("evidence"), dict) else {}
    if isinstance(evidence.get("source_refs"), list):
        source_refs = evidence["source_refs"]
    formal_readiness = assess_candidate_chain(
        candidate_id=candidate_id,
        candidate_name=_text(revised.get("candidate_name")),
        trigger_date=_text(candidate.get("trigger_date")),
        proposed_chain=revised["proposed_chain"],
        source_refs=source_refs,
    )
    revised["formal_readiness"] = formal_readiness
    if isinstance(original_chain_generation, dict):
        revised["chain_generation"] = {
            **original_chain_generation,
            "strategy": "llm_review_revision",
        }
    validation = {**validation, "structure_validation": structure_validation}
    validation["formal_readiness"] = formal_readiness
    init_db()
    conn = get_conn()
    try:
        assistant_record = _record_message(conn, candidate_id, "assistant", content)
        revision = _record_revision(conn, candidate, revised, validation)
        conn.execute(
            """
            INSERT INTO candidate_governance_event_v2
                (event_id, candidate_id, action, from_status, to_status, revision_id, reason, created_at)
            VALUES (?, ?, 'revision_created', ?, 'in_review', ?, '', ?)
            """,
            (
                f"cge-{uuid.uuid4().hex}",
                candidate_id,
                _candidate_status(candidate),
                revision["revision_id"],
                revision["created_at"],
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "status": "success",
        "candidate": revised,
        "revision": revision,
        "user_message": user_record,
        "assistant_message": assistant_record,
        "model": str(result.get("model") or ""),
        "key_slot": str(result.get("key_slot") or ""),
        "selection_reason": str(result.get("selection_reason") or ""),
        "caption": f"LLM 来源：{result.get('key_slot') or 'unknown'} | 模型：{result.get('model') or 'unknown'} | 候选协同",
        "writes_performed": True,
    }


def govern_candidate(candidate_id: str, action: str, reason: str = "") -> dict[str, Any]:
    action = _text(action).lower()
    if action not in GOVERNANCE_ACTIONS:
        raise ValueError("unsupported governance action")
    candidate = get_candidate_draft(candidate_id)
    if candidate is None:
        raise ValueError("candidate not found")
    current_status = _candidate_status(candidate)
    if current_status not in EDITABLE_STATUSES:
        return {"status": "blocked", "message": "当前候选已经完成治理，不能重复处理。", "writes_performed": False}
    normalized_reason = _text(reason)[:500]
    if action == "reject" and not normalized_reason:
        raise ValueError("reject reason is required")
    target_status = {"approve": "approved", "reject": "rejected", "keep": "in_review"}[action]
    latest_revision = (_load_revisions(candidate_id) or [{}])[0]
    revision_id = _text(latest_revision.get("revision_id")) or None
    event_key = f"{candidate_id}|{action}|{revision_id or '-'}|{normalized_reason}"
    event_id = f"cge-{hashlib.sha256(event_key.encode('utf-8')).hexdigest()[:24]}"
    now = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE market_discovery_candidate_v2 SET status=?, updated_at=? WHERE candidate_id=?",
            (target_status, now, candidate_id),
        )
        conn.execute(
            """
            INSERT INTO candidate_governance_event_v2
                (event_id, candidate_id, action, from_status, to_status, revision_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id) DO UPDATE SET
                to_status=excluded.to_status,
                reason=excluded.reason,
                created_at=excluded.created_at
            """,
            (event_id, candidate_id, action, current_status, target_status, revision_id, normalized_reason, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "status": "success",
        "candidate_id": candidate_id,
        "action": action,
        "from_status": current_status,
        "to_status": target_status,
        "revision_id": revision_id,
        "reason": normalized_reason,
        "event_id": event_id,
        "writes_performed": True,
    }


__all__ = ["get_candidate_collaboration", "govern_candidate", "run_candidate_chat"]
