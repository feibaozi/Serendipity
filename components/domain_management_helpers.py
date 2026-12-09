"""Helper renderers and actions for domain management."""

from pathlib import Path

import pandas as pd
import streamlit as st

from core.domain.bootstrap import get_domain_bootstrap_snapshot, run_domain_bootstrap
from core.domain.domain_loader import get_domain_loader
from core.domain.domain_validator import summarize_domain_readiness
from scripts.normalize_domain_configs import normalize_domains as normalize_domain_yaml_configs
from utils.governance_feedback import FeedbackSurface, action_result_details, feedback_key, normalize_action_result, result_details, set_feedback


def _render_domain_creation_steps(*, has_chat: bool, has_yaml: bool, has_chain: bool, save_ready: bool | None, acceptance_status: str | None = None) -> None:
    """Render the four-step domain creation progress strip."""
    steps = [
        ("1. 对话设计", has_chat, "描述研究边界并回答向导追问"),
        ("2. 配置预览", bool(has_yaml and has_chain), "生成 YAML 与标准 layers 产业链 JSON"),
        ("3. 保存前校验", bool(save_ready), "通过创建质量闸门后才允许保存"),
        ("4. 初始化验收", acceptance_status in {"passed", "needs_repair", "blocked"}, "保存后生成验收报告并修复缺口"),
    ]
    cols = st.columns(4)
    for col, (label, done, detail) in zip(cols, steps):
        with col:
            if done:
                st.success(label)
            else:
                st.info(label)
            st.caption(detail)


from core.llm.prompts.domain_wizard import (
    build_domain_wizard_messages, extract_yaml_from_response, extract_json_from_response
)
from core.domain.domain_wizard import DomainWizard
from core.domain.domain_loader import get_domain_loader
from core.domain.bootstrap import get_domain_bootstrap_snapshot, run_domain_bootstrap
from core.domain.domain_validator import validate_all_domains, validate_domain, summarize_domain_readiness
from core.domain.candidate_registry import (
    ensure_governance_schema,
    get_domain_governance_summary,
    list_chain_candidates,
    list_domain_change_reports,
    list_stock_candidates,
    list_theme_registry,
    refresh_domain_governance,
)
from core.domain.change_report import get_latest_actionable_report, set_domain_change_report_status
from core.domain.followup_tasks import get_followup_summary, list_followup_tasks, set_followup_task_status
from core.domain.formal_merge import (
    approve_chain_candidate,
    approve_stock_candidate,
    approve_theme_candidate,
    reject_chain_candidate,
    reject_stock_candidate,
    reject_theme_candidate,
)
from scripts.normalize_domain_configs import normalize_domains as normalize_domain_yaml_configs

ensure_governance_schema()

def _render_bootstrap_status(domain_id: str, validation_summary: dict, compact: bool = False) -> None:
    metrics = validation_summary.get("metrics") or {}
    graph_dir = Path("config/graphs") / domain_id
    global_graph_exists = (graph_dir / "global_graph.json").exists()
    subchains_exist = (graph_dir / "subchains.json").exists()
    theme_rows = int(metrics.get("theme_hot_score_rows", 0) or 0)
    stock_rows = int(metrics.get("stock_five_dim_score_rows", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)
    chain_count = int(metrics.get("chain_count", 0) or 0)
    chain_ticker_count = int(metrics.get("chain_ticker_count", 0) or 0)
    stock_daily_coverage_pct = float(metrics.get("stock_daily_coverage_pct", 0) or 0)
    stock_daily_missing = int(metrics.get("stock_daily_missing_ticker_count", 0) or 0)
    financial_coverage_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    financial_missing = int(metrics.get("financial_missing_ticker_count", 0) or 0)
    stock_score_coverage_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    stock_score_missing = int(metrics.get("stock_score_missing_ticker_count", 0) or 0)

    checklist = [
        ("配置已加载", validation_summary.get("is_valid", False)),
        ("链配置已挂载", chain_count > 0),
        ("全局图谱已生成", global_graph_exists),
        ("子链图谱已生成", subchains_exist),
        ("\u65e5\u884c\u60c5\u6570\u636e\u5df2\u8865\u9f50", chain_ticker_count == 0 or stock_daily_coverage_pct >= 80.0),
        ("题材评分已初始化", theme_rows > 0),
        ("财务数据已补齐", chain_ticker_count == 0 or financial_coverage_pct >= 80.0),
        ("个股评分已覆盖", chain_ticker_count == 0 or stock_score_coverage_pct >= 80.0),
        ("瓶颈评分已初始化", bottleneck_rows > 0),
    ]

    done_count = sum(1 for _, ok in checklist if ok)
    total_count = len(checklist)
    status_rows = [{
        "步骤": name,
        "状态": "已完成" if ok else "待处理",
    } for name, ok in checklist]

    if compact:
        st.caption(f"初始化进度：{done_count}/{total_count}")
    else:
        st.caption("首次初始化状态")
    st.dataframe(pd.DataFrame(status_rows), width="stretch", hide_index=True)

    recommendations = []
    if chain_ticker_count > 0 and stock_daily_missing > 0:
        recommendations.append(
            f"\u5f53\u524d\u94fe\u4e0a A \u80a1\u65e5\u884c\u60c5\u8986\u76d6\u7387\u4ec5 {stock_daily_coverage_pct:.1f}%\uff08\u4ecd\u7f3a {stock_daily_missing} \u53ea\uff09\uff0c\u5efa\u8bae\u5148\u8865\u9f50\u65e5\u884c\u60c5\uff0c\u518d\u751f\u6210\u8d22\u52a1\u548c\u4e2a\u80a1\u8bc4\u5206\u3002"
        )
    if theme_rows == 0:
        recommendations.append("运行 `python scripts/backfill_theme_hot_score.py --domain " + domain_id + " --days 30` 初始化题材评分。")
    if stock_rows == 0 or bottleneck_rows == 0:
        recommendations.append("运行一次日常调度或手动补齐评分流水，让个股五维分和瓶颈分写入运行库。")
    if chain_count > 0 and not global_graph_exists:
        recommendations.append("运行 `python scripts/backfill_graph_artifacts.py --domains " + domain_id + "` 生成图谱产物。")
    if chain_count == 0:
        recommendations.append("当前领域还没有产业链 JSON，可回到设计向导继续细化并生成图谱。")
    if chain_ticker_count > 0 and financial_missing > 0:
        recommendations.append(
            f"当前链上 A 股财务覆盖率仅 {financial_coverage_pct:.1f}%（仍缺 {financial_missing} 只），建议优先运行每日数据同步或财务回填，再观察个股五维分质量。"
        )

    if recommendations:
        for text in recommendations:
            st.write("- " + text)
    elif not compact:
        st.success("这个领域已经具备完整的创建后初始化条件。")

def _run_bootstrap_action(domain_id: str, action: str | list[str]) -> None:
    bootstrap_feedback_key = "dw_bootstrap_feedback"
    try:
        selected_actions = list(action) if isinstance(action, (list, tuple)) else [action]
        spinner_text = "?".join(selected_actions)
        with st.spinner(f"\u6b63\u5728\u4e3a {domain_id} \u6267\u884c\u521d\u59cb\u5316\uff1a{spinner_text}..."):
            result = run_domain_bootstrap(domain_id, actions=selected_actions)

        raw_steps = list(result.get("results", []) or [])
        success_steps = [item for item in raw_steps if item.get("status") == "success"]
        skipped_steps = [item for item in raw_steps if item.get("status") == "skipped"]
        error_steps = [item for item in raw_steps if item.get("status") == "error"]
        normalized = normalize_action_result(
            {
                "ok": not error_steps,
                "steps": [
                    f"{item.get('action', '--')}: {item.get('status', '--')}"
                    + (f" - {item.get('message')}" if item.get("message") else "")
                    for item in raw_steps
                ],
                "errors": [f"{item.get('action', '--')}: {item.get('message', '--')}" for item in error_steps],
                "details": [
                    f"\u6210\u529f: {len(success_steps)}",
                    f"\u8df3\u8fc7: {len(skipped_steps)}",
                    f"\u5931\u8d25: {len(error_steps)}",
                ],
            }
        )
        set_feedback(
            bootstrap_feedback_key,
            "success" if normalized["ok"] else "error",
            f"\u9886\u57df `{domain_id}` \u521d\u59cb\u5316\u5b8c\u6210\u3002" if normalized["ok"] else f"\u9886\u57df `{domain_id}` \u521d\u59cb\u5316\u90e8\u5206\u5931\u8d25\u3002",
            action_result_details(normalized),
        )
    except Exception as exc:
        set_feedback(
            bootstrap_feedback_key,
            "error",
            f"\u9886\u57df `{domain_id}` \u7684\u521d\u59cb\u5316\u52a8\u4f5c\u5931\u8d25\uff1a{exc}",
            [str(exc)],
        )
    st.rerun()


def _run_config_normalization(domain_ids: list[str] | None = None) -> None:
    config_feedback_key = feedback_key(FeedbackSurface.DOMAIN_MANAGEMENT)
    try:
        with st.spinner("\u6b63\u5728\u89c4\u8303\u5316\u9886\u57df\u914d\u7f6e..."):
            results = normalize_domain_yaml_configs(domain_ids=domain_ids, dry_run=False, include_template=False)
        changed_count = sum(1 for item in results if item.get("changed"))
        touched = ", ".join(item.get("domain_id", "-") for item in results if item.get("changed")) or "\u65e0"
        normalized = normalize_action_result(
            {
                "ok": True,
                "processed_count": len(results),
                "changed_count": changed_count,
                "details": [f"\u66f4\u65b0\u9886\u57df: {touched}"],
            }
        )
        set_feedback(
            config_feedback_key,
            "success",
            f"\u9886\u57df\u914d\u7f6e\u89c4\u8303\u5316\u5b8c\u6210\uff0c\u5171\u5904\u7406 {len(results)} \u4e2a\u6587\u4ef6\uff0c\u5b9e\u9645\u66f4\u65b0 {changed_count} \u4e2a\uff1a{touched}",
            action_result_details(normalized),
        )
    except Exception as exc:
        normalized = normalize_action_result({"ok": False, "errors": [str(exc)]})
        set_feedback(config_feedback_key, "error", f"\u9886\u57df\u914d\u7f6e\u89c4\u8303\u5316\u5931\u8d25\uff1a{exc}", action_result_details(normalized))
    st.rerun()

def _build_priority_bootstrap_action(domain_id: str, validation_summary: dict) -> dict:
    snapshot = get_domain_bootstrap_snapshot(domain_id)
    metrics = snapshot.get("metrics") or validation_summary.get("metrics") or {}
    steps = snapshot.get("steps") or {}
    chain_count = int(metrics.get("chain_count", 0) or 0)
    stock_daily_coverage_pct = float(metrics.get("stock_daily_coverage_pct", 0) or 0)
    financial_coverage_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    stock_score_coverage_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)

    if chain_count == 0:
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": "这个领域还没有产业链 JSON，当前最应该先回到设计向导补齐图谱结构。",
            "action": None,
            "button_label": "",
        }
    if not bool(steps.get("graph")):
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": "建议先生成全局图谱产物，这样后面的工作台导航和项目聚焦才会更完整。",
            "action": "graph",
            "button_label": "🗺️ 优先生成图谱",
        }
    if not bool(steps.get("stock_daily")):
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": f"当前链上个股日行情覆盖率仅 {stock_daily_coverage_pct:.1f}%，建议先补齐日行情，后续评分和个股研究才会稳定。",
            "action": "stock_daily",
            "button_label": "📈 优先补齐日行情",
        }
    if not bool(steps.get("theme_hot")):
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": "图谱已经有了，下一步建议先初始化题材热度评分，仪表盘和候选题材才会开始有内容。",
            "action": "theme_hot",
            "button_label": "📈 优先初始化题材评分",
        }
    if not bool(steps.get("financial_data")):
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": f"当前链上个股财务覆盖率仅 {financial_coverage_pct:.1f}%，建议先补齐财务数据，再生成个股五维评分。",
            "action": "financial_data",
            "button_label": "💾 优先补齐财务数据",
        }
    if not bool(steps.get("stock_five_dim")):
        return {
            "level": "warning",
            "title": "推荐下一步",
            "message": f"当前链上个股评分覆盖率仅 {stock_score_coverage_pct:.1f}%，建议补齐个股五维评分，研究工作台才能更快进入可用状态。",
            "action": "stock_five_dim",
            "button_label": "📊 优先补齐个股评分",
        }
    if bottleneck_rows == 0:
        return {
            "level": "info",
            "title": "推荐下一步",
            "message": "核心初始化已经完成，现在可以等待日常调度生成瓶颈评分，或者直接开始检查项目与候选题材。",
            "action": None,
            "button_label": "",
        }
    return {
        "level": "success",
        "title": "推荐下一步",
        "message": "这个领域的创建后初始化已基本就绪，可以直接进入领域监控台和研究工作台继续使用。",
        "action": None,
        "button_label": "",
    }

def _render_bootstrap_actions(domain_id: str, validation_summary: dict, key_scope: str = "default") -> None:
    snapshot = get_domain_bootstrap_snapshot(domain_id)
    safe_scope = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in str(key_scope or "default"))
    metrics = snapshot.get("metrics") or validation_summary.get("metrics") or {}
    steps = snapshot.get("steps") or {}
    graph_ready = bool(steps.get("graph"))
    stock_daily_ready = bool(steps.get("stock_daily"))
    theme_ready = bool(steps.get("theme_hot"))
    financial_ready = bool(steps.get("financial_data"))
    stock_ready = bool(steps.get("stock_five_dim"))
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)
    priority_action = _build_priority_bootstrap_action(domain_id, validation_summary)

    st.caption("\u63a8\u8350\u4e0b\u4e00\u6b65")
    level = priority_action.get("level")
    message = priority_action.get("message", "")
    if level == "success":
        st.success(message)
    elif level == "info":
        st.info(message)
    else:
        st.warning(message)

    priority_name = priority_action.get("action")
    if priority_name:
        priority_disabled = {
            "graph": graph_ready,
            "stock_daily": stock_daily_ready,
            "theme_hot": theme_ready,
            "financial_data": financial_ready,
            "stock_five_dim": stock_ready,
            "bottleneck_runtime": bottleneck_rows > 0,
        }.get(priority_name, False)
        if st.button(
            priority_action.get("button_label", "\u7ee7\u7eed\u521d\u59cb\u5316"),
            key=f"bootstrap_priority_{safe_scope}_{domain_id}_{priority_name}",
            type="primary",
            width="stretch",
            disabled=priority_disabled,
        ):
            _run_bootstrap_action(domain_id, priority_name)

    st.caption("\u5168\u90e8\u521d\u59cb\u5316\u52a8\u4f5c")
    init_col, act_col1, act_col2, act_col3, act_col4, act_col5, act_col6 = st.columns(7)
    with init_col:
        if st.button(
            "\u26a1 \u4e00\u952e\u521d\u59cb\u5316",
            key=f"bootstrap_all_{safe_scope}_{domain_id}",
            width="stretch",
        ):
            _run_bootstrap_action(domain_id, ["graph", "stock_daily", "theme_hot", "financial_data", "stock_five_dim", "bottleneck_runtime"])
    with act_col1:
        if st.button(
            "\U0001f5fa\ufe0f \u751f\u6210\u56fe\u8c31\u4ea7\u7269",
            key=f"bootstrap_graph_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=graph_ready,
        ):
            _run_bootstrap_action(domain_id, "graph")
    with act_col2:
        if st.button(
            "\U0001f4c8 \u8865\u9f50\u65e5\u884c\u60c5",
            key=f"bootstrap_stock_daily_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=stock_daily_ready,
        ):
            _run_bootstrap_action(domain_id, "stock_daily")
    with act_col3:
        if st.button(
            "\U0001f4c8 \u521d\u59cb\u5316\u9898\u6750\u8bc4\u5206",
            key=f"bootstrap_theme_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=theme_ready,
        ):
            _run_bootstrap_action(domain_id, "theme_hot")
    with act_col4:
        if st.button(
            "\U0001f4be \u8865\u9f50\u8d22\u52a1\u6570\u636e",
            key=f"bootstrap_financial_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=financial_ready,
        ):
            _run_bootstrap_action(domain_id, "financial_data")
    with act_col5:
        if st.button(
            "\U0001f4ca \u8865\u9f50\u4e2a\u80a1\u8bc4\u5206",
            key=f"bootstrap_stock_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=stock_ready,
        ):
            _run_bootstrap_action(domain_id, "stock_five_dim")
    with act_col6:
        if st.button(
            "\u26d3\ufe0f \u8865\u9f50\u74f6\u9888\u8bc4\u5206",
            key=f"bootstrap_bottleneck_{safe_scope}_{domain_id}",
            width="stretch",
            disabled=bottleneck_rows > 0,
        ):
            _run_bootstrap_action(domain_id, "bottleneck_runtime")

    if bottleneck_rows == 0:
        st.info("\u74f6\u9888\u5206\u4ecd\u5efa\u8bae\u901a\u8fc7\u65e5\u5e38\u8c03\u5ea6\u6d41\u6c34\u751f\u6210\uff1b\u4e2a\u80a1\u4e94\u7ef4\u5206\u5df2\u652f\u6301\u5f53\u524d\u9886\u57df\u5b9a\u5411\u8865\u9f50\u3002")



def _acceptance_check(name: str, ok: bool, detail: str, *, blocking: bool = False, metric: str = "") -> dict:
    status = "\u901a\u8fc7" if ok else ("\u963b\u65ad" if blocking else "\u5f85\u4fee\u590d")
    return {
        "name": name,
        "ok": bool(ok),
        "blocking": bool(blocking and not ok),
        "metric": metric,
        "detail": detail,
        "row": {
            "\u68c0\u67e5\u9879": name,
            "\u72b6\u6001": status,
            "\u5173\u952e\u6570\u636e": metric or "-",
            "\u8bf4\u660e": detail,
        },
    }

def _build_post_create_acceptance_report(domain_id: str, validation_summary: dict | None = None) -> dict:
    try:
        from core.domain.acceptance_report import refresh_domain_acceptance_report

        return refresh_domain_acceptance_report(domain_id)
    except Exception:
        pass
    validation_summary = validation_summary or {}
    validation_report = None
    validation_error = ""
    try:
        validation_report = validate_domain(domain_id, include_data=True)
    except Exception as exc:
        validation_error = str(exc)

    try:
        snapshot = get_domain_bootstrap_snapshot(domain_id)
    except Exception as exc:
        snapshot = {"metrics": {}, "steps": {}, "readiness": {"status": "error", "message": str(exc)}}

    metrics = dict(snapshot.get("metrics") or {})
    metrics.update(validation_summary.get("metrics") or {})
    steps = snapshot.get("steps") or {}
    readiness = snapshot.get("readiness") or validation_summary.get("readiness") or {}
    is_valid = bool(validation_summary.get("is_valid"))
    if validation_report is not None:
        is_valid = bool(validation_report.is_valid)
        metrics.update(validation_report.metrics or {})

    chain_count = int(metrics.get("chain_count", 0) or 0)
    chain_ticker_count = int(metrics.get("chain_ticker_count", 0) or 0)
    theme_rows = int(metrics.get("theme_hot_score_rows", 0) or 0)
    stock_score_rows = int(metrics.get("stock_five_dim_score_rows", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)
    stock_daily_pct = float(metrics.get("stock_daily_coverage_pct", 0) or 0)
    financial_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    stock_score_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    data_gap_count = int(metrics.get("data_gap_count", 0) or 0)
    graph_ready = bool(steps.get("graph"))
    stock_daily_ready = bool(steps.get("stock_daily"))
    financial_ready = bool(steps.get("financial_data"))
    stock_score_ready = bool(steps.get("stock_five_dim"))

    runtime_domain_row = {}
    quality_gate_runs = []
    try:
        from core.runtime_status import get_runtime_status as _get_runtime_status

        runtime = _get_runtime_status()
        for row in ((runtime.get("quality_panel") or {}).get("domain_rows") or []):
            if row.get("domain_id") == domain_id:
                runtime_domain_row = row
                break
        quality_gate_runs = runtime.get("stock_quality_gate_runs") or []
    except Exception:
        try:
            from core.runtime_status import list_stock_quality_gate_runs
            quality_gate_runs = list_stock_quality_gate_runs(limit=5)
        except Exception:
            quality_gate_runs = []

    if runtime_domain_row:
        data_gap_count = int(runtime_domain_row.get("data_gap_count", data_gap_count) or 0)
        financial_pct = float(runtime_domain_row.get("financial_coverage_pct", financial_pct) or 0)
        stock_score_pct = float(runtime_domain_row.get("stock_score_coverage_pct", stock_score_pct) or 0)

    latest_gate = quality_gate_runs[0] if quality_gate_runs else {}
    latest_gate_ok = bool(latest_gate) and latest_gate.get("status") == "success"
    no_stock_needed = chain_ticker_count == 0
    display_name = validation_summary.get("display_name") or domain_id
    if validation_report is not None and validation_report.display_name:
        display_name = validation_report.display_name

    checks = [
        _acceptance_check(
            "\u9886\u57df\u914d\u7f6e\u53ef\u52a0\u8f7d",
            is_valid and not validation_error,
            "\u914d\u7f6e\u80fd\u88ab\u9886\u57df\u52a0\u8f7d\u5668\u548c\u6821\u9a8c\u5668\u6b63\u5e38\u8bfb\u53d6\u3002" if not validation_error else validation_error,
            blocking=True,
            metric=("\u901a\u8fc7" if is_valid else "\u672a\u901a\u8fc7"),
        ),
        _acceptance_check(
            "\u4ea7\u4e1a\u94fe JSON \u5df2\u6302\u8f7d",
            chain_count > 0,
            "\u81f3\u5c11\u5b58\u5728\u4e00\u6761\u4ea7\u4e1a\u94fe\u914d\u7f6e\uff0c\u540e\u7eed\u56fe\u8c31\u3001\u4e2a\u80a1\u548c\u74f6\u9888\u5206\u624d\u6709\u4f9d\u636e\u3002",
            blocking=True,
            metric=str(chain_count),
        ),
        _acceptance_check(
            "\u5168\u5c40\u56fe\u8c31\u4e0e\u5b50\u94fe\u4ea7\u7269",
            graph_ready,
            "\u5df2\u751f\u6210\u5168\u5c40\u56fe\u8c31\u548c\u5b50\u4ea7\u4e1a\u94fe\u7ed3\u6784\uff0c\u4eea\u8868\u76d8\u548c\u7814\u7a76\u5de5\u4f5c\u53f0\u53ef\u6b63\u5e38\u5c55\u793a\u3002",
            metric=("ready" if graph_ready else "missing"),
        ),
        _acceptance_check(
            "\u9898\u6750\u70ed\u5ea6\u65f6\u95f4\u5e8f\u5217",
            theme_rows > 0,
            "\u4eea\u8868\u76d8\u8d8b\u52bf\u56fe\u548c\u9898\u6750\u6c60\u7b5b\u9009\u9700\u8981\u8fd9\u4e2a\u8868\u6709\u5386\u53f2\u884c\u3002",
            metric=str(theme_rows),
        ),
        _acceptance_check(
            "\u94fe\u4e0a A \u80a1\u65e5\u884c\u60c5",
            no_stock_needed or stock_daily_ready or stock_daily_pct >= 80.0,
            "\u4e2a\u80a1\u7814\u7a76\u53f0\u3001\u4e94\u7ef4\u8bc4\u5206\u548c\u56de\u6eaf\u590d\u76d8\u90fd\u4f9d\u8d56\u65e5\u884c\u60c5\u8986\u76d6\u3002",
            metric=("\u65e0\u94fe\u4e0a A \u80a1" if no_stock_needed else f"{stock_daily_pct:.1f}%"),
        ),
        _acceptance_check(
            "\u94fe\u4e0a A \u80a1\u8d22\u52a1\u6570\u636e",
            no_stock_needed or financial_ready or financial_pct >= 80.0,
            "\u8d22\u52a1\u6570\u636e\u8986\u76d6\u4e0d\u8db3\u65f6\uff0c\u4e2a\u80a1\u684c\u7684\u4f30\u503c\u548c\u57fa\u672c\u9762\u8bc4\u4f30\u4f1a\u504f\u7a7a\u3002",
            metric=("\u65e0\u94fe\u4e0a A \u80a1" if no_stock_needed else f"{financial_pct:.1f}%"),
        ),
        _acceptance_check(
            "\u4e2a\u80a1\u4e94\u7ef4\u8bc4\u5206",
            no_stock_needed or stock_score_ready or stock_score_pct >= 80.0,
            "\u4e2a\u80a1\u7814\u7a76\u53f0\u7684\u6392\u5e8f\u3001\u7b5b\u9009\u548c\u6df1\u5ea6\u5206\u6790\u4f9d\u8d56\u8be5\u8986\u76d6\u7387\u3002",
            metric=("\u65e0\u94fe\u4e0a A \u80a1" if no_stock_needed else f"{stock_score_pct:.1f}% / {stock_score_rows} rows"),
        ),
        _acceptance_check(
            "\u74f6\u9888\u8bc4\u5206\u65f6\u95f4\u5e8f\u5217",
            bottleneck_rows > 0,
            "\u7814\u7a76\u5de5\u4f5c\u53f0\u7684\u74f6\u9888\u8d8b\u52bf\u56fe\u548c\u5b50\u94fe\u6253\u5206\u9700\u8981\u8be5\u8868\u6709\u5386\u53f2\u884c\u3002",
            metric=str(bottleneck_rows),
        ),
        _acceptance_check(
            "\u6570\u636e\u7f3a\u53e3\u6cbb\u7406\u72b6\u6001",
            data_gap_count == 0,
            "\u7cfb\u7edf\u7ba1\u7406\u7684\u5b9e\u65f6\u6570\u636e\u8d28\u91cf\u9762\u677f\u672a\u68c0\u51fa\u8be5\u9886\u57df\u7684\u4e2a\u80a1\u6570\u636e\u7f3a\u53e3\u3002",
            metric=str(data_gap_count),
        ),
        _acceptance_check(
            "\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8\u8bb0\u5f55",
            latest_gate_ok,
            "\u5df2\u6709\u6700\u8fd1\u4e00\u6b21\u6210\u529f\u7684\u4e2a\u80a1\u6570\u636e\u8d28\u91cf\u95f8\u95e8\u8fd0\u884c\u8bb0\u5f55\u3002",
            metric=(latest_gate.get("updated_at") or latest_gate.get("run_date") or "-"),
        ),
    ]

    blocking_failed = [item for item in checks if item.get("blocking")]
    failed = [item for item in checks if not item.get("ok")]
    if blocking_failed:
        status = "blocked"
        status_text = "\u963b\u65ad"
    elif failed:
        status = "needs_repair"
        status_text = "\u5f85\u4fee\u590d"
    else:
        status = "passed"
        status_text = "\u901a\u8fc7"

    next_actions = []
    if any(item["name"] == "\u4ea7\u4e1a\u94fe JSON \u5df2\u6302\u8f7d" and not item["ok"] for item in checks):
        next_actions.append("\u56de\u5230\u9886\u57df\u8bbe\u8ba1\u5411\u5bfc\uff0c\u7ee7\u7eed\u751f\u6210\u5e76\u4fdd\u5b58\u4ea7\u4e1a\u94fe JSON\u3002")
    if any(item["name"] == "\u5168\u5c40\u56fe\u8c31\u4e0e\u5b50\u94fe\u4ea7\u7269" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u751f\u6210\u56fe\u8c31\u4ea7\u7269\u201d\uff0c\u5148\u8ba9\u76d1\u63a7\u53f0\u548c\u7814\u7a76\u5de5\u4f5c\u53f0\u53ef\u89c6\u5316\u6b63\u5e38\u3002")
    if any(item["name"] == "\u94fe\u4e0a A \u80a1\u65e5\u884c\u60c5" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u8865\u9f50\u65e5\u884c\u60c5\u201d\uff0c\u8fd9\u662f\u8d22\u52a1\u3001\u8bc4\u5206\u548c\u4e2a\u80a1\u7814\u7a76\u7684\u524d\u7f6e\u5e95\u5ea7\u3002")
    if any(item["name"] == "\u9898\u6750\u70ed\u5ea6\u65f6\u95f4\u5e8f\u5217" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u521d\u59cb\u5316\u9898\u6750\u8bc4\u5206\u201d\uff0c\u786e\u4fdd\u4eea\u8868\u76d8\u8d8b\u52bf\u56fe\u548c\u9898\u6750\u6c60\u6709\u6570\u636e\u3002")
    if any(item["name"] == "\u94fe\u4e0a A \u80a1\u8d22\u52a1\u6570\u636e" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u8865\u9f50\u8d22\u52a1\u6570\u636e\u201d\uff0c\u4fee\u590d\u4e2a\u80a1\u684c\u7684\u57fa\u672c\u9762\u7a7a\u767d\u3002")
    if any(item["name"] == "\u4e2a\u80a1\u4e94\u7ef4\u8bc4\u5206" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u8865\u9f50\u4e2a\u80a1\u8bc4\u5206\u201d\uff0c\u8ba9\u4e2a\u80a1\u7814\u7a76\u53f0\u7684\u6392\u5e8f\u548c\u7b5b\u9009\u53ef\u7528\u3002")
    if any(item["name"] == "\u74f6\u9888\u8bc4\u5206\u65f6\u95f4\u5e8f\u5217" and not item["ok"] for item in checks):
        next_actions.append("\u70b9\u51fb\u201c\u8865\u9f50\u74f6\u9888\u8bc4\u5206\u201d\u6216\u7b49\u5f85\u65e5\u5e38\u8c03\u5ea6\uff0c\u4fdd\u7559\u8d8b\u52bf\u578b\u6570\u636e\u3002")
    if any(item["name"] == "\u6570\u636e\u7f3a\u53e3\u6cbb\u7406\u72b6\u6001" and not item["ok"] for item in checks):
        next_actions.append("\u5728\u5b9e\u65f6\u6570\u636e\u8d28\u91cf\u9762\u677f\u67e5\u770b\u7f3a\u53e3\u660e\u7ec6\uff0c\u518d\u8fd0\u884c\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8\u6216\u5bf9\u5e94\u56de\u586b\u3002")
    if not next_actions:
        next_actions.append("\u8be5\u9886\u57df\u5df2\u5177\u5907\u8fdb\u5165\u65e5\u5e38\u76ef\u76d8\u3001\u9898\u6750\u6c60\u548c\u4e2a\u80a1\u7814\u7a76\u7684\u57fa\u7840\u6761\u4ef6\u3002")

    return {
        "domain_id": domain_id,
        "display_name": display_name,
        "status": status,
        "status_text": status_text,
        "readiness": readiness,
        "metrics": metrics,
        "checks": checks,
        "next_actions": next_actions,
        "latest_gate": latest_gate,
    }

def _render_post_create_acceptance_report(report: dict) -> None:
    status_text = report.get("status_text") or "-"
    title = f"\u65b0\u9886\u57df\u521b\u5efa\u540e\u9a8c\u6536\u62a5\u544a\uff1a{report.get('display_name') or report.get('domain_id')}"
    if report.get("status") == "passed":
        st.success(f"{title}\uff0c\u7ed3\u8bba\uff1a{status_text}")
    elif report.get("status") == "blocked":
        st.error(f"{title}\uff0c\u7ed3\u8bba\uff1a{status_text}")
    else:
        st.warning(f"{title}\uff0c\u7ed3\u8bba\uff1a{status_text}")

    checks = report.get("checks") or []
    passed = sum(1 for item in checks if item.get("ok"))
    failed = len(checks) - passed
    metrics = report.get("metrics") or {}
    latest_gate = report.get("latest_gate") or {}
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("\u9a8c\u6536\u901a\u8fc7\u9879", f"{passed}/{len(checks)}")
    r2.metric("\u5f85\u5904\u7406\u9879", failed)
    r3.metric("\u94fe\u4e0a A \u80a1", int(metrics.get("chain_ticker_count", 0) or 0))
    r4.metric("\u6700\u8fd1\u8d28\u91cf\u95f8\u95e8", latest_gate.get("status") or "-")
    st.dataframe(pd.DataFrame([item["row"] for item in checks]), width="stretch", hide_index=True)
    st.caption("\u5efa\u8bae\u4e0b\u4e00\u6b65")
    for action in report.get("next_actions") or []:
        st.write("- " + str(action))
    repair_actions = report.get("repair_actions") or []
    if repair_actions:
        if st.button(
            "\u2699\ufe0f \u4e00\u952e\u4fee\u590d\u9a8c\u6536\u7f3a\u53e3",
            key=f"acceptance_repair_{report.get('domain_id', '')}",
            type="primary",
            width="stretch",
        ):
            try:
                from core.domain.acceptance_report import run_acceptance_repair

                result = run_acceptance_repair(str(report.get("domain_id") or ""))
                st.session_state.dw_acceptance_report = result.get("report") or {}
                st.success("\u9a8c\u6536\u7f3a\u53e3\u4fee\u590d\u5df2\u6267\u884c\uff0c\u62a5\u544a\u5df2\u5237\u65b0\u3002")
                st.rerun()
            except Exception as exc:
                st.error("\u4e00\u952e\u4fee\u590d\u5931\u8d25\uff1a" + str(exc))

def _acceptance_report_matches(report: dict | None, domain_id: str) -> bool:
    return bool(report) and report.get("domain_id") == domain_id

def _render_readiness_banner(readiness: dict | None) -> None:
    readiness = readiness or {}
    status = readiness.get("status", "")
    label = readiness.get("label", "未知")
    message = readiness.get("message", "")
    text = f"就绪状态：{label}。{message}"
    if status == "operational":
        st.success(text)
    elif status in {"runtime_pending", "bootstrap_pending", "missing_graph", "missing_chain"}:
        st.warning(text)
    elif status:
        st.error(text)

def _summarize_last_saved_result(last_saved_summary: dict) -> dict:
    validation_summary = last_saved_summary.get("validation_summary") or {}
    validation_issues = last_saved_summary.get("validation_issues") or []
    bootstrap_actions = last_saved_summary.get("bootstrap_actions") or []
    readiness = validation_summary.get("readiness") or {}
    readiness_status = str(readiness.get("status") or "")
    issue_codes = {str(issue.get("code") or "") for issue in validation_issues}
    auto_bootstrap_skipped = bool(bootstrap_actions) and all(
        item.get("status") == "skipped" for item in bootstrap_actions
    ) and any(
        "auto bootstrap skipped" in str(item.get("message") or "").lower()
        for item in bootstrap_actions
    )

    if auto_bootstrap_skipped and "POST_SAVE_VALIDATION_FAILED" in issue_codes:
        return {
            "status_text": "待初始化",
            "tone": "info",
            "message": "配置已经保存，但当前使用的是非默认目录，所以自动初始化被跳过了。切换到“已加载领域”后可以手动执行初始化。",
            "show_validation_issues": False,
        }
    if validation_summary.get("is_valid"):
        return {
            "status_text": "已通过",
            "tone": "success",
            "message": "配置保存完成，当前校验链路已经通过。",
            "show_validation_issues": bool(validation_issues),
        }
    if readiness_status in {"runtime_pending", "bootstrap_pending", "missing_graph", "missing_chain"}:
        return {
            "status_text": "待初始化",
            "tone": "warning",
            "message": "配置已保存，但后续初始化还没有完全完成。",
            "show_validation_issues": bool(validation_issues),
        }
    return {
        "status_text": "需修复",
        "tone": "error",
        "message": "配置虽然已经写入，但当前仍存在需要修复的阻断问题。",
        "show_validation_issues": bool(validation_issues),
    }
