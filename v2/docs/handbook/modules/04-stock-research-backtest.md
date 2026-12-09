# 模块 04 · 个股评价、研究跟踪、对象报告与回测复盘

> **前端入口**：`研究跟踪`（`/?view=research`：研究项目 / 结算处理 / 横向比较 / 个股研究 / 信号归因 / 深链标准对象研究）、`回测复盘`（`/?view=backtest`：回测运行 / 结果分析 / 归因约束）  
> **核对日期**：2026-12-09（源码静态审计 + 权威文档核验）  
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

### 2.1 A2 收敛后的个股评价体系与动作信号
- **核心源码**：`v2/backend/app/stock_research/{evaluation,profile}.py`、`v2/backend/app/scoring/{explainable,context,snapshots,protocol}.py`、`v2/backend/app/signals/{trade_execution,constraints,action_review,cohort_explanation}.py`
- **统一只读评价引擎 `evaluate_stock`**：驱动 `/stocks/{symbol}/evaluation`、`/scores/stocks/{symbol}/{fact-score,context-score}` 与 `/signals/stocks/{symbol}/trade-score`，强制 `no_live_quote`、零 LLM 调用、按北京时间 15:00 收盘切分 `trade_date`、按 `StockEvaluationContext` 隔离。
- **两套明晰分工的评分（旧 `compute_stock_score` 与 `/alpha` 已彻底移除）**：
  - **事实分（`compute_stock_fact_score`，`stock_fact_rule_v2`）**：基于 `stock_daily`、`capital_flow`、`valuation`、`adjustment_factor` 四层已落库事实及财务指标的 7 因子规则分（公司行动与海外/宏观仅作 `unscored_context`）。
  - **研究适配分（`compute_stock_alpha_score`，`stock_alpha_rule_v1`，对外名 `research_fit`）**：仅当传入 `domain_id` 且股票唯一映射到某节点（或显式指定 `chain_node_id`）时计算，定位为规则筛选分而非统计超额预测。
- **动作信号（`trade_signal_rule_v2`）**：6 因子（市场调整 0.20、择时 0.20、流动性 0.15、拥挤度控制 0.15、风险收益 0.15、数据置信度 0.15），配套只读交易约束检查（`trade_constraint_rule_v1`）与 T+5/10/20 信号复盘（`trade_signal_review_rule_v1`）。
- **两类硬保护**：
  - 命中 `individual_boundary` 财务边界的个股，两项评分与动作信号均返回 `total_score=None / action_label="excluded"` 且拒绝持久化；
  - 缺严格证券池（未显式指定 `universe_snapshot_id` 且当日无池）时，**仍返回 `ok=True` 与完整 `profile`/`fact_evidence`（保障行情可读），仅停算评分与信号并标 `market_universe_scope_missing`**。

### 2.2 研究事件、研究篮子、结算与横向比较
- **核心源码**：`v2/backend/app/research/{service,comparison,conclusion_robustness,cost_sensitivity,statistical_inference,uncertainty,event_report}.py`
- **三类研究事件来源**：① 题材推送（幂等键防重，自动剔除财务边界股，创建即算 `[1,5,10,20,60]` 初始收益）；② 历史物化信号确认（`formal_materialization_confirmed=True`）；③ 历史种子重建。
- **T+5 / T+10 / T+20 结算**：`POST /api/v2/research/events/{id}/settle` 硬校验 `horizons == [5, 10, 20]`，基于本地基准（默认 `000300.SH`）重算篮子收益、超额收益、最大回撤、个股归因与 6 条规则解释；多次结算留历史行，读模型取最新。
- **六维横向比较**：研究篮子 vs 动作信号、跨领域比较（门槛 ≥2 域各 ≥2 已结算事件）、三周期矩阵、单事件对比、稳健性与成本敏感度汇总（强制复用详情 `decision_chain` 保证口径一致）、识别时机对比（`first_signal` vs `lagged`，门槛 ≥5 事件）。

### 2.3 对象研究与 AI 复盘报告边界
- **研究事件 AI 复盘报告（`research_event_ai_report_v3`）**：严格基于持久化 `explanation` 与 `event` 事实生成，按 `input_signature`（SHA-256）缓存落库，强校验 5 个固定二级标题且 ≥80 字，禁止编造价格/新闻/买卖建议，不反改评分或事件状态。
- **标准对象研究视图**：`GET /api/v2/object-graph/objects/{id}/research?as_of=...` 为纯只读定义与截止 `as_of` 的不可变导航影响视图（**无独立“对象 AI 报告生成”端点**）；深入提问统一走[模块 03](03-news-and-events.md) 的 `/api/v2/text-research/ask`。

### 2.4 静态篮子回测与点时历史回放
- **静态篮子回测**（`v2/backend/app/backtests/{readiness,static_executor,analytics,industry_attribution,industry_curve}.py`）：
  - **严格门禁**：强要求显式 `universe_snapshot_id`（禁隐式最新）、`rule_id == "BACKTEST_A"`、`is_strict`（快照与历史状态均为 `verified`）、`entry_date == snapshot.as_of_date`；支持 `strict_range` 与 `carry_forward_last_close`（停牌沿用上次收盘价，拒绝全市场缺日）。
  - **执行与约束**：策略固定 `equal_weight_buy_hold_v1`、`pricing_mode="raw"`（未复权原始价）；成本支持 `zero` / `simple_bps_v1`（≤1000 bps）；`a_share_fact_check_v1` 对 T+1、停牌、9.8% 代理涨跌停、`stock_limit_event_v2` 及委托事实做执行约束审计，但**仅作审计披露，不改变净值估值**。
- **点时历史回放**（`signals/historical_{replay,linkage_replay,materialized_replay}.py`）：仅读已物化的 `trade_signal_snapshot_v2`（基准 `000985.CSI`），单次联动回放上限 `MAX_REPLAY_DATES = 120`，缺快照日期严格阻断。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| A2 评分切换（移除 `compute_stock_score` 与旧 `/alpha`） | `代码已实现` + `正式已切换` | `scoring/explainable.py`、`api/scores.py`、`client.ts` 均已彻底移除旧基础分与 `/alpha`；空评分表已重建为 22 列 |
| 个股评价注入 QDC 共享日线 + 缺池优雅降级 | `代码已实现` + `正式启用（窄范围）` | `600519.XSHG` 2026-12-01~12-07 经 8703/5173 实显 `qdc/local` 价格/股成交量，缺证券池不崩页、停评分并标 `scope_missing` |
| 研究事件 / 篮子 / T+5·10·20 结算 / 6 维比较 / AI 报告 v3 | `代码已实现` + `历史隔离已验` | 完整服务与 API 就绪；模块无独立近期产品进度页，线上现存研究样本运行态`未核实` |
| 静态篮子回测与点时历史回放 | `代码已实现` + `历史隔离已验` | 严格门禁与归因/约束审计已实现；仅支持等权未复权买入持有 |
| QDC 估值 / 主力资金 / 当前财务接入个股 | `隔离已验` · **未切生产默认** | 已支持经 `/evidence/facts`（估值/主力资金）与 `/evidence/financial-disclosure`（财务）固定版只读注入，**严禁接入旧评分** |

---

## 四、与其他模块的互动边界

- **← QDC 数据底座**：`evaluate_stock` 首选 `routed_daily_reader`（命中切源彻底跳过 `stock_daily_v2`）；`/evidence/facts` 与 `/evidence/financial-disclosure` 承接 QDC 独立域只读注入。
- **← 模块 02（领域与图谱）**：显式领域节点绑定激活 `research_fit`；题材监控触发研究事件推送。
- **← 模块 03（新闻与事件）**：个股页与标准对象研究页只读消费 `projections.py` 文本影响及 `/text-research/ask` 问答，**文本绝不加减个股分**。
- **≠ 模块 05（单 Agent 研究实验室）**：普通对象研究/静态回测面向平台固定规则与日常跟踪；高自由度量化探索、自定义因子/方法计算与 Docker 审批执行严格归属模块 05，两者职责不混淆。

---

## 五、与数据层的交互

- **主库核心表**：`stock_basic_v2`、`stock_daily_v2`、`stock_financial_v2`、`stock_valuation_daily_v2`、`stock_moneyflow_daily_v2`、`stock_adjustment_factor_daily_v2`、`stock_score_snapshot_v2`、`trade_signal_snapshot_v2`、`trade_signal_review_v2`、`historical_signal_replay_v2`、`research_event_v2`、`research_basket_v2`、`research_basket_return_v2`、`research_event_ai_report{_feedback}_v2`、`benchmark_daily_v2`、`stock_limit_event_v2`、`backtest_{run,position,order_fact,equity_curve,analytics}_v2`、`data_exception_case_v2`。
- **QDC 只读表（按配置/注入）**：`daily_revision`、`reference_calendar`、`valuation_fact`、`main_order_flow_fact`、`financial_fact`。
- **核心 API**：`/api/v2/stocks/*`（3）、`/api/v2/scores/*`（6）、`/api/v2/signals/*`（6）、`/api/v2/research/*`（除简报外 24 端点）、`/api/v2/backtests/*`（22）、`/api/v2/evidence/{facts,financial-disclosure}`。

---

## 六、当前面临的真实缺口与建议动作

1. **【P1】研究篮子与静态回测仅支持“等权 + 未复权原始价（`pricing_mode="raw"`）”**：
   - `research/service.py` 中 `weight_mode` 除 `equal` 外直接抛 `ValueError`，收益按未复权 `close` 计算且不含实盘交易成本（仅在复盘读时做成本敏感度估算）；`backtests/static_executor.py` 同样仅支持等权未复权买入持有。跨除权除息窗口时收益会存在分红/送转失真，建议后续引入基于 `stock_adjustment_factor_daily_v2` / QDC `reference_factor` 的复权口径选项。
2. **【P1】回测执行约束未参与真实撮合，缺少分板块/ST 权威涨跌停规则**：
   - `a_share_fact_check_v1` 明确标注 `queue_not_modeled`、`partial_fill_not_modeled`，涨跌停采用 9.8% 代理阈值加涨跌停事实表审计，不改变净值曲线，也不支持动态调仓/轮动策略。
3. **【P1】同一篇 QDC 新闻到对象报告的端到端消费未验（包 8 缺口）**：
   - 旧研究报告边界验收（2026-10-29）仅覆盖原输入，不可拼接代替 QDC 新材料全链验收。
4. **【P2】非个股处 `v0` 痕迹留存 & 代理纯度风险**：
   - `bottleneck_rule_score_v0`、`market_snapshot_v0`、`news_policy_v0` 与入库默认 `data_version="v0"` 仍在代码中存在；此外 `research_fit` 存在映射代理纯度（如 90 代理值）不等同于主营收入占比的认知风险，前端需保持“规则分/代理依据”显式提示。
