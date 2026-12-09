"""历史回溯：回到过去某天，只使用当时可见的数据，再看后续真实结果。"""

from __future__ import annotations

from datetime import date as dt_date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.navigation import render_app_sidebar

from core.domain.domain_loader import get_domain_loader
from core.pipeline import get_pipeline
from core.research_hub import compute_theme_basket_replay, get_theme_basket_timeseries, get_theme_pool_snapshot

st.set_page_config(page_title="历史回溯", page_icon="🕰️", layout="wide")
render_app_sidebar()
st.title("🕰️ 历史回溯")
st.caption("把视角锚定到过去某一天，只使用当时可见的数据，再用后续真实行情做后验复盘。")

loader = get_domain_loader()
available = loader.load_all()
domain_names = {did: f"{cfg.icon} {cfg.name}" for did, cfg in available.items()} or {"ai_hardware": "AI算力硬件"}
seed = st.session_state.pop("replay_seed", None) or {}
default_domain = seed.get("domain_id") if seed.get("domain_id") in domain_names else next(iter(domain_names.keys()))
default_anchor_date = max(dt_date.today() - timedelta(days=30), dt_date(2024, 1, 1))
if seed.get("anchor_date"):
    try:
        default_anchor_date = dt_date.fromisoformat(str(seed["anchor_date"]))
    except ValueError:
        pass
default_anchor_date = min(max(default_anchor_date, dt_date(2024, 1, 1)), dt_date.today())
default_holding_days = min(max(int(seed.get("holding_days") or 20), 5), 30)
default_basket_size = min(max(int(seed.get("basket_size") or 5), 3), 10)

col1, col2, col3, col4 = st.columns(4)
with col1:
    domain = st.selectbox(
        "领域",
        list(domain_names.keys()),
        index=list(domain_names.keys()).index(default_domain),
        format_func=lambda x: domain_names.get(x, x),
        key="replay_domain",
    )
with col2:
    anchor_date = st.date_input(
        "历史时点",
        value=default_anchor_date,
        min_value=dt_date(2024, 1, 1),
        max_value=dt_date.today(),
        help="系统只使用这个日期及之前的数据来生成当时视角。",
    )
with col3:
    holding_days = st.slider("后验持有期(交易日)", 5, 30, default_holding_days, 5)
with col4:
    basket_size = st.slider("篮子数量", 3, 10, default_basket_size, 1)

pipeline = get_pipeline()
context = pipeline.get_dashboard_data(domain, anchor_date)
themes = get_theme_pool_snapshot(domain, anchor_date, days=14, limit=15)

if not themes:
    st.warning(f"`{domain}` 在 {anchor_date.isoformat()} 附近还没有可回放的题材数据。")
    st.stop()

theme_options = [item["theme_name"] for item in themes]
default_theme = seed.get("theme_name") if seed.get("theme_name") in theme_options else theme_options[0]
selected_theme = st.selectbox("题材", theme_options, index=theme_options.index(default_theme), key="replay_theme")
review = compute_theme_basket_replay(selected_theme, domain, anchor_date, holding_days=holding_days, basket_size=basket_size)
series = get_theme_basket_timeseries(selected_theme, domain, anchor_date, holding_days=holding_days, basket_size=basket_size)

m1, m2, m3, m4 = st.columns(4)
m1.metric("题材池数量", len(themes))
m2.metric("当日国际信号", len(context.get("international_signals", [])))
m3.metric("当日要闻", len(context.get("recent_news", [])))
m4.metric("复盘状态", review.get("status", "pending"))

st.divider()

left, right = st.columns([3, 2])
with left:
    st.subheader("时点题材池")
    theme_rows = []
    for item in themes:
        theme_rows.append(
            {
                "题材": item.get("theme_name", ""),
                "热度": item.get("total_score"),
                "阶段": item.get("lifecycle_stage", ""),
                "日期": item.get("date", ""),
                "涨停": item.get("score_limit_up", 0),
                "资金": item.get("score_capital", 0),
            }
        )
    st.dataframe(pd.DataFrame(theme_rows), width="stretch", hide_index=True)

with right:
    st.subheader("当时上下文")
    catalysts = context.get("catalyst_today", [])
    if catalysts:
        st.caption("近期催化")
        for item in catalysts[:4]:
            st.caption(f"- {item.get('event', '')}")
    else:
        st.caption("近期催化: --")

    intl = context.get("international_signals", [])
    if intl:
        st.caption("国际信号")
        for item in intl[:3]:
            st.caption(f"- {item.get('source_ticker', '?')}: {item.get('narrative', '')[:36]}")
    else:
        st.caption("国际信号: --")

    news = context.get("recent_news", [])
    if news:
        st.caption("今日要闻")
        for item in news[:3]:
            st.caption(f"- {item.get('title', '')[:40]}")
    else:
        st.caption("今日要闻: --")

st.divider()
st.subheader(f"后验复盘： {selected_theme}")

r1, r2, r3, r4 = st.columns(4)
r1.metric("热度延续", "--" if review.get("theme_score_return") is None else f"{float(review['theme_score_return']):+.1%}")
r2.metric("篮子收益", "--" if review.get("basket_return") is None else f"{float(review['basket_return']):+.1%}")
r3.metric("超额收益", "--" if review.get("excess_return") is None else f"{float(review['excess_return']):+.1%}")
r4.metric("最大回撤", "--" if review.get("max_drawdown") is None else f"{float(review['max_drawdown']):.1%}")

st.caption(
    f"锚定日：{review.get('anchor_date')} | 买入日：{review.get('buy_date') or '--'} | "
    f"结算日：{review.get('exit_date') or '--'} | 篮子成分：{review.get('priced_constituent_count', 0)}/{review.get('constituent_count', 0)}"
)

status = review.get("status")
if status == "pending":
    st.info("该时点之后还没有形成可执行买入日，或者行情样本不足。")
elif status == "tracking":
    st.info("买入日已经形成，但持有期尚未走完，当前还不能给出完整的结算结果。")

if series:
    df_series = pd.DataFrame(series)
    value_cols = [col for col in ["basket_curve", "benchmark_curve", "excess_curve"] if col in df_series.columns]
    fig = px.line(df_series, x="date", y=value_cols, height=320, title="题材篮子收益曲线")
    st.plotly_chart(fig, width="stretch")
else:
    st.caption("当前没有可展示的收益曲线。")

constituents = review.get("constituents", [])
if constituents:
    rows = []
    for item in constituents:
        rows.append(
            {
                "股票": item.get("stock_name", ""),
                "代码": item.get("stock_code", ""),
                "评分日": item.get("date", ""),
                "评分": item.get("total_score"),
                "纯度": item.get("purity_grade", ""),
                "买入价": item.get("buy_close", "--"),
                "结算价": item.get("exit_close", "--"),
                "持有收益": "--" if item.get("holding_return") is None else f"{float(item['holding_return']):+.1%}",
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
else:
    st.warning("这个题材在该时点没有找到可用于回放的题材内评分股票。")

with st.expander("说明", expanded=False):
    st.markdown(
        "- 题材池只使用锚定日及以前的数据。\n"
        "- 后验复盘默认按 `次日买入 + 持有 N 个交易日 + 等权篮子` 计算。\n"
        "- 仪表盘里的趋势图完全保留，这里只是新增一条独立的历史回放链路。"
    )
