"""领域监控台：展示官方题材、候选题材、国际信号与产业链治理入口。"""

import json
from datetime import date as dt_date, timedelta
from pathlib import Path

from utils.navigation import render_app_sidebar, resolve_target_page, switch_page_safe

import pandas as pd
import plotly.express as px
import streamlit as st

from components.copy_helpers import empty_state, join_summary, source_label, temporary_unavailable
from components.candidate_review import render_chain_candidate_review, render_stock_candidate_review
from components.graph_explorer import render_graph_panel
from core.domain.change_report import get_latest_actionable_report
from core.domain.candidate_registry import (
    ensure_governance_schema,
    get_domain_governance_summary,
    list_chain_candidates,
    list_domain_change_reports,
    list_stock_candidates,
    list_theme_registry,
    refresh_domain_governance,
)
from core.domain.followup_tasks import get_followup_summary
from core.domain.formal_merge import (
    approve_theme_candidate,
    reject_theme_candidate,
)
from core.event_bus import get_promoted_themes, ignore_theme, promote_theme_to_module2, watch_theme
from core.graph.view_models import load_graph_workspace, slice_graph_by_subchain
from utils.domain_health import render_domain_health_banner
from utils.governance_feedback import FeedbackSurface, action_result_details, feedback_key, normalize_action_result, render_feedback, result_details, set_feedback
from utils.governance_summary import render_governance_summary

st.set_page_config(page_title="领域监控台", page_icon="📊", layout="wide")
render_app_sidebar()
st.title("📊 领域监控台")
st.caption("全市场扫描 · 官方题材 · 候选题材 · 异动监控")
FEEDBACK_KEY = feedback_key(FeedbackSurface.DASHBOARD)
WORKBENCH_FEEDBACK_KEY = feedback_key(FeedbackSurface.WORKBENCH)
render_feedback(FEEDBACK_KEY)


def _page_path(prefix: str) -> str:
    return resolve_target_page(__file__, prefix)


def _switch_page(prefix: str) -> None:
    switch_page_safe(_page_path(prefix))


def _ensure_preview_state() -> None:
    if "preview_chat" not in st.session_state:
        st.session_state.preview_chat = {}
    if "preview_chat_meta" not in st.session_state:
        st.session_state.preview_chat_meta = {}
    if "preview_active" not in st.session_state:
        st.session_state.preview_active = None


def _go_to_workbench(domain_id: str, available_domains: dict) -> None:
    st.session_state.chain_domain = domain_id
    domain_cfg = available_domains.get(domain_id)
    domain_chain_ids = []
    if domain_cfg:
        domain_chain_ids = [str(ref).replace("chains/", "").replace(".json", "") for ref in (domain_cfg.chains or [])]
    if len(domain_chain_ids) == 1:
        st.session_state.active_chain_id = domain_chain_ids[0]
        st.session_state.chain_selected = domain_chain_ids[0]
    elif st.session_state.get("active_chain_id") not in domain_chain_ids:
        st.session_state.active_chain_id = None
        st.session_state.chain_selected = None
    _switch_page("03_")


def _set_promotion_feedback(theme_name: str, result: dict | None) -> None:
    normalized = normalize_action_result(result or {})
    set_feedback(
        WORKBENCH_FEEDBACK_KEY,
        "success" if normalized["ok"] else "warning",
        f"\u9898\u6750 `{theme_name}` \u5df2\u63a8\u9001\u5230\u7814\u7a76\u5de5\u4f5c\u53f0\u3002"
        if normalized["ok"]
        else f"\u9898\u6750 `{theme_name}` \u5df2\u5c1d\u8bd5\u63a8\u9001\uff0c\u4f46\u90e8\u5206\u81ea\u52a8\u5316\u6b65\u9aa4\u5931\u8d25\u3002\u8bf7\u68c0\u67e5\u8be6\u60c5\u540e\u8865\u9f50\u3002",
        result_details(normalized) + action_result_details(normalized),
    )

def _build_registry_rows(domain_id: str, themes: list[dict]) -> list[dict]:
    ensure_governance_schema()
    registry_rows = list_theme_registry(domain_id, statuses=["official", "candidate", "rejected", "archived"])
    if not registry_rows and themes:
        refresh_domain_governance(domain_id, lookback_days=7, auto_report=False)
        registry_rows = list_theme_registry(domain_id, statuses=["official", "candidate", "rejected", "archived"])
    return registry_rows


def _merge_theme_rows(themes: list[dict], registry_rows: list[dict]) -> tuple[list[dict], list[dict]]:
    runtime_map = {str(item.get("theme_name") or "").strip(): dict(item) for item in themes}
    official_rows: list[dict] = []
    candidate_rows: list[dict] = []
    seen_names = set()

    for row in registry_rows:
        name = str(row.get("theme_name") or "").strip()
        if not name:
            continue
        runtime = dict(runtime_map.get(name) or {"theme_name": name})
        merged = {**row, **runtime}
        merged["theme_name"] = name
        status = str(row.get("status") or "candidate")
        seen_names.add(name)
        if status == "official":
            official_rows.append(merged)
        elif status == "candidate":
            candidate_rows.append(merged)

    for name, runtime in runtime_map.items():
        if name in seen_names:
            continue
        candidate_rows.append(
            {
                **runtime,
                "status": "candidate",
                "source": "runtime_only",
                "confidence": min(1.0, float(runtime.get("total_score", 0) or 0) / 100.0),
            }
        )

    official_rows.sort(key=lambda item: float(item.get("total_score", 0) or 0), reverse=True)
    candidate_rows.sort(key=lambda item: float(item.get("total_score", 0) or 0), reverse=True)
    return official_rows, candidate_rows


def _render_theme_cards(rows: list[dict], *, domain_id: str, available_domains: dict, promoted: set[str], candidate_mode: bool) -> None:
    if not rows:
        st.info("当前还没有可展示的数据。")
        return

    for row in rows[:10]:
        name = row.get("theme_name", "")
        score = float(row.get("total_score", 0) or 0)
        stage = row.get("lifecycle_stage", "--")
        source = row.get("source", "")
        confidence = float(row.get("confidence", 0) or 0)
        first_seen = row.get("first_seen_date", "--")
        last_seen = row.get("last_seen_date", row.get("date", "--"))
        linked_subchain = row.get("linked_subchain_id", "") or row.get("subchain_id", "") or "--"
        is_promoted = name in promoted

        with st.container(border=True):
            top_col, action_col = st.columns([3.2, 1.8])
            with top_col:
                status_label = "已推送" if is_promoted else ("候选" if candidate_mode else "正式")
                st.subheader(f"{name} · {status_label}")
                st.caption(f"热度 {score:.0f} | 阶段 {stage} | 来源 {source or '--'} | 置信度 {confidence:.0%}")
                if candidate_mode:
                    st.caption(f"首次出现 {first_seen} | 最近出现 {last_seen} | 建议子链 {linked_subchain}")
                else:
                    st.caption(f"最近出现 {last_seen} | 建议子链 {linked_subchain}")

            with action_col:
                if candidate_mode:
                    if st.button("批准并推送研究", key=f"approve_promote_{domain_id}_{name}", width="stretch", type="primary"):
                        updated = approve_theme_candidate(domain_id, name, note="监控页批准并推送")
                        set_feedback(FEEDBACK_KEY, "success", f"候选题材 `{name}` 已转正并推送到研究工作台。", result_details(updated))
                        promote_theme_to_module2(name, domain_id)
                        _go_to_workbench(domain_id, available_domains)
                    action_row1_col1, action_row1_col2 = st.columns(2)
                    if action_row1_col1.button("仅批准", key=f"approve_{domain_id}_{name}", width="stretch"):
                        updated = approve_theme_candidate(domain_id, name, note="监控页批准")
                        set_feedback(FEEDBACK_KEY, "success", f"候选题材 `{name}` 已转为正式题材。", result_details(updated))
                        st.rerun()
                    if action_row1_col2.button("拒绝", key=f"reject_{domain_id}_{name}", width="stretch"):
                        updated = reject_theme_candidate(domain_id, name, note="监控页拒绝")
                        ignore_theme(name, domain_id)
                        set_feedback(FEEDBACK_KEY, "warning", f"候选题材 `{name}` 已标记为拒绝。", result_details(updated))
                        st.rerun()
                    if st.button("AI预览", key=f"candidate_ai_{domain_id}_{name}", width="stretch"):
                        st.session_state.preview_active = name
                        st.session_state.preview_chat.setdefault(name, [])
                        st.rerun()
                else:
                    act1, act2 = st.columns(2)
                    if is_promoted:
                        act1.success("已推送")
                    elif act1.button("推送研究", key=f"promote_{domain_id}_{name}", width="stretch", type="primary"):
                        promote_theme_to_module2(name, domain_id)
                        _go_to_workbench(domain_id, available_domains)
                    if act2.button("关注", key=f"watch_{domain_id}_{name}", width="stretch"):
                        watch_theme(name, domain_id)
                    _, ai_col = st.columns([1, 1])
                    if ai_col.button("AI预览", key=f"official_ai_{domain_id}_{name}", width="stretch"):
                        st.session_state.preview_active = name
                        st.session_state.preview_chat.setdefault(name, [])
                        st.rerun()


def _render_chain_candidate_cards(rows: list[dict]) -> None:
    render_chain_candidate_review(
        rows,
        feedback_key=FEEDBACK_KEY,
        key_prefix="dashboard_candidate_review",
        note="监控页处理链节点候选",
        empty_message="当前没有待审链节点。",
        limit=20,
    )


def _render_stock_candidate_cards(rows: list[dict]) -> None:
    render_stock_candidate_review(
        rows,
        feedback_key=FEEDBACK_KEY,
        key_prefix="dashboard_candidate_review",
        note="监控页处理个股候选",
        empty_message="当前没有待审候选个股。",
        limit=20,
    )


_ensure_preview_state()
from core.domain.domain_loader import get_domain_loader
from core.pipeline import get_pipeline

loader = get_domain_loader()
available = loader.load_all()
domain_names = {did: f"{cfg.icon} {cfg.name}" for did, cfg in available.items()} or {"ai_hardware": "🖥️ AI算力硬件"}
domain = st.selectbox("领域", list(domain_names.keys()), format_func=lambda x: domain_names.get(x, x), key="dashboard_domain")
render_domain_health_banner(domain, include_data=True)

col_date, ops_col = st.columns([1, 1.2])
with col_date:
    selected_date = st.date_input(
        "日期",
        dt_date.today(),
        min_value=dt_date(2024, 1, 1),
        max_value=dt_date.today(),
        help="选择任意历史日期回溯题材热度排名",
    )
with ops_col:
    st.write("")
    if st.button("\U0001f504 \u540c\u6b65\u5019\u9009\u6cbb\u7406", key="dashboard_sync_governance"):
        result = refresh_domain_governance(domain, lookback_days=7, auto_report=True)
        report = result.get("report") or {}
        summary = report.get("summary") or {}
        theme_result = result.get("themes") or {}
        chain_result = result.get("chain_candidates") or {}
        stock_result = result.get("stock_candidates") or {}
        normalized = normalize_action_result(
            {
                "ok": True,
                "steps": [
                    f"\u5019\u9009\u9898\u6750\u65b0\u589e: {theme_result.get('inserted', summary.get('new_candidate_count', 0))}",
                    f"\u94fe\u8282\u70b9\u65b0\u589e: {chain_result.get('inserted', 0)}",
                    f"\u4e2a\u80a1\u65b0\u589e: {stock_result.get('inserted', 0)}",
                ],
                "details": [
                    f"\u5f85\u5ba1\u94fe\u8282\u70b9: {summary.get('pending_chain_candidates', 0)}",
                    f"\u5f85\u5ba1\u4e2a\u80a1: {summary.get('pending_stock_candidates', 0)}",
                    f"\u62a5\u544a\u65e5\u671f: {report.get('report_date', dt_date.today().isoformat())}",
                ],
            }
        )
        set_feedback(
            FEEDBACK_KEY,
            "success",
            f"\u9886\u57df `{domain}` \u6cbb\u7406\u5e93\u5df2\u540c\u6b65\u3002",
            action_result_details(normalized),
        )
        st.rerun()
if selected_date < dt_date.today():
    st.info(f"🕰️ 当前处于回溯模式：{selected_date.isoformat()}")

from db.connection import get_conn as _gc

_c = _gc()
_latest_row = _c.execute(
    "SELECT date FROM theme_hot_score WHERE domain_id=? ORDER BY date DESC LIMIT 1",
    (domain,),
).fetchone()
_latest_db_date = _latest_row[0] if _latest_row else None
_c.close()

domain_has_any_data = _latest_db_date is not None
pipeline = get_pipeline()
data = pipeline.get_dashboard_data(domain, selected_date)
effective_date = selected_date
if data.get("data_status") == "empty" or not data.get("hot_themes"):
    if _latest_db_date:
        latest_dt = dt_date.fromisoformat(_latest_db_date)
        effective_date = latest_dt
        data = pipeline.get_dashboard_data(domain, latest_dt)

if not domain_has_any_data:
    st.warning(
        "🚫 **该领域暂无数据，请先在系统管理中创建领域配置并运行调度。**"
        f"\n\n领域 `{domain}` 的 `theme_hot_score` 表中还没有任何评分记录。"
        "\n\n**操作指引：**"
        f"\n1. 检查 `config/domains/{domain}.yaml` 中的关键词是否匹配当前市场题材。"
        "\n2. 前往 **系统管理** 页面，运行 `daily_after_market_scan`。"
        "\n3. 或执行回填脚本 `python scripts/backfill_theme_hot_score.py`。"
    )
elif data.get("data_status") == "empty" and selected_date == dt_date.today():
    if effective_date != selected_date:
        st.info(
            f"📡 今日暂无数据，已自动回退到最近可用日期：**{effective_date.isoformat()}**"
            "\n\n调度系统会在 **15:30** 盘后自动扫描。"
        )
    else:
        st.warning("📡 数据库暂无今日数据。调度系统会在 **15:30** 自动运行盘后扫描。")
elif selected_date < dt_date.today() and data.get("data_status") == "empty":
    st.warning(f"📡 所选日期 {selected_date.isoformat()} 无数据。")

runtime_themes = pipeline.get_theme_pool(domain, as_of_date=effective_date)
registry_rows = _build_registry_rows(domain, runtime_themes)
official_rows, candidate_rows = _merge_theme_rows(runtime_themes, registry_rows)
pending_chain_rows = list_chain_candidates(domain, statuses=["pending"])
pending_stock_rows = list_stock_candidates(domain, statuses=["pending"])
governance_summary = get_domain_governance_summary(domain)
followup_summary = get_followup_summary(domain)
promoted = get_promoted_themes(domain)
latest_report = next(iter(list_domain_change_reports(domain, limit=1)), None)
actionable_report = get_latest_actionable_report(domain)

snap = data["market_snapshot"]
broken_rate = snap.get("limit_up_broken_rate", 0) or 0
if 0 < broken_rate < 1:
    broken_rate *= 100

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("\u5168\u5e02\u573a\u6210\u4ea4\u989d", f"{snap.get('total_volume', 0):,.0f} \u4ebf" if snap.get("total_volume") else "-- \u4ebf")
col2.metric("\u6da8\u505c\u5bb6\u6570", str(snap.get("total_limit_up", 0)) if snap.get("total_limit_up") else "--")
col3.metric("\u8dcc\u505c\u5bb6\u6570", str(snap.get("total_limit_down", 0)) if snap.get("total_limit_down") else "--")
col4.metric("\u5317\u5411\u51c0\u6d41\u5165", f"{snap.get('north_net_flow', 0):+.1f} \u4ebf" if snap.get("north_net_flow") is not None else "-- \u4ebf")
col5.metric("\u70b8\u677f\u7387", f"{broken_rate:.0f}%" if snap.get("limit_up_broken_rate") else "--%")
snapshot_date = str(snap.get("date") or "")
requested_snapshot_date = str(snap.get("requested_date") or selected_date.isoformat())
snapshot_source = str(snap.get("source") or "-")
snapshot_source_tier = str(snap.get("source_tier") or "-")
snapshot_quality = str(snap.get("quality_status") or "-")
snapshot_credibility = str(snap.get("credibility_status") or "-")
credibility_labels = {
    "trusted": "\u5b9e\u65f6\u53ef\u4fe1",
    "delayed_trusted": "\u5ef6\u8fdf\u53ef\u4fe1",
    "cached_fallback": "\u7f13\u5b58\u56de\u9000",
    "partial": "\u90e8\u5206\u53ef\u4fe1",
    "missing": "\u7f3a\u5931",
    "abnormal": "\u5f02\u5e38",
}
if snap.get("is_fallback"):
    st.warning(
        f"\u5e02\u573a\u603b\u89c8\u4f7f\u7528\u7684\u662f\u6700\u8fd1\u53ef\u7528\u6570\u636e\uff1a{snapshot_date}\uff0c\u4e0d\u662f\u5f53\u524d\u9009\u62e9\u65e5\u671f {requested_snapshot_date}\u3002"
        "\u8bf7\u5728\u7cfb\u7edf\u7ba1\u7406\u7684\u6570\u636e\u6e90\u5065\u5eb7\u9875\u8fd0\u884c\u4e00\u952e\u66f4\u65b0\u4eca\u65e5\u6570\u636e\u3002"
    )
else:
    quality_flags = snap.get("quality_flags") or []
    if isinstance(quality_flags, str):
        try:
            import json as _json

            quality_flags = _json.loads(quality_flags)
        except Exception:
            quality_flags = [quality_flags] if quality_flags else []
    quality_text = ", ".join(str(flag) for flag in quality_flags) if quality_flags else "ok"
    st.caption(
        f"\u5e02\u573a\u603b\u89c8\u6570\u636e\u65e5\u671f\uff1a{snapshot_date or requested_snapshot_date} | "
        f"\u6765\u6e90\uff1a{snapshot_source} ({snapshot_source_tier}) | "
        f"\u53ef\u4fe1\u5ea6\uff1a{credibility_labels.get(snapshot_credibility, snapshot_credibility)} | "
        f"\u8d28\u91cf\uff1a{snapshot_quality} | \u8bf4\u660e\uff1a{quality_text}"
    )
    if snapshot_quality == "warning" or snapshot_credibility in {"partial", "cached_fallback", "abnormal", "missing"}:
        st.warning("\u5e02\u573a\u603b\u89c8\u6570\u636e\u5b58\u5728\u53ef\u4fe1\u5ea6\u6807\u8bb0\uff0c\u8bf7\u5728\u7cfb\u7edf\u7ba1\u7406\u7684\u6570\u636e\u8d28\u91cf\u9762\u677f\u4e2d\u6267\u884c\u201c\u5e02\u573a\u5feb\u7167\u5237\u65b0\u4e0e\u6821\u9a8c\u201d\u3002")


if actionable_report or latest_report:
    report_payload = actionable_report or latest_report or {}
    render_governance_summary(
        report_payload,
        domain,
        jump_button_key=f"dashboard_governance_jump_{domain}",
        helper_text="这里汇总最近一次治理报告，方便你在盯盘时顺手处理新增候选与回填事项。",
        resolve_target_page=_page_path,
    )

gov_col1, gov_col2, gov_col3, gov_col4, gov_col5 = st.columns(5)
gov_col1.metric("正式题材", governance_summary.get("themes", {}).get("official", len(official_rows)))
gov_col2.metric("候选题材", governance_summary.get("themes", {}).get("candidate", len(candidate_rows)))
gov_col3.metric("待审链节点", len(pending_chain_rows))
gov_col4.metric("待审个股", len(pending_stock_rows))
gov_col5.metric("待回填任务", (followup_summary.get("counts") or {}).get("pending", 0))

if actionable_report:
    focus_section = str(actionable_report.get("focus_section") or "")
    focus_lines = [str(item).strip() for item in (actionable_report.get("digest_lines") or []) if str(item).strip()]
    focus_text = " / ".join(focus_lines[:3]) if focus_lines else "可以从候选题材、候选链节点、候选个股中选择最重要的一项先处理。"
    st.info(f"当前治理焦点：{focus_section}。{focus_text}")

graph_workspace = load_graph_workspace(domain)
if graph_workspace.get("available"):
    graph_subchains = graph_workspace["subchains"]
    graph_option_ids = ["__all__"] + [item.subchain_id for item in graph_subchains]
    graph_option_labels = {"__all__": "全局产业链"}
    graph_option_labels.update({item.subchain_id: item.label for item in graph_subchains})
    preferred_dashboard_subchain = st.session_state.get("active_subchain_id")
    default_dashboard_subchain = preferred_dashboard_subchain if preferred_dashboard_subchain in graph_option_labels else "__all__"
    pending_dashboard_scope = st.session_state.pop("dashboard_pending_graph_scope", None)
    if pending_dashboard_scope in graph_option_ids:
        default_dashboard_subchain = pending_dashboard_scope
        st.session_state["dashboard_graph_scope"] = default_dashboard_subchain
    if st.session_state.get("dashboard_graph_scope") not in graph_option_ids:
        st.session_state["dashboard_graph_scope"] = default_dashboard_subchain

    selected_dashboard_scope = st.selectbox(
        "产业链视图",
        graph_option_ids,
        format_func=lambda key: graph_option_labels.get(key, key),
        key="dashboard_graph_scope",
    )
    focus_subchain_id = None if selected_dashboard_scope == "__all__" else selected_dashboard_scope
    if focus_subchain_id:
        st.session_state.active_subchain_id = focus_subchain_id
        dashboard_graph = slice_graph_by_subchain(graph_workspace["global_graph"], focus_subchain_id)
        dashboard_title = f"子产业链聚焦 / {graph_option_labels[focus_subchain_id]}"
        dashboard_caption = "当前只展示所选子产业链，便于快速浏览上下游关系。"
    else:
        dashboard_graph = graph_workspace["global_graph"]
        dashboard_title = "全局产业链地图"
        dashboard_caption = "保留 30 日趋势图的同时，提供领域级产业链全景视图。"

    dashboard_graph_result = render_graph_panel(
        dashboard_graph,
        graph_subchains,
        title=dashboard_title,
        caption=dashboard_caption,
        focus_subchain_id=focus_subchain_id,
        level_label="\u5b50\u4ea7\u4e1a\u94fe" if focus_subchain_id else "\u5168\u5c40\u4ea7\u4e1a\u94fe",
        focus_label=graph_option_labels.get(focus_subchain_id, "") if focus_subchain_id else None,
        height=360,
        key_prefix="dashboard_graph",
    )
    if dashboard_graph_result and dashboard_graph_result.selected_subchain_id:
        st.session_state["dashboard_pending_graph_scope"] = dashboard_graph_result.selected_subchain_id
        st.session_state.active_subchain_id = dashboard_graph_result.selected_subchain_id
        st.rerun()
else:
    st.info("当前领域还没有可用的全局产业链图谱，请先完成图谱回填。")
col_left, col_right = st.columns([3, 2])
with col_left:
    st.subheader("🔥 官方热题材")
    themes = official_rows or data["hot_themes"]
    if themes:
        df_themes = pd.DataFrame(themes)
        if "total_score" in df_themes.columns:
            df_themes["total_score"] = pd.to_numeric(df_themes["total_score"], errors="coerce").fillna(0)
            df_themes = df_themes.sort_values("total_score", ascending=True)
            fig = px.bar(
                df_themes,
                x="total_score",
                y="theme_name",
                orientation="h",
                color="total_score",
                color_continuous_scale="Reds",
                title=f"官方题材热度排名 ({effective_date.isoformat()})",
                labels={"total_score": "热度分", "theme_name": ""},
                height=400,
            )
            fig.update_layout(coloraxis_showscale=False)
            st.plotly_chart(fig, width="stretch")

        if domain_has_any_data and not df_themes.empty:
            try:
                from db.connection import get_conn

                conn_ts = get_conn()
                thirty_ago = (dt_date.today() - timedelta(days=30)).isoformat()
                today_names = list(df_themes.sort_values("total_score", ascending=False)["theme_name"])
                trend_data = {}
                for name in today_names:
                    rows = conn_ts.execute(
                        """SELECT date, total_score FROM theme_hot_score
                           WHERE theme_name=? AND domain_id=? AND date>=?
                           ORDER BY date""",
                        (name, domain, thirty_ago),
                    ).fetchall()
                    if len(rows) >= 2:
                        trend_data[name] = {r[0]: r[1] for r in rows}
                    if len(trend_data) >= 5:
                        break
                conn_ts.close()
                if trend_data:
                    trend_df = pd.DataFrame(trend_data)
                    trend_df.index = pd.to_datetime(trend_df.index)
                    trend_df = trend_df.sort_index()
                    fig_trend = px.line(
                        trend_df,
                        title="TOP5题材30日热度趋势",
                        labels={"index": "日期", "value": "热度分", "variable": "题材"},
                        height=300,
                    )
                    st.plotly_chart(fig_trend, width="stretch")
            except Exception as exc:
                st.caption(f"趋势图暂时不可用：{exc}")
    else:
        st.info("当前还没有正式题材热度数据。")

with col_right:
    st.subheader("🆕 候选新题材")
    if candidate_rows:
        preview_rows = []
        for item in candidate_rows[:8]:
            preview_rows.append(
                {
                    "题材": item.get("theme_name", ""),
                    "热度": float(item.get("total_score", 0) or 0),
                    "来源": item.get("source", "--"),
                    "置信度": f"{float(item.get('confidence', 0) or 0):.0%}",
                    "最近出现": item.get("last_seen_date", item.get("date", "--")),
                }
            )
        st.dataframe(pd.DataFrame(preview_rows), width="stretch", hide_index=True)
    else:
        st.info("当前没有候选题材。可以先点击上方“同步候选治理”。")

st.divider()
monitor_col1, monitor_col2 = st.columns([1, 1])
with monitor_col1:
    st.subheader("🎯 官方题材动作")
    _render_theme_cards(official_rows, domain_id=domain, available_domains=available, promoted=promoted, candidate_mode=False)
with monitor_col2:
    st.subheader("🧪 候选题材审批")
    st.caption("如果这个候选题材已经值得开项，可以优先点“批准并推送研究”。")
    _render_theme_cards(candidate_rows, domain_id=domain, available_domains=available, promoted=promoted, candidate_mode=True)

chain_candidate_col, stock_candidate_col = st.columns([1, 1])
with chain_candidate_col:
    st.subheader("🧱 候选链节点")
    st.caption("这里处理的是对正式产业链图谱的补充建议。")
    _render_chain_candidate_cards(pending_chain_rows)
with stock_candidate_col:
    st.subheader("📌 候选个股")
    st.caption("这里处理的是待转入正式跟踪池的候选标的。")
    _render_stock_candidate_cards(pending_stock_rows)

col_alert, col_signal = st.columns([1, 1])
with col_alert:
    st.subheader("⚠️ 异动预警")
    alerts = data["anomaly_alerts"]
    if alerts:
        sev_color = {"P0": "🔴", "P1": "🟠", "P2": "🟡", "P3": "🔵"}
        for alert in alerts[:6]:
            sev = alert.get("severity", "P3")
            icon = sev_color.get(sev, "⚪")
            st.caption(f"{icon} [{sev}] {alert.get('theme_name', '')}")
            st.text((alert.get("description") or "")[:80])
            st.divider()
    else:
        st.info("当前没有异常信号。")

with col_signal:
    st.subheader("🌐 国际信号")
    intl = data["international_signals"]
    if intl:
        for signal in intl:
            change_pct = signal.get("change_pct") or 0
            direction = "▲" if change_pct > 0 else "▼"
            themes_mapped = signal.get("mapped_themes", [])
            if isinstance(themes_mapped, str):
                try:
                    themes_mapped = json.loads(themes_mapped)
                except (json.JSONDecodeError, TypeError):
                    themes_mapped = [themes_mapped] if themes_mapped else []
            themes_list = themes_mapped if isinstance(themes_mapped, list) else []
            conf = signal.get("confidence", 0) or 0
            st.caption(
                f"{signal.get('source_ticker', '?')} {direction} {abs(change_pct):.1f}%"
                f" → {', '.join(themes_list[:2]) if themes_list else '全链'}"
                f" (置信度 {conf:.0%})"
            )
    else:
        st.info("美股收盘扫描尚未开始，预计 04:05 后更新。")

st.divider()
col_news, col_bt = st.columns([3, 1])
with col_news:
    st.subheader("📰 今日要闻")
    recent_news = data.get("recent_news", [])
    if recent_news:
        for news in recent_news[:8]:
            imp_icon = {"urgent": "🔴", "high": "🟠", "normal": "🔵"}.get(news.get("importance", "normal"), "")
            st.caption(f"{imp_icon} {news.get('title', '')[:80]}")
    else:
        st.caption("📡 新闻同步尚未完成（15:30），或当前网络不可达。")
with col_bt:
    st.subheader("💸 大宗交易")
    block_trades = data.get("block_trades", [])
    if block_trades:
        for bt in block_trades[:5]:
            premium = bt.get("premium_pct", 0) or 0
            icon = "🔴" if abs(premium) > 8 else ("🟡" if abs(premium) > 3 else "")
            if premium:
                st.caption(f"{icon} {bt.get('stock_name', '?')} {premium:+.1f}% {bt.get('buyer_seat', '')[:12]} → {bt.get('seller_seat', '')[:12]}")
            else:
                st.caption(f"📊 {bt.get('stock_name', '?')}")
    else:
        st.caption("📡 大宗交易数据尚未同步。")

st.divider()
st.subheader("🗓️ 近期催化事件")
catalysts = data["catalyst_today"]
if catalysts:
    cols = st.columns(len(catalysts))
    for idx, catalyst in enumerate(catalysts):
        with cols[idx]:
            impact = catalyst.get("impact", 3)
            try:
                impact_score = int(float(impact))
            except (TypeError, ValueError):
                impact_score = 3
            stars = "★" * max(1, min(impact_score, 5))
            event_name = catalyst.get("event", "")
            freq = catalyst.get("freq", "")
            if freq:
                st.info(f"{stars}\n\n**{event_name}**\n\n*{freq}*")
            else:
                st.info(f"{stars}\n\n**{event_name}**")
else:
    st.info("当前还没有催化日历配置。")

chatting_name = st.session_state.preview_active
if chatting_name:
    st.divider()
    st.subheader(f"🤖 AI 预览 · {chatting_name}")
    chat_history = st.session_state.preview_chat.get(chatting_name, [])
    chat_meta = st.session_state.preview_chat_meta.get(chatting_name, {})
    caption = str(chat_meta.get("caption") or "").strip()
    if caption:
        st.caption(caption)
    for msg in chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
    user_msg = st.chat_input("输入你想追问的问题...", key="monitoring_chat_input")
    if user_msg:
        chat_history.append({"role": "user", "content": user_msg})
        with st.spinner("AI 思考中..."):
            try:
                from core.theme.preview_chat_agent import chat_with_meta as preview_chat

                active_theme = next((x for x in runtime_themes if x.get("theme_name") == chatting_name), {"theme_name": chatting_name})
                other = [x for x in runtime_themes if x.get("theme_name") != chatting_name][:5]
                intl = pipeline.get_dashboard_data(domain).get("international_signals", [])
                result = preview_chat(user_msg, active_theme, other, intl, chat_history[:-1])
                chat_history.append({"role": "assistant", "content": str(result.get("content") or "")})
                st.session_state.preview_chat_meta[chatting_name] = {
                    "caption": str(result.get("caption") or "").strip(),
                    "status": str(result.get("status") or ""),
                }
            except Exception:
                chat_history.append({"role": "assistant", "content": temporary_unavailable("预览对话", "当前模型暂时不可用，请稍后重试。")})
                st.session_state.preview_chat_meta[chatting_name] = {
                    "caption": "LLM 状态：暂时不可用",
                    "status": "error",
                }
        st.session_state.preview_chat[chatting_name] = chat_history
        st.rerun()
    if st.button("关闭 AI 预览", key="close_monitoring_ai"):
        st.session_state.preview_active = None
        st.rerun()

st.divider()
data_status = data.get("data_status", "empty")
if not domain_has_any_data:
    status_label = "领域暂无数据"
elif data_status == "live":
    status_label = "实时数据"
elif effective_date != selected_date:
    status_label = f"历史数据（最近可用 {effective_date.isoformat()}）"
else:
    status_label = "历史数据"
provenance = data.get("data_provenance", {})
source_summary = ", ".join(f"{k}:{v}" for k, v in provenance.items() if v != "empty") or "empty"
st.caption(
    f"展示日期：{effective_date.isoformat()} | "
    f"领域：{data.get('domain', domain)} | "
    f"数据状态：{status_label} | "
    f"来源：{source_summary}"
)



