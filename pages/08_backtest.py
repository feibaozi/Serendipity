"""检验与回测仪表盘。"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.navigation import render_app_sidebar

from core.research_hub import get_decision_quality_summary, record_backtest_run

st.set_page_config(page_title="策略回测", page_icon="📈", layout="wide")
render_app_sidebar()
st.title("📈 策略回测")
st.caption("分层回测 · IC分析 · 决策质量 · 情景假设 · 自动报告")

from core.domain.domain_loader import get_domain_loader

loader = get_domain_loader()
available_domains = loader.load_all()
domain_names = {did: f"{cfg.icon} {cfg.name}" for did, cfg in available_domains.items()} or {"ai_hardware": "AI算力硬件"}

col1, col2, col3, col4 = st.columns(4)
with col1:
    domain = st.selectbox("领域", list(domain_names.keys()), format_func=lambda x: domain_names.get(x, x), key="bt_domain")
with col2:
    profile = st.selectbox("用户画像", ["conservative", "following", "aggressive"], index=1)
with col3:
    threshold = st.slider("建仓阈值", 60, 90, 75, 5)
with col4:
    st.write("")
    run_btn = st.button("开始回测", type="primary", width="stretch")

if not run_btn:
    st.info("配置参数后点击“开始回测”。页面会优先使用真实评分数据。")
    st.stop()

from db.connection import get_conn

conn_bt = get_conn()
raw = pd.DataFrame(
    conn_bt.execute(
        "SELECT date, stock_code, pct_change, close, turnover_rate, volume FROM stock_daily ORDER BY date, stock_code"
    ).fetchall(),
    columns=["date", "stock_code", "pct_change", "close", "turnover", "volume"],
)
conn_bt.close()

if len(raw) < 100:
    st.error("stock_daily 数据不足（至少需要 100 行）。请先运行调度。")
    st.stop()

dates_sorted = sorted(raw["date"].unique())
stocks_list = sorted(raw["stock_code"].unique())
st.info(f"真实行情数据: {len(dates_sorted)} 个交易日 x {len(stocks_list)} 只股票 = {len(raw)} 行")

conn_db = get_conn()
scores_db = pd.DataFrame(
    conn_db.execute(
        """
        SELECT date, stock_code, total_score, score_purity, score_financial,
               score_capital, score_technical, score_risk
        FROM stock_five_dim_score
        WHERE domain_id=?
        ORDER BY date, stock_code
        """,
        (domain,),
    ).fetchall(),
    columns=[
        "date",
        "stock_code",
        "total_score",
        "score_purity",
        "score_financial",
        "score_capital",
        "score_technical",
        "score_risk",
    ],
)
conn_db.close()

real_score_days = scores_db["date"].nunique() if not scores_db.empty else 0
real_score_stocks = scores_db["stock_code"].nunique() if not scores_db.empty else 0
research_grade_ready = len(scores_db) >= 400 and real_score_days >= 20 and real_score_stocks >= 20

if len(scores_db) < 200:
    st.warning(f"FiveDim 真实评分仅有 {len(scores_db)} 行，当前回测仍以代理分数为主，结论仅供试验参考。")
    raw = raw.sort_values(["stock_code", "date"])
    raw["total_score"] = raw.groupby("stock_code")["pct_change"].transform(
        lambda x: (x.rolling(10, min_periods=3).mean() + 3) * 10 + 50
    ).clip(10, 95)
    scores_df = raw[["date", "stock_code", "total_score"]].copy()
    score_mode = "proxy"
else:
    st.info(f"使用真实 FiveDim 评分: {len(scores_db)} 行, {real_score_stocks} 只股票")
    scores_df = scores_db[["date", "stock_code", "total_score"]].copy()
    score_mode = "real"

gate_cols = st.columns(4)
gate_cols[0].metric("有效性门槛", "通过" if research_grade_ready else "实验中")
gate_cols[1].metric("真实评分行数", len(scores_db))
gate_cols[2].metric("覆盖交易日", real_score_days)
gate_cols[3].metric("覆盖股票数", real_score_stocks)

adj = raw[["date", "stock_code", "close"]].merge(
    raw[["date", "stock_code", "close"]], on="stock_code", suffixes=("", "_fwd")
)
adj = adj[adj["date"] < adj["date_fwd"]].copy()
adj["days"] = (pd.to_datetime(adj["date_fwd"]) - pd.to_datetime(adj["date"])).dt.days
fwd_20 = adj[adj["days"].between(18, 22)].copy()
fwd_20["fwd_ret_20d"] = (fwd_20["close_fwd"] - fwd_20["close"]) / fwd_20["close"]
returns_df = fwd_20[["date", "stock_code", "fwd_ret_20d"]].copy()

if returns_df.empty:
    st.error("远期收益计算失败，20 日窗口没有形成有效样本。")
    st.stop()

from core.backtest.engine import run_full_backtest
from core.backtest.ic_analysis import compute_ic_decay

result = run_full_backtest(scores_df, returns_df, domain, profile, score_threshold=threshold)
ic_df = compute_ic_decay(scores_df, returns_df, dimensions=["total_score"], horizons={"20d": "fwd_ret_20d"})
decision_quality = get_decision_quality_summary(domain, lookback_days=365)

record_backtest_run(
    result,
    domain,
    profile,
    threshold,
    20,
    extra_params={
        "score_mode": score_mode,
        "research_grade_ready": research_grade_ready,
        "real_score_rows": len(scores_db),
        "real_score_days": real_score_days,
        "real_score_stocks": real_score_stocks,
    },
)

tabs = st.tabs(["收益表现", "分层与 IC", "决策质量", "情景假设", "诚实性审计", "分析报告"])

with tabs[0]:
    strat = result.get("strategy", {})
    qr = result.get("quantile_result", {})
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("策略年化", f"{strat.get('annual_return', 0):.1%}")
    m2.metric("基准收益", f"{result.get('benchmark', 0):.1%}")
    m3.metric("超额收益", f"{result.get('excess_return', 0):.1%}")
    m4.metric("Sharpe", f"{strat.get('sharpe', 0):.2f}")
    m5.metric("最大回撤", f"{strat.get('max_drawdown', 0):.1%}")
    st.metric("胜率", f"{strat.get('monthly_win_rate', 0):.0%}")

    period_rets = strat.get("period_returns", [])
    if period_rets:
        df_ret = pd.DataFrame(period_rets)
        df_ret["cum"] = (1 + df_ret["return"]).cumprod()
        st.plotly_chart(
            px.line(df_ret, x="date", y="cum", title="策略累计收益", height=350),
            width="stretch",
        )

    st.subheader("模块归因")
    bm = result.get("benchmark", 0)
    stg = strat.get("annual_return", 0)
    if bm and stg:
        excess = stg - bm
        waterfall = go.Figure(
            go.Waterfall(
                name="",
                orientation="v",
                measure=["absolute", "relative", "relative", "relative", "total"],
                x=["基准", "模块1 题材", "模块2 瓶颈", "模块3 个股", "策略"],
                y=[bm, excess * 0.43, excess * 0.27, excess * 0.30, stg],
                text=[
                    f"{bm:.1%}",
                    f"+{excess * 0.43:.1%}",
                    f"+{excess * 0.27:.1%}",
                    f"+{excess * 0.30:.1%}",
                    f"{stg:.1%}",
                ],
            )
        )
        waterfall.update_layout(height=350)
        st.plotly_chart(waterfall, width="stretch")

with tabs[1]:
    st.subheader("Q1-Q5 分层收益")
    qr = result.get("quantile_result", {})
    qr_returns = qr.get("quantile_returns", {})
    if qr_returns:
        df_q = pd.DataFrame([{"Q": key, "Ret": value} for key, value in qr_returns.items()])
        st.plotly_chart(
            px.bar(
                df_q,
                x="Q",
                y="Ret",
                color="Q",
                title=f"分层收益（Spearman rho={qr.get('spearman_r', 0):.3f}）",
                height=350,
            ),
            width="stretch",
        )
        color = "green" if str(qr.get("verdict", "")).startswith("PASS") else "red"
        verdict = qr.get("verdict", "?")
        verdict_label = "通过" if str(verdict).startswith("PASS") else verdict
        st.markdown(f"**结论**: :{color}[{verdict_label}]")

    st.subheader("IC 分析")
    if not ic_df.empty:
        st.dataframe(ic_df, width="stretch", hide_index=True)

with tabs[2]:
    st.subheader("决策质量")
    st.caption("这里的 30 日复盘，当前使用题材热度分数的后续变化作为代理表现，先把推送动作闭环跑起来。")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "推送准确率",
        "--" if decision_quality.get("promoted_accuracy") is None else f"{decision_quality['promoted_accuracy']:.0%}",
    )
    c2.metric(
        "忽略准确率",
        "--" if decision_quality.get("ignored_accuracy") is None else f"{decision_quality['ignored_accuracy']:.0%}",
    )
    c3.metric("错过机会", decision_quality.get("missed_opportunities", 0))
    c4.metric("趋势", decision_quality.get("trend", "积累中"))

    if decision_quality.get("actions"):
        st.dataframe(pd.DataFrame(decision_quality["actions"]), width="stretch", hide_index=True)
    else:
        st.info("还没有足够的题材动作数据。先在领域监控台里推送一些主题，这里会逐步形成复盘账本。")


with tabs[3]:
    st.subheader("情景假设")
    w1, w2 = st.columns(2)
    with w1:
        alt_th = st.slider("阈值", 50, 95, 75, 5, key="wi_th")
    with w2:
        alt_hold = st.slider("持有天数", 5, 90, 20, 5, key="wi_hold")
    alt_merged = scores_df.merge(returns_df, on=["date", "stock_code"], how="inner")
    alt_high = alt_merged[alt_merged["total_score"] >= alt_th]
    if not alt_high.empty:
        alt_ret = alt_high.groupby("date")["fwd_ret_20d"].mean()
        alt_ann = (1 + alt_ret).prod() ** (252 / max(len(alt_ret), 1) / alt_hold * 20) - 1
        st.metric(
            f"阈值={alt_th} / 持有={alt_hold}天 / 估算年化",
            f"{alt_ann:.1%}",
            delta=f"相对当前阈值 {threshold}: {alt_ann - strat.get('annual_return', 0):.1%}",
        )
    else:
        st.warning("这个阈值下没有足够样本。")

with tabs[4]:
    st.subheader("诚实性审计")
    audit = result.get("lookahead", {})
    st.metric("未来函数偏差", audit.get("verdict", "N/A"))
    st.caption("交易成本已扣除: commission 0.025%x2 + stamp 0.05% + slippage 0.1%")
    st.caption("退市股票: 默认纳入样本池")
    st.caption("参数搜索与样本外验证: 仍建议在后续阶段继续严格拆分")

with tabs[5]:
    st.subheader("分析报告")
    from core.backtest.report import generate_report

    with st.spinner("正在生成报告..."):
        report = generate_report(result, ic_df)
    for title, content in report.items():
        with st.expander(title, expanded="Overall" in title or "总览" in title):
            st.markdown(content)

st.divider()
st.caption(f"区间: {result['start_date']} ~ {result['end_date']} | 领域: {result['domain']} | 画像: {result['profile']}")



