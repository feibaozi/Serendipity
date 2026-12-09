# -*- coding: utf-8 -*-
"""Merged research workbench for project tracking, graph drill-down, and candidate governance."""
# 文案基线: 研究工作台 | 治理跟进 | 待跟进任务 | 已完成跟进 | 导航说明 | 全部子产业链 | 仅查看产业链图谱 | 当前层级 | 当前已锁定到子产业链 | 最近任务 | 候选链节点 | 候选个股 | 最近复盘 | 合并进正式产业链 | 纳入正式跟踪池 | 返回全局 | 返回子产业链 | 30日已复盘

from __future__ import annotations

from datetime import date
from pathlib import Path

from utils.navigation import render_app_sidebar, resolve_target_page, switch_page_safe

import pandas as pd
import plotly.express as px
import streamlit as st

from components.candidate_review import render_chain_candidate_review, render_stock_candidate_review
from components.graph_explorer import render_graph_panel
from core.chain.bottleneck_engine import score_chain
from core.chain.chain_loader import get_chain_loader
from core.domain.candidate_registry import list_chain_candidates, list_domain_change_reports, list_stock_candidates
from core.domain.change_report import get_latest_actionable_report
from core.domain.domain_loader import get_domain_loader, load_domain
from core.domain.followup_tasks import get_followup_summary, register_followup_task
from core.event_bus import archive_research, init_session, set_active_research
from core.graph.view_models import graph_focus_keys, load_graph_workspace, slice_graph_by_subchain
from core.pipeline import resolve_domain_id
from core.stock.stock_resolver import is_a_share_code, resolve_a_share_name, resolve_a_share_ticker
from core.research_hub import get_bottleneck_score_timeseries, get_decision_quality_summary, get_research_projects, get_theme_basket_timeseries, refresh_research_project_basket_replays
from utils.domain_health import render_domain_health_banner
from utils.governance_feedback import FeedbackSurface, action_result_details, feedback_key, normalize_action_result, render_feedback, result_details, set_feedback
from utils.governance_summary import render_governance_summary

st.set_page_config(page_title="研究工作台", page_icon="🔬", layout="wide")
render_app_sidebar()
st.title("🔬 研究工作台")
st.caption("项目总览、产业链导航、候选治理和收益复盘都收在这里。")

FEEDBACK_KEY = feedback_key(FeedbackSurface.WORKBENCH)
PENDING_PROJECT_SELECTOR_KEY = "workbench_pending_project_selector"
PENDING_SUBCHAIN_SELECTOR_KEY = "workbench_pending_subchain_selector"
render_feedback(FEEDBACK_KEY)
init_session()


def _page_path(prefix: str) -> str:
    return resolve_target_page(__file__, prefix)


def _switch_page(prefix: str) -> None:
    switch_page_safe(_page_path(prefix))


def _resolved_domain_id(value: str | None) -> str:
    return resolve_domain_id(value)


def _normalize_chain_ref(ref: str) -> str:
    return str(ref).replace("chains/", "").replace(".json", "")


def _format_quick_stock_entry(raw_value: str) -> tuple[str, str, str]:
    value = str(raw_value or "").strip()
    if not value:
        return "", "", ""
    code = value if is_a_share_code(value) else resolve_a_share_ticker(value)
    if not code:
        return "", value, value
    name = resolve_a_share_name(code)
    label = f"{code} {name}" if name and name != code else code
    return code, name or value, label


def _open_replay_page(project: dict) -> None:
    anchor_value = project.get("last_action_date") or project.get("created_date") or date.today().isoformat()
    try:
        anchor_date = date.fromisoformat(str(anchor_value))
    except ValueError:
        anchor_date = date.today()
    review = project.get("basket_review") or {}
    st.session_state["replay_seed"] = {
        "domain_id": _resolved_domain_id(project.get("domain_id")),
        "theme_name": project.get("theme_name"),
        "anchor_date": anchor_date.isoformat(),
        "holding_days": int(review.get("holding_days") or 20),
        "basket_size": int(review.get("basket_size") or 5),
    }
    _switch_page("09_")


projects_all = get_research_projects(include_archived=True)
active_projects = [item for item in projects_all if item.get("status") != "archived"]

quality = get_decision_quality_summary(lookback_days=365)
tracking_count = sum(1 for item in active_projects if item.get("basket_status") == "tracking")
settled_count = sum(1 for item in active_projects if item.get("basket_status") == "settled")
reviewed_count = sum(1 for item in active_projects if item.get("theme_return_30d") is not None)

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("活跃研究", len(active_projects))
m2.metric("跟踪中篮子", tracking_count)
m3.metric("已结算篮子", settled_count)
m4.metric("30日已复盘", reviewed_count)
m5.metric("推送命中率", "--" if quality.get("promoted_accuracy") is None else f"{quality['promoted_accuracy']:.0%}")


ops_left, ops_right = st.columns([1, 4])
if ops_left.button("刷新篮子复盘", key="refresh_research_basket_replays", width="stretch"):
    normalized = normalize_action_result(refresh_research_project_basket_replays(include_archived=False))
    set_feedback(
        FEEDBACK_KEY,
        "success" if normalized["ok"] else "warning",
        "篮子复盘已刷新。" if normalized["ok"] else "篮子复盘刷新未完全成功。",
        action_result_details(normalized),
    )
    st.rerun()
ops_right.caption("项目列表读取保持只读；需要把篮子复盘结果写回数据库时，使用左侧按钮显式刷新。")

st.subheader("项目总览")
if active_projects:
    card_cols = st.columns(min(3, len(active_projects)))
    for idx, item in enumerate(active_projects[:9]):
        with card_cols[idx % len(card_cols)]:
            with st.container(border=True):
                basket_status = item.get("basket_status", "pending")
                basket_label = {"pending": "待开始", "tracking": "跟踪中", "settled": "已结算"}.get(basket_status, basket_status)
                st.subheader(item["theme_name"])
                st.caption(f"领域：{_resolved_domain_id(item.get('domain_id'))} | 收益状态：{basket_label}")
                c1, c2 = st.columns(2)
                c1.metric("最新热度", "--" if item.get("hot_score_latest") is None else f"{float(item['hot_score_latest']):.0f}")
                c2.metric("30日复盘", "--" if item.get("theme_return_30d") is None else f"{float(item['theme_return_30d']):+.1%}")
                b1, b2 = st.columns(2)
                if b1.button("进入", key=f"summary_enter_{idx}", width="stretch", type="primary"):
                    set_active_research(item["theme_name"], item.get("domain_id"))
                    st.session_state["active_research_selector"] = f"{_resolved_domain_id(item.get('domain_id'))}::{item['theme_name']}"
                    st.rerun()
                if b2.button("归档", key=f"summary_archive_{idx}", width="stretch"):
                    archive_research(item["theme_name"], item.get("domain_id"))
                    st.rerun()
else:
    st.info("当前还没有研究项目。仍可先按领域查看产业链图谱和候选治理，再从领域监控台推送正式题材。")

st.divider()

loader = get_domain_loader()
domains = loader.load_all()
domain_options = list(domains.keys()) or sorted({_resolved_domain_id(item.get("domain_id")) for item in active_projects}) or [resolve_domain_id(None)]
domain_names = {did: f"{cfg.icon} {cfg.name}" for did, cfg in domains.items()}
preferred_domain = st.session_state.get("active_research_domain") or domain_options[0]
default_domain = preferred_domain if preferred_domain in domain_options else domain_options[0]
domain = st.selectbox("领域", domain_options, index=domain_options.index(default_domain), format_func=lambda value: domain_names.get(value, value), key="chain_domain")
config = load_domain(domain)
render_domain_health_banner(domain, include_data=True)

latest_report = next(iter(list_domain_change_reports(domain, limit=1)), None)
actionable_report = get_latest_actionable_report(domain)
if actionable_report or latest_report:
    render_governance_summary(
        actionable_report or latest_report or {},
        domain,
        jump_button_key=f"research_governance_jump_{domain}",
        helper_text="这里展示最近一次治理报告，方便你在研究阶段继续消化候选题材、链节点与个股。",
        resolve_target_page=_page_path,
    )

followup_summary = get_followup_summary(domain)
followup_counts = followup_summary.get("counts", {})
followup_pending = int(followup_counts.get("pending", 0))
followup_completed = int(followup_counts.get("completed", 0))
followup_latest = followup_summary.get("latest") or {}
if followup_pending or followup_completed or followup_latest:
    st.caption("治理跟进")
    f1, f2, f3 = st.columns([1, 1, 2])
    f1.metric("待跟进任务", followup_pending)
    f2.metric("已完成跟进", followup_completed)
    f3.metric("最近任务", str(followup_latest.get("title") or "--"), delta=str(followup_latest.get("status") or "--"))

chain_loader = get_chain_loader()
all_chains = chain_loader.list_available()
chain_lookup = {str(item.get("chain_id") or ""): item for item in all_chains if item.get("chain_id")}
if not all_chains:
    st.warning("config/chains/ 目录下还没有可用的产业链 JSON。请先完成领域初始化或补齐图谱。")
    st.stop()

domain_chain_ids = []
missing_chain_refs = []
for ref in config.chains or []:
    chain_id = _normalize_chain_ref(ref)
    if chain_id in chain_lookup:
        domain_chain_ids.append(chain_id)
        continue
    try:
        data = chain_loader.load(chain_id)
        chain_lookup[chain_id] = {
            "chain_id": data.get("chain_id", chain_id),
            "chain_name": data.get("chain_name", chain_id),
            "root_product": data.get("root_product", ""),
            "node_count": len(data.get("nodes", [])) if data.get("nodes") else sum(len(layer.get("nodes", [])) for layer in data.get("layers", [])),
        }
        domain_chain_ids.append(chain_id)
    except Exception:
        missing_chain_refs.append(ref)
if missing_chain_refs:
    st.warning("以下产业链引用无法加载: " + " / ".join(map(str, missing_chain_refs)))
domain_chain_ids = list(dict.fromkeys(domain_chain_ids))
if not domain_chain_ids:
    st.warning(f"领域 {domain_names.get(domain, domain)} 当前没有可用的产业链配置。")
    st.stop()

chain_options = {chain_id: f"{chain_lookup[chain_id]['chain_name']} ({chain_lookup[chain_id].get('node_count', 0)} 节点)" for chain_id in domain_chain_ids}
preferred_chain = st.session_state.get("active_chain_id")
default_chain = preferred_chain if preferred_chain in domain_chain_ids else domain_chain_ids[0]
selected_chain = st.selectbox("产业链配置", domain_chain_ids, index=domain_chain_ids.index(default_chain), format_func=lambda value: chain_options[value], key="chain_selected")
st.session_state.active_chain_id = selected_chain
chain_data = chain_loader.load(selected_chain)

projects_in_domain = get_research_projects(domain_id=domain, include_archived=False)
selector_map = {f"{_resolved_domain_id(item.get('domain_id'))}::{item['theme_name']}": item for item in projects_in_domain}
pending_project_selector = st.session_state.pop(PENDING_PROJECT_SELECTOR_KEY, None)
if pending_project_selector is not None:
    st.session_state["active_research_selector"] = pending_project_selector
active_project_key = st.session_state.get("active_research_selector")
if active_project_key not in selector_map and selector_map:
    active_theme = st.session_state.get("active_research_id")
    active_domain = _resolved_domain_id(st.session_state.get("active_research_domain")) if st.session_state.get("active_research_domain") else None
    fallback_key = None
    if active_theme:
        candidate_key = f"{active_domain or domain}::{active_theme}"
        if candidate_key in selector_map:
            fallback_key = candidate_key
    active_project_key = fallback_key or next(iter(selector_map.keys()))

selected_project_key = st.selectbox(
    "研究项目",
    ["__none__"] + list(selector_map.keys()),
    index=(["__none__"] + list(selector_map.keys())).index(active_project_key) if active_project_key in selector_map else 0,
    format_func=lambda key: "仅查看产业链图谱" if key == "__none__" else selector_map[key]["theme_name"],
    key="active_research_selector",
)
selected_project = selector_map.get(selected_project_key) if selected_project_key != "__none__" else None
if selected_project:
    set_active_research(selected_project["theme_name"], selected_project.get("domain_id"), sync_selector=False)
    st.session_state.active_project_chain_id = selected_project.get("project_chain_id")
else:
    st.session_state.active_project_chain_id = None

project_chain_id = selected_project.get("project_chain_id") if selected_project else None
graph_workspace = load_graph_workspace(domain, project_chain_id=project_chain_id)
graph_available = graph_workspace.get("available", False)
graph_subchains = graph_workspace.get("subchains", [])
graph_labels = {item.subchain_id: item.label for item in graph_subchains}
subchain_option_ids = ["__all__"] + [item.subchain_id for item in graph_subchains]
preferred_subchain_id = (selected_project or {}).get("subchain_id") or st.session_state.get("active_subchain_id")
default_subchain_key = preferred_subchain_id if preferred_subchain_id in graph_labels else "__all__"
pending_subchain_selector = st.session_state.pop(PENDING_SUBCHAIN_SELECTOR_KEY, None)
if pending_subchain_selector is not None:
    default_subchain_key = pending_subchain_selector if pending_subchain_selector in subchain_option_ids else "__all__"
    st.session_state["workbench_subchain_selector_simple"] = default_subchain_key
if st.session_state.get("workbench_subchain_selector_simple") not in subchain_option_ids:
    st.session_state["workbench_subchain_selector_simple"] = default_subchain_key
selected_subchain = st.selectbox(
    "子产业链",
    subchain_option_ids,
    format_func=lambda key: "全部子产业链" if key == "__all__" else graph_labels.get(key, key),
    key="workbench_subchain_selector_simple",
)
selected_subchain_id = None if selected_subchain == "__all__" else selected_subchain
st.session_state.active_subchain_id = selected_subchain_id
filtered_projects = [item for item in projects_in_domain if not selected_subchain_id or item.get("subchain_id") == selected_subchain_id]

st.caption("导航说明")
nav_caption = "当前层级：全局产业链。可先定位子产业链，再继续下钻到具体研究项目。"
if selected_project:
    nav_caption = f"当前层级：项目产业链。正在查看 {selected_project['theme_name']}。"
elif selected_subchain_id:
    nav_caption = f"当前层级：子产业链。当前已锁定到子产业链 {graph_labels.get(selected_subchain_id, selected_subchain_id)}。"
st.info(nav_caption)
nav_col1, nav_col2, nav_col3 = st.columns([1, 1, 3])
if nav_col1.button("返回全局", width="stretch", disabled=selected_subchain_id is None and not selected_project):
    st.session_state[PENDING_SUBCHAIN_SELECTOR_KEY] = "__all__"
    st.session_state[PENDING_PROJECT_SELECTOR_KEY] = "__none__"
    st.session_state.active_subchain_id = None
    st.session_state.active_project_chain_id = None
    st.rerun()
if nav_col2.button("返回子产业链", width="stretch", disabled=selected_subchain_id is None or selected_project is None):
    fallback_subchain = selected_project.get("subchain_id") or selected_subchain_id or "__all__"
    st.session_state[PENDING_SUBCHAIN_SELECTOR_KEY] = fallback_subchain
    st.session_state[PENDING_PROJECT_SELECTOR_KEY] = "__none__"
    st.session_state.active_subchain_id = None if fallback_subchain == "__all__" else fallback_subchain
    st.rerun()
nav_col3.caption("选择了具体研究项目后，三级视图会优先锁定到该项目；只选子产业链时，可以在该子链下继续切换项目。")


project_tab, graph_tab, governance_tab = st.tabs([
    "📌 项目研究",
    "🗺 产业链图谱",
    "🧭 候选治理",
])

with project_tab:
    st.divider()
    st.subheader("当前研究跟踪")
    if selected_project:
        review = selected_project.get("basket_review") or {}
        status = review.get("status", "pending")
        status_label = {"pending": "待开始", "tracking": "跟踪中", "settled": "已结算"}.get(status, status)
        st.caption(
            f"领域：{selected_project.get('domain_id', domain)} | 推送动作：{selected_project.get('last_action_label', '--')}"
            + (f" | 推送日期：{selected_project.get('last_action_date')}" if selected_project.get("last_action_date") else "")
            + f" | 收益状态：{status_label}"
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("30日题材收益", "--" if selected_project.get("theme_return_30d") is None else f"{float(selected_project['theme_return_30d']):+.1%}")
        if status == "settled":
            c2.metric("已结算收益", "--" if review.get("basket_return") is None else f"{float(review['basket_return']):+.1%}")
            c3.metric("超额收益", "--" if review.get("excess_return") is None else f"{float(review['excess_return']):+.1%}")
            c4.metric("最大回撤", "--" if review.get("max_drawdown") is None else f"{float(review['max_drawdown']):.1%}")
        else:
            c2.metric("当前进行中收益", "--" if review.get("current_basket_return") is None else f"{float(review['current_basket_return']):+.1%}")
            c3.metric("当前进行中超额", "--" if review.get("current_excess_return") is None else f"{float(review['current_excess_return']):+.1%}")
            c4.metric("持有进度", f"{review.get('days_elapsed', 0)}/{review.get('holding_days', 20)}")

        action_cols = st.columns([1, 1, 2])
        if action_cols[0].button("打开历史回溯", key=f"open_replay_{selected_project['theme_name']}", width="stretch"):
            _open_replay_page(selected_project)
        if review.get("buy_date"):
            action_cols[1].caption(f"买入日：{review.get('buy_date')}")
        if review.get("latest_mark_date"):
            action_cols[2].caption(f"最新估值日 {review.get('latest_mark_date')} | 锚定日 {review.get('anchor_date')}")

        basket_cols = st.columns([2, 1])
        with basket_cols[0]:
            series = get_theme_basket_timeseries(
                selected_project["theme_name"],
                selected_project.get("domain_id", domain),
                selected_project.get("last_action_date") or selected_project.get("created_date") or date.today().isoformat(),
                holding_days=review.get("holding_days", 20),
                basket_size=review.get("basket_size", 5),
            )
            if series:
                df_series = pd.DataFrame(series)
                value_cols = [col for col in ["basket_curve", "benchmark_curve", "excess_curve"] if col in df_series.columns]
                fig_track = px.line(df_series, x="date", y=value_cols, title="题材篮子收益跟踪", height=300)
                st.plotly_chart(fig_track, width="stretch")
            else:
                st.info("暂无可展示的收益时间序列。")
        with basket_cols[1]:
            constituents = review.get("constituents", [])[:5]
            if constituents:
                rows = [
                    {
                        "名称": item.get("stock_name", ""),
                        "代码": item.get("stock_code", ""),
                        "持有收益": "--" if item.get("holding_return") is None else f"{float(item['holding_return']):+.1%}",
                    }
                    for item in constituents
                ]
                st.caption("持仓篮子")
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            else:
                st.caption("持仓篮子：--")
    elif filtered_projects:
        st.info("请先选择一个研究项目，或先按子产业链浏览图谱。")
    else:
        st.info("当前领域下还没有研究项目。可以先从领域监控台推送正式题材。")

with graph_tab:
    if graph_available:
        if selected_project and graph_workspace.get("project_graph"):
            graph_level = "project"
            display_graph = graph_workspace["project_graph"]
            graph_title = f"项目产业链 / {selected_project['theme_name']}"
            graph_caption = "用于复盘题材推送后，围绕该研究项目展开的局部链路。"
        elif selected_subchain_id:
            graph_level = "subchain"
            display_graph = slice_graph_by_subchain(graph_workspace["global_graph"], selected_subchain_id)
            graph_title = f"子产业链视图 / {graph_labels.get(selected_subchain_id, selected_subchain_id)}"
            graph_caption = "聚焦当前子产业链，便于查看上下游承接与瓶颈位置。"
        else:
            graph_level = "global"
            display_graph = graph_workspace["global_graph"]
            graph_title = "全局产业链地图"
            graph_caption = "领域级全景图，可直接下钻到子产业链或具体研究项目。"
    else:
        graph_level = "legacy"
        display_graph = None
        graph_title = "产业链图谱"
        graph_caption = "当前仅展示基础图谱；待全局产业链回填后，可切换到领域、子链、项目三级视图。"

    graph_level_label = {
        "global": "全局产业链",
        "subchain": "子产业链",
        "project": "研究项目产业链",
        "legacy": "产业链图谱",
    }.get(graph_level, graph_level)
    graph_focus_label = None
    if selected_project:
        graph_focus_label = selected_project.get("theme_name")
    elif selected_subchain_id:
        graph_focus_label = graph_labels.get(selected_subchain_id, selected_subchain_id)
    workbench_graph_result = render_graph_panel(
        display_graph,
        graph_subchains,
        title=graph_title,
        caption=graph_caption,
        focus_subchain_id=(selected_project.get("subchain_id") if selected_project else selected_subchain_id) if graph_level in {"subchain", "project"} else None,
        focus_node_id=selected_project.get("chain_focus_node_id") if selected_project else None,
        level_label=graph_level_label,
        focus_label=graph_focus_label,
        show_legend=graph_level == "global",
        height=600,
        key_prefix="workbench_graph",
        detail_layout="below",
    )
    if workbench_graph_result and workbench_graph_result.selected_subchain_id:
        st.session_state[PENDING_SUBCHAIN_SELECTOR_KEY] = workbench_graph_result.selected_subchain_id
        st.session_state.active_subchain_id = workbench_graph_result.selected_subchain_id
        st.session_state[PENDING_PROJECT_SELECTOR_KEY] = "__none__"
        st.rerun()

    if workbench_graph_result and workbench_graph_result.active_node_id:
        active_node = workbench_graph_result.plan.selected_node(workbench_graph_result.active_node_id)
        if active_node is not None:
            st.caption("图谱动作")
            node_subchain_id = active_node.subchain_id or ""
            top_cols = st.columns([1, 1, 2])
            if top_cols[0].button("聚焦所属子链", key=f"workbench_focus_node_subchain_{active_node.id}", width="stretch", disabled=not node_subchain_id):
                st.session_state[PENDING_SUBCHAIN_SELECTOR_KEY] = node_subchain_id
                st.session_state.active_subchain_id = node_subchain_id
                st.session_state[PENDING_PROJECT_SELECTOR_KEY] = "__none__"
                st.rerun()
            source_node_id = str((active_node.metadata or {}).get("source_node_id") or active_node.id)
            if top_cols[1].button("登记映射补全", key=f"workbench_mapping_followup_{active_node.id}", width="stretch", disabled=bool(active_node.tickers)):
                followup = register_followup_task(
                    domain,
                    "chain_node",
                    source_node_id,
                    "chain_node_stock_mapping",
                    f"补全产业链节点 A 股映射：{active_node.label}",
                    details={
                        "node_id": active_node.id,
                        "source_node_id": source_node_id,
                        "node_label": active_node.label,
                        "subchain_id": node_subchain_id,
                        "subchain_label": graph_labels.get(node_subchain_id, node_subchain_id),
                    },
                    note="研究工作台图谱节点登记",
                )
                set_feedback(FEEDBACK_KEY, "success", f"已登记 `{active_node.label}` 的 A 股映射补全任务。", result_details(followup))
                st.rerun()
            related_projects = [item for item in projects_in_domain if not node_subchain_id or item.get("subchain_id") == node_subchain_id]
            if related_projects:
                top_cols[2].caption("相关研究项目：" + " / ".join(item.get("theme_name", "") for item in related_projects[:4]))
            else:
                top_cols[2].caption("当前节点暂无关联研究项目。")

            stock_entries = []
            seen_codes = set()
            for raw_ticker in active_node.tickers:
                code, name, label = _format_quick_stock_entry(str(raw_ticker).strip())
                if not label:
                    continue
                dedupe_key = code or label
                if dedupe_key in seen_codes:
                    continue
                seen_codes.add(dedupe_key)
                stock_entries.append({"code": code, "name": name, "label": label})
            if stock_entries:
                st.caption("节点 A 股快捷入口")
                for start_index in range(0, min(len(stock_entries), 8), 4):
                    entry_cols = st.columns(min(4, len(stock_entries[start_index:start_index + 4])))
                    for entry_col, entry in zip(entry_cols, stock_entries[start_index:start_index + 4]):
                        safe_code = entry["code"] or entry["label"]
                        if entry_col.button(entry["label"], key=f"workbench_open_stock_{active_node.id}_{safe_code}", width="stretch"):
                            st.session_state.selected_batch_stock = entry["name"]
                            st.session_state.selected_batch_stock_code = entry["code"] or entry["label"]
                            st.session_state._force_single_stock = True
                            st.session_state.batch_stocks = None
                            _switch_page("05_")
            else:
                st.info("该节点没有 A 股映射，可先登记补全任务。")
