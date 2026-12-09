from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.db.connection import get_conn, init_db
from app.knowledge.affected_pages import _page_path
from app.knowledge.change_set_repository import (
    decide_knowledge_change_set,
    get_knowledge_change_set,
    mark_knowledge_change_set_expired,
    register_knowledge_change_set,
)
from app.knowledge.knowledge_patch import (
    _accept_preview_result,
    _accepted_change_set_result,
    _base_fingerprint,
    _manifest_markdown,
    _manifest_path,
    _read_page,
    _sha256,
    _stable_change_set_id,
    _vault_root,
)
from app.knowledge.standard_research_evidence import collect_research_evidence, validate_evidence_pack
from app.knowledge.standard_text_patch import _observation, build_standard_text_patch_preview
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router


TASK_TYPE = "research_synthesis_v1"
_PROMPT_VERSION = "research_synthesis_v5"
_SCHEMA_VERSION = "research_synthesis_schema_v3"
_FORBIDDEN_KEYS = {
    "final_investment_score",
    "buy",
    "sell",
    "position",
    "trade_action",
    "price_target",
    "new_relation",
    "new_target_id",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, limit: int = 2400) -> str:
    return str(value or "").strip()[:limit]


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value: Any) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8")).hexdigest()


def _parse_json(content: str) -> dict[str, Any]:
    text = str(content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("research synthesis must be a JSON object")
    return parsed


def _reject_forbidden(value: Any) -> None:
    if isinstance(value, dict):
        forbidden = _FORBIDDEN_KEYS.intersection(str(key) for key in value)
        if forbidden:
            raise ValueError(f"research synthesis contains forbidden fields: {', '.join(sorted(forbidden))}")
        for item in value.values():
            _reject_forbidden(item)
    elif isinstance(value, list):
        for item in value:
            _reject_forbidden(item)


def _id_list(value: Any, *, allowed: set[str], field: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"claim {field} must be an array")
    normalized: list[str] = []
    for item in value:
        key = _text(item, 120)
        if key and key not in normalized:
            normalized.append(key)
    if not normalized or any(item not in allowed for item in normalized):
        raise ValueError(f"claim {field} must cite only input IDs")
    return normalized


def normalize_research_synthesis(raw: dict[str, Any], *, relation_ids: set[str], evidence_ids: set[str]) -> dict[str, Any]:
    _reject_forbidden(raw)
    title = _text(raw.get("title"), 180)
    summary = _text(raw.get("summary"), 2200)
    if not title or not summary:
        raise ValueError("research synthesis requires title and summary")
    claims_raw = raw.get("claims")
    if not isinstance(claims_raw, list) or not claims_raw:
        raise ValueError("research synthesis requires at least one claim")
    claims: list[dict[str, Any]] = []
    for item in claims_raw[:12]:
        if not isinstance(item, dict):
            continue
        text = _text(item.get("text"), 900)
        if not text:
            continue
        try:
            confidence = float(item.get("confidence"))
            relation_refs = _id_list(item.get("relation_ids"), allowed=relation_ids, field="relation_ids")
            evidence_refs = _id_list(item.get("evidence_ids"), allowed=evidence_ids, field="evidence_ids")
        except (TypeError, ValueError):
            continue
        if not 0 <= confidence <= 1:
            continue
        claim = {
            "text": text,
            "relation_ids": relation_refs,
            "evidence_ids": evidence_refs,
            "confidence": round(confidence, 4),
            "uncertainty": _text(item.get("uncertainty"), 900) or "未提供明确不确定性说明。",
        }
        if claim not in claims:
            claims.append(claim)
    if not claims:
        raise ValueError("research synthesis requires at least one complete cited claim")

    def strings(value: Any, field: str) -> list[str]:
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value[:12]:
            text = _text(item, 600)
            if text and text not in result:
                result.append(text)
        return result

    return {
        "title": title,
        "summary": summary,
        "claims": claims,
        "unknowns": strings(raw.get("unknowns"), "unknowns"),
        "follow_up_questions": strings(raw.get("follow_up_questions"), "follow_up_questions"),
        "target_links": strings(raw.get("target_links"), "target_links"),
    }


def _row_to_proposal(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    try:
        result["proposal"] = json.loads(result.pop("proposal_json") or "{}")
    except (TypeError, ValueError, json.JSONDecodeError):
        result["proposal"] = {}
    return result


def _save_proposal(
    *,
    proposal_id: str,
    evidence_pack: dict[str, Any],
    question: str,
    input_hash: str,
    status: str,
    proposal: dict[str, Any] | None,
    task_run_id: int | None,
    error_text: str = "",
) -> dict[str, Any]:
    now = _now()
    conn = get_conn()
    try:
        existing = conn.execute(
            """
            SELECT proposal_id FROM research_synthesis_proposal_v2
            WHERE target_type=? AND target_id=? AND question=? AND as_of=? AND input_hash=?
            """,
            (
                evidence_pack["target_type"],
                evidence_pack["target_id"],
                question,
                evidence_pack["as_of"],
                input_hash,
            ),
        ).fetchone()
        if existing is not None:
            proposal_id = str(existing["proposal_id"])
        conn.execute(
            """
            INSERT INTO research_synthesis_proposal_v2
            (proposal_id, target_type, target_id, question, as_of, input_hash,
             proposal_json, prompt_version, schema_version, status, task_run_id,
             error_text, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    COALESCE((SELECT created_at FROM research_synthesis_proposal_v2 WHERE proposal_id=?), ?), ?)
            ON CONFLICT(proposal_id) DO UPDATE SET
                prompt_version=excluded.prompt_version,
                schema_version=excluded.schema_version,
                proposal_json=excluded.proposal_json,
                status=excluded.status,
                task_run_id=excluded.task_run_id,
                error_text=excluded.error_text,
                updated_at=excluded.updated_at
            """,
            (
                proposal_id,
                evidence_pack["target_type"],
                evidence_pack["target_id"],
                question,
                evidence_pack["as_of"],
                input_hash,
                json.dumps({**(proposal or {}), "evidence_pack": evidence_pack}, ensure_ascii=False),
                _PROMPT_VERSION,
                _SCHEMA_VERSION,
                status,
                task_run_id,
                _text(error_text, 2000),
                proposal_id,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM research_synthesis_proposal_v2 WHERE proposal_id=?", (proposal_id,)
        ).fetchone()
        return _row_to_proposal(row) or {}
    finally:
        conn.close()


def generate_research_synthesis_proposal(
    *, target_type: str, target_id: str, question: str, as_of: str, vault_path: str, domain_id: str | None = None
) -> dict[str, Any]:
    normalized_question = _text(question, 2000)
    if not normalized_question:
        raise ValueError("question is required")
    evidence_pack = collect_research_evidence(
        target_type=target_type,
        target_id=target_id,
        as_of=as_of,
        domain_id=domain_id,
    )
    _vault_root(vault_path)
    prompt_input = {
        "question": normalized_question,
        "target": {"type": evidence_pack["target_type"], "id": evidence_pack["target_id"], "domain_id": evidence_pack["domain_id"]},
        "contract": [_PROMPT_VERSION, _SCHEMA_VERSION],
        "as_of": evidence_pack["as_of"],
        "observation_timezone": "Asia/Shanghai",
        "observation_date": datetime.fromisoformat(evidence_pack["as_of"]).astimezone(
            ZoneInfo("Asia/Shanghai")).date().isoformat(),
        "confirmed_evidence": evidence_pack["items"],
    }
    input_hash = _hash(prompt_input)
    proposal_id = f"rsp_{_hash({'input_hash': input_hash, 'prompt_version': _PROMPT_VERSION})[:24]}"
    init_db()
    conn = get_conn()
    try:
        existing = _row_to_proposal(
            conn.execute(
                """
                SELECT * FROM research_synthesis_proposal_v2
                WHERE target_type=? AND target_id=? AND question=? AND as_of=? AND input_hash=?
                """,
                (
                    evidence_pack["target_type"],
                    evidence_pack["target_id"],
                    normalized_question,
                    evidence_pack["as_of"],
                    input_hash,
                ),
            ).fetchone()
        )
    finally:
        conn.close()
    if (
        existing is not None
        and existing.get("status") in {"ready", "accepted", "rejected"}
        and existing.get("prompt_version") == _PROMPT_VERSION
        and existing.get("schema_version") == _SCHEMA_VERSION
    ):
        existing["cache_hit"] = True
        existing["llm_calls"] = 0
        existing["formal_score_impact"] = False
        return existing
    if not evidence_pack["items"]:
        return _save_proposal(
            proposal_id=proposal_id,
            evidence_pack=evidence_pack,
            question=normalized_question,
            input_hash=input_hash,
            status="empty",
            proposal=None,
            task_run_id=None,
            error_text="no admitted standard text visible at observation",
        )

    contract = get_prompt_contract(TASK_TYPE)
    llm_task_type, build_router, _ = load_shared_router()
    task = llm_task_type(
        task_type=TASK_TYPE,
        messages=[
            {"role": "system", "content": contract.system_prompt},
            {"role": "user", "content": "请严格按契约回答下面的研究问题：\n" + json.dumps(prompt_input, ensure_ascii=False, indent=2)},
        ],
        domain_id=evidence_pack["target_id"] if evidence_pack["target_type"] == "domain" else None,
        temperature=float(contract.model.get("temperature", 0)),
        max_tokens=int(contract.model.get("max_tokens", 3200)),
        metadata={"response_format": {"type": "json_object"}},
        prompt_version=contract.prompt_version,
        schema_version=contract.schema_version,
    )
    result = build_router().run_task(task)
    task_run_id = int(result["run_id"]) if result.get("run_id") else None
    if result.get("status") != "success":
        return _save_proposal(
            proposal_id=proposal_id,
            evidence_pack=evidence_pack,
            question=normalized_question,
            input_hash=input_hash,
            status="failed",
            proposal=None,
            task_run_id=task_run_id,
            error_text=str(result.get("error_text") or result.get("error_category") or "research synthesis LLM failed"),
        )
    try:
        normalized = normalize_research_synthesis(
            _parse_json(str(result.get("content") or "")),
            relation_ids=set(evidence_pack["relation_ids"]),
            evidence_ids=set(evidence_pack["evidence_ids"]),
        )
        pairs = {item["relation_id"]: item["evidence_id"] for item in evidence_pack["items"]}
        for claim in normalized["claims"]:
            if {pairs[ref] for ref in claim["relation_ids"]} != set(claim["evidence_ids"]):
                raise ValueError("research_claim_relation_evidence_mismatch")
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return _save_proposal(
            proposal_id=proposal_id,
            evidence_pack=evidence_pack,
            question=normalized_question,
            input_hash=input_hash,
            status="failed",
            proposal=None,
            task_run_id=task_run_id,
            error_text=str(exc),
        )
    saved = _save_proposal(
        proposal_id=proposal_id,
        evidence_pack=evidence_pack,
        question=normalized_question,
        input_hash=input_hash,
        status="ready",
        proposal=normalized,
        task_run_id=task_run_id,
    )
    saved["cache_hit"] = bool(result.get("cache_hit"))
    saved["llm_calls"] = 0 if result.get("cache_hit") else 1
    saved["formal_score_impact"] = False
    return saved


def _target_page_content(*, target_type: str, target_id: str, synthesis_path: str, existing: str) -> tuple[str, bool]:
    link = f"[[{synthesis_path.removesuffix('.md')}]]"
    if link in existing or synthesis_path in existing:
        return existing, True
    if not existing:
        content = "\n".join(
            [
                "---",
                f"doc_id: {target_type}_{target_id}",
                f"doc_type: {target_type}",
                f"target_id: {target_id}",
                "sync_status: exported",
                "---",
                "",
                f"# {target_id}",
                "",
                "## 研究综合",
                "",
                f"- {link}",
                "",
            ]
        )
        return content, False
    separator = "" if existing.endswith("\n") else "\n"
    if "## 研究综合" in existing:
        return f"{existing}{separator}\n- {link}\n", False
    return f"{existing}{separator}\n## 研究综合\n\n- {link}\n", False


def _root_operation(
    *, root: Path, document_name: str, proposal_id: str, target_type: str, target_id: str, as_of: str, synthesis_path: str
) -> dict[str, Any]:
    existing, base_hash = _read_page(root, document_name)
    marker = f"<!-- serendipity:research-synthesis:{proposal_id} -->"
    link = f"[{proposal_id}]({synthesis_path})"
    if document_name == "index.md":
        heading = "# Serendipity 知识索引\n\n## 研究综合\n\n"
        entry = f"{marker}\n- `{as_of}` · {target_type} `{target_id}` · {link}\n"
        operation_type = "vault_index_update"
    else:
        heading = "# Serendipity 知识日志\n\n## 研究综合\n\n"
        entry = f"{marker}\n- `{as_of}` · 研究综合 `{proposal_id}` · {target_type} `{target_id}` · {link}\n"
        operation_type = "vault_log_append"
    if marker in existing:
        proposed, action = existing, "unchanged"
    elif not existing:
        proposed, action = heading + entry, "create"
    else:
        separator = "" if existing.endswith("\n") else "\n"
        proposed, action = f"{existing}{separator}\n{entry}", "append"
    return {
        "operation_id": f"research-synthesis:{document_name}:{proposal_id}",
        "operation_type": operation_type,
        "action": action,
        "path": document_name,
        "base_sha256": base_hash,
        "proposed_sha256": _sha256(proposed),
        "target_type": "vault",
        "target_id": document_name.removesuffix(".md"),
        "content": proposed,
        "write_allowed": False,
    }


def _synthesis_markdown(*, proposal: dict[str, Any]) -> str:
    payload = proposal.get("proposal") or {}
    claims = payload.get("claims") or []
    lines = [
        "---",
        f"doc_id: research_synthesis_{proposal['proposal_id']}",
        "doc_type: research_synthesis",
        f"target_type: {proposal['target_type']}",
        f"target_id: {proposal['target_id']}",
        f"as_of: {proposal['as_of']}",
        f"proposal_id: {proposal['proposal_id']}",
        "formal_score_impact: false",
        "sync_status: exported",
        "---",
        "",
        f"# {payload.get('title') or proposal['target_id']}",
        "",
        f"> 研究问题：{proposal['question']}",
        "> 本页只汇总已确认且历史可见的证据，不改变事实、正式评分、催化事件、动作信号、简报或回测。",
        "",
        "## 综合回答",
        "",
        _text(payload.get("summary"), 2200),
        "",
        "## 证据主张",
        "",
    ]
    for claim in claims:
        lines.extend(
            [
                f"- {_text(claim.get('text'), 900)}",
                f"  - 关系：{', '.join(f'`{item}`' for item in claim.get('relation_ids') or [])}",
                f"  - 证据：{', '.join(f'`{item}`' for item in claim.get('evidence_ids') or [])}",
                f"  - 证据置信度：{float(claim.get('confidence') or 0):.0%} · 不确定性：{_text(claim.get('uncertainty'), 900)}",
            ]
        )
    pack = payload["evidence_pack"]
    lines.extend(["", "## 冻结文本与独立影响", ""])
    for item in pack["items"]:
        relation_id, news_id = item["relation_id"], item["evidence_id"]
        card = f"02_Knowledge/Objects/{item['object_id']}/Evidence/{relation_id}"
        lines.extend([f"### {item['object_name']}：{item['title']}",
                      f"关系 `{relation_id}` · [[{card}]] · [[01_Sources/News/{news_id}]]",
                      f"发布：{item['published_at']} · 可见点：{pack['as_of']}",
                      f"关联等级：{item['relation_level']} · 衰减系数：{item['evaluation']['decay_factor']:.6f}（非投资评分）"])
        for key in ("a", "b"):
            lines.append(f"- {key.upper()}：{item['answer'][key]['status']}；{item['answer'][key]['reason']}")
        for impact in item["answer"]["evaluations"]:
            lines.append(f"- {impact['direction']}：{impact['outcome']}；{impact['explanation']}")
        lines.extend(f"- 信息边界：{value}" for value in item["answer"]["limitations"])
    for heading, key, empty in (
        ("## 未知项", "unknowns", "暂无已列未知项。"),
        ("## 后续研究问题", "follow_up_questions", "暂无后续问题。"),
    ):
        values = payload.get(key) or []
        entries = [f"- {_text(value, 600)}" for value in values] or [empty]
        lines.extend(["", heading, "", *entries])
    lines.extend(["", f"<!-- serendipity:research-synthesis:{proposal['proposal_id']} -->", ""])
    return "\n".join(lines)


def build_research_synthesis_patch_preview(
    *, target_type: str, target_id: str, question: str, as_of: str, vault_path: str,
    domain_id: str | None = None,
) -> dict[str, Any]:
    proposal = generate_research_synthesis_proposal(
        target_type=target_type, target_id=target_id, question=question, as_of=as_of,
        vault_path=vault_path, domain_id=domain_id)
    pack = proposal["proposal"]["evidence_pack"]
    result = _build_preview(proposal=proposal, pack=pack, vault_path=vault_path)
    if result.get("change_set_id"):
        register_knowledge_change_set(result, str(_vault_root(vault_path)))
    return result


def _build_preview(*, proposal, pack, vault_path):
    validate_evidence_pack(pack)
    if proposal.get("status") != "ready":
        return {
            "status": proposal.get("status"),
            "preview_only": True,
            "write_performed": False,
            "change_set_id": None,
            "as_of": pack["as_of"],
            "research_synthesis": proposal,
            "evidence_pack": pack,
            "reason": proposal.get("error_text") or "research synthesis proposal is unavailable",
            "formal_score_impact": False,
        }
    root = _vault_root(vault_path)
    relation_ids = pack["relation_ids"]
    evidence_ids = pack["evidence_ids"]
    if not relation_ids:
        raise ValueError("research synthesis needs at least one confirmed relation")
    primary_relation_id = relation_ids[0]
    primary_evidence_id = evidence_ids[0] if evidence_ids else None
    synthesis_path = f"02_Knowledge/Syntheses/{proposal['proposal_id']}.md"
    synthesis_existing, synthesis_hash = _read_page(root, synthesis_path)
    synthesis_content = _synthesis_markdown(proposal=proposal)
    synthesis_action = "create" if synthesis_hash is None else ("unchanged" if synthesis_existing == synthesis_content else "conflict")
    page_id = (pack["domain_id"] + "__" + pack["target_id"]
               if pack["target_type"] in {"theme", "chain_node"} else pack["target_id"])
    target_path = _page_path(pack["target_type"], page_id)
    if target_path is None:
        raise ValueError("target type has no knowledge page contract")
    target_existing, target_hash = _read_page(root, target_path)
    target_content, link_present = _target_page_content(
        target_type=pack["target_type"], target_id=pack["target_id"], synthesis_path=synthesis_path, existing=target_existing
    )
    operations = [
        {
            "operation_id": f"research-synthesis:page:{proposal['proposal_id']}",
            "operation_type": "research_synthesis_page",
            "action": synthesis_action,
            "path": synthesis_path,
            "base_sha256": synthesis_hash,
            "proposed_sha256": _sha256(synthesis_content),
            "target_type": pack["target_type"],
            "target_id": pack["target_id"],
            "relation_ids": relation_ids,
            "evidence_ids": evidence_ids,
            "proposal_id": proposal["proposal_id"],
            "content": synthesis_content,
            "write_allowed": False,
        },
        {
            "operation_id": f"research-synthesis:target:{pack['target_type']}:{pack['target_id']}",
            "operation_type": "knowledge_page_link",
            "action": "link_present" if link_present else ("create_page_link" if target_hash is None else "propose_page_link"),
            "path": target_path,
            "base_sha256": target_hash,
            "proposed_sha256": _sha256(target_content),
            "target_type": pack["target_type"],
            "target_id": pack["target_id"],
            "relation_ids": relation_ids,
            "evidence_ids": evidence_ids,
            "proposal_id": proposal["proposal_id"],
            "content": target_content,
            "write_allowed": False,
        },
        _root_operation(root=root, document_name="index.md", proposal_id=proposal["proposal_id"], target_type=pack["target_type"], target_id=pack["target_id"], as_of=pack["as_of"], synthesis_path=synthesis_path),
        _root_operation(root=root, document_name="log.md", proposal_id=proposal["proposal_id"], target_type=pack["target_type"], target_id=pack["target_id"], as_of=pack["as_of"], synthesis_path=synthesis_path),
    ]
    source_operations = {}
    for relation_id in relation_ids:
        source_preview = build_standard_text_patch_preview(
            relation_id=relation_id, vault_path=vault_path, as_of=pack["as_of"])
        for operation in source_preview["operations"]:
            if operation["operation_type"] in {"source_page_sync", "standard_text_impact"}:
                source_operations[operation["path"]] = operation
    operations = list(source_operations.values()) + operations
    conflicts = [item for item in operations if item["action"] == "conflict"]
    change_set_id = _stable_change_set_id(
        relation_id=primary_relation_id,
        evidence_id=str(primary_evidence_id or ""),
        as_of=pack["as_of"],
        operations=operations,
    )
    change_set_id = "kb_research_" + _hash({"preview": change_set_id, "vault_root": str(root)})[:24]
    return {
        "status": "conflicted" if conflicts else "previewed",
        "preview_only": True,
        "write_performed": False,
        "lifecycle": "generated -> previewed",
        "change_set_id": change_set_id,
        "base_fingerprint": _base_fingerprint(
            relation_id=primary_relation_id,
            evidence_id=str(primary_evidence_id or ""),
            as_of=pack["as_of"],
            operations=operations,
        ),
        "relation_id": primary_relation_id,
        "evidence_id": primary_evidence_id,
        "relation_ids": relation_ids,
        "evidence_ids": evidence_ids,
        "scope_type": "relation_batch" if len(relation_ids) > 1 else "relation",
        "as_of": pack["as_of"],
        "research_synthesis": proposal,
        "evidence_pack": pack,
        "target_type": pack["target_type"], "target_id": pack["target_id"],
        "domain_id": pack["domain_id"], "question": proposal["question"],
        "operations": operations,
        "conflicts": [
            {
                "operation_id": item["operation_id"],
                "path": item["path"],
                "reason": "Vault 中现有内容与本次提案不同，未允许覆盖",
                "base_sha256": item.get("base_sha256"),
                "proposed_sha256": item.get("proposed_sha256"),
            }
            for item in conflicts
        ],
        "counts": {
            "operation_count": len(operations),
            "claim_count": len((proposal.get("proposal") or {}).get("claims") or []),
            "relation_count": len(relation_ids),
            "evidence_count": len(evidence_ids),
            "conflict_count": len(conflicts),
        },
        "policy": [
            "只读取已准入、截点可见的新标准关系及首次冻结精读，按发布日期衰减，不改变正式评分。",
            "不读取旧解释或Vault知识卡，不进行知识库内部迭代。",
            "每条综合主张必须可回溯到输入关系与原始证据。",
            "预览不写入 Vault；人工采纳后才写入综合页、对象页链接、索引和日志。",
            "本次不改变数据库事实、正式评分、催化事件、动作信号、简报或回测。",
        ],
        "formal_score_impact": False,
    }


def _mark_proposal_status(proposal_id: str, status: str) -> None:
    now = _now()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE research_synthesis_proposal_v2 SET status=?, updated_at=?, accepted_at=? WHERE proposal_id=?",
            (status, now, now if status == "accepted" else None, proposal_id),
        )
        conn.commit()
    finally:
        conn.close()


def _decision_preview(*, target_type, target_id, question, as_of, vault_path, change_set_id, domain_id=None):
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id, include_operations=True)
    if not existing or _vault_root(existing["vault_path"]) != root:
        raise ValueError("research_change_scope_mismatch")
    proposal_ids = {op['operation_id'].removeprefix('research-synthesis:page:')
                    for op in existing['operations']
                    if re.fullmatch(r'research-synthesis:page:rsp_[0-9a-f]{24}', op['operation_id'])}
    if len(proposal_ids) != 1:
        raise ValueError("research_proposal_required")
    conn = get_conn()
    try:
        proposal = _row_to_proposal(conn.execute(
            "SELECT * FROM research_synthesis_proposal_v2 WHERE proposal_id=?", (next(iter(proposal_ids)),)).fetchone())
    finally:
        conn.close()
    if not proposal or proposal["prompt_version"] != _PROMPT_VERSION:
        raise ValueError("current_standard_research_proposal_required")
    pack = proposal["proposal"]["evidence_pack"]
    scope_domain = target_id if target_type == "domain" else domain_id
    _, cutoff = _observation(as_of)
    if (pack["target_type"] != target_type or pack["target_id"] != target_id
            or pack["domain_id"] != scope_domain or proposal["question"] != question.strip()
            or pack["as_of"] != cutoff.isoformat()):
        raise ValueError("research_change_scope_mismatch")
    if existing["status"] == "accepted":
        return root, existing, None
    if existing["status"] not in {"previewed", "conflicted"}:
        raise ValueError("research_change_set_not_pending")
    result = _build_preview(proposal=proposal, pack=pack, vault_path=str(root))
    if result["change_set_id"] != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("research_change_set_expired")
    if result["status"] != "previewed":
        raise ValueError("research_conflict_requires_new_preview")
    return root, existing, result


def accept_research_synthesis_patch(
    *, target_type: str, target_id: str, question: str, as_of: str, vault_path: str,
    change_set_id: str, confirm_write: bool, domain_id: str | None = None,
) -> dict[str, Any]:
    if not confirm_write:
        raise ValueError("explicit_vault_write_confirmation_required")
    root, existing, result = _decision_preview(
        target_type=target_type, target_id=target_id, question=question, as_of=as_of,
        vault_path=vault_path, change_set_id=change_set_id, domain_id=domain_id)
    if result is None:
        return _accepted_change_set_result(existing)
    accepted = _accept_preview_result(result=result, root=root, change_set_id=change_set_id)
    if accepted.get("status") == "accepted":
        _mark_proposal_status(result["research_synthesis"]["proposal_id"], "accepted")
    return accepted


def reject_research_synthesis_patch(
    *, target_type: str, target_id: str, question: str, as_of: str, vault_path: str,
    change_set_id: str, domain_id: str | None = None,
) -> dict[str, Any]:
    root, existing, result = _decision_preview(
        target_type=target_type, target_id=target_id, question=question, as_of=as_of,
        vault_path=vault_path, change_set_id=change_set_id, domain_id=domain_id)
    if result is None:
        raise ValueError("research_change_set_not_pending")
    manifest = _manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(_manifest_markdown(result=result, status="rejected", manifest_path=manifest),
                        encoding="utf-8", newline="\n")
    decide_knowledge_change_set(change_set_id, status="rejected", manifest_path=str(manifest.relative_to(root)))
    _mark_proposal_status(result["research_synthesis"]["proposal_id"], "rejected")
    return {**result, "status": "rejected", "preview_only": False, "write_performed": False,
            "manifest_path": str(manifest.relative_to(root)), "written_paths": []}


__all__ = [
    "accept_research_synthesis_patch",
    "build_research_synthesis_patch_preview",
    "collect_research_evidence",
    "generate_research_synthesis_proposal",
    "normalize_research_synthesis",
    "reject_research_synthesis_patch",
]
