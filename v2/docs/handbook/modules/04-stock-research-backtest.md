# 模块 04 · 个股评价、研究跟踪、对象报告与题材快检（原回测复盘）

> **前端入口**：`个股研究`（`/?view=stock`，一级直达，兼容旧 `?view=research&section=profile|signals`，已挂载 ADR-05 只读 `StockQuantReferenceCard` 风格分位参考）、`研究跟踪`（`/?view=research`：研究项目 / 结算处理 / 横向比较）、`题材快检`（`/?view=backtest`，ADR-16 导航方案 B 原「回测复盘」更名保留，支持一键导入自定义股票池至 [M9 独立量化工作坊](09-quant-studio.md)）  
> **核对日期**：2026-12-14（`v2.6-quant-frontier`：QDC 5 域 `stock_fact_rule_v3`、TradingView K 线 + 3D 五维雷达、`hfq/raw`、东财/规则选篮、`weekly/monthly` 定期调仓、SVG 图表防白块修复与 ADR-16/ADR-05 量化联动）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块回答投研闭环的后半段问题——**“落到具体个股客观事实如何、当时的研究假设和固定篮子之后实际表现如何、一套静态规则在历史上经得起检验吗”**。

模块严格区分三种不可互换的验证手段：
1. **个股事实评价与动作信号**：回答当下单只股票的客观基本面/行情事实与特定领域上下文适配度；
2. **研究事件、固定篮子与 T+5/10/20 结算**：检验**用户当时实际记录下来的具体假设样本**，防止事后诸葛亮；
3. **静态篮子回测与点时历史回放**：在严格 `BACKTEST_A` 时点宇宙下检验一套明确规则的历史表现与执行约束边界（绝不替代研究结算，也不得用今日数据补造过去输入）。

---

## 二、基本功能详细介绍与预期效果

### 2.1 QDC 5 域原生个股评价体系（`stock_fact_rule_v3`）
- **核心源码**：`v2/backend/app/scoring/stock_fact_v3.py`、`v2/backend/app/stock_research/{evaluation,profile}.py`、`v2/backend/app/signals/{trade_execution,constraints,action_review,cohort_explanation}.py`
- **统一只读评价引擎 `evaluate_stock`**：直连 D 盘 `qdc_market.sqlite` 5 域原生事实（量价与 `amount_yuan` / 估值水位 / 主力净流 / 当前财报 `current_revision` / 真实涨跌停与 ST 停牌风险），零外部行情请求、零 LLM 调用。
- **评分收敛（旧 `stock_fact_rule_v2` 退居兼容）**：
  - **主轴评分（`stock_fact_rule_v3`）**：支持 ADR-02 局部缺失维度的权重重归一化（绝不填 0 惩罚），已摆脱对旧 `market_universe_snapshot_v2` 强耦合（前端移除过时 `scope_missing` 提示），配备 TradingView `lightweight-charts` v5 交互 K 线（`hfq/raw` + 除权点）与 3D 五维雷达卡；
  - **历史规则兼容参考**：`compute_stock_alpha_score`（`stock_alpha_rule_v1`，`research_fit`）与 L5 交易可执行性退居前端底部默认闭合折叠卡。
- **硬保护**：命中 `individual_boundary` 财务边界仍返回 `total_score=None / action_label="excluded"` 且拒绝持久化。

### 2.2 研究事件、研究篮子、结算与横向比较
- **核心源码**：`v2/backend/app/research/{service,comparison,conclusion_robustness,cost_sensitivity,statistical_inference,uncertainty,event_report}.py`
- **三类研究事件来源**：① 题材推送（幂等键防重，自动剔除财务边界股，创建即算 `[1,5,10,20,60]` 初始收益）；② 历史物化信号确认（`formal_materialization_confirmed=True`）；③ 历史种子重建。
- **T+5 / T+10 / T+20 结算**：`POST /api/v2/research/events/{id}/settle` 硬校验 `horizons == [5, 10, 20]`，基于本地基准（默认 `000300.SH`）重算篮子收益、超额收益、最大回撤、个股归因与 6 条规则解释；多次结算留历史行，读模型取最新。
- **六维横向比较**：研究篮子 vs 动作信号、跨领域比较（门槛 ≥2 域各 ≥2 已结算事件）、三周期矩阵、单事件对比、稳健性与成本敏感度汇总（强制复用详情 `decision_chain` 保证口径一致）、识别时机对比（`first_signal` vs `lagged`，门槛 ≥5 事件）。

### 2.3 对象研究与 AI 复盘报告边界
- **研究事件 AI 复盘报告（`research_event_ai_report_v3`）**：严格基于持久化 `explanation` 与 `event` 事实生成，按 `input_signature`（SHA-256）缓存落库，强校验 5 个固定二级标题且 ≥80 字，禁止编造价格/新闻/买卖建议，不反改评分或事件状态。
- **标准对象研究视图**：`GET /api/v2/object-graph/objects/{id}/research?as_of=...` 为纯只读定义与截止 `as_of` 的不可变导航影响视图（**无独立“对象 AI 报告生成”端点**）；深入提问统一走[模块 03](03-news-and-events.md) 的 `/api/v2/text-research/ask`。

### 2.4 QDC 原生篮子回测与定期再平衡
- **篮子回测引擎**（`v2/backend/app/backtests/{readiness,basket_resolver,static_executor,analytics,industry_attribution,industry_curve}.py`）：
  - **灵活选篮（`POST /api/v2/backtests/resolve-basket`）**：支持直接输入代码，或按 **东财板块 / 领域题材 + 可选 QDC 规则过滤（`pe_ttm_max`、`roe_min`、`main_net_ratio_min`、`exclude_st`）** 从 `qdc_market.sqlite` 只读解析截至 `entry_date` 的标的清单；
  - **复权与基准**：默认 `pricing_mode="hfq"`（支持切换 `raw`）、默认基准 `000300.XSHG`（支持 `000001.XSHG` / `399006.XSHE`）、成本支持 `zero` / `simple_bps_v1`（≤1000 bps）；
  - **定期再平衡与真实约束（`a_share_fact_check_v2`）**：支持 `rebalance_frequency="buy_and_hold" | "weekly" | "monthly"` 定期等权再平衡，并在调仓日与买卖时基于 QDC 真实涨跌停/ST/停牌事实拦截不可交易订单（0 未来数据）；配套申万行业归因、懒加载 `BacktestEquityChart`（策略+基准+回撤）与 `ReturnsCalendar` 收益热力日历；前端已清除第一代 Tushare 抓事实/补数及旧 `BACKTEST_A` 提示。
- **点时历史回放**（`signals/historical_{replay,linkage_replay,materialized_replay}.py`）：仅读已物化的 `trade_signal_snapshot_v2`，单次联动回放上限 `MAX_REPLAY_DATES = 120`。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 个股评价 v3（QDC 5 域直连 + TradingView K 线 + 3D 雷达 + 一级视图） | `代码已实现` + `正式双库与隔离浏览器已验` | `600519` 实测 `stock_fact_rule_v3` `69.13/B`（`43.6 ms`、0 外部请求）、ST 股与停牌股权重重归一化准确、一级入口 `?view=stock` 与旧 URL 兼容全部通过 |
| 研究事件 / 篮子 / T+5·10·20 结算 / 6 维比较 / AI 报告 v3 | `代码已实现` + `正式双库与历史隔离已验` | 已支持 `hfq/raw` 跨除权窗口结算（包 S5 `600519` `2026-06-26` 除权窗实测通过） |
| 静态与周/月定期再平衡回测（`a_share_fact_check_v2` + `ReturnsCalendar` + `BacktestEquityChart`） | `代码已实现` + `隔离双库浏览器已验` | 包 S5/U4/P2 实测通过：`BK0145.DC` 解析选篮 → `monthly` + `hfq` + `a_share_fact_check_v2` 回测净值、换手率、申万行业归因与三合一图表全绿 |

---

## 四、与其他模块的互动边界

- **← QDC 数据底座**：`evaluate_stock`、研究结算与回测全部直读 `qdc_market.sqlite`（`?mode=ro`）。
- **← 模块 02（领域与图谱） / 模块 03（新闻与事件）**：题材监控触发研究事件推送；个股页只读消费 `projections.py` 文本影响及 `/text-research/ask` 问答，**文本绝不加减个股分**。
- **→ 模块 05 / 06**：个股页顶部已挂载 `<ResearchActionBar />`，支持一键预填单 Agent 提问或纯前端复制 Obsidian 卡片。

---

## 五、与数据层的交互

- **QDC 只读市场库（`qdc_market.sqlite`）**：`stock_daily`、`adj_factor`、`stock_st_status`、`stock_suspension`、`index_daily`、`limit_status`、`valuation_mainflow`、`financial_current`、`board_member`。
- **应用库（`serendipity_app.sqlite`）**：`stock_score_snapshot_v2`、`trade_signal_snapshot_v2`、`research_event_v2`、`research_basket_v2`、`research_basket_return_v2`、`research_event_ai_report{_feedback}_v2`、`backtest_{run,position,order_fact,equity_curve,analytics}_v2`、`data_exception_case_v2`。
- **核心 API**：`/api/v2/stocks/*`（3）、`/api/v2/scores/*`（6）、`/api/v2/signals/*`（6）、`/api/v2/research/*`（除简报外 24 端点）、`/api/v2/backtests/*`（23，含 `POST /resolve-basket`）。

---

## 六、当前保留的演进边界

1. **回测权重与撮合深度**：当前定期调仓采用等权再平衡，未建盘口逐笔撮合与部分成交排队模型（如实披露为研究级复盘器）。
2. **`current_revision` 财报/估值口径**：个股 5 域事实与规则选篮中的估值/主力/财务均为 `current_revision` 修订版而非历史 PIT 公告版，前后端已显式提示。
3. **跨模块旧字段兼容**：部分数据库表内仍保留历史 `v0` 兼容键默认值以防既有记录读取报错。
