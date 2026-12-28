# 量化工作坊（`05`）自适应客观评价体系与 A 股历史剧本档案馆升级 SOP（`AE1–AE5`）

- **文档日期**：2026-12-29
- **基线提交**：`main`（`c946eb7` 基线，已具备全站 `392` 活跃路由、`quant_studio = 98`、`sealed = 0`、`89` 核心表、`320` 项 `@pytest.mark.core` 单测、10 年 PIT 底座、严格零前视 Multi-Pod 与 ETF/期货引擎、以及 Tab 3↔Tab 4↔Tab 5 完整直通）
- **需求来源**：经两轮共 9 问 `/grill-me` 深度对齐，针对现有评价体系「固定死门槛脱离 A 股收益分布」「一刀切 10 年全区间抹杀制度变迁」「事后从策略结果反推、缺乏统一的 A 股历史行情考场」三大痛点，确立新一代 **「A 股历史剧本档案馆（Canonical Regime Archive）+ 自适应双轨评价（Adaptive Verdict v2）+ 反向按剧本选将与定向区间回测」** 完整体系。
- **核心架构原则**：
  - **0 新增数据库表**（`v2/db/schema_app_core.sql` 核心表严格守恒 **`89`**，零正式库 DDL 迁移）：
    - 权威内置剧本基线固化在后端代码模块 `regime_archive.py`，市场指纹由只读 QDC 实数实时计算并内存缓存；
    - 用户新增的「自定义关注区间」与任意剧本的「复盘学习笔记」以原子写入落盘 `quant_lake/regime_archive_user.json`（单测与 E2E 自动随 `SERENDIPITY_QUANT_LAKE_ROOT` 完全隔离）；
    - 策略角色定位（`strategy_role`）、剧本通关徽章缓存与手动学习备注复用 `quant_strategy_v1.source_metadata_json`；
  - **仅新增 4 条剧本库只读/轻量端点**：`quant_studio` 路由 `98 -> 102`，全站活跃 `/api/v2` 路由 `392 -> 396`（`sealed = 0`），既有全部回测与策略接口 100% 向后兼容；
  - **严格 `llm_calls = 0`、零新增 npm 依赖、零修改 D 盘正式双库 / `QDCData` / `market_cockpit.sqlite` / `.env`**。

---

## 一、核心架构：先给 A 股历史建档，再做双向评价与选将

```mermaid
flowchart TB
  subgraph Archive["第一层：A 股历史剧本档案馆（统一客观考场，独立于任何策略）"]
    B1["9 段连续主周期剧本<br/>2017-01-03 ~ 2026-12-25 全覆盖"]
    B2["3 段极端危机 / 脉冲压力窗<br/>疫情休克 / 微盘踩踏 / 924 踏空脉冲"]
    B3["用户自定义关注区间 + 复盘学习笔记<br/>quant_lake/regime_archive_user.json"]
    FP["QDC 实数市场指纹<br/>四大宽基涨跌/回撤 · 大小盘差 · 成交额 · 波动率 · 制度政策背景"]
    B1 & B2 & B3 --> FP
  end

  subgraph Micro["第二层：5 档每日市场温度计（保留原有微观短周期情绪切片）"]
    T5["主升 / 可交易 / 震荡 / 弱势 / 退潮"]
  end

  Archive --> Forward["正向考场（Strategy → Regimes）<br/>每次回测自动产出 9 主剧本 + 3 压力窗通关成绩单<br/>自动生成「剧本通关徽章」与「场景说明书」"]
  Micro --> Forward
  Forward --> Verdict["Adaptive Verdict v2 双轨判定<br/>🛡️ 核心压舱石（全周期） vs 🎯 卫星战术（2019+ 现代窗）<br/>相对基准动态标尺 + 4 条不可妥协底线 + 精选组合互补雷达"]

  Archive --> Reverse["反向选将（Regime → Strategies）<br/>选中任意历史剧本 → 一键排出全库策略实战榜<br/>一键「定向回测此区间」把起止日填入 Tab 4 控台"]
```

---

## 二、权威内置 A 股 10 年历史剧本基线（QDC 本地实数核验）

所有日期范围与指数指纹均经本地 `D:\数据\QDCData\cn_index_1d` 实数核验（以下为内置权威基线，**不可删改时间范围以确保全库策略绝对同口径可比**；用户可为任意剧本追加个人学习笔记，也可自由新增自定义区间）：

### 2.1 九段连续无重叠主周期剧本（`2017-01-03 ~ 2026-12-25`）

| 剧本 ID | 剧本名称 | 时间区间（交易日） | QDC 实测宽基指纹（300 / 500 / 1000 / 创业板） | 主导风格与制度背景标签 |
| :--- | :--- | :---: | :--- | :--- |
| `R01_2017_bluechip_deleveraging` | **2017 蓝筹白马·去杠杆一九分化** | `2017-01-03 ~ 2018-01-26` (`263d`) | 300 **`+31.1%`**(`-6%`) · 500 `+1.0%` · 1000 **`-17.6%`** · 创 `-7.5%` | `核准制末期` · `大盘白马极致占优` · `小盘杀估值` |
| `R02_2018_tradewar_bear` | **2018 贸易战+去杠杆全面熊市** | `2018-01-29 ~ 2019-01-03` (`226d`) | 300 `-31.1%` · 500 `-34.8%` · 1000 **`-37.2%`**(`-40%`) · 创 `-32.5%` | `全面单边熊市` · `信用收缩` · `防盾大考场` |
| `R03_2019_2021_core_asset_bull` | **2019–2021.02 核心资产·茅指数牛市** | `2019-01-04 ~ 2021-02-18` (`514d`) | 300 **`+90.0%`** · 500 `+57.1%` · 1000 `+42.4%` · 创 **`+166.6%`** | `注册制启幕` · `机构抱团成长` · `公募大年` |
| `R04_2021_cycle_smallcap_rot` | **2021 抱团瓦解·周期与中小盘轮动** | `2021-02-19 ~ 2021-12-31` (`214d`) | 300 **`-14.5%`** · 500 `+9.8%` · 1000 **`+22.7%`** · 创 `+1.1%` | `风格大切换` · `小盘/周期占优` · `量化崛起` |
| `R05_2022_fed_hike_bear` | **2022 俄乌+美联储加息熊市** | `2022-01-04 ~ 2022-10-31` (`198d`) | 300 `-28.7%` · 500 `-21.0%` · 1000 `-21.2%` · 创 **`-30.3%`** | `外围紧缩熊市` · `成长杀估值` · `宏观避险考场` |
| `R06_2022_2023_reopen_ai_microcap` | **2022.11–2023 弱复苏·AI/红利/微盘分化** | `2022-11-01 ~ 2023-12-29` (`286d`) | 300 `-5.6%` · 500 `-8.6%` · 1000 `-8.6%` · 创 `-19.1%` | `宽基阴跌震荡` · `红利+小微盘独立超额` |
| `R07_2024_guojiutiao_shakeout` | **2024.01–09 新国九条·微盘出清磨底** | `2024-01-02 ~ 2024-09-23` (`176d`) | 300 `-5.1%` · 500 `-16.9%` · 1000 **`-23.7%`** · 创 `-17.5%` | `新国九条落地` · `高股息避险` · `绩差出清` |
| `R08_2024_2025_policy_reversal_bull` | **2024.09–2025 924政策反转+ETF成长牛** | `2024-09-24 ~ 2025-12-31` (`309d`) | 300 `+38.1%` · 500 **`+59.2%`** · 1000 **`+63.6%`** · 创 **`+98.3%`** | `全面政策反转牛` · `宽基ETF主导` · `高弹性行情` |
| `R09_2026_consolidation_pullback` | **2026 高位退潮与成长深回调** | `2026-01-01 ~ 2026-12-25` (`238d`) | 300 `-17.3%` · 500 `-17.4%` · 1000 `-23.5%` · 创 **`-33.5%`**(`-50%`) | `高位估值消化` · `防御回归` · `最新样本外` |

### 2.2 三段可重叠极端压力 / 脉冲测试窗

| 压力窗 ID | 名称 | 时间区间（交易日） | QDC 实测冲击指纹 | 专测目的 |
| :--- | :--- | :---: | :--- | :--- |
| `S01_2020_covid_shock` | **2020 疫情流动性休克** | `2020-01-20 ~ 2020-03-23` (`40d`) | 300 `-15.7%` · 500 `-10.5%` · 创回撤 `-20%` | 突发性黑天鹅全球流动性冲击抗压能力 |
| `S02_2024_microcap_stampede` | **2024 初微盘流动性踩踏** | `2024-01-02 ~ 2024-02-05` (`25d`) | 300 `-5.5%` vs 1000 **`-26.7%`** | 检验策略是否暗含微盘/流动性挤兑暴露 |
| `S03_2024_924_surge` | **2024.924 史诗级踏空脉冲** | `2024-09-24 ~ 2024-10-08` (`6d`) | 300 `+27.0%` · 创 **`+57.9%`** | 专测择时/减仓策略在暴力反转时的踏空成本 |

---

## 三、自适应双轨评价数学口径（Adaptive Verdict v2 · 0 LLM）

### 3.1 同期基准对照块（`benchmark_comparison`）
在 `compute_backtest_kpis(...)` 及旧回测只读现场补算中，基于同一交易日序列与同一无风险利率 $r_f$（默认 `2.0%`）产出：
- `benchmark_annual_return`、`benchmark_volatility_annual`、`benchmark_sharpe`、`benchmark_max_drawdown`、`benchmark_calmar`；
- **`drawdown_ratio`** $= \frac{|\text{strategy\_max\_dd}|}{\max(|\text{benchmark\_max\_dd}|, 0.01)}$（回撤压降比，越小越优；基准无回撤按 ADR-02 返 `None`）；
- **`sharpe_delta`** $= \text{strategy\_sharpe} - \text{benchmark\_sharpe}$；
- **`calmar_delta`** $= \text{strategy\_calmar} - \text{benchmark\_calmar}$；
- **`positive_year_ratio`**（正收益自然年占比）。

### 3.2 历史剧本通关成绩单（`historical_regime_scores`）与双窗切片（`era_slices`）
- **`historical_regime_scores`**：对当前回测曲线与剧本档案馆中全部重叠交易日 `≥ 5`（主周期要求 `≥ 20`，短压力窗如 `924` 允许 `≥ 5`）的剧本逐一核算：
  - `regime_id`、`name`、`kind`（`main_cycle | stress_window | custom`）、`start_date`、`end_date`、`trading_days`；
  - `strategy_return`、`benchmark_return`、`excess_return`、`sharpe`、`max_drawdown`、`benchmark_max_drawdown`、`drawdown_ratio`；
  - **客观通关等级 `grade`**：
    - `excel`（`🏆 优异`）：熊市/压力窗中正收益或跑赢基准 `≥ +10%` 且回撤 `≤ 0.70×基准`；牛市/震荡窗中跑赢基准 `≥ +8%` 或夏普 `≥ 1.0`；
    - `pass`（`✓ 过关`）：跑赢基准 `> 0%` 或绝对收益 `> 0%` 且回撤优于基准；
    - `weak`（`△ 偏弱`）：小幅跑输或滞涨；
    - `fail`（`✕ 雷区`）：大幅跑输基准（`< -10%`）或出现深回撤（`< -25%` 且劣于基准）。
- **`era_slices`**：自动聚合两段客观制度窗（`modern_era_2019_plus` 对应 `R03–R09` 注册制时代、`guojiutiao_era_2024_plus` 对应 `R07–R09` 新国九条时代）及强制披露的 `full_period_stress`（最痛年份、最痛剧本、全周期最大回撤、2019 前最大回撤）。

### 3.3 场景说明书（`scenario_portrait`）与精选组合互补雷达（`portfolio_complementarity`）
1. **`scenario_portrait`（双层融合提炼）**：
   - **剧本级通关徽章（`proven_regime_badges`）**：直接从 `historical_regime_scores` 提取所有 `grade == "excel"` 的权威剧本自动生成可沉淀徽章（如 `18熊市抗跌🏆`、`24微盘免疫🏆`、`24-25反转达标✓`）与 `fail` 雷区剧本清单（如 `17-18去杠杆雷区✕`）；
   - **微观温度计主场/雷区（`best_regimes` / `weak_regimes`）**：保留 5 档每日市场温度计的短周期擅长/弱势环境；
   - **推荐定位角色（`suggested_role`）**与**跨时代断层提示（`era_divergence_note`）**。
2. **`portfolio_complementarity`（只读实时合舱测算）**：
   - 严格只读加载当前 `validated / production_paper` 精选策略最新 `equity.parquet`（优先 `multi_pod` 旗舰），计算与各核心腿的同期日收益相关系数，以及按 **20% 权重混入旗舰组合** 的边际夏普变化 `marginal_sharpe_delta` 与回撤变化 `marginal_dd_delta`，输出 `high_diversifier`（`💎 稀缺增厚源`）/ `moderate_complement` / `redundant_overlap`（`📎 高相关同质`）/ `dilutive`。

### 3.4 4 条不可妥协底线 + 核心/卫星双轨判定矩阵
1. **先查 4 条不可妥协底线**：
   - ① `vectorized` 向量化粗测最高封顶「观察」；
   - ② `market_blocked_rate > 25%` 或 `annual_turnover > 3000%` 直接红牌（`> 15%` 或 `> 1500%` 强警示）；
   - ③ `dsr_probability < 0.35` 红牌（`< 0.50` 或 ADR-19 `< 250` 日封顶观察）；
   - ④ 样本外 OOS（`≥ 120` 日）若 `oos_sharpe < -0.20` 且 `oos_excess < -5%` 直接红牌。
2. **双轨角色判定（支持 Tab 4 实时切换视角）**：
   - **`🛡️ 核心压舱石（全周期主考）`**：`drawdown_ratio ≤ 0.65`（或绝对回撤 `≤ 20%`；指增看超额回撤 `≤ 20%` 且回撤 `≤ 0.90×基准`）、`sharpe_delta ≥ +0.35` 且夏普 `≥ 0.45`（指增年化超额 `≥ +4%` 且 `IR ≥ 0.45`）、`top_year_profit_share ≤ 0.60`、正收益年/超额胜率达标 → **✅ 核心达标**。
   - **`🎯 卫星 / 场景战术（现代制度窗 2019+ 主考 + 全周期压力强制透明）`**：现代窗 `sharpe_delta ≥ +0.35`（或现代窗超额 `≥ +5%`）且现代窗 `drawdown_ratio ≤ 0.85`（或现代窗回撤 `≤ 25%`）且现代窗正收益年占比 `≥ 65%`；或命中 `high_diversifier` 组合增厚路径 → **✅ 卫星场景可用**（若全周期最大回撤 `> 30%`，顶部 Verdict Banner 强制钉住橙色全周期风险条与雷区剧本名）。

---

## 四、强制红线与工程不变量

1. **零库迁移 & 精确路由增量**：
   - `v2/db/schema_app_core.sql` 核心表严格维持 **`89`**（`0` 新增表、`0` DDL 变更）；
   - 仅在 `v2/backend/app/api/quant_studio.py` 新增 **4 条** `/regimes/*` 路由（`quant_studio: 98 -> 102`，全站活跃 `/api/v2: 392 -> 396`，`sealed = 0`）；
   - 严禁修改 D 盘正式双库（`serendipity_app.sqlite`、`qdc_market.sqlite`）、`D:\数据\QDCData`、`market_cockpit.sqlite`、`quant_lake/pit_panels/` 与 `.env`。
2. **ADR 纪律与 0 LLM**：
   - 严守 ADR-01（零前视）、ADR-02（缺值返 `None` / 前端 `—` 绝不填 0）、ADR-05（不改主观评分）、ADR-19（短样本封顶）、ADR-20（零自动部署模拟盘）；全部时间用 `datetime.now(timezone.utc)`；`llm_calls = 0`。
3. **前端硬指标**：
   - 零新增 npm 依赖；新组件全部放 `v2/frontend/src/features/quant/` 归入异步 `QuantStudioView` 分块，严禁在 `main.tsx` 静态导入；
   - 产线构建必须守住 **`index-*.js < 500 KB`**、**`0 ': any'`**、量化页 **100% ECharts SVG（`0 <canvas>`）**、`dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`，禁用 `&&`/`||`）；
   - `pytest` 与隔离浏览器验收临时目录统一放 `_tmp/` 并在提交前彻底删净；严禁 `git add -A`，按包显式路径原子提交，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

---

## 五、两波次 · 五原子包施工蓝图（`AE1–AE5`）

```mermaid
flowchart LR
  subgraph W1["Wave 1：历史剧本档案馆 + 自适应评价内核 + 反向选将 API"]
    AE1["包 AE1（剧本档案引擎）<br/>regime_archive.py (9主剧本+3压力窗+QDC实数指纹<br/>+自定义区间/复盘笔记JSON持久+跨策略剧本选将榜)"]
    AE2["包 AE2（自适应评价内核 + 路由 + 核心单测）<br/>adaptive_eval.py (基准对照/剧本通关表/双窗/场景画像/互补雷达)<br/>接入 backtest_vectorized.py & api/quant_studio.py (+4路由->396)<br/>test_quant_adaptive_eval.py + 4策略真实只读校准"]
    AE1 --> AE2
  end

  subgraph W2["Wave 2：前端双轨 Verdict v2 + Tab 4 剧本库/选将/定向回测 + 总验收"]
    AE3["包 AE3（前端 Verdict v2 + 场景与剧本通关卡）<br/>api/quant.ts + quantVerdictEngine.ts 双轨动态标尺<br/>BacktestAdaptiveEvalCard.tsx (剧本通关单/双窗/场景/互补)<br/>Tab 4 左侧补齐通用起止日期 & 评价轨道视角切换"]
    AE4["包 AE4（Tab 4 剧本档案馆/反向选将子视图 + Tab 3 徽章）<br/>MarketRegimeArchivePanel.tsx (剧本指纹卡片/笔记/自定义区间<br/>+ 全库策略剧本排行榜 + 一键定向回测此区间)<br/>StrategyBuilderTab.tsx 角色与剧本徽章展示/备注"]
    AE5["包 AE5（收官总验收与手册同步）<br/>tsc & vite build (<500KB / 0 any / 0 canvas)<br/>隔离真浏览器多视口双主题验收 (正反向双链路)<br/>pytest -m core 全绿 + 37份手册同步 (broken=0)"]
    AE3 --> AE4 --> AE5
  end

  W1 --> W2
```

---

### Wave 1：历史剧本档案馆 + 自适应评价内核 + 反向选将 API（包 `AE1` + `AE2`）

#### 包 `AE1`（新建 `v2/backend/app/quant_studio/regime_archive.py`）
1. **权威内置剧本库**：定义 §2.1 的 **9 段连续主周期剧本（`R01–R09`）** 与 §2.2 的 **3 段极端压力/脉冲窗（`S01–S03`）**，每条包含 `regime_id, name, kind, start_date, end_date, era_group, macro_policy_summary, style_tags, built_in=True`。
2. **QDC 只读市场指纹引擎**：`compute_regime_fingerprint(start_date, end_date, *, quant_config=None)` 严格只读加载 `000300.XSHG / 000905.XSHG / 000852.XSHG / 399006.XSHE` 真实日线，计算：
   - 四大宽基区间涨跌幅与最大回撤；
   - 大小盘风格差 `small_minus_large = ret_1000 - ret_300`；
   - 沪深 300 区间年化波动率与日均成交额（若可用，否则 `None` 遵守 ADR-02）；
   - 按进程级缓存（基于 `(qdc_root, start_date, end_date)`），避免重复读盘。
3. **用户自定义区间与学习笔记持久化**（零 DDL）：
   - 读写 `quant_config.quant_lake_root / "regime_archive_user.json"`（原子写临时文件再 `replace`）：
     - `list_regime_archive(*, quant_config=None, include_fingerprints=True)`：合并权威基线（叠加用户笔记）+ 用户自定义区间；
     - `upsert_custom_regime_or_note(...)`：支持为任意内置/自定义剧本保存 `user_note`（复盘心得），或创建/修改自定义时间区间（校验 `start_date < end_date`，防覆盖内置剧本的起止日）；
     - `delete_custom_regime(regime_id)`：删除自定义区间，对内置权威剧本抛 `ValueError`（接口映射 `409 Conflict`）。
4. **跨策略反向选将排行榜**：`rank_strategies_on_regime(regime_id, *, sort_by="sharpe", limit=50, quant_config=None)`：
   - 严格只读扫描 `quant_backtest_run_v1`（按 `strategy_id` 去重保留每个策略在覆盖该区间的最新/最优回测运行），读对应 `equity.parquet` 切片至 `[start_date, end_date]`，按统一口径计算 `strategy_return / benchmark_return / excess_return / annual_return / sharpe / max_drawdown / drawdown_ratio / calmar / grade`，附带策略名、`strategy_kind`、`status`、`strategy_role` 与排名返回。

#### 包 `AE2`（新建 `adaptive_eval.py` + 接入 API + 核心单测 + 4 策略真实只读校准）
1. **新建 `v2/backend/app/quant_studio/adaptive_eval.py`（纯只读 0 LLM）**：
   - 实现 `compute_benchmark_comparison`、`compute_historical_regime_scores`（对全部内置+自定义剧本逐一打分）、`compute_era_slices`、`build_scenario_portrait`（融合剧本通关徽章 + 5 档温度计 + 推荐定位）、`compute_portfolio_complementarity` 与 `ensure_adaptive_eval_on_detail`（兼容所有历史旧回测记录）。
2. **接入现有模块与新增 4 条路由**：
   - `v2/backend/app/quant_studio/backtest_vectorized.py`：`compute_backtest_kpis` 自动附带 `benchmark_comparison`、`era_slices`、`historical_regime_scores`、`scenario_portrait`；
   - `v2/backend/app/quant_studio/strategy_registry.py`：`update_strategy_status` 新增可选参数 `strategy_role` 与 `study_note`（写入 `source_metadata_json`，零迁库）；
   - `v2/backend/app/api/quant_studio.py`：
     - `api_get_backtest_detail(run_id)` 实时只读调用 `ensure_adaptive_eval_on_detail`；
     - `StrategyStatusUpdateRequest` 新增可选 `strategy_role` 与 `study_note`；
     - 新增 4 条路由：`GET /regimes/archive`、`POST /regimes/custom`、`DELETE /regimes/custom/{regime_id}`、`GET /regimes/{regime_id}/leaderboard`（全站活跃 `/api/v2` 路由 `392 -> 396`，`quant_studio: 98 -> 102`）。
3. **核心单测与路由守卫同步**：
   - 新建 `v2/backend/tests/core/test_quant_adaptive_eval.py`（`@pytest.mark.core`）：覆盖 9 主剧本 + 3 压力窗基线完整性、自定义区间 CRUD + 内置剧本删除 `409` 防护、相对基准动态指标、双窗断层识别、剧本通关徽章、精选组合互补雷达、反向剧本选将排行榜排序、`writes_performed=False`、`llm_calls=0` 及 `396` 路由 / `89` 表守恒；
   - 同步更新既有活跃路由断言（`392 -> 396`、`98 -> 102`）；
   - 运行全量 `pytest -m core --basetemp ../../_tmp/pytest-ae-w1` 全绿并删净 `_tmp/`；
   - 在本地只读正式库上实测 `黄金双轨 (bt_mp_6942a56b84)`、`D v2 (bt_evt_22f2644bd864)`、`A (bt_evt_4656050bd615)`、`C (bt_evt_3c2cdf5eb99f)` 的剧本通关单与 `R02/R08/S02` 反向选将排行。

---

### Wave 2：前端 Adaptive Verdict v2 + 剧本档案馆/选将 UI + 总验收（包 `AE3–AE5`）

#### 包 `AE3`（前端强类型 + Adaptive Verdict v2 + 场景与剧本通关卡片 + Tab 4 通用起止日）
1. **`v2/frontend/src/api/quant.ts`**：新增剧本档案馆、市场指纹、剧本通关单、双窗对照、场景画像、组合互补雷达、反向剧本选将排行榜全部强类型接口与 API 函数（`0 ': any'`）。
2. **`v2/frontend/src/features/quant/quantVerdictEngine.ts`**：升级 `evaluateBacktestVerdict` 为 §3.4 的 **4 条不可妥协底线 + 相对基准动态标尺 + 核心压舱石/卫星战术双轨判定**。
3. **新建 `v2/frontend/src/features/quant/BacktestAdaptiveEvalCard.tsx`** 并接入 `BacktestRigorPanels.tsx` / `BacktestLabTab.tsx`：
   - 左侧控台：① 新增 **「评价轨道视角」** 实时切换（`自动推荐 / 🛡️ 核心压舱石 / 🎯 卫星战术`）；② 为所有策略（不再仅限 Multi-Pod）补齐 **「定向区间起止日（`start_date ~ end_date`）」** 及「快速套用历史剧本区间」下拉，支持对任意历史剧本一键定向回测；
   - 右侧渲染紧凑玻璃箱卡片：① **相对基准 & 双窗对照**（全周期 vs `2019+` 现代窗 vs `2024+` 国九条窗）；② **A 股历史剧本通关成绩单**（9 主剧本 + 3 压力窗通关徽章、区间收益/超额/回撤比一目了然，点击剧本可一键跳转至反向选将视图）；③ **场景说明书 + 精选组合互补雷达**（相关系数与 20% 混仓边际夏普/回撤变化）。

#### 包 `AE4`（Tab 4「📚 A 股历史剧本库 & 选将」子视图 + Tab 3 角色与剧本徽章）
1. **新建 `v2/frontend/src/features/quant/MarketRegimeArchivePanel.tsx` 并以双子视图接入 `BacktestLabTab.tsx` 顶部**（`🔬 策略回测与体检` | `📚 A 股历史剧本库 & 剧本选将`）：
   - **左栏（剧本档案馆列表）**：分组展示 9 段主周期剧本、3 段极端压力窗与用户自定义关注区间；顶部提供 **`+ 新建自定义关注区间`** 表单；
   - **右栏上半部（选中剧本的客观指纹与政策复盘档案）**：展示四大宽基涨跌/最大回撤、大小盘差、波动率、政策与风格标签，以及可随时编辑保存的 **「我的复盘学习笔记」** 输入框 + 醒目的 **`▶ 用此区间定向回测`** 按钮（点击自动切回回测视图并将起止日期填入左侧控台）；
   - **右栏下半部（反向「剧本选将」全库策略实战排行榜）**：一键查看全库所有已测策略在该剧本下的真实收益、超额、夏普、最大回撤、回撤压降比与通关等级，支持多列排序与点击策略行直接跳转/加载该回测详情。
2. **升级 `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`**：
   - 在策略版本库表格展示策略定位角色徽章（`🛡️ 核心` / `🎯 卫星` / `🧯 防盾`）与用户学习备注预览，支持轻量切换策略角色与保存学习备注（复用 `POST /strategies/{id}/status`，零迁库）。

#### 包 `AE5`（产线构建 + 隔离真浏览器全链路验收 + 核心回归 + 手册同步）
1. **静态与产线构建门禁**：`cd v2/frontend; npx tsc -b; npm run build` 零错，确认 **`index-*.js < 500 KB`**、`0 ': any'`、`0 <canvas>`。
2. **隔离真浏览器多视口双主题验收**（`_tmp/quant-adaptive-e2e/` 隔离副本，后端 `127.0.0.1:8776` / 前端 `127.0.0.1:5226`，测 `1920×1080 dark + light`、`1440×900 dark`）：
   - **正向体检链路**：在 Tab 4 分别查看 `黄金双轨`、`D v2`、`A`、`C`，核验核心/卫星视角切换、剧本通关单、双窗对照、场景说明书、互补雷达与底线不放水；
   - **反向剧本选将 + 定向回测链路**：切至 `📚 A 股历史剧本库 & 剧本选将`，核验 9 主剧本 + 3 压力窗客观指纹，点击 `R02 2018熊市` / `S02 2024微盘踩踏` 核验全库策略排行榜，新建 1 个自定义关注区间并写复盘笔记、刷新验证持久化后再删除清理，点击 `▶ 用此区间定向回测` 核验自动切回并带入起止日期；
   - **Tab 3 角色标签**：切换 1 条隔离策略的角色徽章并刷新验证持久化；
   - 全程门禁：量化页 `0 <canvas>`、全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`。
3. **后端回归与 37 份手册同步**：
   - 停服删净 `_tmp/quant-adaptive-e2e/`，跑全量 `pytest -m core --basetemp ../../_tmp/pytest-ae-final` 全绿并删净 `_tmp/`；
   - 按 `serendipity-handbook-sync` 静动态分离原则同步 `00-README.md`、`02-data-layer-and-apis.md`（路由 `392 -> 396`、`quant_studio 98 -> 102`）、`05-status-and-gaps.md`、`modules/09-quant-studio.md`、`modules/11-metrics-and-glassbox-handbook.md`，校验全手册内链 `broken = 0`；
   - 按 `AE1`–`AE5` 显式路径 `git add` 原子提交至 `main`，输出完整四级证据收官回执。

---

## 六、退出门禁清单

| 门禁项 | 验收标准 |
| :--- | :--- |
| **数据库与路由守恒** | 核心表 `= 89`（0 DDL）、活跃 `/api/v2` 路由 `= 396`（`quant_studio = 102`、`sealed = 0`）、正式双库 `0` 修改 |
| **后端核心回归** | `pytest -m core` 全量通过（含 `test_quant_adaptive_eval.py`），`llm_calls = 0` |
| **前端静态与构建** | `npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>` |
| **正反向双链路实测** | 正向：4 条真实策略校准准确（核心/卫星/防盾/底线拦截）；反向：9 主剧本 + 3 压力窗指纹准确、全库选将排序、自定义区间/笔记 CRUD 与一键定向回测打通 |
| **隔离真浏览器验收** | `1920×1080` (`dark`+`light`) & `1440×900` (`dark`)，`scrollWidth <= innerWidth`，`0` Console/Page/HTTP 错误 |
| **手册与工作区清洁** | 全手册内链 `broken = 0`，`_tmp/` 彻底删净，按包原子提交至 `main` 且不触碰 5 个外部未跟踪文件及 15 个黄金标签 |
