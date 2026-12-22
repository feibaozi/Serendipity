from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from app.domains.creation import build_prompt_context
from app.llm.runtime import friendly_error, load_shared_router
from app.llm.slot_health import record_task_result_slot_status
from app.object_graph.creation import IDENTITY_GENERATION_RULES
from app.shared.graph.standards import CHAIN_INPUT_RULES


MAX_HISTORY_MESSAGES = 30
MAX_MESSAGE_CHARS = 64000
MAX_HISTORY_CHARS = 160000
MAX_DRAFT_CHARS = 1000000

CHAIN_QUALITY_CODES = frozenset(
    {
        "ROOT_COUNT_INVALID",
        "SUBCHAIN_COUNT_TOO_FEW",
        "TOO_FEW_NODES",
        "TOO_FEW_DETAIL_NODES",
        "A_SHARE_MAPPING_TOO_FEW",
        "A_SHARE_MAPPING_COVERAGE_LOW",
        "SUPPLY_DATA_COVERAGE_LOW",
        "NODE_MAPPING_INVALID",
        "MAPPING_SCOPE_INVALID",
        "CHAIN_ID_MISMATCH",
        "CHAIN_SCHEMA_INVALID",
        "CHAIN_LAYERS_EMPTY",
        "CHAIN_QUALITY_CHECK_FAILED",
        "OBJECT_IDENTITY_INPUT_INVALID",
        "STOCK_PROFILE_INPUT_INVALID",
        "STOCK_PROFILE_COVERAGE_INVALID",
        "SUPPLY_DATA_PROXY_LABEL_MISSING",
        "SUPPLY_DATA_VALUE_INVALID",
        "STOCK_REGISTRY_MAPPING_INVALID",
    }
)

_CANONICAL_CHAIN_SCHEMA_RULES = """产业链 JSON 必须遵循以下唯一标准：
- 根对象必须包含非空 chain_id、chain_name 和 layers；chain_id 必须与指定领域 ID 完全一致。
- layers 必须是层级对象数组，每项都包含整数 layer、name、nodes；节点对象只能放在该层的 nodes 数组中，禁止把节点直接放进 layers，禁止使用顶层 nodes。
- layer 0 恰好一个根节点，根节点 parent 必须为 null；layer 1 只放一级子产业链，建议 5-8 个且不得把细分环节放入 layer 1；layer 2 及更深必须至少 20 个细分节点，总节点数至少 25 个。
- 所有节点 id 必须唯一；除根节点外每个节点都必须有指向现有节点的 parent。
- layer 2 及更深节点必须声明 mapping_scope：a_share、overseas_reference 或 non_a_share_reference。
- mapping_scope 为 a_share 的细分节点必须使用嵌套 {"stocks": {"a_share": ["公司名"]}, "a_share_tickers": ["六位代码"]}，两个数组等长；“stocks.a_share”只是字段路径，不是允许输出的字面键。参考节点不得填写 A 股映射，参考字段必须符合下面 scope 专属契约。
- 所有 layer 2 及更深节点中，至少 60% 的 a_share 节点必须有完整 A 股映射（参考节点不计入该分母），全链至少 15 个去重六位代码；不能用大量 layer 1 节点代替 layer 2 细分环节。
- 至少 70% 的 layer 2 及更深节点必须包含数值型 supply_data.supply_gap_pct、expansion_cycle_months、price_change_6m。
  本生成通道不执行供给事实采集：凡输出 supply_data 数值的节点（包括根和一级），必须在节点 evidence_status 填写 proxy。已核实来源事实由数据源流程入库，不由生成配置声明为事实。
- 个股映射须通过本地证券主表核验代码、交易所和名称；若修订反馈指出主表不存在或不一致，不能凭公司名称猜测替代代码，也不能把境外或未上市公司强写为A股。
""" + "\n" + CHAIN_INPUT_RULES + "\n" + IDENTITY_GENERATION_RULES


def _normalize_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    normalized_reversed: list[dict[str, str]] = []
    remaining_chars = MAX_HISTORY_CHARS
    for message in reversed((history or [])[-MAX_HISTORY_MESSAGES:]):
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip().lower()
        content = str(message.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            content = content[:MAX_MESSAGE_CHARS]
            if remaining_chars <= 0:
                break
            if len(content) > remaining_chars:
                content = content[:remaining_chars]
            normalized_reversed.append({"role": role, "content": content})
            remaining_chars -= len(content)
    return list(reversed(normalized_reversed))


def _load_prompt_helpers():
    project_root = Path(__file__).resolve().parents[4]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from app.shared.llm.prompts.domain_wizard import (
        build_domain_wizard_messages,
        extract_json_from_response,
        extract_yaml_from_response,
    )

    return build_domain_wizard_messages, extract_json_from_response, extract_yaml_from_response


def _detected_domain_id(domain_yaml: str) -> str:
    try:
        parsed = yaml.safe_load(domain_yaml) or {}
    except yaml.YAMLError:
        return ""
    domain = parsed.get("domain") if isinstance(parsed, dict) else None
    return str(domain.get("id") or "").strip() if isinstance(domain, dict) else ""


def _validate_extracted_chain(chain_json: str, expected_domain_id: str) -> tuple[str, str]:
    """Keep only a minimally canonical chain draft for editor auto-fill.

    Full business quality is checked by ``validate_domain_draft``. This early
    guard prevents examples, legacy ``nodes`` objects, empty IDs, and partial
    model output from entering the editor as if they were a real chain draft.
    """
    text = str(chain_json or "").strip()
    if not text:
        return "", "模型本轮没有返回产业链 JSON。"
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return "", "模型返回的产业链 JSON 无法解析。"
    if not isinstance(parsed, dict):
        return "", "模型返回的产业链 JSON 必须是对象。"
    chain_id = str(parsed.get("chain_id") or "").strip()
    if not chain_id:
        return "", "产业链 JSON 缺少非空 chain_id，未自动回填。"
    if expected_domain_id and chain_id != expected_domain_id:
        return "", f"产业链 JSON 的 chain_id 为 {chain_id}，与领域 ID {expected_domain_id} 不一致，未自动回填。"
    if not isinstance(parsed.get("layers"), list):
        return "", "产业链 JSON 缺少标准 layers 数组，未自动回填。"
    if not any(
        isinstance(layer, dict)
        and any(isinstance(node, dict) for node in layer.get("nodes") or [])
        for layer in parsed["layers"]
    ):
        return "", "产业链 JSON 的 layers 为空或没有有效节点，未自动回填。"
    # Normalize the layer label before the draft reaches the editor or disk.
    # Some model outputs use ``level`` for the same semantic field; retaining
    # that spelling makes downstream theme extraction treat all nodes as 0.
    normalized_layers: list[dict[str, Any]] = []
    for fallback_layer, layer in enumerate(parsed["layers"]):
        if not isinstance(layer, dict):
            continue
        normalized_layer = dict(layer)
        raw_layer = normalized_layer.get("layer", normalized_layer.get("level", fallback_layer))
        try:
            normalized_layer["layer"] = int(raw_layer)
        except (TypeError, ValueError):
            normalized_layer["layer"] = fallback_layer
        normalized_layer.pop("level", None)
        # Auto-normalize pure reference nodes (overseas_reference / non_a_share_reference)
        # with proposal=null from role="object" to role="structural_group" so they never
        # silently brick domain matching-network publication.
        for node in normalized_layer.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            scope = str(node.get("mapping_scope") or "").strip().lower()
            ident = node.get("object_identity")
            if (
                scope in {"overseas_reference", "non_a_share_reference"}
                and isinstance(ident, dict)
                and ident.get("role") == "object"
                and ident.get("proposal") is None
            ):
                ident["role"] = "structural_group"
        normalized_layers.append(normalized_layer)
    parsed["layers"] = normalized_layers
    from app.domains.securities import bind_generated_securities
    try:
        parsed = bind_generated_securities(parsed)
    except ValueError as exc:
        return json.dumps(parsed, ensure_ascii=False, indent=2), f"证券身份绑定失败：{exc}"
    from app.object_graph.company_materials import supplement_missing_company_materials
    try:
        parsed = supplement_missing_company_materials(parsed)
    except ValueError as exc:
        return json.dumps(parsed, ensure_ascii=False, indent=2), f"公司业务资料补充失败：{exc}"
    return json.dumps(parsed, ensure_ascii=False, indent=2), ""


def _canonical_chain_json(raw_chain_json: str) -> str:
    """Discard tool-call metadata and generic JSON that is not a chain map."""
    text = str(raw_chain_json or "").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    if not str(parsed.get("chain_id") or "").strip() or not isinstance(parsed.get("layers"), list):
        return ""
    return text


def _chain_quality_issues(
    domain_yaml: str,
    chain_json: str,
    domain_id: str,
    creation_context: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Run the same chain rules as the formal gate before editor auto-fill."""
    try:
        from app.domains.configuration import validate_domain_draft

        result = validate_domain_draft(
            domain_id,
            domain_yaml,
            chain_json,
            creation_context=creation_context,
        )
    except ValueError as exc:
        # A parsed JSON draft can still violate the canonical grouped-layer
        # contract. Keep that failure in the repair loop instead of silently
        # dropping it and leaving the editor empty.
        return [
            {
                "code": "CHAIN_SCHEMA_INVALID",
                "message": "产业链 JSON 必须使用标准 grouped layers 结构。",
                "detail": str(exc),
            }
        ]
    except Exception as exc:
        return [
            {
                "code": "CHAIN_QUALITY_CHECK_FAILED",
                "message": "产业链质量校验未能完成，禁止把草稿当作已通过。",
                "detail": str(exc),
            }
        ]
    return [
        issue
        for issue in result.get("issues") or []
        if str(issue.get("code") or "") in CHAIN_QUALITY_CODES
    ]


def _format_chain_quality_error(issues: list[dict[str, str]]) -> str:
    if not issues:
        return ""
    details = "；".join(
        f"{issue.get('code', 'CHAIN_QUALITY_INVALID')}：{issue.get('detail') or issue.get('message', '')}"
        for issue in issues[:6]
    )
    suffix = "；其余阻断项请在校验结果中查看" if len(issues) > 6 else ""
    return f"产业链已回填，但仍有待修复项：{details}{suffix}"


def _build_chain_quality_repair_request(
    chain_json: str,
    domain_id: str,
    issues: list[dict[str, str]],
    domain_yaml: str = "",
) -> str:
    issue_text = "\n".join(
        f"- {issue.get('code', 'CHAIN_QUALITY_INVALID')}: {issue.get('message', '')} {issue.get('detail', '')}".strip()
        for issue in issues
    )
    yaml_context = f"\n当前领域 YAML（用于确定产业范围，不得输出 YAML）：\n```yaml\n{domain_yaml}\n```\n" if domain_yaml else ""
    securities_context = _security_candidate_context(chain_json)
    has_identity_issue = any(
        str(issue.get("code") or "") == "OBJECT_IDENTITY_INPUT_INVALID" for issue in issues
    )
    identity_reminder = (
        "\n【重点修复】上述阻断项包含 OBJECT_IDENTITY_INPUT_INVALID：每个节点（包括 layer 0 根节点和所有 layer 1/2 节点）"
        "都必须包含完整的字典字段 `object_identity`（含 `role`、`research_profile`、`proposal`、`unresolved_reason`、`profile_materials`），"
        "绝不可省略或写为 null/字符串；顶层也必须包含 `stock_profiles` 数组。\n"
        if has_identity_issue
        else ""
    )
    return f"""当前产业链 JSON 已能解析，但没有通过正式创建质量闸门。请基于原 JSON 修订，并输出完整的新 JSON。

领域 ID 与 chain_id 必须保持：{domain_id}
{yaml_context}
{securities_context}

当前阻断项：
{issue_text}
{identity_reminder}
当前 JSON：
```json
{chain_json}
```

修订要求：
1. 只输出完整、合法、紧凑的一份 JSON；禁止 tool_call、Python、伪代码、校验脚本、YAML、解释、注释或省略号。
2. 如果原 JSON 的 layers 为空、层级分布错误或节点不完整，必须依据领域 YAML 和当前研究上下文重新构建完整产业链；不要原样返回空 layers，也不要把所有节点继续放在 layer 1。
{_CANONICAL_CHAIN_SCHEMA_RULES}
输出前自行检查 JSON 完整性和以上全部规则。"""


def _run_chain_json_stage(
    router: Any,
    task_class: Any,
    build_messages: Any,
    extract_json: Any,
    expected_domain_id: str,
    creation_context: dict[str, Any] | None,
    prompt: str,
    stage: str,
) -> tuple[str, str, str]:
    message_kwargs: dict[str, Any] = {
        "user_message": prompt,
        "conversation_history": [],
    }
    if creation_context:
        message_kwargs["creation_context"] = creation_context
    messages = build_messages(**message_kwargs)
    result = None
    content = ""
    for attempt in range(2):
        result = router.run_task(task_class(
            task_type="L0a_domain_wizard",
            domain_id="__system__",
            messages=messages,
            max_tokens=32768,
            metadata={
                "surface": "v2_domain_wizard",
                "stage": stage if attempt == 0 else stage + "_format_repair",
                "response_format": {"type": "json_object"},
            },
        ))
        record_task_result_slot_status(result, default_provider="deepseek")
        if result.get("status") != "success":
            return "", f"产业链{stage}失败：{friendly_error(str(result.get('error_category') or 'provider_error'))}", ""
        content = str(result.get("content") or "").strip()
        fenced = re.fullmatch(r'```(?:json)?\s*(.*?)\s*```', content, re.DOTALL)
        try:
            json.loads(fenced.group(1) if fenced else content)
            break
        except json.JSONDecodeError as exc:
            if attempt:
                return "", "产业链 JSON 格式补答后仍无法解析，未自动回填。", ""
            messages = [*messages, {"role": "assistant", "content": content},
                        {"role": "user", "content": f"仅修复上一份完整JSON的语法，不改业务判断、不增删对象。错误：{exc}。只返回完整JSON对象。"}]
    raw_output = extract_json(content)
    raw_json = _canonical_chain_json(raw_output)
    if raw_json:
        chain_json, error = _validate_extracted_chain(raw_json, expected_domain_id)
        return chain_json, error, raw_output
    if raw_output:
        return "", "产业链分步生成返回了非标准 JSON，需要非空 chain_id 和标准 layers，未自动回填。", raw_output
    return "", "产业链分步生成没有返回 JSON。", raw_output


def _should_generate_chain_separately(user_message: str) -> bool:
    text = str(user_message or "").strip().lower()
    return any(
        marker in text
        for marker in (
            "生成",
            "草稿",
            "配置",
            "产业链",
            "完整",
            "开始",
            "确认",
            "方案",
            "框架",
            "搭建",
            "创建",
            "构建",
            "输出",
            "梳理",
            "映射",
            "板块",
            "修复",
            "修改",
            "调整",
            "补充",
            "完善",
            "重生成",
            "object_identity",
            "yaml",
            "json",
            "start",
            "draft",
            "chain",
        )
    )


def _security_candidate_context(chain_json: str) -> str:
    from app.domains.securities import generation_security_candidates

    try:
        chain = json.loads(chain_json)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(chain, dict):
        return ""
    try:
        candidates = generation_security_candidates(chain)
    except ValueError:
        return "本地证券主表不可用，不能声称证券身份已核验。"
    return ("本草稿公司名称精确命中的证券身份候选（仅证明身份，不证明业务关联；未命中不得猜配）：\n"
            + json.dumps(candidates, ensure_ascii=False))


def _build_chain_generation_request(domain_yaml: str, domain_id: str, draft_chain_json: str = "") -> str:
    return f"""领域 YAML 已经生成，请据此补全产业链。

准确领域 ID：{domain_id or "请从 YAML 的 domain.id 读取"}

```yaml
{domain_yaml}
```
{_security_candidate_context(draft_chain_json)}

只输出一份完整、合法、紧凑的标准产业链 JSON。不要调用任何工具，不要输出 tool_call、Python、伪代码、校验脚本、YAML、解释、注释、示例或半截 JSON。JSON 必须包含：
1. chain_id 必须与 YAML 的 domain.id 完全一致。
2. 遵循下面列出的唯一标准：
{_CANONICAL_CHAIN_SCHEMA_RULES}
3. 只填写可审计的公司映射和产业事实；不要为了满足数量臆造公司、代码或事件。无法确认的参考信息应使用对应参考 scope，并提供证据，不能伪装成 A 股映射。

为避免输出截断，节点描述保持简短，只保留验收所需字段。输出前检查 JSON 是否完整、chain_id 是否非空、layers 是否存在。"""


def run_domain_wizard_chat(
    user_message: str,
    conversation_history: list[dict[str, Any]] | None = None,
    requested_domain_id: str = "",
    creation_context: dict[str, Any] | None = None,
    draft_domain_yaml: str = "",
    draft_chain_json: str = "",
) -> dict[str, Any]:
    try:
        LLMTask, build_router, llm_error_label = load_shared_router()
        build_messages, extract_json, extract_yaml = _load_prompt_helpers()
    except Exception:
        category = "provider_error"
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": friendly_error(category),
                "caption": "LLM 状态：其他",
            },
            "error": friendly_error(category),
        }

    normalized_message = str(user_message or "").strip()[:32000]
    requested_id = str(requested_domain_id or "").strip()[:64]
    generation_requested = _should_generate_chain_separately(normalized_message)
    current_domain_yaml = str(draft_domain_yaml or "").strip()[:MAX_DRAFT_CHARS]
    current_chain_json = str(draft_chain_json or "").strip()[:MAX_DRAFT_CHARS]
    model_user_message = normalized_message
    if requested_id:
        model_user_message = f"表单中用户填写的领域 ID 是 `{requested_id}`。生成配置时必须使用这个 ID，并保持 domain.id、chain_id 和 chains/{requested_id}.json 完全一致。\n\n用户请求：{normalized_message}"
    if generation_requested and (current_domain_yaml or current_chain_json):
        model_user_message += "\n\n以下是当前编辑器草稿。修订或重新生成时必须以它为输入，不要假设草稿不存在："
        if current_domain_yaml:
            model_user_message += f"\n当前领域 YAML：\n```yaml\n{current_domain_yaml}\n```"
        if current_chain_json:
            model_user_message += f"\n当前产业链 JSON：\n```json\n{current_chain_json}\n```"
    message_kwargs: dict[str, Any] = {
        "user_message": model_user_message,
        "conversation_history": _normalize_history(conversation_history),
    }
    if creation_context:
        message_kwargs["creation_context"] = creation_context
        if generation_requested:
            message_kwargs["user_message"] += (
                "\n\n本轮采用分步生成：先只输出完整领域 YAML，不要输出产业链 JSON、Python、伪代码、XML/tool_call 或任何工具调用；"
                "服务端会在下一步单独生成标准产业链 JSON。"
            )
    messages = build_messages(**message_kwargs)
    if generation_requested or current_chain_json:
        messages.insert(0, {"role": "system", "content": IDENTITY_GENERATION_RULES})
    router = build_router()
    result = router.run_task(
        LLMTask(
            task_type="L0a_domain_wizard",
            domain_id="__system__",
            messages=messages,
            max_tokens=32768,
            metadata={"surface": "v2_domain_wizard"},
        )
    )
    record_task_result_slot_status(result, default_provider="deepseek")
    if result.get("status") != "success":
        category = str(result.get("error_category") or "provider_error")
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": friendly_error(category),
                "caption": f"LLM 状态：{llm_error_label(category)}",
            },
            "error": friendly_error(category),
        }

    content = str(result.get("content") or "").strip()
    if not content:
        category = "empty_response"
        message = friendly_error(category)
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": message,
                "caption": f"LLM 状态：{llm_error_label(category)}",
            },
            "error": message,
        }
    domain_yaml, explanation = extract_yaml(content)
    domain_yaml = domain_yaml or current_domain_yaml
    raw_chain_output = extract_json(content)
    raw_chain_json = _canonical_chain_json(raw_chain_output)
    if not raw_chain_json and generation_requested and current_chain_json:
        draft_chain_candidate = _canonical_chain_json(current_chain_json)
        if draft_chain_candidate:
            raw_chain_output = draft_chain_candidate
            raw_chain_json = draft_chain_candidate
    detected_domain_id = _detected_domain_id(domain_yaml)
    expected_domain_id = requested_id or detected_domain_id
    if raw_chain_json:
        chain_json, chain_draft_error = _validate_extracted_chain(raw_chain_json, expected_domain_id)
    elif raw_chain_output:
        chain_json = ""
        chain_draft_error = "模型返回了非标准产业链 JSON，需要非空 chain_id 和标准 layers，未自动回填。"
    else:
        chain_json = ""
        chain_draft_error = "模型本轮没有返回产业链 JSON。"
    chain_stage_used = False
    if domain_yaml and not chain_json and generation_requested:
        chain_stage_used = True
        chain_json, chain_draft_error, raw_chain_output = _run_chain_json_stage(
            router,
            LLMTask,
            build_messages,
            extract_json,
            expected_domain_id,
            creation_context,
            _build_chain_generation_request(domain_yaml, expected_domain_id, current_chain_json),
            "chain_generation",
        )

    quality_base_json = chain_json or _canonical_chain_json(raw_chain_output)
    if quality_base_json:
        chain_quality_issues = _chain_quality_issues(
            domain_yaml,
            quality_base_json,
            expected_domain_id,
            creation_context,
        )
        if chain_quality_issues:
            # Whenever a structurally valid chain JSON draft was produced (even on a conversational turn),
            # or when generation/repair was requested, run automatic quality repair so missing
            # object_identity / schema gaps are fixed before returning the draft to the editor.
            if chain_stage_used or generation_requested or bool(chain_json):
                chain_stage_used = True
                repair_input = quality_base_json
                remaining_issues = chain_quality_issues
                repair_error = ""
                for repair_attempt in range(4):
                    repaired_chain_json, repair_error, _ = _run_chain_json_stage(
                        router,
                        LLMTask,
                        build_messages,
                        extract_json,
                        expected_domain_id,
                        creation_context,
                        _build_chain_quality_repair_request(
                            repair_input,
                            expected_domain_id,
                            remaining_issues,
                            domain_yaml,
                        ),
                        "chain_quality_repair" if repair_attempt == 0 else "chain_quality_repair_retry",
                    )
                    if not repaired_chain_json:
                        break
                    chain_json = repaired_chain_json
                    remaining_issues = _chain_quality_issues(
                        domain_yaml,
                        chain_json,
                        expected_domain_id,
                        creation_context,
                    )
                    if not remaining_issues:
                        break
                    repair_input = chain_json
                chain_draft_error = _format_chain_quality_error(remaining_issues)
                if repair_error and remaining_issues:
                    chain_draft_error = f"{chain_draft_error}；{repair_error}" if chain_draft_error else repair_error
            else:
                chain_draft_error = _format_chain_quality_error(chain_quality_issues)
    slot = str(result.get("key_slot") or "unknown")
    caption = f"LLM 来源：{slot}"
    if result.get("model"):
        caption += f" | 模型：{result.get('model')}"
    if result.get("selection_reason"):
        caption += f" | 命中策略：{result.get('selection_reason')}"
    if result.get("fallback_used"):
        caption += " | 状态：备用网关"

    return {
        "ok": True,
        "data": {
            "status": "success",
            "content": content,
            "domain_yaml": domain_yaml or None,
            "chain_json": chain_json or None,
            "explanation": explanation,
            "detected_domain_id": detected_domain_id,
            "chain_draft_status": "valid_structure" if chain_json else ("invalid_structure" if raw_chain_output else "missing"),
            "chain_draft_error": chain_draft_error or None,
            "chain_generation_stage_used": chain_stage_used,
            "caption": caption,
            "model": str(result.get("model") or ""),
            "key_slot": slot,
            "selection_reason": str(result.get("selection_reason") or ""),
            "fallback_used": bool(result.get("fallback_used")),
        },
        "error": None,
    }


__all__ = ["run_domain_wizard_chat"]
