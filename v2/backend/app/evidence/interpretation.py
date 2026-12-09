from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.eligibility import NEWS_MATCH_JOIN, impact_eligibility_sql, evidence_cutoffs, evidence_timestamp, register_evidence_time_functions
from app.evidence.repository import get_evidence_relation_context, list_evidence_relation_review_history
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router


INTERPRETATION_TASK = "impact_mechanism_v1"
PROMPT_VERSION = "impact_mechanism_v4"
SCHEMA_VERSION = "impact_mechanism_schema_v2"
MAX_SOURCE_CHARS = 18000
_CODE_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_DIRECTION_VALUES = {"positive", "negative", "neutral", "mixed", "uncertain"}
_HORIZON_VALUES = {"short", "medium", "long", "uncertain"}
_STAGE_VALUES = {
    "demand",
    "supply",
    "price",
    "profit",
    "competition",
    "policy",
    "technology",
    "capital",
    "overseas",
    "risk",
    "unknown",
}
_QUALITY_VALUES = {"high", "medium", "low", "unknown"}
_FORBIDDEN_KEYS = {"final_investment_score", "buy", "sell", "position", "trade_action"}


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value: Any) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, limit: int = 1200) -> str:
    return str(value or "").strip()[:limit]


def _list(value: Any, limit: int = 8) -> list[Any]:
    return list(value)[:limit] if isinstance(value, list) else []


def _bounded_confidence(value: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def _required_confidence(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a finite number between 0 and 1")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a finite number between 0 and 1") from exc
    if not math.isfinite(number) or number < 0 or number > 1:
        raise ValueError(f"{field_name} must be a finite number between 0 and 1")
    return number


def _required_as_of(value: Any) -> str:
    text = str(value or "").strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("as_of must be a valid YYYY-MM-DD date") from exc
    if parsed.isoformat() != text:
        raise ValueError("as_of must be a valid YYYY-MM-DD date")
    latest_allowed = date.today()
    if parsed > latest_allowed:
        raise ValueError(
            f"as_of cannot be in the future; latest_allowed_date={latest_allowed.isoformat()}"
        )
    return text


def _required_event_date(value: Any) -> str:
    text = str(value or "").strip()[:10]
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("evidence event date must be a valid YYYY-MM-DD date") from exc
    return parsed.isoformat()


def _validate_temporal_cutoff(as_of: str, available_at: Any) -> str:
    normalized_available_date = _required_event_date(available_at)
    if normalized_available_date > as_of:
        raise ValueError(
            f"as_of {as_of} is before evidence availability date {normalized_available_date}; future evidence is not eligible"
        )
    return normalized_available_date


def _parse_json(content: str) -> dict[str, Any]:
    text = str(content or "").strip()
    text = _CODE_FENCE.sub("", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("LLM response does not contain a JSON object")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM response is not valid JSON: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError("LLM response must be a JSON object")
    return value


def _reject_forbidden_keys(value: Any) -> None:
    if isinstance(value, dict):
        forbidden = _FORBIDDEN_KEYS.intersection(str(key) for key in value)
        if forbidden:
            raise ValueError(f"LLM response contains forbidden investment fields: {', '.join(sorted(forbidden))}")
        for item in value.values():
            _reject_forbidden_keys(item)
    elif isinstance(value, list):
        for item in value:
            _reject_forbidden_keys(item)


def _normalize_fact(item: Any, evidence_id: str, source_passages: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(item, dict) or set(item) != {"quote", "evidence_ids"}:
        raise ValueError("confirmed_facts items require only quote and evidence_ids")
    quote = item["quote"]
    if not isinstance(quote, str) or not quote.strip() or len(quote) > 500:
        raise ValueError("confirmed_facts quote must be non-empty and at most 500 characters")
    if item["evidence_ids"] != [evidence_id]:
        raise ValueError("confirmed_facts must cite exactly the input evidence_id")
    if not any(quote in passage for passage in source_passages):
        raise ValueError("confirmed_facts quote must occur in one source field, without stitching")
    return {"statement": quote, "evidence_ids": [evidence_id], "quote": quote}


def _normalize_hypothesis(item: Any, evidence_ids: list[str]) -> dict[str, Any]:
    if isinstance(item, str):
        item = {"statement": item}
    if not isinstance(item, dict):
        return {"stage": "unknown", "statement": "", "evidence_ids": [], "confidence": 0.0, "hypothesis": True}
    stage = str(item.get("stage") or item.get("transmission_stage") or "unknown").strip().lower()
    if stage not in _STAGE_VALUES:
        stage = "unknown"
    refs = [str(value).strip() for value in _list(item.get("evidence_ids"), 8) if str(value).strip() in evidence_ids]
    return {
        "stage": stage,
        "statement": _text(item.get("statement")),
        "evidence_ids": refs or evidence_ids,
        "confidence": _bounded_confidence(item.get("confidence")),
        "hypothesis": True,
    }


def _normalize_risk(item: Any, evidence_ids: list[str]) -> dict[str, Any]:
    if isinstance(item, str):
        item = {"statement": item}
    if not isinstance(item, dict):
        return {"statement": "", "evidence_ids": []}
    refs = [str(value).strip() for value in _list(item.get("evidence_ids"), 8) if str(value).strip() in evidence_ids]
    return {"statement": _text(item.get("statement")), "evidence_ids": refs}


def _normalize_effect(item: Any, evidence_ids: list[str], relation: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(item, dict):
        return {}
    direction = str(item.get("direction") or "uncertain").strip().lower()
    if direction not in _DIRECTION_VALUES:
        direction = "uncertain"
    stage = str(item.get("transmission_stage") or item.get("stage") or "unknown").strip().lower()
    if stage not in _STAGE_VALUES:
        stage = "unknown"
    horizon = str(item.get("time_horizon") or "uncertain").strip().lower()
    if horizon not in _HORIZON_VALUES:
        horizon = "uncertain"
    refs = [str(value).strip() for value in _list(item.get("evidence_ids"), 8) if str(value).strip() in evidence_ids]
    statement = _text(item.get("statement"))
    mechanism = _text(item.get("mechanism"), 500)
    if not statement or not mechanism:
        return {}
    return {
        "direction": direction,
        "mechanism": mechanism,
        "statement": statement,
        "transmission_stage": stage,
        "impact_scope": _text(item.get("impact_scope"), 80) or relation.get("target_type", "unknown"),
        "time_horizon": horizon,
        "confidence": _bounded_confidence(item.get("confidence")),
        "uncertainty": _bounded_confidence(item.get("uncertainty"), 1.0),
        "evidence_ids": refs or evidence_ids,
        "hypothesis": True,
        **({"impact_strength": item["impact_strength"]} if "impact_strength" in item else {}),
        **({"quote": item["quote"]} if "quote" in item else {}),
    }


def normalize_interpretation(
    raw: dict[str, Any], *, relation: dict[str, Any], evidence_id: str, source_passages: tuple[str, ...]
) -> dict[str, Any]:
    from app.evidence.event_identity import grounded_event_identity

    _reject_forbidden_keys(raw)
    required_arrays = ("confirmed_facts", "mechanism_hypotheses", "unknowns_and_risks")
    if any(not isinstance(raw.get(field), list) for field in required_arrays):
        raise ValueError("LLM response is missing required interpretation arrays")
    if not isinstance(raw.get("features"), dict):
        raise ValueError("LLM response is missing required features object")
    confidence = _required_confidence(raw.get("confidence"), "confidence")
    uncertainty = _required_confidence(raw.get("uncertainty"), "uncertainty")
    evidence_ids = [evidence_id]
    features = raw["features"]
    direction = str(features.get("direction") or raw.get("direction") or "uncertain").strip().lower()
    if direction not in _DIRECTION_VALUES:
        direction = "uncertain"
    horizon = str(features.get("time_horizon") or raw.get("time_horizon") or "uncertain").strip().lower()
    if horizon not in _HORIZON_VALUES:
        horizon = "uncertain"
    stage = str(features.get("transmission_stage") or raw.get("transmission_stage") or "unknown").strip().lower()
    if stage not in _STAGE_VALUES:
        stage = "unknown"
    quality = str(features.get("evidence_quality") or raw.get("evidence_quality") or "unknown").strip().lower()
    if quality not in _QUALITY_VALUES:
        quality = "unknown"
    normalized_features = {
        "relevance": _bounded_confidence(features.get("relevance"), 0.0),
        "novelty": _bounded_confidence(features.get("novelty"), 0.0),
        "credibility": _bounded_confidence(features.get("credibility"), 0.0),
        "impact_scope": _text(features.get("impact_scope") or raw.get("impact_scope"), 80) or relation.get("target_type", "unknown"),
        "persistence": _bounded_confidence(features.get("persistence"), 0.0),
        "direction": direction,
        "transmission_stage": stage,
        "evidence_quality": quality,
        "time_horizon": horizon,
    }
    if len(raw["confirmed_facts"]) > 12:
        raise ValueError("confirmed_facts must contain at most 12 items")
    facts = []
    for item in raw["confirmed_facts"]:
        normalized = _normalize_fact(item, evidence_id, source_passages)
        if normalized not in facts:
            facts.append(normalized)
    hypotheses = []
    for item in _list(raw["mechanism_hypotheses"], 12):
        normalized = _normalize_hypothesis(item, evidence_ids)
        if normalized["statement"]:
            hypotheses.append(normalized)
    risks = []
    for item in _list(raw["unknowns_and_risks"], 12):
        normalized = _normalize_risk(item, evidence_ids)
        if normalized["statement"]:
            risks.append(normalized)
    effects = []
    raw_effects = raw.get("effects", [])
    if raw_effects is not None and not isinstance(raw_effects, list):
        raise ValueError("LLM response effects must be an array")
    if direction == "mixed":
        if not isinstance(raw_effects, list) or len(raw_effects) > 12:
            raise ValueError("mixed requires at most 12 explicit directional effects")
        for item in raw_effects:
            if not isinstance(item, dict) or item.get("direction") not in {"positive", "negative"}:
                raise ValueError("mixed effects must use explicit positive or negative directions")
            if item.get("evidence_ids") != evidence_ids or item.get("hypothesis") is not True:
                raise ValueError("mixed effects require exact source evidence and hypothesis=true")
            _required_confidence(item.get("confidence"), "effect.confidence")
            _required_confidence(item.get("uncertainty"), "effect.uncertainty")
            _required_confidence(item.get("impact_strength"), "effect.impact_strength")
            if item["impact_strength"] not in {0.0, 0.25, 0.5, 0.75, 1.0}:
                raise ValueError("effect.impact_strength must use a defined impact tier")
            quote = item.get("quote")
            if (not isinstance(quote, str) or not quote.strip() or len(quote) > 500
                    or not any(quote in passage for passage in source_passages)):
                raise ValueError("mixed effect requires a contiguous source quote")
            if item.get("time_horizon") not in _HORIZON_VALUES:
                raise ValueError("mixed effect requires a valid time_horizon")
            if any(not isinstance(item.get(field), str) or not item[field].strip()
                   for field in ("statement", "mechanism")):
                raise ValueError("mixed effect requires a statement and mechanism")
    for item in _list(raw_effects, 12):
        normalized = _normalize_effect(item, evidence_ids, relation)
        if normalized.get("statement"):
            effects.append(normalized)
    if direction == "mixed" and {item["direction"] for item in effects} != {"positive", "negative"}:
        raise ValueError("mixed requires both supported positive and negative effects")
    return {
        "target": {
            "target_type": str(relation.get("target_type") or ""),
            "target_id": str(relation.get("target_id") or ""),
        },
        "confirmed_facts": facts,
        "mechanism_hypotheses": hypotheses,
        "unknowns_and_risks": risks,
        "effects": effects,
        "features": normalized_features,
        "confidence": confidence,
        "uncertainty": uncertainty,
        "source_evidence_ids": evidence_ids,
        "event_identity": grounded_event_identity(raw.get("event_identity"), "\n".join(source_passages)),
    }


def _row_to_snapshot(row: Any) -> dict[str, Any]:
    if row is None:
        return None
    try:
        feature_json = json.loads(row["feature_json"] or "{}")
    except (TypeError, ValueError, json.JSONDecodeError):
        feature_json = {}
    try:
        source_ids = json.loads(row["source_evidence_ids_json"] or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        source_ids = []
    result = dict(row)
    result.pop("anchor_rank", None)
    result["feature_json"] = feature_json
    result["source_evidence_ids"] = source_ids
    return result


def get_text_interpretation(snapshot_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM text_interpretation_snapshot_v2 WHERE snapshot_id=?",
            (str(snapshot_id),),
        ).fetchone()
        return _row_to_snapshot(row)
    finally:
        conn.close()


def list_text_interpretations(
    *,
    relation_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
    as_of: str | None = None,
    cutoff_at: str | None = None,
) -> dict[str, Any]:
    if limit < 1 or limit > 5000 or offset < 0:
        raise ValueError("limit or offset is out of range")
    init_db()
    observation = _required_as_of(as_of or date.today().isoformat())
    processing, _ = evidence_cutoffs(date.fromisoformat(observation), cutoff_at, None)
    clauses: list[str] = [
        "schema_version=?",
        "as_of IS NOT NULL",
        "event_date IS NOT NULL",
        "substr(as_of, 1, 10) <= ?",
        "evidence_visible(created_at, ?, 0)=1",
    ]
    params: list[Any] = [SCHEMA_VERSION, observation, processing.isoformat()]
    for field, value in (("relation_id", relation_id), ("target_type", target_type), ("target_id", target_id)):
        if value:
            clauses.append(f"{field}=?")
            params.append(str(value))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_conn()
    try:
        register_evidence_time_functions(conn)
        total = int(
            conn.execute(
                f"""
                WITH ranked AS (
                    SELECT relation_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY relation_id
                               ORDER BY CASE WHEN status='generated' THEN 0 ELSE 1 END,
                                        substr(as_of, 1, 10) ASC, created_at ASC, snapshot_id ASC
                           ) AS anchor_rank
                    FROM text_interpretation_snapshot_v2{where}
                )
                SELECT COUNT(*) FROM ranked WHERE anchor_rank=1
                """,
                params,
            ).fetchone()[0]
        )
        rows = conn.execute(
            f"""
            WITH ranked AS (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY relation_id
                           ORDER BY CASE WHEN status='generated' THEN 0 ELSE 1 END,
                                    substr(as_of, 1, 10) ASC, created_at ASC, snapshot_id ASC
                       ) AS anchor_rank
                FROM text_interpretation_snapshot_v2{where}
            )
            SELECT * FROM ranked
            WHERE anchor_rank=1
            ORDER BY created_at DESC, snapshot_id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        return {
            "items": [_row_to_snapshot(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
            "filters": {"relation_id": relation_id, "target_type": target_type, "target_id": target_id},
        }
    finally:
        conn.close()


def _save_snapshot(
    *,
    snapshot_id: str,
    relation: dict[str, Any],
    evidence_id: str,
    input_hash: str,
    status: str,
    interpretation: dict[str, Any] | None,
    task_run_id: int | None,
    error_text: str | None,
    as_of: str | None,
    event_date: str | None,
) -> dict[str, Any]:
    now = _now()
    interpretation = interpretation or {}
    features = interpretation.get("features") if isinstance(interpretation.get("features"), dict) else {}
    output_hash = _hash(interpretation) if interpretation else None
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO text_interpretation_snapshot_v2
            (snapshot_id, relation_id, evidence_id, target_type, target_id, as_of, event_date,
             feature_json, confidence, uncertainty, direction, transmission_stage, evidence_quality,
             review_status, prompt_version, input_hash, output_hash, schema_version, status,
             source_evidence_ids_json, task_run_id, error_text, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed', ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                as_of=excluded.as_of,
                feature_json=excluded.feature_json,
                confidence=excluded.confidence,
                uncertainty=excluded.uncertainty,
                direction=excluded.direction,
                transmission_stage=excluded.transmission_stage,
                evidence_quality=excluded.evidence_quality,
                prompt_version=excluded.prompt_version,
                input_hash=excluded.input_hash,
                output_hash=excluded.output_hash,
                schema_version=excluded.schema_version,
                status=excluded.status,
                source_evidence_ids_json=excluded.source_evidence_ids_json,
                task_run_id=excluded.task_run_id,
                error_text=excluded.error_text,
                created_at=CASE WHEN excluded.status='generated' THEN excluded.created_at
                                ELSE text_interpretation_snapshot_v2.created_at END,
                updated_at=excluded.updated_at
            WHERE text_interpretation_snapshot_v2.status='failed'
              AND text_interpretation_snapshot_v2.as_of<=excluded.as_of
            """,
            (
                snapshot_id,
                relation["relation_id"],
                evidence_id,
                relation["target_type"],
                relation["target_id"],
                as_of,
                event_date,
                json.dumps(interpretation, ensure_ascii=False),
                _bounded_confidence(interpretation.get("confidence"), 0.0),
                _bounded_confidence(interpretation.get("uncertainty"), 1.0),
                str(features.get("direction") or "uncertain"),
                str(features.get("transmission_stage") or "unknown"),
                str(features.get("evidence_quality") or "unknown"),
                PROMPT_VERSION,
                input_hash,
                output_hash,
                SCHEMA_VERSION,
                status,
                json.dumps(interpretation.get("source_evidence_ids") or [evidence_id], ensure_ascii=False),
                task_run_id,
                str(error_text or "")[:2000] or None,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM text_interpretation_snapshot_v2 WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        return _row_to_snapshot(row)
    finally:
        conn.close()


def _relation_interpretation_anchor(relation_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM text_interpretation_snapshot_v2
            WHERE relation_id=? AND schema_version=? AND as_of IS NOT NULL
            ORDER BY CASE WHEN status='generated' THEN 0 ELSE 1 END,
                     substr(as_of, 1, 10) ASC, created_at ASC, snapshot_id ASC
            LIMIT 1
            """,
            (relation_id, SCHEMA_VERSION),
        ).fetchone()
        return _row_to_snapshot(row) if row is not None else None
    finally:
        conn.close()


def interpret_confirmed_relation(
    relation_id: str, *, as_of: str | None = None,
    cutoff_at: str | None = None, source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    effective_as_of = _required_as_of(as_of)
    processing, source = evidence_cutoffs(date.fromisoformat(effective_as_of), cutoff_at, source_cutoff_at)
    context = get_evidence_relation_context(relation_id, as_of=processing.isoformat())
    if context is None:
        raise ValueError(f"relation_id does not exist: {relation_id}")
    relation = context["relation"]
    if relation.get("review_status") != "confirmed":
        current_context = get_evidence_relation_context(relation_id)
        current_relation = (current_context or {}).get("relation") or {}
        if current_relation.get("review_status") == "confirmed":
            history = list_evidence_relation_review_history(relation_id)
            confirmed_events = [
                event for event in history.get("events", [])
                if event.get("review_status") == "confirmed"
            ]
            first_confirmed_at = str(confirmed_events[0].get("effective_at") or "") if confirmed_events else ""
            confirmed_date = first_confirmed_at[:10] if first_confirmed_at else "未知日期"
            raise ValueError(
                f"relation was not historically confirmed as of {effective_as_of}; "
                f"first confirmation date is {confirmed_date}"
            )
        raise ValueError("only confirmed evidence relations can be interpreted")
    if not relation.get("formal_eligible"):
        raise ValueError("only confirmed direct or indirect impact relations can be interpreted")
    evidence = context.get("evidence") or {}
    source_article = context.get("source_article") or {}
    if evidence.get("evidence_type") == "news_policy_article" and not source_article.get("first_seen_at"):
        raise ValueError("news interpretation requires its actual first-seen record")
    available_dates = [
        str(value)[:10]
        for value in (
            source_article.get("published_at"),
            source_article.get("first_seen_at"),
            evidence.get("published_at"),
            evidence.get("fetched_at"),
        )
        if str(value or "").strip()
    ]
    available_at = max(available_dates) if available_dates else (
        source_article.get("event_date") or evidence.get("event_date")
    )
    _validate_temporal_cutoff(effective_as_of, available_at)
    visible = (relation.get("created_at"), (relation.get("relevance") or {}).get("evaluated_at"),
               source_article.get("first_seen_at"), evidence.get("fetched_at"))
    if any(value and evidence_timestamp(value) > processing for value in visible):
        raise ValueError("interpretation input is not available at the processing cutoff")
    published = source_article.get("published_at") or evidence.get("published_at")
    if published and evidence_timestamp(published, source_time=True) > source:
        raise ValueError("evidence publication is after the source cutoff")
    anchor = _relation_interpretation_anchor(relation_id)
    if anchor:
        anchor_as_of = str(anchor.get("as_of") or "")[:10]
        if anchor_as_of and effective_as_of < anchor_as_of:
            raise ValueError(
                f"as_of cannot precede the frozen interpretation anchor; anchor_as_of={anchor_as_of}"
            )
        if anchor.get("status") != "failed":
            if anchor.get("created_at") and evidence_timestamp(anchor["created_at"]) > processing:
                raise ValueError("frozen interpretation is not available at the processing cutoff")
            anchor["cache_hit"] = True
            return anchor
    input_payload = {
        "confirmed_relations": [relation],
        "evidence": {
            "evidence_id": evidence.get("evidence_id"),
            "evidence_type": evidence.get("evidence_type"),
            "title": evidence.get("title"),
            "summary": evidence.get("summary"),
            "published_at": evidence.get("published_at"),
            "source_article": {
                "title": source_article.get("title"),
                "summary": source_article.get("summary"),
                "content": _text(source_article.get("content") or "", MAX_SOURCE_CHARS),
            },
        },
        "domain_context": {},
        "chain_context": {},
        "as_of": effective_as_of,
    }
    input_hash = _hash(input_payload)
    snapshot_id = str(anchor.get("snapshot_id")) if anchor else (
        f"tis_{_hash({'relation_id': relation_id, 'schema_version': SCHEMA_VERSION})[:24]}"
    )

    contract = get_prompt_contract(INTERPRETATION_TASK)
    system_prompt = (
        f"{contract.system_prompt}\n输出字段必须包括 confirmed_facts、mechanism_hypotheses、unknowns_and_risks、effects、features、confidence、uncertainty。"
        "effects 必须是逐条独立的可能影响数组；同一原文存在利好和利空时分开输出，不能互相覆盖，也不能复制成新的关系。"
        "features 必须包含 relevance、novelty、credibility、impact_scope、persistence、direction、"
        "transmission_stage、evidence_quality、time_horizon；confidence 和 uncertainty 必须是 0 到 1 的有限数字。"
        "confirmed_facts每项严格只含quote、evidence_ids，不输出statement或其他字段；事实陈述由后端直接使用校验后的quote。"
        "quote必须逐字复制本次evidence或source_article某一个标题、摘要、正文内的连续片段，最长500字符，不得跨字段拼接。"
        "evidence_ids必须恰为本次输入的单个evidence_id；无原文支持时返回空数组，不得补造事实或用机制推论替代。"
        "最多4项，优先提取与对象有关的价格、数量、日期、政策条件、经营进展等来源所述事实，不限于关联命中的短引。"
        "例如输入evidence_id为ev_1且原文含‘成交均价站上4万元/吨’，事实项为"
        "{\"quote\":\"成交均价站上4万元/吨\",\"evidence_ids\":[\"ev_1\"]}，不能自行补上句号或改写。"
        "顶层 event_identity 用于跨来源事实去重，不是投资判断。仅原文描述单一事件且主体、事件日期、实质事实均可逐字引用时，"
        "返回 subject、event_date、material_fact、quote 四个字符串；前三者都必须是同一 quote 的原文片段。"
        "event_date 是包含明确年份的事件发生日期原文（如2026年9月1日），不得补推年份、以报道日期或观察日代替。material_fact 必须保留金额、进展、条件等新增事实；"
        "不要用泛化事件名掩盖差异，不得改写为统一表达。多事件、仅标题、无明确事件日期或信息不足时返回 null。"
    )
    user_prompt = "请解释下面这条已确认证据关系，并严格返回 JSON：\n" + json.dumps(input_payload, ensure_ascii=False, indent=2)
    llm_task_type, build_router, _ = load_shared_router()
    task = llm_task_type(
        task_type=INTERPRETATION_TASK,
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        domain_id=str(relation.get("target_id") or "") if relation.get("target_type") == "domain" else None,
        temperature=float(contract.model.get("temperature", 0)),
        max_tokens=int(contract.model.get("max_tokens", 3000)),
        metadata={"response_format": {"type": "json_object"}},
        prompt_version=contract.prompt_version,
        schema_version=contract.schema_version,
    )
    result = build_router().run_task(task)
    task_run_id = int(result["run_id"]) if result.get("run_id") else None
    if result.get("status") != "success":
        return _save_snapshot(
            snapshot_id=snapshot_id,
            relation=relation,
            evidence_id=str(evidence.get("evidence_id") or relation.get("evidence_id")),
            input_hash=input_hash,
            status="failed",
            interpretation=None,
            task_run_id=task_run_id,
            error_text=str(result.get("error_text") or result.get("error_category") or "LLM interpretation failed"),
            as_of=effective_as_of,
            event_date=source_article.get("event_date") or evidence.get("published_at"),
        )
    try:
        normalized = normalize_interpretation(
            _parse_json(str(result.get("content") or "")),
            relation=relation,
            evidence_id=str(evidence.get("evidence_id") or relation.get("evidence_id")),
            source_passages=tuple(
                str(value or "") for value in (
                    evidence.get("title"),
                    evidence.get("summary"),
                    input_payload["evidence"]["source_article"]["title"],
                    input_payload["evidence"]["source_article"]["summary"],
                    input_payload["evidence"]["source_article"]["content"],
                )
            ),
        )
    except ValueError as exc:
        return _save_snapshot(
            snapshot_id=snapshot_id,
            relation=relation,
            evidence_id=str(evidence.get("evidence_id") or relation.get("evidence_id")),
            input_hash=input_hash,
            status="failed",
            interpretation=None,
            task_run_id=task_run_id,
            error_text=str(exc),
            as_of=effective_as_of,
            event_date=source_article.get("event_date") or evidence.get("published_at"),
        )
    snapshot = _save_snapshot(
        snapshot_id=snapshot_id,
        relation=relation,
        evidence_id=str(evidence.get("evidence_id") or relation.get("evidence_id")),
        input_hash=input_hash,
        status="generated",
        interpretation=normalized,
        task_run_id=task_run_id,
        error_text=None,
        as_of=effective_as_of,
        event_date=source_article.get("event_date") or evidence.get("published_at"),
    )
    snapshot["cache_hit"] = False
    return snapshot


def materialize_missing_confirmed_interpretations(
    *,
    as_of: str,
    cutoff_at: str | None = None,
    source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    """Generate one cached interpretation for confirmed relations without one.

    This reuses the existing interpretation snapshot as the idempotency boundary:
    a confirmed relation is sent to the LLM only until its first successful snapshot.
    Failed attempts may resume on later dates; success is dated to that attempt,
    never backdated to the failure, and freezes all subsequent consumption.
    Daily score propagation remains deterministic and happens in the existing
    text-input stage after this enrichment pass. Fix the compact ID set before
    network calls; no business limit or open read transaction spans the calls.
    """
    normalized_as_of = _required_as_of(as_of)
    processing, source = evidence_cutoffs(date.fromisoformat(normalized_as_of), cutoff_at, source_cutoff_at)

    init_db()
    conn = get_conn()
    try:
        register_evidence_time_functions(conn)
        rows = conn.execute(
            f"""
            WITH review_ranked AS (
                SELECT relation_id, review_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY relation_id
                           ORDER BY effective_at DESC, created_at DESC, review_event_id DESC
                       ) AS review_row_number
                FROM evidence_relation_review_event_v2
                WHERE evidence_visible(effective_at, ?, 0)=1 AND evidence_visible(created_at, ?, 0)=1
            ), review_as_of AS (
                SELECT relation_id, review_status
                FROM review_ranked
                WHERE review_row_number=1
            )
            SELECT r.relation_id
            FROM evidence_relation_v2 r
            JOIN review_as_of review_state ON review_state.relation_id=r.relation_id
            LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=r.relation_id
            JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id
            {NEWS_MATCH_JOIN}
            WHERE review_state.review_status='confirmed'
              AND {impact_eligibility_sql('?')}
              AND evidence_visible(r.created_at, ?, 0)=1
              AND evidence_visible(e.fetched_at, ?, 0)=1
              AND (e.published_at IS NULL OR evidence_visible(e.published_at, ?, 1)=1)
              AND evidence_visible(COALESCE(m.decided_at,rr.evaluated_at), ?, 0)=1
              AND (e.evidence_type<>'news_policy_article' OR EXISTS (
                  SELECT 1 FROM news_intake_state_v2 s
                  WHERE s.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json)
                        THEN e.llm_extract_json ELSE '{{}}' END,'$.source_news_id')
                    AND evidence_visible(s.first_seen_at, ?, 0)=1
                    AND (s.lifecycle_status='active' OR (s.expired_at IS NOT NULL
                         AND evidence_visible(s.expired_at, ?, 0)=0))
              ))
              AND (r.valid_from IS NULL OR substr(r.valid_from, 1, 10) <= ?)
              AND NOT EXISTS (
                  SELECT 1
                  FROM text_interpretation_snapshot_v2 i
                  WHERE i.relation_id=r.relation_id
                    AND i.schema_version=?
                    AND i.status='generated'
              )
            ORDER BY r.created_at ASC, r.relation_id ASC
            """,
            (
                processing.isoformat(),
                processing.isoformat(),
                normalized_as_of,
                processing.isoformat(),
                processing.isoformat(),
                source.isoformat(),
                processing.isoformat(),
                processing.isoformat(),
                processing.isoformat(),
                normalized_as_of,
                SCHEMA_VERSION,
            ),
        ).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for row in rows:
        relation_id = str(row["relation_id"] or "").strip()
        if not relation_id:
            continue
        try:
            snapshot = interpret_confirmed_relation(
                relation_id, as_of=normalized_as_of,
                cutoff_at=processing.isoformat(), source_cutoff_at=source.isoformat(),
            )
            results.append(
                {
                    "relation_id": relation_id,
                    "status": snapshot.get("status"),
                    "snapshot_id": snapshot.get("snapshot_id"),
                    "cache_hit": bool(snapshot.get("cache_hit")),
                    "error_text": snapshot.get("error_text"),
                }
            )
        except (ValueError, TypeError) as exc:
            results.append(
                {
                    "relation_id": relation_id,
                    "status": "blocked",
                    "snapshot_id": None,
                    "cache_hit": False,
                    "error_text": str(exc),
                }
            )

    generated_count = sum(item["status"] == "generated" for item in results)
    failed_count = sum(item["status"] == "failed" for item in results)
    blocked_count = sum(item["status"] == "blocked" for item in results)
    cache_hit_count = sum(bool(item["cache_hit"]) for item in results)
    status = "passed" if not failed_count and not blocked_count else "partial"
    return {
        "status": status if results else "normal_empty",
        "quality_status": "passed" if status == "passed" else "partial",
        "quality_state": "normal_empty" if not results else status,
        "as_of": normalized_as_of,
        "requested_count": len(rows),
        "processed_count": len(results),
        "generated_count": generated_count,
        "failed_count": failed_count,
        "blocked_count": blocked_count,
        "cache_hit_count": cache_hit_count,
        "llm_calls": generated_count + failed_count,
        "formal_score_impact": False,
        "results": results,
    }


__all__ = [
    "get_text_interpretation",
    "interpret_confirmed_relation",
    "materialize_missing_confirmed_interpretations",
    "list_text_interpretations",
    "normalize_interpretation",
]
