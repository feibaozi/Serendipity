# 量化工作坊（`05`）Tab 2「一键单因子全维度体检 + 全因子一键赛马」改造 SOP（`QD1–QD4`）

- **文档日期**：2026-12-27
- **基线提交**：`main`（`3bbf62d` 之后基线，已具备全站 `382` 活跃路由、`89` 核心表、`284` 项核心单测、`QU1–QU4` 双层体检结论卡与候选篮闭环、`quant_lake/pit_panels/` 5 年底座及 `14` 个已注册有效因子）
- **需求来源**：用户审阅并确认独立前端交互原型（`quant_oneclick_diagnostic_mockup.html`）
- **核心目标**：解决当前 Tab 2 左侧 8 个手动旋钮（股票池 / 持有期 / 分层组数 / 去极值 / 缺失策略 / 行业中性化 / 标准化 / 市值中性）需要人工逐一排列组合试跑的痛点——将 5 个行业标准卫生参数折叠为默认锁定基线，通过**共享 PIT 面板单次加载的只读批量引擎**，在 Tab 2 提供 **⚡ 一键单因子全维度体检（6 组黄金对照 + 6 周期自动寻峰 + 183 维正交）** 与 **🏆 全因子一键赛马总榜（全库横向 PK + 相关性热力图 + 低相关优胜入篮）**，同时 **100% 保留原有「🎛 高级自定义单因子」全部旋钮、模板保存、相关性矩阵与事件研究功能**，零隐藏、零删减。

---

## 一、设计契约与架构选型

### 1.1 为什么采用「2 条后端共享面板只读批接口 + 前端双视图」（而非浏览器发 6–14 次并行请求）

| 对比维度 | 浏览器连发 6–14 次 `/evaluations/single-factor` | 本 SOP 方案：新增 2 条共享面板只读批接口（`factor_diagnostic.py`） |
| :--- | :--- | :--- |
| **磁盘 I/O 与耗时** | 每次重新读取 628 万行 5 年 PIT Parquet 并重算 6 期前向收益，总耗时高且易阻塞 | **单次加载 PIT 面板（含 `w_000300`/`w_000905`/`w_000852` 权重列）与 6 期前向收益**，6 组对照与 14 因子赛马全部在 Polars 内存中复用，提速 **5×–10×** |
| **相关性矩阵开销** | 赛马后再二次读盘算相关性 | 赛马过程中已读入各因子 DataFrame，**内存直接计算两两 Spearman 相关性矩阵**，零重复读盘 |
| **数据库影响** | 默认每次 `persist_run=True` 写 6–14 条 SQLite 评估日志易引起锁争用 | 严格只读 **`writes_performed=False`、`persist_run=False`、`llm_calls=0`**，**`0` 新增表**（核心表保持 `89`） |
| **向后兼容** | — | 既有 `/evaluations/single-factor`、`/evaluations/correlation-matrix`、`/factors/{id}/orthogonality-check` 100% 保持原样 |

### 1.2 固定标准卫生基线 vs 6 组黄金对照矩阵

- **默认锁定卫生基线（5 项无需人工乱调，折叠展示、切至高级模式可任意覆写）**：
  - 去极值：`MAD 3×`（`winsorize_method="mad", winsorize_n=3.0`）
  - 缺失策略：`保留 NaN`（`nan_policy="keep"`，严守 ADR-02 绝不填 0）
  - 标准化：`Z-Score`（第 6 对照组切 `rank` 验证非极端值驱动）
  - 分层组数：`5 组`（`n_quantiles=5`）
  - 交易卫生过滤：`min_listed_days=60`、`exclude_st=True`、`exclude_suspended=True`、`exclude_one_word_limit=True`
- **6 组黄金对照（`run_single_factor_diagnostic` 一次产出）**：

| 序号 | `group_key` | 名称 | 股票池（`universe_id`） | 中性化配置 | 标准化 | 核心检验意图 |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `all_a_neutral` | 全 A 行业+市值双中性（基准） | `ALL_A` | `sw_l1` + `size=True` | `zscore` | 剥离行业与市值后的纯净 Alpha 基准；同步产出完整图表详情 |
| 2 | `all_a_raw` | 全 A 原始未中性 | `ALL_A` | `none` + `size=False` | `zscore` | 与基准对比，计算**中性化留存率** `\|RankIC_neutral\| / \|RankIC_raw\|`（识别伪 Alpha / 风格寄生） |
| 3 | `hs300_neutral` | 沪深 300 成分内双中性 | `HS300`（`w_000300`） | `sw_l1` + `size=True` | `zscore` | 大盘核心资产有效性 & 机构资金容量验证 |
| 4 | `zz500_neutral` | 中证 500 成分内双中性 | `ZZ500`（`w_000905`） | `sw_l1` + `size=True` | `zscore` | 中盘成长/均衡风格适配度检验 |
| 5 | `zz1000_neutral` | 中证 1000 成分内双中性 | `ZZ1000`（`w_000852`） | `sw_l1` + `size=True` | `zscore` | 小盘弹性与高频换手摩擦承载力检验 |
| 6 | `all_a_rank` | 全 A Rank 排序稳健组 | `ALL_A` | `sw_l1` + `size=True` | `rank` | 检验信号是否依赖极端值（若 Rank 组暴跌说明受尾部异常股扭曲） |

### 1.3 自动寻峰（Auto-Peak Horizon）与低相关优胜推荐算法（确定性 0-LLM）

1. **6 周期自动寻峰**：
   - 在基准组 `all_a_neutral` 上对 `DEFAULT_HORIZONS = (1, 3, 5, 10, 20, 60)` 全部计算 `RankIC / RankICIR / NW-t / WinRate`；
   - 从 `valid_days >= 5` 且 `rank_icir` 有限的周期中，选取 **`argmax |rank_icir|`** 作为 `best_horizon`（若全部无有效值回退至 `5`）；
   - 用户也可显式传入 `primary_horizon` 锁定单一周期（`auto_peak_horizon=False`）；默认 `auto_peak_horizon=True` 时，6 组对照统一按发现的 `best_horizon` 口径横向对齐，确保可比性。
2. **赛马总榜低相关优胜 3 因子贪心推荐（`recommended_low_corr_ids`）**：
   - 按 `|rank_icir|` 降序遍历入榜且满足基本门槛（`|rank_ic_mean| >= 0.015` 且 `|rank_ic_nw_t| >= 1.96` 且 `cost_20bps_ls_ann > 0`）的候选因子；
   - 依次贪心加入推荐集（上限 `3` 个），约束新加入因子与已选集每个因子的两两横截面 Spearman 相关系数绝对值 **`|corr| < 0.45`**；
   - 返回 `recommended_low_corr_ids` 与 `recommendation_rationale`（白话解释每个入选因子的优势与最大两两相关系数，绝不黑箱）。

---

## 二、强制红线与工程不变量

1. **数据库与资产隔离红线**：
   - 严禁修改 D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）、`D:\数据\QDCData`、`market_cockpit.sqlite`、`quant_lake/` 与 `.env`；
   - **零 Schema 变更**：`v2/db/schema_app_core.sql` 核心表严格维持 **`89`**，不新增任何数据库表；
   - **路由守恒**：仅新增 `2` 条只读 `/api/v2/quant/evaluations/*` 路由，`quant_studio` 路由 `88 -> 90`，全站活跃 `/api/v2` 路由 **`382 -> 384`**（封存多 Agent 路由 `sealed=0`）。
2. **只读、0-LLM 与 ADR 纪律**：
   - 新增 2 条接口严格 `writes_performed=False`、`llm_calls=0`、`datetime.now(timezone.utc)`；
   - **ADR-01（PIT 纪律）**：仅使用 `quant_lake/pit_panels/` 既有点位面板与严格后置计算的前向收益，绝不泄露未来；
   - **ADR-02（缺失绝不填 0）**：任一对照组或指标缺失时返回 `None`，前端渲染 `—` / 灰色「缺失」状态灯；
   - **ADR-05（主客观单向隔离）**：绝不反向修改个股主观评分；
   - **ADR-19（样本跨度诚实门禁）**：有效交易日 `< 250` 时 `sample_adequacy="short_sample_prototype"`，前端结论卡强制封顶黄色「谨慎观察」；
   - **传统基础/风格因子豁免换皮红牌**：`style_*` / `category="style_barra"` / `compute_mode="qdc_native"` / `source_kind="paid_vendor"` 在 183 维正交中标记 `is_traditional_baseline=True`，结论卡与状态灯显示 `⚪ 参考` 而非误报换皮。
3. **前端硬指标**：
   - 零新增 npm 依赖；全部新组件置于 `v2/frontend/src/features/quant/` 下，归入异步懒加载分块 `QuantStudioView`，严禁抬高首屏主包——确保 **`index-*.js < 500 KB`**、`0 ': any'`；
   - 量化工作坊全页严格保持 **100% ECharts `renderer: 'svg'`（`0 <canvas>`）** 与 `ResizeObserver` 防 0 宽塌陷，完整适配 `dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 仅使用 `;` 与 `$LASTEXITCODE`（禁用 `&&`/`||`）；
   - `pytest` 与隔离真浏览器验收临时目录统一放 `_tmp/` 下并在提交前彻底删净；
   - 严禁 `git add -A`，按显式路径原子提交；严禁触碰工作区既有外部未跟踪文件及 15 个黄金标签。

---

## 三、分波次施工计划（2 Waves · 4 原子包 `QD1–QD4`）

```mermaid
flowchart LR
  subgraph W1["Wave 1：后端共享面板高效引擎 + 2 路由 + 核心回归"]
    QD1["包 QD1<br/>factor_diagnostic.py (共享PIT面板单次读)<br/>POST /evaluations/single-factor-diagnostic<br/>POST /evaluations/tournament<br/>test_quant_oneclick_diagnostic.py + 384路由守卫"]
  end

  subgraph W2["Wave 2：前端双视图 + 高级模式兼容 + 真浏览器总验收 + 手册同步"]
    QD2["包 QD2<br/>api/quant.ts 强类型封装<br/>quantVerdictEngine.ts (一键体检/赛马规则)<br/>SingleFactorDiagnosticPanel.tsx (6组矩阵+寻峰+正交)"]
    QD3["包 QD3<br/>FactorTournamentPanel.tsx (全库赛马+热力图+优胜入篮)<br/>SingleFactorLabTab.tsx (4子模式整合+极简栏+高级保留)<br/>接入 useBackgroundTasks 任务进度"]
    QD4["包 QD4<br/>tsc & build (<500KB / 0 any / 0 canvas)<br/>隔离真浏览器多视口双主题总验收<br/>pytest -m core + 37份手册同步 (broken=0)"]
    QD2 --> QD3 --> QD4
  end

  W1 --> W2
```

---

### Wave 1：后端共享面板引擎与核心回归（包 `QD1`）

#### 包 `QD1`：只读批量诊断与赛马引擎 + 路由暴露 + 核心单测

1. **新建 `v2/backend/app/quant_studio/factor_diagnostic.py`**：
   - 复用 `QdcDuckDbPanelProvider`、`load_factor_values`、`preprocess_factor_panel`、`_compute_forward_returns`、`_daily_ic_stats`、`_summarize_ic_df`、`_compute_quantile_nav_and_turnover`、`_compute_factor_autocorrelation`、`_compute_regime_slicing`、`_compute_size_and_industry_heatmaps`、`_extract_extreme_samples`、`check_factor_orthogonality`、`classify_sample_adequacy`。
   - **共享面板读取**：
     - 一次调用 `prov.get_panel(start_date=..., end_date=..., universe="ALL_A", columns=REQ_COLS + ["w_000300", "w_000905", "w_000852"])`；
     - `HS300` / `ZZ500` / `ZZ1000` 组直接在内存中按 `pl.col(wcol).is_not_null()` 过滤，零二次 Parquet I/O；
     - 一次计算 `fwd_df = _compute_forward_returns(panel, DEFAULT_HORIZONS)` 供全部 6 组（或赛马全部因子）复用。
   - **导出函数 1：`run_single_factor_diagnostic(...)`**：
     - 入参：`factor_id`, `factor_version=None`, `start_date=None`, `end_date=None`, `auto_peak_horizon=True`, `primary_horizon=5`, `horizons=DEFAULT_HORIZONS`, `include_orthogonality=True`, `ortho_max_sample_days=40`, `provider=None`；
     - 输出结构：
       ```json
       {
         "factor_id": "...",
         "factor_version": "v1",
         "factor_meta": { "name": "...", "category": "...", "compute_mode": "...", "source_kind": "...", "is_traditional_baseline": false },
         "hygiene_defaults": { "winsorize": "MAD 3x", "nan_policy": "keep", "standardize": "zscore", "n_quantiles": 5, "exclude_st": true, "exclude_suspended": true, "exclude_one_word_limit": true, "min_listed_days": 60 },
         "start_date": "2022-01-04",
         "end_date": "2026-12-18",
         "trading_days": 1202,
         "sample_adequacy": "cross_cycle_adequate",
         "sample_adequacy_detail": { ... },
         "auto_peak_horizon": true,
         "best_horizon": 5,
         "suggested_direction": 1,
         "best_universe_key": "zz1000_neutral",
         "neutralization_retention": 0.79,
         "horizon_decay": [ ... ],
         "groups": [
           {
             "group_key": "all_a_neutral",
             "label": "全 A 行业+市值双中性（基准）",
             "universe_id": "ALL_A",
             "neutralized": true,
             "standardize_method": "zscore",
             "valid_days": 1202,
             "avg_stocks": 4720.5,
             "rank_ic_mean": 0.0412,
             "rank_icir": 0.562,
             "rank_ic_nw_t": 7.84,
             "rank_ic_win_rate": 0.681,
             "monotonicity_score": 1.0,
             "is_strictly_monotonic": true,
             "top_turnover_mean": 0.148,
             "ew_ls_annualized_return": 0.246,
             "vw_ls_annualized_return": 0.198,
             "cost_20bps_ls_annualized_return": 0.184,
             "cost_20bps_top_annualized_return": 0.152
           }
         ],
         "primary_detail": { "...完整单因子评估明细(与 evaluate_single_factor 兼容，直接驱动原 Tab 2 全部 SVG 图表)..." },
         "orthogonality": { "...check_factor_orthogonality 结果或 null..." },
         "writes_performed": false,
         "llm_calls": 0,
         "elapsed_seconds": 3.42,
         "created_at": "..."
       }
       ```
   - **导出函数 2：`run_factor_tournament(...)`**：
     - 入参：`factor_ids=None`（默认从 `quant_factor_v1` 只读查询全部 `status != 'deprecated'` 且有落盘数据的因子，上限 30 个）, `universe_id="ALL_A"`, `neutralize=True`, `auto_peak_horizon=True`, `primary_horizon=5`, `start_date=None`, `end_date=None`, `corr_max_sample_days=60`, `provider=None`；
     - 输出结构：
       ```json
       {
         "universe_id": "ALL_A",
         "neutralized": true,
         "auto_peak_horizon": true,
         "evaluated_count": 14,
         "skipped_factors": [],
         "trading_days": 1202,
         "sample_adequacy": "cross_cycle_adequate",
         "sample_adequacy_detail": { ... },
         "rows": [
           {
             "factor_id": "...",
             "name": "...",
             "category": "...",
             "compute_mode": "...",
             "source_kind": "...",
             "is_traditional_baseline": false,
             "best_horizon": 5,
             "suggested_direction": 1,
             "valid_days": 1202,
             "rank_ic_mean": 0.0412,
             "abs_rank_ic_mean": 0.0412,
             "rank_icir": 0.562,
             "abs_rank_icir": 0.562,
             "rank_ic_nw_t": 7.84,
             "rank_ic_win_rate": 0.681,
             "monotonicity_score": 1.0,
             "is_strictly_monotonic": true,
             "top_turnover_mean": 0.148,
             "ew_ls_annualized_return": 0.246,
             "vw_ls_annualized_return": 0.198,
             "cost_20bps_ls_annualized_return": 0.184,
             "sample_adequacy": "cross_cycle_adequate"
           }
         ],
         "correlation": { "factors": [...], "sample_days": 60, "matrix": [...], "pairs": [...] },
         "recommended_low_corr_ids": ["...", "...", "..."],
         "recommendation_rationale": "...",
         "writes_performed": false,
         "llm_calls": 0,
         "elapsed_seconds": 6.85,
         "created_at": "..."
       }
       ```
2. **路由暴露（`v2/backend/app/api/quant_studio.py`）**：
   - 新增 Pydantic 请求体 `SingleFactorDiagnosticRequest`、`FactorTournamentRequest`（均 `ConfigDict(extra="forbid")`）；
   - 新增 `POST /api/v2/quant/evaluations/single-factor-diagnostic` 与 `POST /api/v2/quant/evaluations/tournament`（`quant_studio` `88 -> 90`，全站活跃 `/api/v2` 路由 `382 -> 384`，`sealed=0`）。
3. **离线核心单测与路由守卫更新**：
   - 新建 `v2/backend/tests/core/test_quant_oneclick_diagnostic.py`（`@pytest.mark.core`），构造隔离合成 PIT 面板（覆盖 `w_000300`/`w_000905`/`w_000852`、行业与市值列及多因子）验证：
     - 6 组黄金对照完整性、自动寻峰 `best_horizon`、中性化留存率数值精度、传统风格因子 `is_traditional_baseline=True`、ADR-02 缺值 `None` 不填 0、ADR-19 `< 250` 日标记、`writes_performed=False`、`llm_calls=0`；
     - 赛马总榜排序、内存相关性矩阵对称性、低相关贪心推荐严格满足两两 `|corr| < 0.45`、空/无效因子优雅跳过入 `skipped_factors`；
     - 活跃路由总数 `== 384` 且封存多 Agent `== 0`。
   - 同步更新既有 12 处活跃路由断言文件（`382 -> 384`）：
     `test_analyst_compare_calendar_thesis_r3r4.py`、`test_analyst_fundamentals_and_comps_r1r2.py`、`test_domain_graph_upgrade.py`、`test_graph_quant_ready.py`、`test_multi_day_intraday.py`、`test_news_intelligence_upgrade.py`、`test_pro_chart_backend.py`、`test_serendipity_os_upgrade.py`、`test_stock_research_backtest_upgrade.py`、`test_universal_compare.py`、`test_visual_workbench_and_admin_upgrade.py`、`test_workspace_cockpit.py`。
4. **Wave 1 退出门禁**：
   - `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qd1` 全绿（`284 + 新增用例`），并彻底清理 `_tmp/pytest-qd1`；
   - 本地只读实数冒烟（0 写入 / 0 LLM）：分别实测 `run_single_factor_diagnostic(factor_id="chain_purity_mainflow_consensus_5d", include_orthogonality=True)` 与 `run_factor_tournament()` 在真实 5 年 PIT 面板上的运行耗时与出数，核验 D 盘双库 mtime/内容零修改；
   - 显式按文件路径 `git add` 原子提交包 `QD1` 到 `main`。

---

### Wave 2：前端双视图集成、真浏览器总验收与手册同步（包 `QD2–QD4`）

#### 包 `QD2`：前端 API 契约 + 规则引擎扩展 + `<SingleFactorDiagnosticPanel />`

1. **`v2/frontend/src/api/quant.ts`**：
   - 新增完整强类型定义：`QuantDiagnosticGroupRow`、`QuantSingleFactorDiagnosticResponse`、`QuantTournamentRow`、`QuantTournamentResponse` 与请求参数类型；
   - 新增 `runQuantSingleFactorDiagnostic(...)` 与 `runQuantFactorTournament(...)`（`0 ': any'`）。
2. **`v2/frontend/src/features/quant/quantVerdictEngine.ts`**：
   - 新增 `evaluateDiagnosticVerdict(diag: QuantSingleFactorDiagnosticResponse): QuantVerdictReport`：
     - 复用 `evaluateSingleFactorVerdict(diag.primary_detail, diag.orthogonality, diag.factor_meta)` 的红黄绿基准 + 传统风格因子豁免 + ADR-19 `< 250` 日黄牌封顶；
     - 叠加 6 组黄金对照维度诊断：
       - 若 `neutralization_retention != null && neutralization_retention < 0.35`，追加黄色/红色警示“中性化留存仅 XX%，原始收益高度依赖行业或市值暴露”；
       - 若 4 个宽基池（全 A / 沪深 300 / 中证 500 / 中证 1000）中仅在 `zz1000_neutral` 达标而在 `hs300_neutral` 失效，自动在 `actionAdvice` 中点明“偏中小盘容量型 Alpha，建策略时建议限定中证 500/1000 并严控冲击”；
       - 若 `all_a_rank` 相对 `all_a_neutral` 衰减超 `50%`，提示“排序稳健组大幅衰减，疑似受少数极端值拉动”。
   - 新增 `evaluateTournamentRowVerdict(row: QuantTournamentRow, isShortSample: boolean)`：为赛马总榜每一行提供一致的 🟢 建议可用 / 🟡 谨慎观察 / 🔴 暂不建议 标签与白话悬浮原因。
3. **新建 `v2/frontend/src/features/quant/SingleFactorDiagnosticPanel.tsx`**：
   - 顶部挂载 `<QuantVerdictBanner />`（含 `+ 加入策略候选篮`、`用此因子建策略 →` 与可展开玻璃箱阈值规则表）；
   - **4 张核心洞察摘要卡**：最佳适用股票池、自动寻峰最佳持有期（标注建议方向 `+1/-1`）、中性化留存率（双中性 vs 原始）、183 维独立性（传统基准显示 `⚪ 参考`）；
   - **6 组黄金对照矩阵表**：支持 `等权 EW` ↔ `市值加权 VW` 一键切换，展示股票池、中性化、RankIC、ICIR、NW-t、单调性 MR、日均换手、20bps 费后多空年化与行级达标徽章（空值按 ADR-02 显示 `—`）；
   - **6 周期 (`T+1..T+60`) 自动寻峰 ECharts SVG 柱状图**（包裹 `<ProChartFrame />`，高亮最佳周期）；
   - **183 维正交照妖镜卡片**（直接复用 `<FactorOrthogonalityGlassBoxCard />` 传入预计算的 `orthogonality` 结果，避免重复请求，同时保留手动重跑能力）；
   - **深度明细图表折叠/直展区**：复用基准组 `primary_detail` 渲染每日/累计 RankIC、5 组分层净值、成本衰减曲线、市场温度计状态切片、市值/行业热力图与极值样本 `1m` 跳转（全量 ECharts SVG + `<ProChartFrame />`）。

#### 包 `QD3`：`<FactorTournamentPanel />` + `SingleFactorLabTab.tsx` 四模式重构与任务进度

1. **新建 `v2/frontend/src/features/quant/FactorTournamentPanel.tsx`**：
   - 顶部操作条：股票池切换（`全 A` / `沪深 300` / `中证 500` / `中证 1000`）、行业+市值双中性开关、`一键开跑全库赛马` 按钮（接入 `useBackgroundTasks` 进度通知）、`✨ 一键选中低相关优胜 3 因子入篮` 按钮（批量写入持久化 `factorCart` 并弹 toast 说明筛选理由）；
   - 筛选与排序：类别胶囊（`全部` / `Serendipity 独门` / `Lite-Barra 风格` / `其他`）、结论胶囊（`全部` / `🟢 建议可用` / `🟡 谨慎观察` / `🔴 暂不建议`）、可排序表头（`|RankIC|`、`RankICIR`、`NW-t`、`20bps 费后年化`、`日均换手`、`单调性`）；
   - 行级操作：勾选/点 `+ 入篮`、点 **`全维度 →`** 立即切换至 `⚡ 一键全维度体检` 并自动触发该因子的 6 组黄金体检；
   - 底部 **因子相关性矩阵 ECharts SVG 热力图**（包裹 `<ProChartFrame />`，高亮 `|corr| >= 0.45` 的冗余因子对，直观解释为何优胜组合排除了高相关因子）。
2. **升级 `v2/frontend/src/features/quant/SingleFactorLabTab.tsx`**：
   - 顶部子导航升级为 4 项（保留全部既有高阶能力，零删减）：
     1. **`⚡ 一键全维度体检`（默认激活）**
     2. **`🏆 全因子一键赛马`**
     3. **`🎛 高级自定义单因子`**（完整保留原有 8 个参数旋钮、模板加载/保存、手工跑单因子与单独跑正交）
     4. **`📊 相关性与事件研究`**（保留原有「多因子相关性矩阵」与「事件研究 CAR & 1m→1d」双子卡）
   - 在 `⚡ 一键全维度体检` 模式下，左侧控台瘦身为极简三块：待检因子选择器、183 维正交扫描勾选框 + 主操作按钮、`🔒 标准卫生条件` 折叠说明手风琴（附「需要微调去极值/中性化？→ 切至高级自定义」直达入口）；
   - 接入 `useBackgroundTasks()` 追踪一键体检与全因子赛马长耗时计算进度；
   - 从 Tab 1（因子库）点击某因子「去检验」跳转至 Tab 2 时，自动落在 `⚡ 一键全维度体检` 并预选该因子，开箱即用。

#### 包 `QD4`：构建验证 + 隔离真浏览器总验收 + 核心回归 + 37 份手册同步

1. **静态与生产构建门禁**：
   - `cd v2/frontend; npx tsc -b; npm run build` 零错；
   - 核验 `index-*.js < 500 KB`、`0 ': any'`、新增图表全部 `renderer: 'svg'`；
   - `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qd-final` 全绿并彻底删净 `_tmp/pytest-qd-final`。
2. **隔离真浏览器多视口双主题总验收**（隔离副本 `_tmp/quant-oneclick-e2e/`，端口 `127.0.0.1:8774` / `127.0.0.1:5224`，`llm_calls=0`）：
   - 视口：`1920×1080`（`dark` + `light`）、`1440×900`（`dark`）；
   - 核心验收路径：
     1. 打开 `/?view=quant&quant_tab=single_eval`，默认落在 **`⚡ 一键全维度体检`**，选择 `chain_purity_mainflow_consensus_5d` 运行一键体检，核验顶部红/黄/绿结论卡、6 组黄金对照表（测试 `EW ↔ VW` 切换）、6 周期自动寻峰 SVG 图、183 维正交卡与展开的基准明细图；
     2. 切换 `style_value_bp` 跑一键体检，核验传统风格因子豁免换皮红牌（显示 `⚪ 参考`）；
     3. 点击极值样本跳转 `01 行情深度 1m` 后按浏览器 `←` 保活退回 Tab 2；
     4. 切换 **`🏆 全因子一键赛马`**，一键跑完当前全库 14 因子，核验排序/筛选、SVG 相关性热力图、点击 `✨ 一键选中低相关优胜 3 因子入篮` 写入候选篮、点击任意因子 `全维度 →` 无缝切回一键体检；
     5. 点击候选篮 `带入 Tab 3 建策略 →` 核验 3 因子自动勾选；
     6. 切换 **`🎛 高级自定义单因子`** 与 **`📊 相关性与事件研究`** 核验原有全部功能完好；
     7. 全程门禁：量化页 **`0 <canvas>`**、全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`。
   - 验收完毕停服并彻底清理 `_tmp/quant-oneclick-e2e/`。
3. **37 份手册静动态同步（`serendipity-handbook-sync`）**：
   - 更新 `v2/docs/handbook/00-README.md`、`02-data-layer-and-apis.md`（活跃路由 `382 -> 384`，`quant_studio` `88 -> 90`，新增 2 条只读评价端点说明）、`05-status-and-gaps.md`（动态进度台账）、`modules/09-quant-studio.md`（Tab 2 一键体检与全因子赛马架构）、`modules/11-metrics-and-glassbox-handbook.md`（6 组对照、中性化留存率与低相关贪心推荐口径）；
   - 校验全 37 份手册内链 `broken=0`、路由总和 `= 384`、核心表 `= 89`。
4. **原子提交与收官**：
   - 分别按 `QD2`、`QD3`、`QD4` 显式路径 `git add` 原子提交到 `main`，核对 `git status --short` 无残留 `_tmp/`，输出完整四级证据收官回执。

---

## 四、最终总验收退出门禁清单

| 维度 | 验收标准 |
| :--- | :--- |
| **后端核心单测** | `pytest -m core` 全量通过（原有 `284` 项 + `QD1` 新增用例），活跃 `/api/v2` 路由 `= 384`（`sealed=0`），核心表 `= 89` |
| **只读与零费用红线** | 2 条新接口 `writes_performed=False`、`llm_calls=0`；D 盘正式双库、`QDCData`、`quant_lake/`、`.env` 零修改 |
| **真实面板性能基线** | 5 年真实 PIT 面板上：单因子 6 组一键体检（含正交）`< 15s`；14 因子全库赛马（含相关性矩阵）`< 25s` |
| **前端类型与包体** | `npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'` |
| **隔离真浏览器总验收** | `1920×1080` 双主题 + `1440×900` `dark` 全链路 PASS；量化页 `0 <canvas>`、全 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console/PageError、`0` 意外 HTTP `>= 400` |
| **手册与仓库卫生** | 37 份手册内链 `broken=0`；`_tmp/` 彻底删净；按 `QD1–QD4` 原子提交，不触碰外部未跟踪文件与 15 个黄金标签 |
