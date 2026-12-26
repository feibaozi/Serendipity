# 量化工作坊（`05`）体检结论卡、流水线闭环与交互体验改造 SOP（`QU1–QU4`）

- **文档日期**：2026-12-26
- **基线提交**：`main`（`c5d3c26` 之后基线，已具备全站 `382` 活跃路由、`89` 核心表、`<ProMarketChart />`、`05 量化工作坊` 6 Tab 全 SVG 图表与 `<ProChartFrame />`）
- **需求来源**：用户 `/grill-me` 5 分支设计共识确认
- **定位**：**保留 `05 量化工作坊` 现有全部高阶功能与 6 Tab 结构（不做基础/专家隐藏模式）**，聚焦解决“数值无参考区间、不知可用与否、跨 Tab 断点、表单易错与主客观联动不顺”五大体验瓶颈，用 **100% 纯前端、确定性 0-LLM 规则**打造透明玻璃箱体检体系与丝滑投研闭环。

---

## 一、`/grill-me` 锁定的 5 项设计契约

| 设计分支 | 最终锁定方案 |
| :--- | :--- |
| **0. 视图形态** | **保留现状全部功能**：不拆分“基础/专家模式”，不隐藏 ML/DL/GP/SDK/HMM/DFL/Bandit 等高阶入口 |
| **1. 体检结论卡与参考区间覆盖范围** | **全覆盖双层体系**：在 **Tab 2（单因子+183 维正交）、Tab 4（回测+容量/受阻）、Tab 5（防过拟合+归因）、Tab 6（盘后模拟盘执行偏差）** 顶部均增设红/黄/绿综合结论卡（`QuantVerdictBanner`），同时在各页每个核心 KPI 卡片内联展示**参考区间标尺 + 绿/黄/红达标状态灯 + 悬浮白话释义** |
| **2. 判定标准与计算位置** | **前端确定性 0-LLM 三档基准 + 玻璃箱明示规则**：内置 A 股多因子行业实战三档标准（`usable` 绿可用 / `caution` 黄观察 / `reject` 红不建议），结论卡支持一键展开完整规则依据与阈值对照表，并**硬联动 ADR-19**（有效样本 `< 250` 日最高仅给黄色「原型观察」，绝不误发绿色）；零后端改动 |
| **3. 跨 Tab 流水线闭环** | **打通全部 3 处断点 + 轻量化「因子候选篮（Factor Cart）」**：Tab 2 验出好因子可点「+ 加入策略候选篮」跨页暂存多个因子到 Tab 3 自动勾选，或一键「用此因子建策略 →」；Tab 4 回测页一键「送入防过拟合与归因体检 →」精准带入 `run_id`；Tab 5 体检结论卡一键「部署至盘后模拟盘 →」自动预选 `strategy_id` |
| **4. 参数体验、预设、2D 扫描与任务进度** | **全纯前端纳入**：① Tab 3 声明式表单新增 **3 套 0-LLM 场景预设**、所有比例参数改 `%` 直观输入、关键参数配 `?` 白话释义、新建策略 ID 自动防重名；② Tab 5 二维参数热力图开放 X/Y 轴参数与目标指标自选（复用现有后端契约）；③ 回测/CPCV/2D 扫描/ML-DL/NLP 全部接入右上角全站任务进度中心 `useBackgroundTasks` |
| **5. 量化 → 主观跨战区双联动** | **双联动全部打通**：Tab 4 回测持仓/成交明细、Tab 6 模拟盘持仓与明日建议调仓单中，① 点击任意股票直达 `04 个股验证`（支持 `←` 保活退回）；② 新增「批量带入 `04 多标的对比` →」按钮，一键将 Top 持仓或明日建议单送入通用多标的自由对比引擎做主观排雷 |

---

## 二、强制红线与工程不变量

1. **纯前端零后端侵入**：
   - 严禁修改 `v2/backend/`、`v2/db/`、`.env`、D 盘正式双库、`D:\数据\QDCData`、`market_cockpit.sqlite` 与 `quant_lake/`；
   - 活跃 `/api/v2` 路由维持 **`382`**（`sealed=0`）、核心表维持 **`89`**、零新增 npm 依赖。
2. **ADR 纪律**：
   - **ADR-02（缺失不填 0）**：当某项统计量为空/`null`/`NaN` 时，状态灯显示灰色「缺失/待计算」，绝不按 `0` 参与达标或扣分判定；
   - **ADR-05（主客观单向隔离）**：仅从量化页向主观 `04` 跳转或带入对比，绝不反向修改个股主观评分；
   - **ADR-19（样本跨度诚实门禁）**：所有体检结论卡强制读取 `sample_adequacy` / `trading_days`，若有效交易日 `< 250`，即使账面指标全绿也**强制封顶为黄色 `caution`（短样本原型，仅供观察）**并展示显著提示。
3. **前端硬指标**：
   - 新增与改动文件 **`0 ': any'`**；生产构建 **`index-*.js < 500 KB`**（所有新组件放在 `v2/frontend/src/features/quant/` 下，归入异步懒加载的 `QuantStudioView` 分块，绝不抬高主包体积）；
   - `05 量化工作坊` 保持 **100% ECharts SVG（`0 <canvas>`）** 与 `ResizeObserver` 防 0 宽塌陷，完整适配 `dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 使用 `;` 与 `$LASTEXITCODE`；隔离真浏览器验收使用 `_tmp/quant-ux-e2e/` 副本与隔离端口，验收后停服并删净 `_tmp/`；
   - 严禁 `git add -A`，严禁触碰外部未跟踪文件与 15 个黄金标签。

---

## 三、核心设计规范：四工作台「体检结论卡 + KPI 参考区间基准表」

所有判定逻辑集中于纯函数模块 `v2/frontend/src/features/quant/quantVerdictEngine.ts`（0-LLM、无副作用、全强类型），输出统一结构 `QuantVerdictReport`：

```ts
export type MetricHealthLevel = 'good' | 'warn' | 'bad' | 'neutral';
export type OverallVerdictLevel = 'usable' | 'caution' | 'reject' | 'insufficient';

export interface MetricBenchmarkEval {
  key: string;
  label: string;
  formattedValue: string;
  level: MetricHealthLevel;
  referenceRange: string;   // 如 "≥ 0.50 优秀 · 0.30~0.50 观察"
  plainHint: string;        // 一句话人话解释
  reason?: string;          // 命中告警/加分的具体原因
}

export interface QuantVerdictReport {
  scope: 'single_factor' | 'backtest' | 'attribution_overfit' | 'paper_trading';
  level: OverallVerdictLevel;
  badgeText: string;        // 绿「建议可用」/ 黄「谨慎观察」/ 红「暂不建议」/ 灰「数据不足」
  headline: string;         // 一句话核心结论（直接告诉用户能不能用、核心优缺点）
  actionAdvice: string;     // 具体下一步操作建议
  sampleCappedByAdr19: boolean;
  highlights: string[];     // 亮点条目（绿）
  warnings: string[];       // 风险/缺陷条目（黄/红）
  metrics: Record<string, MetricBenchmarkEval>; // 供同页各 KPI 卡按 key 直接挂载内联标尺
}
```

### 3.1 Tab 2：单因子检验室 + 183 维正交照妖镜（`evaluateSingleFactorVerdict`）

| 指标字段 | 中文名称 | 🟢 达标（优秀/可用） | 🟡 观察（临界/偏弱） | 🔴 警报（不建议） | 白话说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `abs(ic_summary.rank_ic_mean)` | 绝对 RankIC 均值 | `≥ 0.03` | `0.015 ~ 0.03` | `< 0.015` | 因子排位与未来收益的平均相关强度 |
| `abs(ic_summary.rank_icir)` | RankICIR（稳定性） | `≥ 0.50` | `0.25 ~ 0.50` | `< 0.25` | 预测力均值 ÷ 波动，越高越稳定 |
| `abs(ic_summary.rank_ic_nw_t)` | Newey-West t 值 | `≥ 2.50` | `1.96 ~ 2.50` | `< 1.96` | 扣除自相关后的统计显著性（≥1.96 为 95% 置信） |
| `ic_summary.rank_ic_win_rate` | IC 方向胜率 | `≥ 55%`（或负向 `≤ 45%`） | `52% ~ 55%` | `< 52%` | 因子方向猜对的交易日占比 |
| `quantiles.monotonicity.score` | 分层单调性 | `≥ 0.80` 且严格单调 | `0.50 ~ 0.80` | `< 0.50` | 排名前后各组收益是否按阶梯拉开 |
| `cost_decay[20bps].ls_annualized_return` | 扣 20bps 费后多空年化 | `> 5%` | `0% ~ 5%` | `≤ 0%` | 扣除双边千二摩擦成本后是否仍能赚钱 |
| `quantiles.turnover.top_mean` | 多头日均换手率 | `≤ 25%` | `25% ~ 45%` | `> 45%` | 换手过高会严重侵蚀实盘收益 |
| `ortho.ic_comparison.ic_retention_ratio` | 183 维正交残差留存 | `≥ 50%` | `25% ~ 50%` | `< 25%` | 剥离最像的 3 个传统因子后剩余的纯增量 |
| `ortho.mean_ols_r2` | Top 3 传统因子解释 R² | `≤ 30%` | `30% ~ 60%` | `> 60%` | R² 过高说明疑似把传统因子换了马甲 |

- **综合判定逻辑**：
  - 🔴 **暂不建议（`reject`）**：`|RankIC| < 0.015` 或 `|RankICIR| < 0.25` 或 `|NW-t| < 1.96` 或 `20bps 费后多空年化 ≤ 0%` 或（已跑正交扫描且 `残差留存 < 25%` 且 `R² > 60%`，直指“疑似换皮”）；
  - 🟢 **建议可用（`usable`）**：`|RankIC| ≥ 0.03` 且 `|RankICIR| ≥ 0.50` 且 `|NW-t| ≥ 2.50` 且单调性 `≥ 0.60` 且无正交换皮红牌，**且 `trading_days ≥ 250`**；
  - 🟡 **谨慎观察（`caution`）**：介于绿红之间，或虽全绿但命中 **ADR-19（`< 250` 日）** 强制封顶降级。
  - **额外智能提示**：若 `rank_ic_mean < -0.02`，主动提示“该因子为显著**反向因子**，加入策略时请将方向设为 `-1`”。

### 3.2 Tab 4：回测实验室（`evaluateBacktestVerdict`）

| 指标字段 | 中文名称 | 🟢 达标 | 🟡 观察 | 🔴 警报 | 白话说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `kpis.annual_excess_return` | 年化超额收益 | `≥ 8%` | `2% ~ 8%` | `< 2%` | 跑赢所选基准指数的年化幅度 |
| `kpis.sharpe_annual` | 年化夏普比率 | `≥ 1.20` | `0.60 ~ 1.20` | `< 0.60` | 单位总风险换取的超额回报 |
| `kpis.information_ratio` | 信息比率（IR） | `≥ 0.80` | `0.30 ~ 0.80` | `< 0.30` | 稳定跑赢基准的能力 |
| `kpis.max_drawdown`（取绝对值） | 最大回撤 | `≤ 18%` | `18% ~ 30%` | `> 30%` | 历史最痛跌幅，超过 30% 实盘极难拿住 |
| `kpis.calmar_ratio` | 卡尔玛比率 | `≥ 0.80` | `0.40 ~ 0.80` | `< 0.40` | 年化收益 ÷ 最大回撤（性价比） |
| `kpis.annual_turnover` | 年化双边换手率 | `≤ 600%` | `600% ~ 1200%` | `> 1200%` | 换手过高对滑点与冲击成本极度敏感 |
| `blocked_order_count / total_trades` | 涨跌停/停牌受阻率 | `≤ 5%` | `5% ~ 15%` | `> 15%` | A 股一字板买不进/卖不出的执行损耗 |
| `kpis.trial_audit.dsr_probability` | 试参折扣夏普 DSR | `≥ 80%` | `50% ~ 80%` | `< 50%` | 考虑历史试参次数后，真有效而非运气的概率 |
| `capacity.breakeven_capacity_yuan` | 盈亏平衡资金容量 | `≥ 5,000万` | `1,000万 ~ 5,000万` | `< 1,000万` | 策略容纳资金上限，过小容易冲击失真 |

- **综合判定逻辑**：
  - 🔴 **暂不建议**：`年化超额 ≤ 0%` 或 `夏普 < 0.50` 或 `最大回撤 > 35%` 或 `DSR < 50%`；
  - 🟢 **回测表现达标（建议送入 Tab 5 归因复核）**：`年化超额 ≥ 8%` 且 `夏普 ≥ 1.20` 且 `最大回撤 ≤ 20%` 且（无 DSR 或 `DSR ≥ 80%`）且引擎为 `event_astock` 且 `trading_days ≥ 250`；
  - 🟡 **谨慎观察**：若使用 `vectorized` 快速引擎，明确提示“当前为向量化粗测，请切换 **A 股高保真事件撮合** 验证涨跌停与冲击后再做决定”；同样受 ADR-19 `< 250` 日封顶。

### 3.3 Tab 5：防过拟合与深度归因（`evaluateAttributionOverfitVerdict`）

| 指标字段 | 中文名称 | 🟢 达标 | 🟡 观察 | 🔴 警报 | 白话说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cpcv.pbo_probability` | PBO 过拟合概率 | `≤ 25%` | `25% ~ 50%` | `> 50%` | 样本内最优参数在样本外跑输中位数的概率 |
| `cpcv.median_oos_sharpe` | CPCV 样本外中位夏普 | `≥ 0.80` | `0.30 ~ 0.80` | `< 0.30` | 多路径纯样本外真实风险收益比 |
| `cpcv.block_bootstrap.prob_positive_sharpe` | Bootstrap 正夏普概率 | `≥ 85%` | `65% ~ 85%` | `< 65%` | 分块重抽样下夏普仍为正的置信度 |
| `sweep.plateau.plateau_score` | 2D 参数高原稳健度 | `≥ 0.65` | `0.40 ~ 0.65` | `< 0.40` | 邻近参数是否成片有效（高=高原，低=尖峰孤岛） |
| `barra.specific_alpha_effect / total_active` | 特质选股 Alpha 贡献占比 | `≥ 40%` | `15% ~ 40%` | `< 15%` | 收益是靠真选股还是靠押大盘/风格 |
| `max(abs(barra.style_effects))` | 单一风格依赖度 | 占超额 `< 45%` | `45% ~ 70%` | `> 70%` | 若超 70% 来自单一风格（如小盘），风格切换会大回撤 |
| `brinson.selection_effect` | Brinson 行业内选股效应 | `> 0` 且占比 `≥ 50%` | `> 0` | `≤ 0` | 在同行业里是否选出了更强的个股 |

- **综合判定逻辑**：
  - 🔴 **高过拟合 / 假 Alpha 警报**：`PBO > 50%` 或 `CPCV 样本外夏普 < 0.30` 或（已跑 2D 扫描且 `高原得分 < 0.40`）或（`Barra 特质 Alpha ≤ 0` 且超 70% 收益来自单一风格暴露）；
  - 🟢 **通过过拟合与归因体检（可部署模拟盘）**：`PBO ≤ 25%` 且 `样本外夏普 ≥ 0.80` 且 `正夏普概率 ≥ 85%` 且 `特质 Alpha > 0` 且无单一风格 > 70% 依赖，**且 `trading_days ≥ 250`**；
  - 🟡 **临界观察**：其余情况，并在 `actionAdvice` 给出针对性整改建议（如“增加市值/行业中性化”“提高 Rank Buffer 降换手”）。

### 3.4 Tab 6：盘后模拟盘（`evaluatePaperTradingVerdict`）

| 指标字段 | 中文名称 | 🟢 正常 | 🟡 关注 | 🔴 异常告警 | 白话说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `abs(lastNav.implementation_shortfall_bps)` | 累计执行偏差 Shortfall | `≤ 30 bps` | `30 ~ 80 bps` | `> 80 bps` | 模拟盘实测净值相对理论无摩擦净值的滑点损耗 |
| `nav_gap = (nav - theoretical_nav)` | 实测 vs 理论净值偏离 | `≥ -1.0%` | `-1.0% ~ -3.0%` | `< -3.0%` | 连续偏离扩大说明实盘流动性/冲击超出预期 |
| `recent_blocked_ratio` | 近期受阻/未成交订单占比 | `≤ 10%` | `10% ~ 25%` | `> 25%` | 涨跌停或停牌导致调仓失败的比例 |
| `excess_vs_benchmark = nav - benchmark_nav` | 模拟期相对基准超额 | `> 0` | `-2% ~ 0` | `< -2%` | 样本外实盘跟踪阶段的真实超额表现 |

- **注**：若 `nav_curve.length < 5`，提示 `🟡 样本外跟踪天数不足（当前 N 日，建议至少连续手工推进 20 个交易日后再评估实盘偏差）`，绝不草率下红/绿结论。

---

## 四、分波次施工计划（2 Waves · 4 原子包 `QU1–QU4`）

```mermaid
flowchart LR
  subgraph W1["Wave 1：体检引擎与全四页双层结论体系"]
    QU1["包 QU1<br/>quantVerdictEngine.ts (0-LLM 规则引擎)<br/>QuantVerdictBanner.tsx (红黄绿玻璃箱结论卡)<br/>QuantMetricHint.tsx (内联标尺 + ? 释义)<br/>quantPresets.ts (3套策略预设 + 2D扫描轴字典)"]
    QU2["包 QU2<br/>Tab 2 / Tab 4 / Tab 5 / Tab 6 全量接入<br/>顶部综合结论卡 + 全部 KPI 内联参考区间标尺"]
    QU1 --> QU2
  end

  subgraph W2["Wave 2：流水线闭环、参数效率、跨战区联动与验收"]
    QU3["包 QU3<br/>跨 Tab 3 处断点直通 + 因子候选篮 (Factor Cart)<br/>Tab 3 预设/%/释义/防重名 + Tab 5 2D 扫描自选轴<br/>耗时任务接入 useBackgroundTasks<br/>Tab 4/6 持仓与明日调仓单双联动 04 个股/多标的对比"]
    QU4["包 QU4<br/>tsc & build (<500KB / 0 any / 0 canvas)<br/>隔离真浏览器双主题多视口总验收<br/>pytest -m core + 手册同步 (broken=0)"]
    QU3 --> QU4
  end

  W1 --> W2
```

### Wave 1：体检结论引擎与四工作台全覆盖（包 `QU1` + `QU2`）

#### 包 `QU1`：共享体检规则引擎、双层结论 UI 原语与预设字典
在 `v2/frontend/src/features/quant/` 下新建 4 个纯前端强类型文件（`0 ': any'`）：
1. **`quantVerdictEngine.ts`**：实现第 3 节全部 4 个确定性 0-LLM 评估函数（`evaluateSingleFactorVerdict`、`evaluateBacktestVerdict`、`evaluateAttributionOverfitVerdict`、`evaluatePaperTradingVerdict`），内建 ADR-02 缺失安全处理与 ADR-19 `< 250` 日封顶守卫。
2. **`QuantVerdictBanner.tsx`**：通用红/黄/绿/灰顶部综合体检结论卡组件：
   - 左侧：醒目状态徽章 + 一句话核心结论 `headline` + 下一步操作建议 `actionAdvice`；
   - 右侧：可插拔「流水线直通主按钮」（如「+ 加入策略候选篮」「送入归因体检 →」「部署至模拟盘 →」）+「展开规则依据」折叠按钮；
   - 展开态：透明玻璃箱表格列出每一项触发的亮点、告警与对应 A 股三档参考阈值，并标注 `0-LLM 确定性规则 · 非投资建议`。
3. **`QuantMetricHint.tsx`**：提供两个轻量原语：
   - `<QuantKpiCell />`（或 `<MetricBenchmarkBadge />`）：在 KPI 数值下方/右侧紧凑展示 `🟢/🟡/🔴 达标状态点 + 参考区间标签（如 参考 ≥0.50）` 与悬浮白话释义；
   - `<ParamHelpTip />`：用于表单标签旁的 `?` 悬浮白话提示气泡（纯 CSS/React 轻量实现，零新依赖，支持键盘聚焦与双主题）。
4. **`quantPresets.ts`**：
   - 3 套 0-LLM 策略场景预设（点击即可一键填充 Tab 3 声明式表单，自动匹配当前已注册因子池中的可用因子并防重名）：
     1. **经典价值 × 动量均衡**（`HS300` · `style_value_bp + style_momentum` · 对称正交 · 周频 · Top 25 / Hold 40 · 波动率倒数加权）
     2. **Serendipity 独门主力与被动流共振**（`ALL_A` · `chain_purity_mainflow_consensus_5d + etf_passive_flow_5d_ratio` · 滚动 ICIR · 周频 · Top 20 / Hold 35 · 温度计缩放）
     3. **低波质量稳健防守**（`CSI500` · `style_low_vol + style_quality_roe` · 等权 · 双周频 · Top 30 / Hold 50 · HRP 风险平价）
   - Tab 5 二维参数扫描可选轴字典（`top_n`、`hold_rank_limit`、`buy_rank_limit`、`max_single_weight`、`rebalance_freq`）及目标指标字典（`sharpe_annual`、`annual_return`、`annual_excess_return`、`calmar_ratio`、`information_ratio`）。

#### 包 `QU2`：Tab 2 / Tab 4 / Tab 5 / Tab 6 全面挂载双层体检体系
1. **`SingleFactorLabTab.tsx` & `FactorOrthogonalityGlassBoxCard.tsx`**：
   - 回调透传 183 维正交扫描结果到 `SingleFactorLabTab`，使顶部 `QuantVerdictBanner` 能综合单因子 IC/分层/成本衰减 **+** 183 维防换皮结果给出统一红/黄/绿判定；
   - 单因子全部核心 KPI 卡片（RankIC、ICIR、NW-t、胜率、单调性、多头换手、20bps 费后多空年化）及正交卡的 `残差留存比` / `OLS R²` 全部内联参考区间与达标状态灯。
2. **`BacktestLabTab.tsx`**：
   - 主回测区域顶部挂载 `QuantVerdictBanner`（融合 `primaryRun.kpis` + `trialLedger` + `capacity` + `blockedData`）；
   - 年化收益、年化超额、夏普、IR、最大回撤、卡尔玛、换手率、受阻率、DSR 全部升级内联参考区间与达标状态灯。
3. **`AttributionAndOverfitTab.tsx`**：
   - 顶部挂载 `QuantVerdictBanner`（融合 `cpcv` + `barra` + `brinson` + `sweep`）；
   - PBO、样本外夏普、正夏普概率、参数高原得分、特质 Alpha 占比与最大风格暴露全部内联参考区间与状态灯。
4. **`PaperTradingTab.tsx`**：
   - 模拟盘概览顶部挂载 `QuantVerdictBanner`（融合 `detail.nav_curve` + `recent_orders`），对 `< 5` 日新组合给出温和观察提示；
   - 执行偏差（bps）、理论净值偏离、受阻单占比等 KPI 卡片内联参考区间与状态灯。

---

### Wave 2：流水线闭环、表单效率、跨战区双联动与总验收（包 `QU3` + `QU4`）

#### 包 `QU3`：3 处断点直通 + 因子候选篮 + 表单/2D 扫描/任务中心 + `04` 双联动
1. **跨 Tab 流水线与「因子候选篮（Factor Cart）」（`QuantStudioView.tsx` + 各 Tab）**：
   - 在 `QuantStudioView.tsx` 维护：
     - `factorCart: string[]`（持久化至 `localStorage`，并在 Tab 栏或顶条显示紧凑徽标 `候选篮 (N)`，支持一键移除与「带入策略构建器 →」）；
     - `selectedRunForAttribution: string`（从 Tab 4 一键传入 Tab 5，自动选中并触发归因+CPCV 分析）；
     - `selectedStrategyForPaper: string`（从 Tab 5 一键传入 Tab 6，自动预选策略并聚焦部署表单）。
   - 打通 3 处直通 CTA：
     - **Tab 2 → Tab 3**：结论卡右侧提供「`+ 加入候选篮`」与「`用候选篮建策略 →`」；
     - **Tab 4 → Tab 5**：回测结论卡右侧提供「`送入防过拟合与归因体检 →`」；
     - **Tab 5 → Tab 6**：归因结论卡右侧提供「`部署该策略至盘后模拟盘 →`」（受 ADR-19 短样本门禁约束）。
2. **Tab 3 表单效率升级（`StrategyBuilderTab.tsx`）**：
   - 表单顶部新增 **3 套 0-LLM 场景预设按钮**，点击一键填充并自动生成带时间戳防重名 `strategy_id`（用户仍可随时修改）；
   - 新增「导入候选篮因子（N 个）」快捷按钮（当 `factorCart.length > 0` 时高亮显示）；
   - `maxSingleWeight`（单票上限）与 `maxIndustryDev`（最大行业偏离）改用 **`%` 直观展示输入**（如 `8%`、`5%`，提交时自动换算为 `0.08`、`0.05`）；
   - 为 `combineMethod`、`orthogonalize`、`buyRankLimit / holdRankLimit`（Rank Buffer）、`weightingMethod`、`useRegimeScaler`、`maxSingleWeight`、`maxIndustryDev` 全部补充 `<ParamHelpTip />` 白话释义与推荐范围。
3. **Tab 5 二维参数扫描开放轴自选（`AttributionAndOverfitTab.tsx`）**：
   - 在「二维参数热力图」卡片头部新增 **X 轴参数 / Y 轴参数 / 评估指标** 三个下拉选择器（带合理的默认网格值，防止 X=Y 重复选择），彻底解放后端已有的通用 `runQuantParamSweep` 能力。
4. **耗时计算接入全站后台任务中心（`useBackgroundTasks`）**：
   - 在 `BacktestLabTab`（运行回测）、`AttributionAndOverfitTab`（2D 参数扫描 / CPCV 重跑）、`MlModelDrawer`（ML/DL 训练）、`NlpAlphaPanel`（NLP 因子构建）接入 `bgTasks.registerTask / completeTask / failTask`，用户切去 `01` 或 `04` 看盘时右上角也能实时掌握进度并在完成后一键回跳。
5. **量化 → 主观 `04` 双联动（`main.tsx` + `QuantStudioView.tsx` + `BacktestLabTab.tsx` + `PaperTradingTab.tsx`）**：
   - `main.tsx` 向 `<QuantStudioView />` 传入 `onOpenStock={(code) => pickStock(code)}` 与 `onCarryToCompare={(ctx) => navigateTo('compare', { compareContext: ctx })}`；
   - Tab 4 回测持仓/成交明细与 Tab 6 模拟盘持仓/明日建议调仓单中：
     - 每只股票代码均可点击直达 **`04 个股验证`**（按浏览器 `←` 保活退回量化页原 Tab）；
     - 持仓表头与明日建议单表头均新增 **「批量带入 04 多标的对比 →」** 按钮，将当前 Top 持仓或明日建议买入清单（去重，默认携带近 60 日周期）直接送入通用多标的自由对比工作台做主观横评排雷。

#### 包 `QU4`：全链路构建、隔离真浏览器总验收与手册同步
1. **静态与构建门禁**：
   - `cd v2/frontend; npx tsc -b; npm run build` 零错；
   - 核验 **`index-*.js < 500 KB`**、`0 ': any'`、`0` 新增 npm 依赖。
2. **后端核心回归确认**：
   - `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-quant-ux` 全绿（`284/284`）并删净临时目录。
3. **隔离真浏览器多视口双主题验收（`_tmp/quant-ux-e2e/`，隔离端口 `8773 / 5223`）**：
   - 覆盖 `1920×1080`（`dark` + `light`）与 `1440×900`（`dark`）：
     - Tab 2：跑一次单因子检验，核验顶部红/黄/绿体检结论卡（含展开规则表）、KPI 内联参考区间灯、点击「`+ 加入候选篮`」→ 切 Tab 3 自动带入；
     - Tab 3：点选 1 套场景预设，核验 `%` 参数显示、`?` 提示气泡与自动防重名 ID，保存策略并一键送入 Tab 4；
     - Tab 4：跑一次回测，核验回测结论卡与 KPI 参考区间灯、点击持仓单只股票跳 `04 个股验证` 后按 `←` 返回、点击「批量带入 04 多标的对比 →」成功直达多标的对比页后按 `←` 返回、点击「送入防过拟合与归因体检 →」直达 Tab 5 并自动锁定该 `run_id`；
     - Tab 5：核验归因与防过拟合结论卡、修改 2D 参数扫描 X/Y 轴并运行热力图、点击「部署至盘后模拟盘 →」直达 Tab 6 自动预选策略；
     - Tab 6：核验模拟盘结论卡与明日调仓单双联动按钮；
     - 全程核验：`0 <canvas>`（100% ECharts SVG）、SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`；停服并删净 `_tmp/quant-ux-e2e/`。
4. **手册同步（`serendipity-handbook-sync`）**：
   - 更新 [modules/09-quant-studio.md](../handbook/modules/09-quant-studio.md)（补充 0-LLM 体检结论卡、因子候选篮、流水线直通与 `04` 双联动架构）；
   - 更新 [05-status-and-gaps.md](../handbook/05-status-and-gaps.md)（登记 `QU1–QU4` 收官状态与四级验证回执）；
   - 全量内链审计 `broken=0`。

---

## 五、退出门禁（Definition of Done）

1. **双层体检结论体系完整落地**：Tab 2 / Tab 4 / Tab 5 / Tab 6 均具备红/黄/绿玻璃箱综合结论卡与核心 KPI 内联参考区间，严格遵守 ADR-02（缺失不填 0）与 ADR-19（`< 250` 日最高封顶黄色），`0-LLM` 纯前端确定性计算。
2. **闭环与联动全通**：`Tab 1 → 2 → 3 → 4 → 5 → 6` 全链路无断点；因子候选篮跨 Tab 生效；Tab 3 3 套预设/`%`/提示/防重名与 Tab 5 2D 扫描自选轴可用；Tab 4/6 股票单股跳 `04 个股验证` + 批量带入 `04 多标的对比` 且 `←` 保活返回正常。
3. **工程与质量硬指标**：`npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`、量化页 `0 <canvas>`、`pytest -m core` 全绿、隔离真浏览器双主题多视口 `0` 报错、手册内链 `broken=0`。
4. **原子提交与工作区洁净**：按 `QU1` / `QU2` / `QU3` / `QU4` 显式路径 `git add` 原子提交到 `main`，`_tmp/` 彻底清理，未触碰外部未跟踪文件、正式双库与黄金标签。
