# 量化工作坊（`05`）机构级评测严谨性、策略风控表达力与多资产组合升级 SOP（`QR1–QR6`）

- **文档日期**：2026-12-27
- **基线提交**：`main`（`d759500` 之后基线，已具备全站 `384` 活跃路由、`89` 核心表、`291` 项核心单测、10 年 PIT 列式底座、`QD1–QD4` 一键全维度体检与全因子赛马、防脏分红护栏、成分股调出全市场撮合解耦及 `CSI*` 宽基别名兼容）
- **需求来源**：全量复盘 593 份聚宽实战源码（2020–2026）与 49 份 QMT 执行风控策略库后，针对 Serendipity `05 量化工作坊` 源码逐模块对标形成的 **P0 + P1 + P2 系统性补强方案**（聚焦底层框架、评测标准、防偏差机制与组合方式本身，不盲目搬运具体网红策略）
- **核心架构原则**：
  - **0 新增数据库表**（核心表严格维持 **`89`**）、**0 新增 API 路由**（全站活跃 `/api/v2` 路由严格守恒 **`384`**，`quant_studio = 90`，`sealed = 0`）——所有能力均以**100% 向后兼容的可选配置字段与响应增量**挂载于现有端点与现有 10 年 `quant_lake/pit_panels/` 底座（已含 `stmt_total_operate_income` / `stmt_netprofit` / `fin_roe_kcjq` / `pe_ttm_excl_nonrecurring` / `dividend_yield_ttm` / `sw_l1_code` 等全量 PIT 字段，零重算底座）；
  - **严格 `llm_calls = 0`**、零新增 npm 依赖、零修改 D 盘正式双库 / `QDCData` / `market_cockpit.sqlite` / `.env`。

---

## 一、全链路 12 处真实短板与升级目标总览

| 阶段 | 编号 | 当前代码真实短板（源码实核） | 本 SOP 补强方案 |
| :---: | :---: | :--- | :--- |
| **P0** | 1 | `backtest_vectorized.py:199` 夏普未扣无风险利率；`quantVerdictEngine.ts` 对指增/绝对收益一刀切同一套标尺 | 夏普扣 $r_f$（默认 2%，保留 `sharpe_raw_rf0` 对照）；体检卡分 **3 套定位标尺**（`指数增强` / `绝对收益·择时对冲` / `多资产轮动`） |
| **P0** | 2 | `compute_backtest_kpis` 仅算全区间合并值，缺分年度稳健度、超额最大回撤、交易级盈亏比、回测环境切片与近 1Y/3Y 衰减 | 补齐 `yearly_breakdown`、年度超额胜率、单年利润集中度告警（`> 60%`）、`excess_max_drawdown`、`max_underwater_days`、FIFO `trade_stats`、`regime_breakdown` 与 `period_decay` |
| **P0** | 3 | `blocked_rate` 将 `lot_size`（100 股碎股）与 `insufficient_cash` 混入涨跌停/停牌受阻率，失真拉高告警 | 双轨拆分 `market_blocked_rate`（停牌/涨跌停/一字板/T+1）vs `sizing_blocked_count`（碎股/尾款），展示分类受阻明细 |
| **P0** | 4 | Tab 4 默认跑全区间，缺直观的样本内 `IS` / 样本外 `OOS` 硬切割对照 | 新增可选 `oos_split_date`：净值图竖线分割 `IS \| OOS`，KPI 并排对照 `IS vs OOS` 夏普与衰减率 |
| **P0** | 5 | **`multi_pod.py:86-102` 存在隐性全样本协方差前视偏差**（`inv_volatility` / `risk_parity` / `max_diversification` 用了全区间协方差） | 默认切换为 **`causal_monthly` 严格因果月末滚动窗口**（仅用 $\le t$ 过去 60/120 日协方差 + 扣再平衡摩擦），单测截断微扰验证零前视 |
| **P0** | 6 | 回测缺前置「数据健康审计摘要」披露 | 回测响应新增 `data_sanity_audit`（自动披露拦截的异常分红数、`|ret_1d| > 35%` 异常跳变条数、成分股调出全市场补齐条数） |
| **P1** | 7 | `declarative_strategy.py` 缺 PIT 基本面硬过滤（新国九条排雷）与板块开关 | 新增声明式 `hard_filters`（一键「新国九条基础排雷」：营收 > 1 亿、净利 > 0、扣非 ROE > 0；PE/市值区间；科创/北交/创业板开关；可选日历空仓月） |
| **P1** | 8 | 非 MVO 配权（等权/线性/波动率倒数/HRP）无单申万行业上限，易单押单一行业 | 通用配权层支持 **`max_industry_weight`（单行业硬上限）** 与 **`max_stocks_per_industry`（单行业最多入选只数）** |
| **P1** | 9 | `execution_astock.py` 缺个股止损、盈利移动跟踪止盈与昨日涨停顺延续持 | 新增可选执行风控：`stock_stop_loss_pct`、`trailing_stop_activate_pct/drawdown_pct`、`hold_prev_limit_up` |
| **P1** | 10 | 降仓/空仓闲置资金默认吃 `0%` 利息，且择时缩放仅硬编码绑定市场温度计 1 种 | 新增可插拔 **5 合 1 择时外挂槽**（`thermometer` / `causal_hmm` / `vol_rsrs` 成交量加权钝化右偏 RSRS / `market_breadth` 全市场 MA20 宽度 / `macro_erp` 沪深 300 ERP 分位）+ 闲置资金 **国债/货基 ETF（`511010`/`511880`）或无风险利率停泊** |
| **P2** | 11 | 声明式仅支持全池一步打分，且 ETF 轮动/期货对冲结果无法直接合入 Multi-Pod | 支持可选 **两阶段「申万行业打分 → 行业内选龙头」**；ETF 轮动与期货对冲结果标准化落盘 `runs/<run_id>/equity.parquet`，实现 **股票 + ETF + 期货异构三轨 Multi-Pod 合舱** |
| **P2** | 12 | Tab 6 模拟盘明日建议单缺实盘拆单与持仓预警辅助 | 吸收 QMT 执行思想：按 `20D ADV` 自动提示大额订单 **TWAP / VWAP 建议拆单时段与预估冲击 bps**，持仓表展示止损/跟踪止盈预警线（纯提示，严守零自动下单红线） |

---

## 二、强制红线与工程不变量

1. **零库迁移 & 路由守恒**：
   - `v2/db/schema_app_core.sql` 核心表维持 **`89`**（`0` 新增表、`0` DDL 改动）；
   - 全站活跃 `/api/v2` 路由维持 **`384`**（`quant_studio = 90`、封存多 Agent `sealed = 0`）；
   - 严禁修改 D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）、`D:\数据\QDCData`、`market_cockpit.sqlite`、`quant_lake/`（正式历史面板）与 `.env`。
2. **因果防穿越与 ADR 纪律**：
   - **ADR-01 / ADR-18**：全部硬过滤、择时外挂（RSRS/宽度/ERP/HMM）、两阶段行业打分与 Multi-Pod 滚动协方差严格使用 $\le t$ 因果信息，必须通过截断微扰零前视单测；
   - **ADR-02**：缺失指标一律返 `None`，前端渲染 `—` / 灰色「缺失」，绝不填 `0`；
   - **ADR-05**：量化侧永不反向篡改主观个股评分；
   - **ADR-19**：有效样本 `< 250` 日结论卡强制黄色封顶；
   - **零自动下单与 0 LLM**：全流程 `llm_calls = 0`，Tab 6 拆单与止损线仅作人工决策提示，严禁任何实盘下单逻辑。
3. **前端硬指标**：
   - 零新增 npm 依赖；全部新组件置于 `v2/frontend/src/features/quant/` 下归入懒加载的 `QuantStudioView` 分块，严禁在 `main.tsx` 静态引入；
   - 严格守住产线构建 **`index-*.js < 500 KB`**、**`0 ': any'`**、量化页 **100% ECharts `renderer: 'svg'`（`0 <canvas>`）** + `ResizeObserver` 防 0 宽塌陷，完整适配 `dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`，禁用 `&&`/`||`）；
   - `pytest` 与隔离真浏览器临时目录统一放 `_tmp/` 并在提交前删净；严禁 `git add -A`，按包显式路径原子提交，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

---

## 三、三波次 · 六原子包施工蓝图（`QR1–QR6`）

```mermaid
flowchart LR
  subgraph W1["Wave 1（P0）：评测严谨性、Multi-Pod 因果化与数据安检门"]
    QR1["包 QR1（后端）<br/>KPI 全量扩展 (扣rf/分年/超额回撤/FIFO交易/环境切片/双轨受阻/IS-OOS/数据审计)<br/>multi_pod.py 因果月末滚动去前视 + 避险停泊<br/>test_quant_rigor_qr1.py"]
    QR2["包 QR2（前端）<br/>api/quant.ts + quantVerdictEngine.ts 3定位标尺<br/>BacktestRigorPanels.tsx (IS|OOS线/分年表/双轨受阻/数据审计)<br/>tsc & build (<500KB)"]
    QR1 --> QR2
  end

  subgraph W2["Wave 2（P1）：PIT 硬过滤、行业上限、执行风控与多择时外挂"]
    QR3["包 QR3（后端）<br/>timing_overlays.py (5合1因果择时外挂)<br/>declarative_strategy.py (国九条硬过滤/单行业硬上限/空仓月)<br/>execution_astock.py + backtest_event.py (止损/跟踪止盈/涨停续持/现金停泊)<br/>test_quant_rigor_qr3.py"]
    QR4["包 QR4（前端）<br/>StrategyBuilderTab.tsx (硬过滤/行业上限/择时外挂槽)<br/>BacktestLabTab.tsx (执行风控/现金停泊)<br/>MultiPodPanel.tsx (因果滚动开关 + 动态权重SVG面积图)"]
    QR3 --> QR4
  end

  subgraph W3["Wave 3（P2）：两阶段选股、异构合舱、模拟盘拆单预警与总验收"]
    QR5["包 QR5（全栈）<br/>declarative_strategy.py 两阶段行业→龙头选股<br/>ETF轮动/期货对冲落盘直连 Multi-Pod 异构三轨合舱<br/>paper_trading.py + PaperTradingTab.tsx (TWAP/VWAP拆单 + 止损预警线)<br/>test_quant_rigor_qr5.py"]
    QR6["包 QR6（验收与收官）<br/>tsc & build (<500KB / 0 any / 0 canvas)<br/>隔离真浏览器多视口双主题总验收<br/>pytest -m core 全绿 + 37份手册同步 (broken=0)"]
    QR5 --> QR6
  end

  W1 --> W2 --> W3
```

---

### Wave 1（P0）：评测严谨性、Multi-Pod 因果化与数据安检门（包 `QR1` + `QR2`）

#### 包 `QR1`（后端评测扩展 + Multi-Pod 去前视 + 核心单测）
1. **`v2/backend/app/quant_studio/backtest_vectorized.py` & `backtest_event.py`**：
   - `BacktestRunConfig` 新增可选字段：`risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.2)`、`strategy_profile: Literal["auto", "index_enhancement", "absolute_return", "multi_asset"] = "auto"`、`oos_split_date: str | None = None`。
   - `compute_backtest_kpis(...)` 保持 100% 向后兼容并增量返回：
     - 扣无风险利率年化夏普 `sharpe_annual`（$\frac{\bar{r} - r_f/252}{\sigma_r}\sqrt{252}$）及 `sharpe_raw_rf0`、`risk_free_rate`；
     - `excess_max_drawdown`（超额净值曲线最大回撤）与 `max_underwater_days`（最长水下恢复天数）；
     - `yearly_breakdown`（按自然年聚合：`year, trading_days, strategy_return, benchmark_return, excess_return, sharpe, max_drawdown`）、`yearly_excess_win_rate`、`top_year_profit_share`；
     - `trade_stats`（FIFO 完整买卖闭环统计：`closed_trades, trade_win_rate, profit_loss_ratio, avg_holding_days, avg_win_pct, avg_loss_pct`）；
     - `period_decay`（`recent_1y` 近 252 日、`recent_3y` 近 756 日、`full` 全区间三段年化收益/超额/夏普对照）；
     - `blocked_breakdown`：`market_blocked_count`、`market_blocked_rate`（仅计 `suspended / limit_up / limit_down / one_word_limit / t_plus_1_locked`）、`sizing_blocked_count`（`lot_size / insufficient_cash`）及 `by_reason: dict[str, int]`；
     - `cost_drag`：`total_cost_pct_of_capital`、`commission_pct`、`stamp_duty_pct`、`slippage_pct`、`avg_cash_ratio`；
     - `is_oos_split`（传入 `oos_split_date` 时输出 `split_date, is_days, oos_days, is_kpis, oos_kpis, oos_sharpe_decay_ratio`）；
   - `backtest_event.py` & `backtest_vectorized.py` 传入市场温度计计算 `regime_breakdown`（5 档市场环境切片），并在 `backtest_event.py` 汇总输出 `data_sanity_audit`（`corrupt_dividends_blocked`, `extreme_ret_days_flagged`, `universe_exit_bars_backfilled`）。
2. **`v2/backend/app/quant_studio/multi_pod.py`（消除静态协方差前视）**：
   - `MultiPodConfig` 新增：`rebalance_mode: Literal["causal_monthly", "static_full_sample"] = "causal_monthly"`、`cov_lookback_days: int = Field(default=120, ge=20, le=504)`、`rebalance_cost_bps: float = Field(default=5.0, ge=0.0, le=50.0)`、`cash_parking_rate_annual: float = Field(default=0.018, ge=0.0, le=0.10)`。
   - 在 `causal_monthly` 模式下，仅使用严格 $\le t$ 的滚动协方差于每月末重估 `inv_volatility / risk_parity / max_diversification` 权重并扣减换手成本；当触发回撤阶梯减仓（`exposure < 1.0`）时，闲置仓位 `(1 - exposure)` 按日获得 `cash_parking_rate_annual / 252` 无风险停泊收益；响应新增 `lookahead_free: bool`、`rebalance_mode`、`weight_history` 与 `yearly_breakdown`。
3. **新建 `v2/backend/tests/core/test_quant_rigor_qr1.py`（`@pytest.mark.core`）**：
   - 验证扣 $r_f$ 夏普精度、分年度拆解与 `top_year_profit_share`、超额最大回撤、FIFO 交易盈亏比、双轨受阻率拆分、IS/OOS 切分、`data_sanity_audit`，以及 `multi_pod` `causal_monthly` 截断微扰验证（修改后半段收益不影响前半段权重，`max_diff < 1e-12`）。

#### 包 `QR2`（前端 P0 体检标尺 + 回测深度面板）
1. **`v2/frontend/src/api/quant.ts`**：补齐 `QR1` 全部响应与请求强类型（`0 ': any'`）。
2. **`v2/frontend/src/features/quant/quantVerdictEngine.ts`**：
   - `evaluateBacktestVerdict` 按 `strategy_profile` 切换三档判定标尺（`index_enhancement` 以 IR ≥ 0.80 / 超额年化 ≥ +6% / 超额最大回撤 ≤ 10% / 年度超额胜率 ≥ 65% 为核心，不再因熊市大盘下跌错杀；`absolute_return` 以扣 $r_f$ 夏普 ≥ 1.20 / 最大回撤 ≤ 15% / Calmar ≥ 0.80 为核心）；
   - 受阻率红黄绿改为读取 `blocked_breakdown.market_blocked_rate`（碎股/尾款仅温和提示不发红牌）；
   - 追加三条玻璃箱警示：`top_year_profit_share > 0.60`（单年暴富集中风险）、`is_oos_split.oos_sharpe_decay_ratio < 0.50`（样本外大幅衰减告警）、`data_sanity_audit.corrupt_dividends_blocked > 0`（已自动拦截脏分红透明提示）。
3. **新建 `v2/frontend/src/features/quant/BacktestRigorPanels.tsx` 并接入 `BacktestLabTab.tsx`**：
   - 左侧控台新增「策略定位标尺」下拉、`IS | OOS 样本外切割日` 快捷选择（不切割 / `2024-01-01` / `2025-01-01` / 自定义）与无风险利率展示；
   - 策略净值曲线支持 `IS | OOS` 竖向虚线 `markLine`；
   - 渲染 4 张紧凑玻璃箱卡片（全量 ECharts SVG）：① **IS vs OOS 对比与近 1Y/3Y/全历史衰减表**；② **分年度收益/超额/回撤明细表**；③ **5 档市场环境切片回测表现**；④ **FIFO 交易胜率/盈亏比 + 双轨受阻明细 + 成本拖累与数据健康审计条**。

---

### Wave 2（P1）：PIT 硬过滤、单行业硬上限、执行风控与多择时外挂（包 `QR3` + `QR4`）

#### 包 `QR3`（后端策略表达力 + 5 合 1 择时外挂 + 执行风控与现金停泊）
1. **新建 `v2/backend/app/quant_studio/timing_overlays.py`（纯只读 0-LLM 严格因果）**：
   - 实现 5 种可插拔择时外挂，统一输出 `(trade_day, exposure_scale, signal_value, signal_label)`（严格 $\le t$）：
     - `thermometer`：市场环境温度计（兼容现有）；
     - `causal_hmm`：复用 `regime_hmm.py` 因果前向滤波状态概率映射仓位；
     - `vol_rsrs`：沪深 300 **成交量加权-钝化-右偏 RSRS**（$N=18, M=200$，`zscore * beta * (r2 ** (2 * std_pct))`，超买阈 0.75 满仓、中性减仓、超卖阈 -0.75 低仓）；
     - `market_breadth`：全 A 站上 20 日均线占比（极冷/正常/过热三档仓位映射）；
     - `macro_erp`：只读 `market_cockpit.sqlite:market_macro_erp_panel` 的沪深 300 10Y 因果 ERP 分位（>70% 高赔率 1.0×、30–70% 0.8×、<30% 0.5×，缺库优雅降级 1.0×）。
2. **升级 `v2/backend/app/quant_studio/declarative_strategy.py`**：
   - `DeclarativeStrategyConfig` 新增可选配置（100% 向后兼容）：
     - `hard_filters: HardFilterConfig`（`enable_guojiutiao_basic: bool = False`、`min_revenue_yuan`、`require_positive_netprofit`、`require_positive_roe_kcjq`、`pe_min/pe_max`、`min_market_cap_yi/max_market_cap_yi`、`exclude_kcb: bool = False`、`exclude_bj: bool = False`、`exclude_cyb: bool = False`、`min_listed_days: int = 60`）；
     - `max_industry_weight: float | None = Field(default=None, gt=0.0, le=1.0)` 与 `max_stocks_per_industry: int | None = Field(default=None, ge=1, le=50)`（在非 MVO 规则配权与选股阶段直接强制生效！）；
     - `timing_overlay: Literal["none", "thermometer", "causal_hmm", "vol_rsrs", "market_breadth", "macro_erp"] | None = None`；
     - `empty_months: list[int] = Field(default_factory=list)`（如 `[1, 4]` 空仓月自动输出 0 仓位意图）。
3. **升级 `v2/backend/app/quant_studio/execution_astock.py` & `backtest_event.py`**：
   - `BacktestRunConfig` 新增可选执行风控与资金停泊字段：
     - `stock_stop_loss_pct: float | None = Field(default=None, lt=0.0, gt=-0.5)`（如 `-0.10`）；
     - `trailing_stop_activate_pct: float | None = Field(default=None, gt=0.0, le=2.0)` 与 `trailing_stop_drawdown_pct: float | None = Field(default=None, gt=0.0, lt=0.5)`（从持仓最高价回撤触发止盈）；
     - `hold_prev_limit_up: bool = False`（昨日收盘涨停股，调仓日顺延续持不强卖）；
     - `cash_parking_mode: Literal["none", "rf_rate", "etf"] = "none"`、`cash_parking_symbol: str | None = None`（如 `511010.XSHG` 国债 ETF / `511880.XSHG` 货基，降仓或空仓日闲置现金按真实日收益曲线或无风险利率计息，且在 `cost_drag` 中披露 `cash_parking_return_contrib`）。
4. **新建 `v2/backend/tests/core/test_quant_rigor_qr3.py`（`@pytest.mark.core`）**：
   - 验证新国九条 PIT 硬过滤、板块剔除、单行业权重硬上限与单行业最多只数、5 种择时外挂截断零前视、个股止损 / 移动跟踪止盈 / 昨日涨停续持与现金停泊计息。

#### 包 `QR4`（前端 Tab 3 声明式升级 + Tab 4 执行风控 + Multi-Pod 因果动态权重图）
1. **`v2/frontend/src/api/quant.ts`**：同步 `QR3` 强类型字段（`0 ': any'`）。
2. **`v2/frontend/src/features/quant/StrategyBuilderTab.tsx`**：
   - 新增可折叠「🛡️ PIT 基本面与新国九条硬过滤」（含一键「新国九条排雷」开关、PE/市值区间、科创/北交/创业板过滤、可选 1月/4月空仓月）；
   - 新增「⚖️ 申万行业风控」（单行业硬上限 `%` + 单行业最多入选只数）；
   - 将原单一“温度计仓位缩放”升级为「🧭 择时外挂槽」下拉（关闭 / 市场温度计 / 因果 HMM / 成交量加权 RSRS / 全市场宽度 / 宏观 ERP 分位）。
3. **`v2/frontend/src/features/quant/BacktestLabTab.tsx`**：
   - 左侧控台新增可折叠「执行风控与闲置现金停泊」（个股止损 `%`、盈利移动止盈触发/回撤 `%`、昨日涨停续持开关、闲置资金停泊模式 `无 / 无风险利率 / 国债ETF 511010 / 货基 511880`）。
4. **`v2/frontend/src/features/quant/MultiPodPanel.tsx`**：
   - 新增「重平衡模式（默认 `严格因果月末滚动 · 0 前视`）」、协方差回看窗口（60/120/250日）、闲置避险停泊年化利率设置，并新增 **Pod 动态权重演化 ECharts SVG 堆叠图**（包裹 `<ProChartFrame />`）+ 零前视绿色护盾徽章。

---

### Wave 3（P2）：两阶段行业选股、异构多资产合舱、模拟盘执行辅助与收官验收（包 `QR5` + `QR6`）

#### 包 `QR5`（两阶段行业→龙头 + 异构 Multi-Pod 合舱 + Tab 6 拆单与预警线）
1. **`declarative_strategy.py` 两阶段选股（`two_stage_industry`）**：
   - `DeclarativeStrategyConfig` 新增可选 `two_stage_industry: TwoStageIndustryConfig | None = None`（`enabled: bool = False`, `top_industries: int = 5`, `stocks_per_industry: int = 4`, `industry_metric: Literal["sharpe_60d", "breadth_ma20", "composite_trend_crowd"] = "composite_trend_crowd"`）；
   - 第一阶段严格用 $\le t$ 的 PIT 行业截面特征选 Top $M$ 申万一级行业；第二阶段仅在入选行业内按多因子综合得分选每行业 Top $K$ 龙头，天然支持产业链高纯度因子！
2. **异构多资产统一 Multi-Pod 合舱（`execution_multi_asset.py` + `multi_pod.py` + `HedgeAndAssetPanel.tsx`）**：
   - `run_multi_asset_rotation_backtest` 与 `apply_futures_hedge_to_equity_run` 支持可选 `persist_as_pod: bool = True`：将标准化 `equity.parquet` 写入 `quant_lake/runs/<run_id>/` 并记入 `quant_backtest_run_v1`（`engine_type="multi_asset_etf"` / `"futures_hedge"`），使 Tab 3 `MultiPodPanel` 下拉能直接勾选 **A 股股票策略 + ETF 轮动策略 + 股指期货对冲策略** 混排合舱，实现「大 + E + 小 + 对冲」全天候组合；
   - 在 `HedgeAndAssetPanel.tsx` 的 ETF 轮动池旁增加 **「后视镜选池偏差提示」** 与一键「客观全宽基+股债商品标准池」预设。
3. **Tab 6 模拟盘 QMT 风格执行辅助（`paper_trading.py` + `PaperTradingTab.tsx` · 严守零自动下单）**：
   - 后端 `get_paper_portfolio_detail` / `advance_paper_portfolio_eod` 的明日建议调仓单只读附带个股 `adv_20d_yuan`、`order_adv_ratio`、`suggested_exec_algo`（`> 3% ADV -> VWAP 分 4 段`、`1%~3% ADV -> TWAP 分 2–3 段`、`< 1% ADV -> 集合竞价/开盘限价`）与 `estimated_impact_bps`；
   - 持仓明细附带基于持仓成本与持仓期最高价计算的 `stop_loss_price`、`trailing_stop_price` 与 `alert_status`（`normal / near_stop / triggered_alert`）；前端 `PaperTradingTab.tsx` 以彩色预警徽章与拆单建议列直观呈现（纯提醒不自动下单）。
4. **前端 `StrategyBuilderTab.tsx` 暴露两阶段行业选股开关**，新建 `v2/backend/tests/core/test_quant_rigor_qr5.py`（`@pytest.mark.core`）全量覆盖两阶段选股、异构 Multi-Pod 合舱与模拟盘拆单/止损预警计算。

#### 包 `QR6`（产线构建 + 隔离真浏览器多视口双主题总验收 + 核心回归 + 37 份手册同步）
1. **静态与生产构建门禁**：
   - `cd v2/frontend; npx tsc -b; npm run build` 零错；
   - 严守 **`index-*.js < 500 KB`**、`0 ': any'`、量化页 **`0 <canvas>`**。
2. **隔离真浏览器全链路总验收**（`_tmp/quant-rigor-e2e/`，隔离端口 `8775 / 5225`，`1920×1080` `dark` + `light`、`1440×900` `dark`，`llm_calls=0`）：
   - **Tab 3 策略构建**：勾选新国九条硬过滤 + 单行业 20% 硬上限 + 成交量加权 RSRS 择时 + 测试两阶段行业→龙头模式并注册隔离策略；
   - **Tab 4 回测实验室**：切换「指数增强型」vs「绝对收益型」定位标尺，开启 `IS | OOS` 切割（`2025-01-01`）、个股止损 `-10%` 与现金停泊 `rf_rate` 发起高保真回测，核验净值图 `IS | OOS` 分割线、分年度表、环境切片、FIFO 交易盈亏比、双轨受阻明细与数据健康审计条；
   - **Tab 3 Multi-Pod 组合舱**：验证「严格因果月末滚动」模式与动态权重 SVG 堆叠图渲染（`width > 0`、`0 <canvas>`）；
   - **Tab 6 盘后模拟盘**：验证明日建议调仓单展示 TWAP/VWAP 拆单建议列、持仓表展示止损/跟踪止盈预警线；
   - 全程门禁：`0 <canvas>`、全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`。
3. **后端核心回归与手册同步**：
   - `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qr-final` 全绿（原 `291` + `QR1`/`QR3`/`QR5` 全部新增用例），彻底清理 `_tmp/`；
   - 按 `serendipity-handbook-sync` 静动态分离原则同步 `v2/docs/handbook/`（`00-README.md`、`02-data-layer-and-apis.md`、`05-status-and-gaps.md`、`modules/09-quant-studio.md`、`modules/11-metrics-and-glassbox-handbook.md`），校验 37 份手册内链 `broken=0`、路由守恒 `384`、核心表守恒 `89`。
   - 原子提交 `QR6` 到 `main`，输出完整四级证据收官回执。

---

## 四、最终总验收退出门禁清单

| 维度 | 验收标准 |
| :--- | :--- |
| **后端核心回归与不变量** | `pytest -m core` 全绿（`291 + QR1/QR3/QR5` 新增用例）；活跃 `/api/v2` 路由严格守恒 **`384`**（`quant_studio=90`, `sealed=0`）；`schema_app_core.sql` 核心表严格守恒 **`89`** |
| **因果防穿越验证** | `multi_pod` 因果滚动、5 种择时外挂、新国九条 PIT 硬过滤与两阶段行业选股全部通过截断微扰测试（`max_diff < 1e-9`） |
| **前端类型、包体与 SVG** | `npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`、量化页 **`0 <canvas>`** |
| **隔离真浏览器总验收** | `1920×1080` 双主题 + `1440×900` `dark` 全链路 PASS；全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console/PageError、`0` 意外 HTTP `>= 400`、`llm_calls=0` |
| **手册与仓库卫生** | 37 份手册 `broken=0`；`_tmp/` 彻底删净；按 `QR1–QR6` 原子提交，不触碰 D 盘正式双库 / `.env` / 5 个外部未跟踪文件 / 15 个黄金标签 |
