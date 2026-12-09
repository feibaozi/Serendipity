"""系统管理 —— 数据源健康 · 领域管理 · LLM配置"""

import pandas as pd
import streamlit as st

from components.data_quality_panel import render_runtime_quality_panel
from components.domain_management_panel import render_domain_management_panel
from utils.navigation import render_app_sidebar


st.set_page_config(page_title="系统管理", page_icon="⚙️", layout="wide")
render_app_sidebar()

st.title("⚙️ 系统管理")

tab1, tab2, tab3 = st.tabs(["📡 数据源健康", "🏷️ 领域管理", "🔌 LLM配置"])

with tab1:
    st.subheader("📡 数据源健康检查")
    try:
        from data.registry import list_all_fetchers

        fetchers = list_all_fetchers()
        if fetchers:
            st.caption(f"已注册数据源：{len(fetchers)} 个")
        else:
            st.warning("未发现已注册的 Fetcher。请检查 data/fetchers/ 目录。")
    except Exception as exc:
        st.error(f"无法加载 Fetcher 注册表：{exc}")
        fetchers = {}

    if st.button("检查全部连接", type="primary"):
        with st.spinner("正在对所有数据源执行健康检查..."):
            try:
                import data.fetchers.akshare_fetcher  # noqa: F401
                import data.fetchers.tushare_fetcher  # noqa: F401
                import data.fetchers.yfinance_fetcher  # noqa: F401
                import data.fetchers.fred_fetcher  # noqa: F401
                import data.fetchers.eastmoney_fetcher  # noqa: F401
                import data.fetchers.sina_fetcher  # noqa: F401
                import data.fetchers.iwencai_fetcher  # noqa: F401
                import data.fetchers.commodity_fetcher  # noqa: F401
                import data.fetchers.baostock_fetcher  # noqa: F401
                import data.fetchers.news_fetcher  # noqa: F401
                import data.fetchers.smm_fetcher  # noqa: F401
                import data.fetchers.blocktrade_fetcher  # noqa: F401
                from data.registry import health_check_all, list_all_fetchers

                fetchers = list_all_fetchers()
                health = health_check_all()
                rows = []
                for name in fetchers:
                    detail = health.get("details", {}).get(name, {})
                    status = detail.get("status", "unknown")
                    latency = detail.get("latency_ms")
                    rows.append({
                        "Fetcher": name,
                        "状态": status,
                        "延迟": f"{latency:.0f}ms" if isinstance(latency, (int, float)) else str(latency or "-"),
                        "Metrics": ", ".join(fetchers.get(name, [])),
                        "错误": str(detail.get("error") or "")[:120] or "-",
                    })
                if rows:
                    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
                    overall = health.get("overall_health", 0)
                    st.progress(overall, text=f"整体健康度：{overall:.0%} ({health.get('healthy_count', 0)}/{health.get('total_count', 0)} 通过)")
                else:
                    st.warning("没有已注册的 Fetcher。")
            except Exception as exc:
                st.error(f"健康检查失败：{exc}")

    st.divider()
    st.subheader("运行时总览")
    try:
        from core.runtime_status import get_runtime_status

        runtime = get_runtime_status()
        summary = runtime.get("summary", {})
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("运行表", summary.get("table_count", 0))
        m2.metric("日期表", summary.get("dated_table_count", 0))
        m3.metric("陈旧/缺失", summary.get("stale_table_count", 0))
        m4.metric("领域数", summary.get("domain_count", 0))
        render_runtime_quality_panel(runtime, key_prefix="system_runtime_quality")
    except Exception as exc:
        st.warning(f"运行时状态暂不可用：{exc}")

with tab2:
    render_domain_management_panel()

with tab3:
    st.subheader("🔌 LLM 路由配置")

    from core.llm.llm_gateway import get_gateway
    from core.llm.compat_checker import check_compatibility
    from core.llm.key_pool import KeyPool
    from core.llm.task_router import get_task_router, list_task_runs, summarize_task_runs

    gw = get_gateway()
    router = get_task_router()
    key_pool = KeyPool(gateway=gw)
    runtime_settings = key_pool.get_runtime_settings()
    cache_reconcile = getattr(router, "cache_reconcile", {}) or {}
    cache_hygiene = getattr(router, "cache_hygiene", {}) or {}
    col1, col2, col3 = st.columns(3)
    col1.metric("路由规则", len(gw.routing))
    col2.metric("模型总数", len(gw.models))
    col3.metric("预算上限", f"¥{gw.monthly_budget}")
    if cache_reconcile.get("changed"):
        st.warning(f"检测到 llm_routing.yaml 已变更，已自动失效 {int(cache_reconcile.get('invalidated', 0) or 0)} 条旧缓存记录。")

    # -- Concurrency config --
    st.divider()
    st.caption("并发调度配置")
    open_circuit_count = sum(1 for slot in key_pool.slots if slot.circuit_state == "open")
    runtime_col1, runtime_col2, runtime_col3, runtime_col4 = st.columns(4)
    runtime_col1.metric("Key 槽位", len(key_pool.slots))
    runtime_col2.metric("并发工作线程", runtime_settings.get("max_workers", 0))
    runtime_col3.metric("默认超时(s)", runtime_settings.get("default_timeout_sec", 0))
    runtime_col4.metric("熔断槽位", open_circuit_count)

    slot_rows = key_pool.summarize_slots()
    if slot_rows:
        slot_df = pd.DataFrame(slot_rows).rename(columns={
            "slot_id": "槽位",
            "model": "模型",
            "enabled": "启用",
            "api_key_env": "Key 环境变量",
            "priority": "优先级",
            "max_concurrency": "最大并发",
            "requests_per_minute": "RPM",
            "task_types": "任务范围",
            "domain_allowlist": "领域范围",
            "failure_threshold": "熔断阈值",
            "cooldown_sec": "冷却(s)",
            "circuit_state": "熔断状态",
            "cooldown_remaining_sec": "剩余冷却(s)",
            "consecutive_failures": "连续失败",
            "active_count": "活跃请求",
            "last_error": "最近错误",
        })
        st.dataframe(slot_df, width='stretch', hide_index=True)
        st.caption("这些槽位来自 config/llm_routing.yaml 中的 llm_runtime.key_slots，用于控制模型路由、并发和限流策略。")
        st.caption(f"默认熔断策略：连续失败 {runtime_settings.get('default_failure_threshold', 0)} 次后进入冷却，冷却时长 {runtime_settings.get('default_cooldown_sec', 0)} 秒。")
    else:
        st.info("当前没有可用的 LLM 槽位配置，系统会退回到默认模型路由。")


    # ── LLM 健康检查 ──
    st.divider()
    st.caption("模型连接健康检查")
    if st.button("测试所有模型连接"):
        with st.spinner("正在测试所有 LLM 模型连通性..."):
            results = gw.health_check_all()
            if not results:
                st.info("当前没有已注册模型可用于连通性测试。")
            else:
                health_rows = []
                for mid, info in results.items():
                    status = info.get("status", "unknown")
                    latency = info.get("latency_ms", None)
                    error = info.get("error", "")
                    icon = "OK" if status == "connected" else "ERR"
                    health_rows.append({
                        "模型": mid,
                        "状态": f"{icon} {status}",
                        "延迟": f"{latency}ms" if isinstance(latency, (int, float)) else "-",
                        "错误": str(error)[:80] if error else "-",
                    })
                st.dataframe(
                    pd.DataFrame(health_rows), width='stretch', hide_index=True
                )
                st.caption(
                    "健康检查会向每个模型发送一条最小化请求（回复 'OK'）。"
                    "断开可能是因为 API key 未配置或网络不可达。"
                )

    # ── 兼容性快速检查 ──
    st.divider()
    st.caption("兼容性快速检查")
    test_task = st.selectbox(
        "选择任务",
        ["L1_news_nlp", "L5_daily_brief", "L7_supply_chain", "L9_earnings_call"],
    )
    if test_task and gw.models:
        for mid in gw.models:
            result = check_compatibility(test_task, mid)
            icon = "OK" if result == ["OK"] else "WARN"
            st.text(f"{icon} {test_task} x {mid}: {result[0]}")
    elif not gw.models:
        st.info("当前没有已注册模型，暂时无法执行兼容性检查。")

    # ── 月度成本 ──
    st.divider()
    st.caption("本月成本")
    cost = gw.get_monthly_cost()
    st.metric("累计花费", f"¥{cost:.4f}", delta=f"预算剩余 ¥{gw.monthly_budget - cost:.2f}")
    st.divider()
    st.caption("最近调度运行")
    llm_history = list_task_runs(limit=200)
    domain_options = ["全部"] + sorted({str(row.get("domain_id") or "-") for row in llm_history})
    task_options = ["全部"] + sorted({str(row.get("task_type") or "-") for row in llm_history})
    status_options = ["全部", "success", "failed", "running"]

    filter_col1, filter_col2, filter_col3 = st.columns(3)
    selected_domain = filter_col1.selectbox("领域筛选", domain_options, key="llm_runs_domain_filter")
    selected_task = filter_col2.selectbox("任务筛选", task_options, key="llm_runs_task_filter")
    selected_status = filter_col3.selectbox("状态筛选", status_options, key="llm_runs_status_filter")

    filtered_domain = None if selected_domain == "全部" else selected_domain
    filtered_tasks = None if selected_task == "全部" else [selected_task]
    filtered_statuses = None if selected_status == "全部" else [selected_status]
    failure_history = list_task_runs(
        limit=200,
        task_types=filtered_tasks,
        domain_id=filtered_domain,
        statuses=["failed"],
    )
    failure_reason_options = ["全部"] + sorted({str(row.get("failure_reason") or "其他") for row in failure_history})
    selected_failure_reason = st.selectbox(
        "失败类型筛选",
        failure_reason_options,
        key="llm_runs_failure_reason_filter",
    )
    filtered_failure_reasons = None if selected_failure_reason == "全部" else [selected_failure_reason]

    llm_summary = summarize_task_runs(
        limit=200,
        task_types=filtered_tasks,
        domain_id=filtered_domain,
        statuses=filtered_statuses,
        failure_reasons=filtered_failure_reasons if (filtered_statuses == ["failed"] or selected_status == "全部") else None,
    )
    obs1, obs2, obs3, obs4, obs5 = st.columns(5)
    obs1.metric("最近任务", llm_summary.get("total", 0))
    obs2.metric("成功率", f"{llm_summary.get('success_rate', 0.0) * 100:.0f}%")
    obs3.metric("缓存命中", llm_summary.get("cache_hits", 0))
    obs4.metric("命中率", f"{llm_summary.get('cache_hit_rate', 0.0) * 100:.0f}%")
    obs5.metric("平均耗时", f"{int(llm_summary.get('avg_latency_ms', 0) or 0)} ms")

    selection_reason_rows = llm_summary.get("by_selection_reason") or []
    selection_reason_df = pd.DataFrame()
    if selection_reason_rows:
        st.caption("槽位选择原因")
        selection_reason_df = pd.DataFrame(selection_reason_rows).rename(columns={
            "name": "命中策略",
            "total": "次数",
        })
        st.dataframe(selection_reason_df, width='stretch', hide_index=True)

    failed_runs = list_task_runs(limit=5, task_types=filtered_tasks, domain_id=filtered_domain, statuses=["failed"], failure_reasons=filtered_failure_reasons)
    if failed_runs:
        for row in failed_runs:
            if row.get("cache_hit") and row.get("cache_source_slot"):
                row["display_slot"] = f"router_cache -> {row.get('cache_source_slot')}"
            else:
                row["display_slot"] = row.get("key_slot")
        st.caption("最近失败任务")
        reason_rows = llm_summary.get("by_failure_reason") or []
        if reason_rows:
            reason_df = pd.DataFrame(reason_rows).rename(columns={
                "name": "失败类型",
                "total": "次数",
            })
            st.dataframe(reason_df, width='stretch', hide_index=True)

        failed_df = pd.DataFrame(failed_runs).rename(columns={
            "created_at": "时间",
            "task_type": "任务",
            "domain_id": "领域",
            "key_slot": "槽位",
            "selection_reason": "命中策略",
            "model": "模型",
            "failure_reason": "失败类型",
            "latency_ms": "耗时(ms)",
        })
        st.dataframe(
            failed_df[["时间", "任务", "领域", "槽位", "命中策略", "模型", "失败类型", "耗时(ms)"]],
            width='stretch',
            hide_index=True,
        )

    recent_runs = list_task_runs(
        limit=20,
        task_types=filtered_tasks,
        domain_id=filtered_domain,
        statuses=filtered_statuses,
        failure_reasons=filtered_failure_reasons if (filtered_statuses == ["failed"] or selected_status == "全部") else None,
    )
    if recent_runs:
        for row in recent_runs:
            if row.get("cache_hit") and row.get("cache_source_slot"):
                row["display_slot"] = f"router_cache -> {row.get('cache_source_slot')}"
            else:
                row["display_slot"] = row.get("key_slot")
        run_df = pd.DataFrame(recent_runs).rename(columns={
            "task_type": "任务",
            "domain_id": "领域",
            "model": "模型",
            "key_slot": "槽位",
            "selection_reason": "命中策略",
            "status": "状态",
            "latency_ms": "耗时(ms)",
            "failure_reason": "失败类型",
            "created_at": "时间",
        })
        st.dataframe(
            run_df[["时间", "任务", "领域", "模型", "槽位", "命中策略", "状态", "失败类型", "耗时(ms)"]],
            width='stretch',
            hide_index=True,
        )

        split_col1, split_col2, split_col3 = st.columns(3)
        if llm_summary.get("by_task"):
            split_col1.caption("按任务聚合")
            split_col1.dataframe(pd.DataFrame(llm_summary["by_task"]).rename(columns={
                "name": "任务",
                "total": "次数",
                "success": "成功",
                "failed": "失败",
                "cache_hits": "缓存命中",
                "avg_latency_ms": "平均耗时(ms)",
            }), width='stretch', hide_index=True)
        if llm_summary.get("by_slot"):
            split_col2.caption("按槽位聚合")
            split_col2.dataframe(pd.DataFrame(llm_summary["by_slot"]).rename(columns={
                "name": "槽位",
                "total": "次数",
                "success": "成功",
                "failed": "失败",
                "cache_hits": "缓存命中",
                "avg_latency_ms": "平均耗时(ms)",
            }), width='stretch', hide_index=True)
        if not selection_reason_df.empty:
            split_col3.caption("按策略命中聚合")
            split_col3.dataframe(selection_reason_df, width='stretch', hide_index=True)
    else:
        st.info("当前筛选条件下还没有 LLM 调度记录。运行一次晨报、新闻 NLP 或日扫后，这里会显示任务耗时、缓存命中和失败原因。")

    st.caption(
        "LLM 路由配置由 config/llm_routing.yaml 驱动。"
        "当前面板展示最近调度记录、缓存命中、策略命中和失败信息，便于排查并发任务。"
    )

# ═══════════════════════════════════════════════════════════════
#
