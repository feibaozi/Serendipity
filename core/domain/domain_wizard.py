"""Domain wizard helpers for validating and saving generated domain configs."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from core.graph.domain_graph_generator import build_domain_global_graph
from core.graph.granularity import assess_chain_granularity
from core.graph.standards import DEFAULT_GRANULARITY_PROFILE, build_generation_standard_text
from core.graph.storage import save_domain_graph_artifacts
from core.llm.cache_control import invalidate_llm_task_cache
from core.domain.active_domains import ensure_domain_active
from core.domain.domain_creation_gate import DomainCreationGate
from core.stock.stock_resolver import normalize_a_share_mapping_chain
from utils.logger import logger


SYSTEM_PROMPT = """你是 Serendipity 的领域设计助手。

你的任务是把用户想研究的方向整理成可落地的领域配置，服务于领域监控、研究工作台和研究项目跟踪。

输出要求：
1. 先通过简短对话确认领域边界、研究周期、重点角度、数据偏好。
2. 当信息足够或用户要求直接生成时，输出一份完整的 `yaml` 代码块。
3. 最终稿必须同时输出一份完整的 `yaml` 代码块和一份完整的 `json` 代码块；
   只有用户明确要求只输出 YAML 时才省略 JSON。
4. 最后附上 3-5 句简短说明，解释关键设计选择。

硬约束：
- 不提供买卖建议、目标价或仓位建议。
- `domain.id` 使用稳定的 snake_case。
- 生成 YAML 时必须包含 `history.effective_from`、`history.config_version` 和 `history.chain_version`；保存流程会把缺省日期登记为创建日，非法占位日期会被拦截。
- `theme_hot` 与 `stock_five_dim` 字段名固定。
- `bottleneck` 下的权重字段统一以 `weight_` 开头。
- 各评分权重之和应接近 1.0。
- `international_signals` 必须是顶层字段。
- Final drafts must include both domain YAML and chain JSON unless the user explicitly asks for YAML only.
- New-domain Chain JSON must use the canonical `layers` schema only: layer 0 has exactly one root node, layer 1 has at least 5 subchain nodes, layer 2 has at least 20 detailed nodes. Do not output legacy `nodes`, root-only `children`, or free-form structures for new domains.
- YAML `chains` must be a non-empty list containing exactly `chains/{domain.id}.json`.
  The same exact ID must be copied to `domain.id`, the JSON `chain_id`, and the
  file name. For example, `agriculture_planting` maps to
  `chains/agriculture_planting.json`, never `chains/agriculture_planting_chain.json`.
- Layer-2 key nodes must include paired A-share mappings: `stocks.a_share` contains company short names, `a_share_tickers` contains matching six-digit A-share codes in the same order. Never put company names in `a_share_tickers`, and never put stock codes in `stocks.a_share`. At least 60% of layer-2 nodes need valid paired mappings and at least 70% need supply_data.
- 回复语言跟随用户。
- \u9762\u5411\u4e2d\u6587\u754c\u9762\u4f7f\u7528\u65f6\uff0c\u9886\u57df\u540d\u79f0\u3001\u9898\u6750\u3001\u4ea7\u4e1a\u94fe\u8282\u70b9\u3001\u50ac\u5316\u4e8b\u4ef6\u548c A \u80a1\u516c\u53f8\u540d\u5fc5\u987b\u4ee5\u4e2d\u6587\u4e3a\u4e3b\uff0cAI/GPU/HBM/CoWoS \u7b49\u884c\u4e1a\u7f29\u5199\u53ef\u4ee5\u4fdd\u7559\u3002
"""
SYSTEM_PROMPT = SYSTEM_PROMPT + "\n\n" + build_generation_standard_text(DEFAULT_GRANULARITY_PROFILE)
SYSTEM_PROMPT = SYSTEM_PROMPT + """

新领域保存闸门标准（最终优先级最高）：
- 新领域 Chain JSON 必须使用 layers 标准结构；legacy nodes、root-only children、自由结构只能作为草稿，不能作为最终保存稿。
- layer 0 必须且只能有 1 个根节点；layer 1 至少 5 条业务子产业链；layer 2 至少 20 个细分环节，总节点数不少于 25。
- 至少 15 个去重 A 股六位代码；至少 60% 的 layer 2 节点同时具备 stocks.a_share 与 a_share_tickers。
- 至少 70% 的 layer 2 节点具备 supply_data，且 supply_gap_pct、expansion_cycle_months、price_change_6m 必须是数字。
- 最终稿必须能生成非空全局图谱与不少于 5 条子产业链，否则用户无法保存。
- 如果历史对话中已经出现不符合上述规则的 YAML 或 JSON，只把它当作待修复草稿，
  不要照抄其中的链路 ID、`chains` 路径或旧版 `nodes` 结构。
- 当用户要求在已有 YAML 基础上补链时，只返回一份从头完整生成的 `json` 代码块，
  不返回 YAML、解释、注释或 JSON 片段。
"""


class DomainWizard:
    """Validate, normalize, preview, and persist generated domain drafts."""

    def __init__(self) -> None:
        self.config_dir = Path("config/domains")
        self.chains_dir = Path("config/chains")
        self.graphs_dir = Path("config/graphs")
        self.logs_dir = self.config_dir / "design_logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def _normalize_stock_five_dim_overrides(self, overrides: dict[str, Any]) -> dict[str, Any]:
        stock_cfg = dict((overrides or {}).get("stock_five_dim") or {})
        if not stock_cfg:
            return overrides or {}

        normalized = {
            "weight_purity": float(stock_cfg.get("weight_purity", stock_cfg.get("purity", 0.0)) or 0.0),
            "weight_financial": float(stock_cfg.get("weight_financial", stock_cfg.get("financial", stock_cfg.get("fundamental", 0.0))) or 0.0),
            "weight_capital": float(stock_cfg.get("weight_capital", stock_cfg.get("capital_flow", 0.0)) or 0.0),
            "weight_technical": float(stock_cfg.get("weight_technical", stock_cfg.get("technical", 0.0)) or 0.0),
            "weight_risk": float(stock_cfg.get("weight_risk", stock_cfg.get("risk", 0.0)) or 0.0),
        }
        if normalized["weight_risk"] == 0.0:
            normalized["weight_risk"] = float(stock_cfg.get("valuation", 0.0) or 0.0) + float(stock_cfg.get("sentiment", 0.0) or 0.0)

        return self._replace_override_block(overrides or {}, "stock_five_dim", normalized)

    def _normalize_theme_hot_overrides(self, overrides: dict[str, Any]) -> dict[str, Any]:
        theme_cfg = dict((overrides or {}).get("theme_hot") or {})
        if not theme_cfg:
            return overrides or {}

        normalized = {
            "weight_limit_up": float(theme_cfg.get("weight_limit_up", theme_cfg.get("limit_up_weight", 0.30)) or 0.0),
            "weight_capital": float(theme_cfg.get("weight_capital", theme_cfg.get("capital_flow_weight", 0.25)) or 0.0),
            "weight_catalyst": float(theme_cfg.get("weight_catalyst", theme_cfg.get("news_catalyst_weight", theme_cfg.get("sentiment_weight", 0.25))) or 0.0),
            "weight_continuity": float(theme_cfg.get("weight_continuity", theme_cfg.get("continuity_weight", 0.20)) or 0.0),
        }
        return self._replace_override_block(overrides or {}, "theme_hot", normalized)

    def _normalize_bottleneck_overrides(self, overrides: dict[str, Any]) -> dict[str, Any]:
        bottleneck_cfg = dict((overrides or {}).get("bottleneck") or {})
        if not bottleneck_cfg:
            return overrides or {}

        normalized: dict[str, float] = {}
        if isinstance(bottleneck_cfg.get("dimensions"), list):
            for item in bottleneck_cfg.get("dimensions", []):
                if not isinstance(item, dict):
                    continue
                for name, weight in item.items():
                    if name in {"note", "description", "display_name"}:
                        continue
                    try:
                        key = str(name)
                        if not key.startswith("weight_"):
                            key = f"weight_{key}"
                        normalized[key] = float(weight)
                    except (TypeError, ValueError):
                        continue

        for name, weight in bottleneck_cfg.items():
            if name == "dimensions":
                continue
            if not isinstance(weight, (int, float)):
                continue
            key = str(name)
            if not key.startswith("weight_"):
                key = f"weight_{key}"
            normalized[key] = float(weight)

        return self._replace_override_block(overrides or {}, "bottleneck", normalized)

    def _replace_override_block(self, overrides: dict[str, Any], block_name: str, values: dict[str, float]) -> dict[str, Any]:
        fixed = dict(overrides or {})
        total = sum(values.values())
        if total > 0 and abs(total - 1.0) > 0.0001:
            values = {key: round(value / total, 4) for key, value in values.items()}
        fixed[block_name] = values
        return fixed

    def _normalize_domain_yaml_for_save(self, content: str, domain_id: str, *, has_chain_json: bool = False) -> str:
        raw = yaml.safe_load(content) or {}
        if not isinstance(raw, dict):
            raise ValueError("Domain YAML must parse to a mapping.")

        raw.setdefault("domain", {})
        raw["domain"]["id"] = domain_id
        raw.setdefault("data_sources", {})
        raw.setdefault("international_signals", [])
        raw.setdefault("keywords", {"high": [], "medium": []})
        raw.setdefault("catalyst_calendar", [])
        raw["chains"] = [f"chains/{domain_id}.json"] if has_chain_json else []

        history = raw.get("history") if isinstance(raw.get("history"), dict) else {}
        creation_date = date.today().isoformat()
        history.setdefault("effective_from", creation_date)
        history.setdefault("config_version", f"domain_config_{creation_date.replace('-', '')}_v1")
        history.setdefault("chain_version", f"chain_config_{creation_date.replace('-', '')}_v1")
        raw["history"] = history

        overrides = raw.get("scoring_overrides") or {}
        overrides = self._normalize_theme_hot_overrides(overrides)
        overrides = self._normalize_bottleneck_overrides(overrides)
        overrides = self._normalize_stock_five_dim_overrides(overrides)
        raw["scoring_overrides"] = overrides
        return yaml.safe_dump(raw, allow_unicode=True, sort_keys=False)

    def _normalize_name_literal(self, value: str) -> str:
        text = str(value or "")
        if "\\u" not in text and "\\x" not in text:
            return text
        try:
            return text.encode("utf-8").decode("unicode_escape")
        except Exception:
            return text

    def _safe_json_loads(self, content: str, label: str = "json") -> dict[str, Any]:
        text = str(content or "").strip()
        if not text:
            raise ValueError(f"{label} is empty.")

        fence_match = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass

        snippet = text[:200] + ("..." if len(text) > 200 else "")
        raise ValueError(f"Cannot parse {label} as JSON. Content starts with: {snippet}")

    def _iter_chain_nodes(self, payload: dict[str, Any]):
        if payload.get("layers"):
            for layer in payload.get("layers", []) or []:
                for node in layer.get("nodes", []) or []:
                    yield node
        if payload.get("nodes"):
            for node in payload.get("nodes", []) or []:
                yield node
        global_chain = ((payload.get("structure") or {}).get("global_chain") or {})
        for node in global_chain.get("nodes", []) or []:
            yield node
        for subchain in global_chain.get("children", []) or []:
            for node in subchain.get("nodes", []) or []:
                yield node

    def _node_has_a_share_mapping(self, node: dict[str, Any]) -> bool:
        return self._node_has_valid_a_share_pair(node)

    def _node_has_valid_a_share_pair(self, node: dict[str, Any]) -> bool:
        stocks = node.get("stocks") or {}
        overseas_markers = ("\u6e2f\u80a1", "\u7f8e\u80a1", ".HK", ".US", "ADR")
        names = [
            str(name or "").strip()
            for name in stocks.get("a_share") or []
            if str(name or "").strip() and not any(marker in str(name or "") for marker in overseas_markers)
        ]
        tickers = [str(code or "").strip() for code in node.get("a_share_tickers") or [] if str(code or "").strip()]
        valid_tickers = [code for code in tickers if re.fullmatch(r"\d{6}", code)]
        return bool(names) and bool(valid_tickers) and len(names) == len(valid_tickers) == len(tickers)

    def _collect_a_share_mapping_format_errors(self, chain_data: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        for node in self._iter_chain_nodes(chain_data):
            node_id = str(node.get("id") or node.get("name") or "<unknown>").strip()
            stocks = node.get("stocks") or {}
            overseas_markers = ("\u6e2f\u80a1", "\u7f8e\u80a1", ".HK", ".US", "ADR")
            names = [
                str(name or "").strip()
                for name in stocks.get("a_share") or []
                if str(name or "").strip() and not any(marker in str(name or "") for marker in overseas_markers)
            ]
            tickers = [str(code or "").strip() for code in node.get("a_share_tickers") or [] if str(code or "").strip()]
            invalid_tickers = [code for code in tickers if not re.fullmatch(r"\d{6}", code)]
            if invalid_tickers:
                errors.append(f"{node_id}: a_share_tickers \u53ea\u80fd\u586b\u5199\u516d\u4f4d\u80a1\u7968\u4ee3\u7801\uff0c\u53d1\u73b0 {', '.join(invalid_tickers[:3])}")
            if tickers and not names:
                errors.append(f"{node_id}: \u6709 a_share_tickers \u4f46\u7f3a\u5c11 stocks.a_share \u516c\u53f8\u540d")
            if names and tickers and len(names) != len(tickers):
                errors.append(f"{node_id}: stocks.a_share \u4e0e a_share_tickers \u6570\u91cf\u4e0d\u4e00\u81f4\uff0c\u65e0\u6cd5\u5f62\u6210 \u4ee3\u7801+\u516c\u53f8\u540d \u6620\u5c04")
            if any(re.fullmatch(r"\d{6}", name) for name in names):
                errors.append(f"{node_id}: stocks.a_share \u5e94\u586b\u5199\u516c\u53f8\u540d\uff0c\u4e0d\u5e94\u586b\u5199\u80a1\u7968\u4ee3\u7801")
        return errors

    def _node_has_supplier_context(self, node: dict[str, Any]) -> bool:
        stocks = node.get("stocks") or {}
        return bool(node.get("key_suppliers") or stocks.get("a_share") or stocks.get("overseas") or node.get("a_share_tickers"))

    def _node_has_supply_data(self, node: dict[str, Any]) -> bool:
        supply_data = node.get("supply_data") or {}
        if not isinstance(supply_data, dict):
            return False
        return any(
            key in supply_data
            for key in (
                "supply_gap_pct",
                "expansion_cycle_months",
                "price_change_6m",
                "domestic_substitution_rate",
                "supplier_concentration",
                "china_import_dependency",
            )
        )

    def _collect_chain_completeness_metrics(self, chain_data: dict[str, Any]) -> dict[str, Any]:
        nodes = list(self._iter_chain_nodes(chain_data))
        node_count = len(nodes)
        mapped_node_count = sum(1 for node in nodes if self._node_has_a_share_mapping(node))
        supplier_node_count = sum(1 for node in nodes if self._node_has_supplier_context(node))
        supply_node_count = sum(1 for node in nodes if self._node_has_supply_data(node))
        mapping_format_errors = self._collect_a_share_mapping_format_errors(chain_data)
        ticker_count = 0
        for node in nodes:
            tickers = [str(code).strip() for code in (node.get("a_share_tickers") or []) if str(code).strip()]
            ticker_count += len(set(tickers))
        return {
            "node_count": node_count,
            "mapped_node_count": mapped_node_count,
            "supplier_node_count": supplier_node_count,
            "supply_node_count": supply_node_count,
            "a_share_ticker_count": ticker_count,
            "mapping_format_error_count": len(mapping_format_errors),
            "mapping_format_errors": mapping_format_errors[:10],
            "mapping_coverage_pct": round(mapped_node_count / node_count * 100, 1) if node_count else 0.0,
            "supplier_coverage_pct": round(supplier_node_count / node_count * 100, 1) if node_count else 0.0,
            "supply_coverage_pct": round(supply_node_count / node_count * 100, 1) if node_count else 0.0,
        }

    def _normalize_chain_json_for_save(self, content: str, domain_id: str) -> str:
        content_stripped = re.sub(r"^//.*\n", "", str(content or ""), count=1)
        data = self._safe_json_loads(content_stripped, label=f"chain_json for {domain_id}")
        data["chain_id"] = domain_id
        data = normalize_a_share_mapping_chain(data)

        overseas_markers = ("港股", "美股", ".HK", ".US", "ADR")
        for node in self._iter_chain_nodes(data):
            if isinstance(node.get("key_suppliers"), list):
                node["key_suppliers"] = [self._normalize_name_literal(name) for name in node.get("key_suppliers", [])]
            stocks = dict(node.get("stocks") or {})
            a_share = [self._normalize_name_literal(name) for name in (stocks.get("a_share") or [])]
            overseas = [self._normalize_name_literal(name) for name in (stocks.get("overseas") or [])]
            clean_a_share: list[str] = []
            for name in a_share:
                if any(marker in name for marker in overseas_markers):
                    if name not in overseas:
                        overseas.append(name)
                elif name not in clean_a_share:
                    clean_a_share.append(name)
            if stocks or clean_a_share or overseas:
                stocks["a_share"] = clean_a_share
                stocks["overseas"] = list(dict.fromkeys(overseas))
                node["stocks"] = stocks
            if isinstance(node.get("a_share_tickers"), list):
                clean_tickers = []
                for code in node.get("a_share_tickers", []) or []:
                    text = str(code or "").strip()
                    if re.fullmatch(r"\d{6}", text) and text not in clean_tickers:
                        clean_tickers.append(text)
                node["a_share_tickers"] = clean_tickers

        return json.dumps(data, ensure_ascii=False, indent=2)

    def _collect_granularity_issue_codes(self, preview: dict[str, Any]) -> list[str]:
        issues = (preview.get("chain_granularity") or {}).get("issues") or []
        return [str(issue.get("code") or "") for issue in issues if issue.get("code")]

    def _build_refinement_focus_points(self, preview: dict[str, Any]) -> list[str]:
        issue_codes = set(self._collect_granularity_issue_codes(preview))
        metrics = (preview.get("chain_granularity") or {}).get("metrics") or {}
        profile = DEFAULT_GRANULARITY_PROFILE
        focus_points: list[str] = []

        if "EMPTY_CHAIN" in issue_codes:
            focus_points.append("当前产业链还是空的，先补出主链、关键环节和代表节点。")
        if {"TOO_FEW_NODES_ERROR", "TOO_FEW_NODES_WARNING"} & issue_codes:
            focus_points.append(
                f"节点数量偏少，建议至少补到 {profile.min_nodes_warning} 个节点，并覆盖上游、中游、下游关键环节。"
            )
        if "TOO_FEW_TOP_LEVEL_SUBCHAINS" in issue_codes:
            current = int(metrics.get("top_level_branch_count", 0) or 0)
            focus_points.append(
                f"当前只有 {current} 条一级子产业链，建议扩到至少 {profile.min_top_level_subchains} 条，避免结构过于扁平。"
            )
        if "SHALLOW_DEPTH" in issue_codes:
            focus_points.append("层级偏浅，建议形成总链、子产业链、关键节点至少 3 层结构。")
        if "TOO_FEW_INTERNAL_NODES" in issue_codes:
            focus_points.append("中间层节点偏少，建议补充关键加工、制造、材料或设备环节。")
        if "HIGH_LEAF_RATIO" in issue_codes:
            focus_points.append("叶子节点占比过高，建议增加可承接上下游关系的中间节点。")

        if not focus_points:
            for issue in (preview.get("chain_granularity") or {}).get("issues") or []:
                detail = str(issue.get("detail") or "").strip()
                if detail:
                    focus_points.append(detail)
        return focus_points[:4]

    def _build_refinement_prompt(self, preview: dict[str, Any]) -> str:
        focus_points = self._build_refinement_focus_points(preview)
        if not focus_points:
            return ""
        lines = ["建议先沿着下面这些方向细化，再继续生成领域配置："]
        lines.extend(f"{index}. {point}" for index, point in enumerate(focus_points, start=1))
        lines.append("请直接返回更新后的 domain YAML 和 chain JSON，我会继续帮你校对。")
        return "\n".join(lines)

    def _build_action_reason(self, issue_codes: list[str], quality_gate_issues: list[dict[str, Any]] | None = None) -> str:
        if quality_gate_issues:
            return str(quality_gate_issues[0].get("message") or "当前结果还需要继续细化，建议先补齐结构后再保存。")
        labels = {
            "EMPTY_CHAIN": "产业链为空",
            "TOO_FEW_NODES_ERROR": "节点过少",
            "TOO_FEW_NODES_WARNING": "节点偏少",
            "TOO_FEW_TOP_LEVEL_SUBCHAINS": "子产业链不足",
            "SHALLOW_DEPTH": "层级过浅",
            "TOO_FEW_INTERNAL_NODES": "中间节点不足",
            "HIGH_LEAF_RATIO": "叶子节点过多",
        }
        ordered = [labels[code] for code in labels if code in issue_codes]
        if not ordered:
            return "当前结果还需要继续细化，建议先补齐结构后再保存。"
        return f"主要问题：{'、'.join(ordered[:3])}。"

    def _looks_garbled_text(self, value: str) -> bool:
        text = str(value or "").strip()
        if not text:
            return False
        suspicious_markers = ("�", "鈥", "锛", "銆", "馃", "鈫", "鏄", "鏈", "鍏")
        return any(marker in text for marker in suspicious_markers)

    def _has_cjk_text(self, value: Any) -> bool:
        return bool(re.search(r"[\u4e00-\u9fff]", str(value or "")))

    def _collect_language_gate_texts(self, yaml_data: dict[str, Any], chain_data: dict[str, Any] | None = None) -> list[str]:
        texts: list[str] = []

        def add(value: Any) -> None:
            if isinstance(value, str):
                value = value.strip()
                if value:
                    texts.append(value)
            elif isinstance(value, list):
                for item in value:
                    add(item)
            elif isinstance(value, dict):
                for item in value.values():
                    add(item)

        domain_meta = yaml_data.get("domain") or {}
        add(domain_meta.get("name"))
        add(domain_meta.get("description"))
        add((yaml_data.get("keywords") or {}).get("high") or [])
        add((yaml_data.get("keywords") or {}).get("medium") or [])
        for item in yaml_data.get("catalyst_calendar") or []:
            if isinstance(item, dict):
                add(item.get("event"))
                add(item.get("impact"))
            else:
                add(item)

        if isinstance(chain_data, dict):
            add(chain_data.get("chain_name"))
            add(chain_data.get("root_product"))
            root = ((chain_data.get("structure") or {}).get("global_chain") or {})
            add(root.get("name"))
            for node in self._iter_chain_nodes(chain_data):
                add(node.get("name"))
                add(node.get("key_suppliers") or [])
                stocks = node.get("stocks") or {}
                add(stocks.get("a_share") or [])
        return texts

    def _language_gate_summary(self, yaml_data: dict[str, Any], chain_data: dict[str, Any] | None = None) -> dict[str, Any]:
        texts = self._collect_language_gate_texts(yaml_data, chain_data)
        checked = [text for text in texts if len(str(text).strip()) >= 2]
        cjk_count = sum(1 for text in checked if self._has_cjk_text(text))
        ratio = round(cjk_count / len(checked) * 100, 1) if checked else 0.0
        return {"checked_count": len(checked), "cjk_count": cjk_count, "cjk_ratio_pct": ratio}

    def _collect_quality_gate_issues(self, yaml_data: dict[str, Any], generated: dict[str, Any], preview: dict[str, Any]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        domain_meta = yaml_data.get("domain") or {}
        data_sources = yaml_data.get("data_sources") or {}
        keywords = yaml_data.get("keywords") or {}
        overrides = yaml_data.get("scoring_overrides") or {}

        def add_issue(message: str, detail: str = "", severity: str = "ERROR", code: str = "") -> None:
            issues.append({
                "severity": severity,
                "message": message,
                "detail": detail,
                "code": code,
            })

        if not generated.get("chain_json"):
            add_issue(
                "必须同时生成产业链 JSON 后才能保存领域。",
                "只保存 YAML 会导致工作台、图谱和后续初始化流程不完整。",
                code="MISSING_CHAIN_JSON",
            )

        if not str(domain_meta.get("name") or "").strip():
            add_issue("domain.name 不能为空。", code="MISSING_DOMAIN_NAME")
        if not str(domain_meta.get("description") or "").strip():
            add_issue(
                "domain.description 为空。",
                "建议补充一句领域边界说明，方便后续识别与维护。",
                severity="WARNING",
                code="MISSING_DOMAIN_DESCRIPTION",
            )
        if not str(domain_meta.get("icon") or "").strip():
            add_issue(
                "domain.icon 为空。",
                "将使用默认图标，不影响领域加载。",
                severity="WARNING",
                code="MISSING_DOMAIN_ICON",
            )

        for field_name in ("name", "description"):
            if self._looks_garbled_text(domain_meta.get(field_name, "")):
                add_issue(
                    f"domain.{field_name} 可能存在乱码。",
                    "建议回到向导中重新生成中文名称或描述。",
                    severity="WARNING",
                    code=f"DOMAIN_{field_name.upper()}_GARBLE",
                )

        chain_data_for_language_gate = None
        if generated.get("chain_json"):
            try:
                chain_data_for_language_gate = self._safe_json_loads(
                    preview.get("normalized_chain_json") or generated.get("chain_json") or "",
                    label="chain_json language gate",
                )
            except Exception:
                chain_data_for_language_gate = None
        language_summary = self._language_gate_summary(yaml_data, chain_data_for_language_gate)
        if language_summary["checked_count"] >= 4 and language_summary["cjk_ratio_pct"] < 50.0:
            add_issue(
                "\u9886\u57df\u5c55\u793a\u5b57\u6bb5\u9700\u8981\u4ee5\u4e2d\u6587\u4e3a\u4e3b\u3002",
                f"\u5f53\u524d\u4ec5 {language_summary['cjk_count']}/{language_summary['checked_count']} \u4e2a\u5c55\u793a\u5b57\u6bb5\u5305\u542b\u4e2d\u6587\uff08{language_summary['cjk_ratio_pct']}%\uff09\u3002\u8bf7\u5c06\u9886\u57df\u540d\u79f0\u3001\u9898\u6750\u3001\u4ea7\u4e1a\u94fe\u8282\u70b9\u3001\u50ac\u5316\u4e8b\u4ef6\u548c\u80a1\u7968\u540d\u6539\u4e3a\u4e2d\u6587\uff0cAI/GPU/HBM \u7b49\u7f29\u5199\u53ef\u4ee5\u4fdd\u7559\u3002",
                code="DISPLAY_LANGUAGE_NOT_CHINESE",
            )

        commodity_sources = data_sources.get("commodity_prices") or []
        macro_sources = data_sources.get("macro_indicators") or []
        if not isinstance(commodity_sources, list):
            add_issue("data_sources.commodity_prices 必须是列表。", code="COMMODITY_SOURCES_INVALID")
        if not isinstance(macro_sources, list):
            add_issue("data_sources.macro_indicators 必须是列表。", code="MACRO_SOURCES_INVALID")

        high_keywords = keywords.get("high") or []
        medium_keywords = keywords.get("medium") or []
        if not isinstance(high_keywords, list) or not isinstance(medium_keywords, list):
            add_issue("keywords.high / keywords.medium 必须是列表。", code="KEYWORDS_INVALID")
        if isinstance(high_keywords, list) and len(high_keywords) == 0:
            add_issue(
                "高优先级关键词为空。",
                "建议至少配置一组高优先级关键词，保证题材发现与新闻匹配效果。",
                severity="WARNING",
                code="HIGH_KEYWORDS_EMPTY",
            )

        theme_hot = overrides.get("theme_hot") or {}
        theme_hot_sum = sum(float(theme_hot.get(key, 0) or 0) for key in (
            "weight_limit_up", "weight_capital", "weight_catalyst", "weight_continuity"
        ))
        if theme_hot and abs(theme_hot_sum - 1.0) > 0.02:
            add_issue("theme_hot 权重和必须接近 1.0。", f"当前为 {theme_hot_sum:.4f}。", code="THEME_WEIGHT_SUM_INVALID")

        stock_five_dim = overrides.get("stock_five_dim") or {}
        stock_weight_sum = sum(float(stock_five_dim.get(key, 0) or 0) for key in (
            "weight_purity", "weight_financial", "weight_capital", "weight_technical", "weight_risk"
        ))
        if stock_five_dim and abs(stock_weight_sum - 1.0) > 0.02:
            add_issue("stock_five_dim 权重和必须接近 1.0。", f"当前为 {stock_weight_sum:.4f}。", code="STOCK_WEIGHT_SUM_INVALID")

        bottleneck = overrides.get("bottleneck") or {}
        bottleneck_items = [
            (key, float(value))
            for key, value in bottleneck.items()
            if str(key).startswith("weight_") and isinstance(value, (int, float))
        ]
        if bottleneck and not (4 <= len(bottleneck_items) <= 6):
            add_issue("bottleneck 必须包含 4-6 个维度。", f"当前识别到 {len(bottleneck_items)} 个。", code="BOTTLENECK_DIM_COUNT_INVALID")
        bottleneck_sum = sum(value for _, value in bottleneck_items)
        if bottleneck_items and abs(bottleneck_sum - 1.0) > 0.02:
            add_issue("bottleneck 权重和必须接近 1.0。", f"当前为 {bottleneck_sum:.4f}。", code="BOTTLENECK_WEIGHT_SUM_INVALID")

        chain_granularity = preview.get("chain_granularity") or {}
        for issue in chain_granularity.get("issues") or []:
            add_issue(
                "产业链图谱体检未通过，需继续细化后再保存。",
                f"{issue.get('message', '')} {issue.get('detail', '')}".strip(),
                severity="ERROR" if issue.get("severity") == "ERROR" else "WARNING",
                code=str(issue.get("code") or "CHAIN_QUALITY_GATE"),
            )

        graph_preview = preview.get("graph_preview") or {}
        subchain_count = int(graph_preview.get("subchain_count", 0) or 0)
        if generated.get("chain_json") and subchain_count < DEFAULT_GRANULARITY_PROFILE.min_top_level_subchains:
            add_issue(
                "子产业链数量不足，不能支撑后续工作台导航。",
                f"当前仅识别到 {subchain_count} 个子产业链。",
                severity="WARNING",
                code="SUBCHAIN_COUNT_TOO_FEW",
            )


        completeness = preview.get("chain_completeness") or {}
        node_count = int(completeness.get("node_count", 0) or 0)
        mapped_node_count = int(completeness.get("mapped_node_count", 0) or 0)
        supply_node_count = int(completeness.get("supply_node_count", 0) or 0)
        mapping_coverage = float(completeness.get("mapping_coverage_pct", 0) or 0)
        supply_coverage = float(completeness.get("supply_coverage_pct", 0) or 0)
        mapping_format_errors = completeness.get("mapping_format_errors") or []
        if generated.get("chain_json") and mapping_format_errors:
            add_issue(
                "A \u80a1\u6620\u5c04\u5fc5\u987b\u7edf\u4e00\u4e3a\u516c\u53f8\u540d\u4e0e\u516d\u4f4d\u4ee3\u7801\u4e00\u4e00\u914d\u5bf9\u3002",
                "\uff1b".join(str(item) for item in mapping_format_errors[:8]),
                code="A_SHARE_MAPPING_FORMAT_INVALID",
            )
        if generated.get("chain_json") and node_count > 0:
            if mapped_node_count == 0:
                add_issue(
                    "Chain JSON is missing A-share mappings, so stock pools and financial backfill targets cannot be generated.",
                    "Add stocks.a_share or a_share_tickers to key nodes; do not output node names only.",
                    code="MISSING_A_SHARE_MAPPING",
                )
            elif mapping_coverage < 50.0:
                add_issue(
                    "Chain A-share mapping coverage is low.",
                    f"Only {mapped_node_count}/{node_count} nodes have A-share mappings ({mapping_coverage:.1f}%).",
                    severity="WARNING",
                    code="LOW_A_SHARE_MAPPING_COVERAGE",
                )
            if supply_node_count == 0:
                add_issue(
                    "Chain JSON is missing supply_data, so bottleneck scores cannot be generated.",
                    "Add supply_gap_pct, expansion_cycle_months, price_change_6m, and related supply metrics to bottleneck-relevant nodes.",
                    code="MISSING_SUPPLY_DATA",
                )
            elif supply_coverage < 50.0:
                add_issue(
                    "Chain supply_data coverage is low.",
                    f"Only {supply_node_count}/{node_count} nodes have supply metrics ({supply_coverage:.1f}%).",
                    severity="WARNING",
                    code="LOW_SUPPLY_DATA_COVERAGE",
                )
        return issues

    def suggest_next_actions(self, preview: dict[str, Any]) -> dict[str, Any]:
        readiness = (preview.get("save_readiness") or {}).get("status", "ready")
        issue_codes = self._collect_granularity_issue_codes(preview)
        quality_gate_issues = preview.get("quality_gate_issues") or []
        focus_points = self._build_refinement_focus_points(preview)
        refinement_prompt = self._build_refinement_prompt(preview)

        if quality_gate_issues:
            focus_points = focus_points + [issue.get("message", "") for issue in quality_gate_issues[:3]]
            focus_points = [point for point in focus_points if point]

        if readiness == "blocked":
            return {
                "recommended_action": "refine_in_chat",
                "headline": "建议先继续细化，再保存领域配置",
                "reason": self._build_action_reason(issue_codes, quality_gate_issues),
                "focus_points": focus_points,
                "refinement_prompt": refinement_prompt,
                "allow_save": False,
            }
        if readiness == "needs_attention":
            return {
                "recommended_action": "review_then_save",
                "headline": "可以保存，但建议先检查结构完整性",
                "reason": self._build_action_reason(issue_codes, quality_gate_issues),
                "focus_points": focus_points,
                "refinement_prompt": refinement_prompt,
                "allow_save": True,
            }
        return {
            "recommended_action": "save_now",
            "headline": "配置已经达到保存条件，可以直接落库",
            "reason": "结构和质量检查已基本通过，适合进入下一步初始化流程。",
            "focus_points": [],
            "refinement_prompt": "",
            "allow_save": True,
        }

    def inspect_generated_domain(self, generated: dict[str, Any], domain_id: str) -> dict[str, Any]:
        preview: dict[str, Any] = {
            "domain_id": domain_id,
            "save_readiness": {"status": "ready", "message": "校对通过，可直接保存。"},
        }
        yaml_data: dict[str, Any] = {}

        if generated.get("domain_yaml"):
            normalized_yaml = self._normalize_domain_yaml_for_save(
                generated["domain_yaml"],
                domain_id,
                has_chain_json=bool(generated.get("chain_json")),
            )
            yaml_data = yaml.safe_load(normalized_yaml) or {}
            preview["normalized_domain_yaml"] = normalized_yaml
            preview["domain_preview"] = {
                "name": ((yaml_data.get("domain") or {}).get("name") or domain_id),
                "chain_refs": len(yaml_data.get("chains") or []),
                "keyword_high_count": len(((yaml_data.get("keywords") or {}).get("high") or [])),
                "keyword_medium_count": len(((yaml_data.get("keywords") or {}).get("medium") or [])),
                "international_signal_count": len(yaml_data.get("international_signals") or []),
            }

        if generated.get("chain_json"):
            normalized_chain = self._normalize_chain_json_for_save(generated["chain_json"], domain_id)
            chain_data = json.loads(normalized_chain)
            granularity = assess_chain_granularity(chain_data, domain_id=domain_id, profile=DEFAULT_GRANULARITY_PROFILE)
            preview["normalized_chain_json"] = normalized_chain
            preview["chain_data"] = chain_data
            preview["chain_granularity"] = {
                "status": granularity["status"],
                "profile": DEFAULT_GRANULARITY_PROFILE.name,
                "metrics": granularity["metrics"],
                "issues": [
                    {
                        "severity": issue.severity,
                        "message": issue.message,
                        "detail": issue.detail,
                        "code": issue.code,
                    }
                    for issue in granularity["issues"]
                ],
            }
            graph, subchains = build_domain_global_graph(domain_id, chain_data)
            preview["graph_preview"] = {
                "node_count": len(graph.nodes),
                "edge_count": len(graph.edges),
                "subchain_count": len(subchains),
                "title": graph.title,
            }
            preview["chain_completeness"] = self._collect_chain_completeness_metrics(chain_data)

            creation_gate = DomainCreationGate().validate(
                domain_id=domain_id,
                yaml_data=yaml_data,
                chain_data=chain_data,
            )
            preview["creation_gate"] = creation_gate.to_dict()

            if granularity["status"] == "error":
                preview["save_readiness"] = {
                    "status": "blocked",
                    "message": "产业链颗粒度未达标，建议先回到对话继续细化后再保存。",
                }
            elif granularity["status"] == "warning":
                preview["save_readiness"] = {
                    "status": "needs_attention",
                    "message": "产业链可保存，但存在待优化项，建议先检查图谱体检结果。",
                }

        quality_gate_issues = self._collect_quality_gate_issues(yaml_data, generated, preview)
        creation_gate = preview.get("creation_gate") or {}
        for issue in creation_gate.get("issues") or []:
            if issue.get("severity") == "ERROR" and not any(existing.get("code") == issue.get("code") for existing in quality_gate_issues):
                quality_gate_issues.append({
                    "severity": "ERROR",
                    "message": issue.get("message") or "New-domain creation gate failed.",
                    "detail": issue.get("detail") or "",
                    "code": issue.get("code") or "CREATION_GATE_FAILED",
                })
        preview["quality_gate_issues"] = quality_gate_issues
        if quality_gate_issues:
            error_count = sum(1 for issue in quality_gate_issues if issue.get("severity") == "ERROR")
            preview["save_readiness"] = {
                "status": "blocked" if error_count else "needs_attention",
                "message": f"创建质量闸门未通过：{quality_gate_issues[0].get('message', '请继续完善领域配置。')}",
            }

        preview["action_recommendation"] = self.suggest_next_actions(preview)
        return preview
    def generate_domain(self, conversation: list[dict[str, str]], gateway=None) -> dict[str, str]:
        conversation = (conversation or [])[-12:]
        conv_text = "\n".join(
            f"{'用户' if message.get('role') == 'user' else '助手'}: {str(message.get('content', '') or '')[:4000]}"
            for message in conversation
        )
        gen_prompt = (
            "请根据下面的对话整理领域配置，输出 YAML 草稿；如果你能构建产业链，也请一并输出 JSON 草稿。\n\n"
            f"对话记录:\n{conv_text}\n\n"
            "输出顺序：\n"
            "1. ```yaml``` 代码块\n"
            "2. 可选的 ```json``` 代码块\n"
            "3. 3-5 句配置说明\n"
            "只整理用户提供的领域配置，不执行外部操作，不输出买卖、仓位或交易指令。\n"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": gen_prompt},
        ]
        if gateway is not None:
            response = gateway.chat("L0a_domain_wizard", messages)
            return self._parse_response(response)

        from core.llm.task_router import LLMTask, get_task_router

        result = get_task_router().run_task(
            LLMTask(
                task_type="L0a_domain_wizard",
                domain_id="__system__",
                messages=messages,
                metadata={"surface": "domain_wizard"},
            )
        )
        if result.get("status") != "success":
            from core.llm.task_router import llm_error_label

            category = str(result.get("error_category") or "provider_error")
            raise RuntimeError(f"领域配置生成暂不可用：{llm_error_label(category)}")
        return self._parse_response(str(result.get("content") or ""))

    def create_domain_files(self, generated: dict[str, Any], domain_id: str) -> dict[str, Any]:
        results: dict[str, Any] = {}
        preview = self.inspect_generated_domain(generated, domain_id)
        action_recommendation = preview.get("action_recommendation") or {}
        force_save_reasons = {
            "TOO_FEW_NODES_WARNING",
            "HIGH_LEAF_RATIO",
        }
        blocking_codes = {
            str(issue.get("code") or "")
            for issue in (preview.get("quality_gate_issues") or [])
            if issue.get("severity") == "ERROR"
        }
        hard_blockers = blocking_codes - force_save_reasons
        if hard_blockers:
            first_blocker = next(
                (issue for issue in (preview.get("quality_gate_issues") or []) if str(issue.get("code") or "") in hard_blockers),
                {},
            )
            message = first_blocker.get("message") or (preview.get("save_readiness") or {}).get("message") or "Generated domain is not ready to save."
            raise ValueError(message)

        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.chains_dir.mkdir(parents=True, exist_ok=True)
        self.graphs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        cache_invalidated = 0

        if generated.get("domain_yaml") and preview.get("normalized_domain_yaml"):
            yaml_path = self.config_dir / f"{domain_id}.yaml"
            yaml_path.write_text(preview["normalized_domain_yaml"], encoding="utf-8")
            results["domain_yaml"] = str(yaml_path)
            if preview.get("domain_preview"):
                results["domain_preview"] = dict(preview["domain_preview"])
            logger.info(f"Domain YAML saved: {yaml_path}")

        if generated.get("chain_json") and preview.get("normalized_chain_json"):
            chain_path = self.chains_dir / f"{domain_id}.json"
            chain_path.write_text(preview["normalized_chain_json"], encoding="utf-8")
            results["chain_json"] = str(chain_path)
            if preview.get("chain_granularity"):
                results["chain_granularity"] = dict(preview["chain_granularity"])
            if preview.get("graph_preview"):
                results["graph_preview"] = dict(preview["graph_preview"])
            logger.info(f"Chain JSON saved: {chain_path}")

            try:
                graph, subchains = build_domain_global_graph(domain_id, preview["chain_data"])
                manifest = save_domain_graph_artifacts(
                    domain_id,
                    graph,
                    subchains,
                    root=self.graphs_dir,
                    source_chain_path=str(chain_path),
                )
                results["graph_manifest"] = str(self.graphs_dir / domain_id / "graph_manifest.json")
                results["global_graph"] = manifest.global_graph_path
                results["subchains"] = manifest.subchains_path
            except Exception as exc:
                logger.warning(f"Graph artifacts skipped for {domain_id}: {exc}")

        results["save_readiness"] = dict(preview.get("save_readiness") or {})

        if generated.get("international_mapping"):
            map_path = Path("config/international_mapping.yaml")
            existing = map_path.read_text(encoding="utf-8") if map_path.exists() else ""
            new_content = existing + ("\n" if existing and not existing.endswith("\n") else "") + str(generated["international_mapping"])
            map_path.write_text(new_content, encoding="utf-8")
            results["international_mapping"] = "appended"

        log_path = self.logs_dir / f"{domain_id}_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
        log_content = f"# Domain Design Log: {domain_id}\n\nDate: {datetime.now().isoformat()}\n\n"
        log_content += str(generated.get("explanation", ""))
        log_path.write_text(log_content, encoding="utf-8")
        results["log"] = str(log_path)

        bootstrap_actions = []
        report = None
        readiness_summary = {
            "status": "blocked",
            "label": "校验失败",
            "message": "创建后校验尚未执行。",
        }
        use_default_paths = (
            self.config_dir == Path("config/domains")
            and self.chains_dir == Path("config/chains")
            and self.graphs_dir == Path("config/graphs")
        )
        if use_default_paths:
            try:
                from core.domain.bootstrap import run_domain_bootstrap

                ensure_domain_active(domain_id)
                bootstrap_result = run_domain_bootstrap(domain_id, actions=["graph", "stock_daily", "theme_hot", "financial_data", "stock_five_dim", "bottleneck_runtime"], force=True)
                bootstrap_actions = bootstrap_result.get("results") or []
                report = bootstrap_result["after"]["report"]
                readiness_summary = bootstrap_result["after"]["readiness"]
            except Exception as exc:
                bootstrap_actions.append({
                    "action": "post_save_validation",
                    "status": "error",
                    "message": str(exc),
                })
                readiness_summary = {
                    "status": "blocked",
                    "label": "校验失败",
                    "message": f"创建后校验失败：{exc}",
                }
        else:
            bootstrap_actions.append({
                "action": "theme_hot",
                "status": "skipped",
                "message": "Non-default paths detected; auto bootstrap skipped.",
            })
        if report is not None:
            results["validation_summary"] = {
                "domain_id": domain_id,
                "display_name": report.display_name or domain_id,
                "is_valid": report.is_valid,
                "error_count": report.error_count,
                "warning_count": report.warning_count,
                "info_count": report.info_count,
                "metrics": dict(report.metrics),
                "readiness": readiness_summary,
            }
            results["validation_issues"] = [
                {
                    "severity": issue.severity,
                    "category": issue.category,
                    "message": issue.message,
                    "detail": issue.detail,
                    "code": issue.code,
                }
                for issue in report.issues
            ]
        else:
            results["validation_summary"] = {
                "domain_id": domain_id,
                "display_name": domain_id,
                "is_valid": False,
                "error_count": 1,
                "warning_count": 0,
                "info_count": 0,
                "metrics": {},
                "readiness": readiness_summary,
            }
            results["validation_issues"] = [
                {
                    "severity": "ERROR",
                    "category": "post_save_validation",
                    "message": "Post-save validation failed",
                    "detail": readiness_summary.get("message", ""),
                    "code": "POST_SAVE_VALIDATION_FAILED",
                }
            ]

        if results.get("domain_yaml") or results.get("chain_json"):
            cache_invalidated = invalidate_llm_task_cache(domain_id=domain_id, reason="domain_config_saved")
        results["llm_cache_invalidated"] = cache_invalidated
        results["bootstrap_actions"] = bootstrap_actions
        try:
            from core.domain.acceptance_report import build_domain_acceptance_report, save_domain_acceptance_report

            acceptance_report = build_domain_acceptance_report(
                domain_id,
                validation_summary=results.get("validation_summary") or {},
                bootstrap_actions=bootstrap_actions,
            )
            acceptance_path = save_domain_acceptance_report(acceptance_report)
            acceptance_report["path"] = str(acceptance_path)
            results["acceptance_report"] = acceptance_report
            results["acceptance_report_path"] = str(acceptance_path)
        except Exception as exc:
            results["acceptance_report_error"] = str(exc)
        return results

    def _parse_response(self, text: str) -> dict[str, str]:
        result = {"domain_yaml": "", "chain_json": "", "international_mapping": "", "explanation": ""}

        yaml_match = re.search(r"```yaml\s*\n(.*?)```", text, re.DOTALL)
        if yaml_match:
            result["domain_yaml"] = yaml_match.group(1).strip()

        json_match = re.search(r"```json\s*\n(.*?)```", text, re.DOTALL)
        if json_match:
            result["chain_json"] = json_match.group(1).strip()

        mapping_match = re.search(r"```(?:yml|yaml)\s*\n(.*?international.*?mapping.*?)```", text, re.DOTALL | re.IGNORECASE)
        if mapping_match:
            result["international_mapping"] = mapping_match.group(1).strip()

        explanation_source = text
        if json_match:
            explanation_source = explanation_source[json_match.end() :]
        elif yaml_match:
            explanation_source = explanation_source[yaml_match.end() :]
        result["explanation"] = explanation_source.strip()
        return result


def start_wizard_conversation() -> list[dict[str, str]]:
    return [
        {
            "role": "assistant",
            "content": (
                "你好，我是 Serendipity 的领域设计助手。\n\n"
                "我会用几轮简短对话帮你把一个研究方向整理成可落地的领域配置。\n"
                "先告诉我，你想研究哪个领域，或者你现在最想盯的那条产业线是什么？"
            ),
        }
    ]


__all__ = ["SYSTEM_PROMPT", "DomainWizard", "start_wizard_conversation"]
