# 13 · 量化工作坊 Q1–Q2 施工 SOP：PIT 底座、因子检验与双引擎高保真回测（包 Q1A–Q2D）

> **状态**：待启施工 SOP（第五阶段第一程，承接 [12 · 量化工作坊蓝图与可行性](12-quant-studio-blueprint-and-feasibility.md) 之 Phase Q1 + Phase Q2 联程；前置基线 `v2.3-product-closure`）  
> **负责范围**：在宿主 V2 运行环（`C:\veighna_studio\python.exe`）建立 `DuckDB + Polars + quant_lake/` PIT 数据底座与 4 套统一留口子抽象契约，落地 5 入口因子注册中心（含 QDC 原生 300+ 基准目录、Lite-Barra 8 风格前置、子进程隔离与未来函数安检门）、横截面预处理与单因子检验室、多因子线性/正交合成、声明式策略注册中心、向量化 + A 股日频高保真撮合双回测引擎、Trial Counter / DSR / Brinson / 资金容量审计，以及导航方案 B + 前端 `/?view=quant` 前 4 个核心工作台（包 `Q1A–Q1D` + `Q2A–Q2D`，收口打标 **`v2.4-quant-core`**）。  
> **本文权威定义**：分包施工动作、Schema/接口/契约边界、人工授权关口（QG1–QG3）、硬性验收判据与回滚规范；**本 SOP 绝不记录动态执行流水或“唯一下一步”**，逐包实测与收口回执统一写入 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[04 决议录](../04-decisions-and-glossary.md)（特别是 ADR-01/02/05/14/16/17/18/19）及 [06 运行与红线](../06-operations-and-guardrails.md) 并行有效。

---

## 一、总体目标、分包全景与绝对红线

### 1.1 分包总览（8 包 · 推荐拆 3 个 `/goal` 阶段推进）

| 推荐阶段 | 包号 | 核心主题 | 交付终态摘要 | 依赖前置 |
| :--- | :--- | :--- | :--- | :--- |
| **阶段 1**（底座与因子工厂） | **Q1A** | **环境、存储、Schema 与 4 套抽象契约** | 宿主 Python 补装 `duckdb`+`polars`；建 `quant_lake/` 管理与 `schema_app_core.sql` 新增 `quant_*` 元数据表；固化 `DataPanelProvider` / `FactorSpec` / `StrategyContract` / `ExecutionModel`；DuckDB 零拷贝直读 `QDCData` 构建按年分区日频 PIT 面板（含 8 风格原料与 Serendipity 另类桥） | `v2.3-product-closure` |
| **阶段 1** | **Q1B** | **5 入口因子注册中心 + 子进程隔离 + 安检门** | 落地 QDC 300+ 原生基准因子目录（含 8 大 Lite-Barra 风格预置）、DSL 60+ 算子引擎、Python 子进程隔离执行器（只读 `DataAPI` + AST + 超时/内存熔断）、外部 Parquet/CSV 导入、Serendipity 特色衍生模板、论文/付费库溯源卡与**截断微扰未来函数安检门** | Q1A |
| **阶段 1** | **Q1C** | **横截面预处理与单因子检验引擎** | 宇宙过滤、去极值、NaN 策略、申万历史行业+市值+8 风格 OLS 中性化、标准化；输出 IC/RankIC/ICIR/Newey-West t/p、多持有期衰减、5/10 组分层净值与单调性、换手与 0–30bps 成本衰减、**市场环境温度计分状态切片**、因子相关性矩阵与 **Sample-Adequacy Guard** | Q1B |
| **阶段 2**（前端半程与策略构建） | **Q1D** | **导航方案 B + `/?view=quant` Tab 1–2** | 顶栏原「回测复盘」更名 **「题材快检」** + 增加一键导入自定义股票池桥接；新增懒加载一级视图 **「量化工作坊（`/?view=quant`）」**，点亮 **Tab 1 `因子库与注册台`** 与 **Tab 2 `单因子检验室`**（全 SVG 图表、双主题） | Q1C |
| **阶段 2** | **Q2A** | **多因子合成 + 声明式策略注册中心 + 血缘** | 等权/滚动 IC/ICIR/半衰期/正交合成引擎；No-Code 声明式策略注册（宇宙→因子→调仓周期与买卖 Rank Buffer→规则权重→市场温度计仓位缩放→费率）；完整 `Data → Factor → Strategy → Run` DAG 血缘 | Q1C |
| **阶段 3**（双引擎回测与总验收） | **Q2B** | **向量化 + A 股高保真撮合双引擎** | 极速向量化回测引擎 + `AStockExecutionModel`（现金/T+1 冻结账本、次日开盘/VWAP 撮合、100 股整手、`cn_limit_flag` 精确涨跌停与一字板拦截、停牌顺延、`cn_dividend` 分红送转、参与率上限、平方根冲击、真实佣金/印花税/过户费、受阻委托审计日志）；流水落盘 `quant_lake/runs/` | Q2A |
| **阶段 3** | **Q2C** | **Trial Counter、DSR、Brinson 与资金容量** | 不可篡改 `quant_trial_ledger` 实验计数与 DSR 修正夏普显著性；申万一级行业 Brinson 归因（配置+选股+交互）；资金容量曲线（50 万→5 亿冲击衰减） | Q2B |
| **阶段 3** | **Q2D** | **`/?view=quant` Tab 3–4 + Q1–Q2 总验收打标** | 点亮 **Tab 3 `策略库与构建器`**（含血缘图）与 **Tab 4 `回测实验室`**（2–5 次运行同图 SVG 净值/超额/回撤对比 + Brinson/容量 + 逐笔成交与受阻委托穿透）；核心回归 + 隔离双库双主题浏览器验收 + 打标 **`v2.4-quant-core`** | Q1D + Q2C |

### 1.2 全包绝对红线（不可违背）
1. **运行环与只读隔离红线**：
   - 严禁触碰或修改单 Agent 专用的 `.venv` 环境及封存多 Agent 源码（默认 0 导入、0 挂载、0 删除）；新依赖仅装在宿主 V2 环境 `C:\veighna_studio\python.exe`；
   - `D:\数据\QDCData`、`data/serendipity_v2.db` 永久只读；严禁自动化测试向 `D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite` 或正式 `quant_lake/` 写入测试数据，所有测试与浏览器写验收必须在 `_tmp/quant-<pkg>/` 独立沙箱目录执行并于提交前删净；
   - `qdc_market.sqlite` 不得因量化需求新增宽表膨胀；`serendipity_app.sqlite` 不得存入逐笔成交流水或全市场因子矩阵（大矩阵一律落盘 `quant_lake/` Parquet）。
2. **安全执行与零偷跑红线**：
   - 严禁读取、打印或修改 `.env` 密钥（新增 `SERENDIPITY_QUANT_LAKE_ROOT` 仅写 `.env.example` 注释与代码默认值）；
   - 用户 Python 代码因子必须在独立子进程中执行（注入只读 `DataAPI`、AST 禁用危险系统/写盘模块、强制超时与内存上限），绝不允许在 FastAPI 主进程裸 `exec()`；
   - 自动调度保持关闭（`scheduler_runtime_v2.enabled=False`），全链路 `llm_calls=0`，严禁向 `D:\个人知识库` 写盘。
3. **口径诚实与架构红线**：
   - 严守 [ADR-01](../04-decisions-and-glossary.md)（三时间分离）、[ADR-02](../04-decisions-and-glossary.md)（缺失不静默填 0）、[ADR-05](../04-decisions-and-glossary.md)（量化指标绝不反向修改主观研究总分）、[ADR-18](../04-decisions-and-glossary.md)（未来函数拦截）与 [ADR-19](../04-decisions-and-glossary.md)（`cn_index_cons` 月末前向填充显式标注、`< 250` 日显式挂短样本原型门禁徽章）；
   - 严禁使用 `datetime.utcnow()`（统一 `datetime.now(timezone.utc)`）；
   - 前端保持 `api/client.ts` / `styles.css` 薄出口、主包 `index-*.js < 500 KB`、`QuantStudioView` 与图表全部按需懒加载、Backtest/Quant ECharts 统一使用 **`SVGRenderer`**（防 Windows Chromium Canvas 悬停白块回归）。

---

## 二、人工授权关口（QG1 – QG3）

| 关口 | 涉及包 | 需用户明确确认事项 | 默认安全行为（未获批时） |
| :--- | :--- | :--- | :--- |
| **QG1 · 宿主 Python 增量装包** | Q1A | 在宿主环境 `C:\veighna_studio\python.exe` 安装 `duckdb` 与 `polars`（并同步写入根 `requirements.txt` 备注） | 未获批前仅在离线单测验证契约，不改宿主环境 |
| **QG2 · 正式 `D:\数据\SerendipityDATAbase\quant_lake\` 首次物化** | Q1A/Q1B | 首次基于只读 `D:\数据\QDCData` 2026 年卷在 D 盘正式目录物化 `pit_panels/2026.parquet` 与内置 8 风格因子缓存，并对正式 `serendipity_app.sqlite` 执行幂等 `CREATE TABLE IF NOT EXISTS` | 所有开发与测试均在 `_tmp/quant-<pkg>/` 独立 `quant_lake` 与副本 SQLite 执行，零触碰 D 盘正式库 |
| **QG3 · Q1–Q2 总验收与打标 `v2.4-quant-core`** | Q2D | 在隔离双库完成双主题浏览器与实数全链路验收后，执行正式只读核验并打 `v2.4-quant-core` 标签 | 不擅自改写历史黄金标签（`v2.0`–`v2.3`） |

---

## 三、分包施工细则（包 Q1A – 包 Q2D）

> **执行纪律**：严格按 `Q1A → Q1B → Q1C → Q1D → Q2A → Q2B → Q2C → Q2D` 推进；每包完成「核心回归 `pytest -m core --basetemp ../../_tmp/pytest-<pkg>` + 新增 `tests/core/test_quant_*.py` 全绿 + 前端 `tsc -b && vite build`（涉前端包）+ 清理 `_tmp/` + 单笔原子 Git 提交」后方可进入下一包。

---

### 包 Q1A · 量化存储底座、`quant_*` 元数据 Schema 与 4 套留口子抽象契约

**目标**：建立与 `D:\数据\QDCData` 零拷贝衔接的 DuckDB/Polars PIT 面板底座，并在 `v2/backend/app/quant_studio/` 固化支持未来多频/多资产扩展的 4 套核心契约。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/__init__.py`
  - `v2/backend/app/quant_studio/config.py`（解析 `SERENDIPITY_QDC_ROOT` 与 `SERENDIPITY_QUANT_LAKE_ROOT`，默认 `D:\数据\SerendipityDATAbase\quant_lake`，严格校验禁止把 `quant_lake` 设在 `QDCData` 内）
  - `v2/backend/app/quant_studio/contracts.py`（固化 4 套抽象协议：`DataPanelProvider`、`FactorSpec`、`StrategyContract` / `TargetIntent`、`ExecutionModel`）
  - `v2/backend/app/quant_studio/pit_builder.py`（DuckDB 只读直读 `QDCData` Parquet，构建并按年分区输出 `pit_panels/{year}.parquet`）
  - `v2/backend/app/quant_studio/data_provider.py`（实现 `QdcDuckDbPanelProvider`，支持日频面板读取、交易日历对齐、宇宙掩码、`ASOF JOIN` PIT 财报/一致预期，以及只读桥接 `serendipity_app.sqlite` 图谱邻接表、冻结新闻与市场温度计）
  - `v2/backend/tests/core/test_quant_pit_provider_q1a.py`
- 后端修改：
  - `v2/db/schema_app_core.sql`（幂等追加 `quant_*` 核心元数据表，零 `DROP TABLE`）
  - `.env.example`（仅新增 `SERENDIPITY_QUANT_LAKE_ROOT` 注释说明，不触 `.env`）

**核心元数据表（`v2/db/schema_app_core.sql` 新增）**：
- `quant_universe_v1`（自定义股票池定义，含来源类型 `builtin_index / eastmoney_board / domain / research_event / custom_list`）
- `quant_factor_v1`（因子主档案：ID、名称、分类、`compute_mode`、`input_freq`、`asset_scope`、`output_granularity`、来源类型 `paid_vendor/academic_paper/broker_report/qdc_native/in_house`、论文/付费库元数据 JSON、经济学假设、生命周期状态）
- `quant_factor_version_v1`（不可变版本：`factor_id`, `version`, `code_or_expr`, `code_sha256`, `params_json`, `parquet_rel_path`, `audit_status`, `lookahead_passed`, `audit_report_json`, `created_at`）
- `quant_preprocess_template_v1`（可复用预处理模板）
- `quant_factor_eval_run_v1`（单因子检验运行记录、样本跨度门禁等级与核心 KPI 摘要）
- `quant_strategy_v1` / `quant_strategy_version_v1`（策略主档与不可变版本配置、DAG 上游因子版本列表）
- `quant_backtest_run_v1`（回测运行记录、引擎类型、样本门禁等级、KPI 摘要与 `quant_lake/runs/<run_id>/` 指针）
- `quant_trial_ledger_v1`（不可篡改多重检验实验计数账本，禁止硬删除）
- `quant_lineage_edge_v1`（统一血缘边：`upstream_kind/id/version → downstream_kind/id/version`）

**PIT 面板构建硬标准（`pit_builder.py`）**：
1. 统一主键归一化为 `trade_day`（`YYYY-MM-DD`）+ `instrument_id`（`600519.XSHG`），剔除 B 股与 `.NQ`，保留历史退市股；
2. 后复权价按 `cn_daily_full` × `cn_adj_factor`（`ASOF` 生效日）计算，保留原始 `open/high/low/close/volume_shares/amount_yuan` 与 `hfq_*`；
3. 财务指标与三表严格按 **`notice_date <= trade_day`** 做 DuckDB `ASOF JOIN`（绝不用 `report_date` 直接对齐），一致预期严格按 **`visible_from <= trade_day`** 对齐；
4. 申万行业归属严格按 `cn_sw_index/index_member_history` 的 **`in_date <= trade_day AND (out_date IS NULL OR out_date > trade_day)`** 还原；
5. 9 大宽基成分权重按 `cn_index_cons` **上一月末已知快照前向填充**，并显式写入口径元字段 `index_cons_mode="month_end_ffill"`；
6. 合并 `cn_st`、`cn_suspend`、`cn_limit_flag/limits`（精确 `up_limit`/`down_limit`）与 `cn_float_shares`，产出每日可交易布尔掩码。

**验收判据**：
- 合成迷你 Parquet 夹具单测验证 PIT `ASOF JOIN`（T 日公布财报在 T-1 不可见、T 日可见）、申万历史行业切变日准确切换、月末成分前向填充无前视泄漏、`init_db()` 幂等不丢既有表；
- 经 QG1/QG2 后，针对 `D:\数据\QDCData` 2026 年卷实测构建 `pit_panels/2026.parquet` 耗时 `< 30s`，5,688 股 × 225 日面板读取耗时 `< 1s`。

---

### 包 Q1B · 5 入口因子注册中心、子进程安全隔离与未来函数安检门

**目标**：交付面向付费库、论文与自研的 5 种一等因子接入引擎，并实现业界最可靠的截断微扰未来函数检测门禁。

**目标新增文件**：
- `v2/backend/app/quant_studio/factor_catalog_qdc.py`（自动索引 `QDCData` 原生 300+ 列目录，并内建 **8 大 Lite-Barra 基础风格因子** 计算器：`style_size`, `style_beta`, `style_momentum`, `style_resvol`, `style_value_bp`, `style_liquidity`, `style_growth`, `style_earnings_yield`）
- `v2/backend/app/quant_studio/dsl_engine.py`（安全递归下降 AST 解析器 + 60+ 向量化 Polars/NumPy 算子：`Ts_Mean/Std/Sum/Min/Max/Rank/Decay/Corr/Cov/Delta/Delay/ArgMax/ArgMin/Skew/Kurt/Ema`、`Cs_Rank/ZScore/Neutralize/Industry_Mean/Demean/Scale`、条件与数学算子，零 `eval()`）
- `v2/backend/app/quant_studio/python_runner.py`（独立子进程隔离执行器：`subprocess` 拉起受控 worker、AST 静态预检拦截危险模块与写盘调用、只注入只读 `DataAPI`、强制超时默认 60s 与内存限制、返回标准化 Parquet 路径与执行画像）
- `v2/backend/app/quant_studio/external_import.py`（外部 Parquet/CSV 因子面板校验、代码格式归一化、交易日历对齐、覆盖率报告与只读锁盘）
- `v2/backend/app/quant_studio/serendipity_factors.py`（3 个特色另类衍生模板：产业链上游 N 日动量溢出 `graph_upstream_momentum`、近 K 日冻结正向新闻催化密度 `news_positive_catalyst_density`、东财板块内龙头领涨扩散分 `board_leader_diffusion`，严格遵守 ADR-14 `available_date`）
- `v2/backend/app/quant_studio/factor_auditor.py`（4 项入库安检门：① **截断微扰未来函数测试**：随机抽 3 个历史截断点 `T`，比较全量计算与截断至 `T` 日计算的 `T` 日横截面值，`max_abs_diff > 1e-9` 即硬红牌 `lookahead_passed=False`；② 覆盖率/缺失率/零值与常量占比/偏度峰度；③ 与库内已有 `validated` 及 QDC 基准代表因子的 RankIC 相关性去重提示；④ 计算耗时画像）
- `v2/backend/app/quant_studio/factor_registry.py`（统一注册、版本冻结、生命周期流转与 Parquet 落盘服务）
- `v2/backend/tests/core/test_quant_factor_registry_q1b.py`

**验收判据**：
- 5 种接入模式（QDC 原生、DSL、Python、外部 Parquet、Serendipity 模板）全覆盖离线单测；
- 反例单测证实：故意使用 `shift(-1)` 或全区间 `mean()` 的 Python/DSL 因子被未来函数安检门 **100% 拦截**，企图导入 `os.remove` / 写文件的 Python 因子被 AST 预检拦截，死循环因子被超时安全终止且不影响主进程。

---

### 包 Q1C · 横截面预处理管道、Alphalens 级单因子检验室与 REST API

**目标**：完成工业级单因子检验引擎并暴露完整 Q1 REST 接口。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/preprocessing.py`（可配置管道：宇宙与上市日数/ST/停牌/一字板/流动性尾部过滤 → MAD/3σ/分位数去极值 → NaN 保留或行业中位数填充[强制披露填充率] → 申万历史一级/二级行业 + 对数市值 + 可选 Lite-Barra 风格 OLS 残差中性化 → Z-Score/Rank/Rank-Gaussian 标准化）
  - `v2/backend/app/quant_studio/factor_evaluator.py`（计算 Normal/Rank IC 序列、均值/标准差/ICIR/胜率、`statsmodels` Newey-West 自相关调整 t/p、多持有期 `1/3/5/10/20/60` IC 衰减、5/10 组等权与市值加权分层净值及单调性 MR 检验、因子自相关半衰期、Top 组双边换手与 `0/10/20/30 bps` 成本衰减曲线、**按 Serendipity 市场环境温度计分状态切片**、市值分层与申万行业 IC 热力图、多因子相关性矩阵、以及 **Sample-Adequacy Guard** 自动分级标注）
  - `v2/backend/app/api/quant_studio.py`（注册 `/api/v2/quant/*` Q1 路由：PIT 面板状态与刷新、股票池管理与主站导入、因子 CRUD/试算/注册/安检/激活、预处理模板 CRUD、单因子检验与相关性矩阵）
  - `v2/backend/tests/core/test_quant_factor_eval_q1c.py`
- 后端修改：`v2/backend/app/main.py`（挂载 `quant_studio` 路由）

**验收判据**：
- 单测核验合成已知信号因子的 RankIC、分层收益单调性、中性化后与市值/行业的相关系数 `< 1e-6`、Newey-West t 值精确度以及样本 `< 250` 日时强制返回 `sample_adequacy="short_sample_prototype"`；
- D 盘 2026 年全 A 股实数单因子完整检验耗时 `< 5s`。

---

### 包 Q1D · 导航方案 B 收口 + `/?view=quant` 前端框架与 Tab 1–2

**目标**：按 [ADR-16](../04-decisions-and-glossary.md) 落地导航方案 B，并以独立懒加载 chunk 点亮「量化工作坊」前两个核心工作台。

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/api/quant.ts`
  - `v2/frontend/src/styles/quant.css`
  - `v2/frontend/src/features/quant/QuantStudioView.tsx`（独立懒加载一级视图，含 6 个 `FluidTabs` 导航壳与顶部 PIT 数据水位 + 样本跨度门禁条）
  - `v2/frontend/src/features/quant/FactorRegistryTab.tsx`（Tab 1：分类/来源/状态/ICIR 筛选表格 + QDC 300+ 原生目录切换 + 「+ 注册新因子」多模态抽屉[DSL 带算子提示与即时试算 / Python 编辑器 / Parquet 上传 / Serendipity 模板 + 论文付费库元数据卡 + 安检门结果面板]）
  - `v2/frontend/src/features/quant/SingleFactorLabTab.tsx`（Tab 2：选因子 + 预处理模板 + 宇宙/区间 → 一键渲染全套 **SVG** 图表：IC 柱状与累计曲线、多持有期衰减、分层净值、成本衰减、市场环境温度计切片对比、因子相关性热力图）
- 前端修改：
  - `v2/frontend/src/features/shell/navigation.tsx` & `v2/frontend/src/main.tsx`（原 `/?view=backtest` 标签更名 **「题材快检」**；新增一级入口 **「量化工作坊（`/?view=quant`）」**，懒加载 `QuantStudioView`）
  - `v2/frontend/src/components/BacktestPanel.tsx` / 领域与板块页（新增「导入量化工作坊股票池」桥接按钮）
  - `v2/frontend/src/api/client.ts` & `v2/frontend/src/styles.css`（维持薄出口，各追加 1 行 export/import）

**验收判据**：
- `tsc -b && vite build` 零错误，主包 `index-*.js < 500 KB`（`QuantStudioView` 拆为独立懒加载 chunk）；
- 隔离双库浏览器双主题（dark/light）实显：顶栏同时呈现「题材快检」与「量化工作坊」且无挤压，所有图表采用 `SVGRenderer` 悬停零白块，全站无 404/5xx/控制台报错。

---

### 包 Q2A · 多因子合成引擎、声明式策略注册中心与血缘 DAG

**目标**：实现从多个已验证因子到标准化 `TargetIntent` 目标权重的声明式流水线，并落地完整的因子↔策略血缘追踪。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/factor_combiner.py`（等权、滚动窗口 IC/ICIR 加权、指数半衰期加权、对称正交/施密特正交合成、无效因子剔除，严格只使用 `<= T` 历史 IC 防前视）
  - `v2/backend/app/quant_studio/declarative_strategy.py`（实现 `StrategyContract`：读取声明式配置——宇宙 + 因子合成配置 + 调仓周期[日/周/双周/月] + **买卖 Rank Buffer 缓冲带** + 规则权重[等权/打分线性/Softmax/市值/波动率倒数 `1/σ`] + **市场环境温度计仓位缩放器**——输出每日 `TargetIntent`）
  - `v2/backend/app/quant_studio/strategy_registry.py`（策略 CRUD、来源溯源卡、版本不可变冻结、`quant_lineage_edge_v1` 自动写入与上游/下游血缘查询）
  - `v2/backend/tests/core/test_quant_strategy_registry_q2a.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（追加策略注册、多因子合成试算与血缘查询接口）

**验收判据**：
- 单测验证滚动 ICIR 加权严格无前视泄漏、买卖 Rank Buffer 显著降低换手率、市场环境温度计弱势状态下仓位按配置缩放、策略血缘 DAG 正反向查询完整准确。

---

### 包 Q2B · 向量化 + A 股日频高保真事件撮合双回测引擎

**目标**：交付双引擎回测内核，高保真还原 A 股真实交易规则与冲击成本，大明细流水落盘 `quant_lake/runs/`。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/backtest_vectorized.py`（NumPy/Polars 极速向量化引擎，毫秒~秒级输出净值/超额/回撤/近似换手）
  - `v2/backend/app/quant_studio/execution_astock.py`（实现 `AStockExecutionModel`：T+1 可卖冻结、100 股整手向下取整、真实 `cn_limit_flag` 涨跌停价判定[涨停买不进、跌停卖不出、一字板封单拦截]、停牌不可交易顺延、`cn_dividend` 除权除息现金分红与送转股处理、单日买入 ≤ 成交额参与率上限[默认 5%]、平方根市场冲击 `σ·√(Q/ADV)`、分段佣金含最低 5 元 + 卖出印花税 0.05% + 过户费）
  - `v2/backend/app/quant_studio/backtest_event.py`（事件驱动账户状态机引擎：严格按交易日步进处理盘前分红/解冻 → 信号生成 → 次日开盘/VWAP 撮合 → 盘后估值记账，产出 `equity.parquet`, `positions.parquet`, `trades.parquet`, `blocked_orders.parquet`）
  - `v2/backend/tests/core/test_quant_backtest_engines_q2b.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（追加回测发起、运行列表、净值/持仓/逐笔成交与受阻委托分页查询接口）

**验收判据**：
- 构造 8 组边界合成用例全部 100% 精确核对：T+1 当日买入次日方可卖出、一字涨停买单被记入 `blocked_orders`、跌停卖单顺延至次日打开、停牌期间持仓冻结、除权日现金分红与送转后净值连续无跳变、100 股整手与最低 5 元佣金精确到分；
- 225 交易日全 A 股实数高保真回测耗时 `< 15s`。

---

### 包 Q2C · Trial Counter 实验账本、DSR、Brinson 归因与资金容量曲线

**目标**：让每一次策略回测自带学术防过拟合记账、行业选股拆解与真实容量上限画像。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/overfit_basic.py`（每次提交策略回测自动向 `quant_trial_ledger_v1` 追加不可删记录，自动累计同策略族 `N_trials`，计算 **Deflated Sharpe Ratio (DSR)** 概率值并叠加 Sample-Adequacy Guard 等级）
  - `v2/backend/app/quant_studio/attribution_brinson.py`（按申万历史一级行业与基准指数月末前向权重计算 Brinson-Fachler 归因：行业配置效应 + 行业内选股效应 + 交互效应）
  - `v2/backend/app/quant_studio/capacity_analyzer.py`（基于同策略目标权重与真实日均成交额 `ADV` / 波动率，在 `50万 / 200万 / 1000万 / 5000万 / 2亿 / 5亿` 6 档资金规模下模拟冲击成本与净年化超额衰减曲线）
  - `v2/backend/tests/core/test_quant_audit_brinson_q2c.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（追加 DSR/Trial Counter、Brinson 归因与资金容量接口）

**验收判据**：
- 单测验证：连续试参 10 次后 `N_trials=10` 且同夏普下的 DSR 显著下降；Brinson 三项之和严格等于总超额收益（误差 `< 1e-6`）；资金容量随本金增大呈单调成本递增、超额递减。

---

### 包 Q2D · `/?view=quant` Tab 3–4 交付与 Q1–Q2 总验收打标（`v2.4-quant-core`）

**目标**：点亮策略构建与回测实验室两个工作台，完成 Q1–Q2 全链验收并打标收口。

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`（Tab 3：策略版本库、声明式无代码构建器抽屉、交互式因子↔策略血缘视图）
  - `v2/frontend/src/features/quant/BacktestLabTab.tsx`（Tab 4：双引擎运行配置、**2–5 次运行勾选同图 SVG 净值/超额/回撤对比**、Trial Counter + DSR + 样本门禁徽章、Brinson 拆解图、资金容量曲线、逐笔成交流水与受阻委托穿透表）
- 前端修改：`v2/frontend/src/features/quant/QuantStudioView.tsx`、`v2/frontend/src/api/quant.ts`、`v2/frontend/src/styles/quant.css`
- 文档同步：[02-data-layer-and-apis.md](../02-data-layer-and-apis.md)、[05-status-and-gaps.md](../05-status-and-gaps.md)（按 `serendipity-handbook-sync` 同步实际新增表、路由与收口回执）

**总验收判据（`v2.4-quant-core`）**：
1. 后端 `pytest -m core`（含全部 `test_quant_*` 新增用例）100% 通过且耗时 `< 45s`，0 `utcnow()` 告警；
2. 前端 `tsc -b && vite build` 零错误，主包 `index-*.js < 500 KB`，`QuantStudioView` 独立懒加载；
3. 隔离双库 + 隔离 `quant_lake` 浏览器双主题验收：从「题材快检」一键导池 → 量化工作坊 Tab 1 注册/检验因子 → Tab 2 单因子报告 → Tab 3 创建声明式多因子策略 → Tab 4 跑双引擎回测并同图对比 2 条曲线、穿透受阻委托与 Brinson/容量卡片，全程 0 5xx、0 控制台错、0 外部行情请求、0 LLM 调用；
4. `D:\数据\QDCData` 与既有 D 盘正式库零非授权污染，清理全部 `_tmp/`，在 `main` 创建附注里程碑标签 **`v2.4-quant-core`**。

---

## 四、回滚规范

- 每包独立原子提交，任意包验收失败时直接回退该包改动并清理 `_tmp/quant-<pkg>/`；
- `v2/db/schema_app_core.sql` 新增的 `quant_*` 表全部以独立前缀命名且不修改既有主观表结构，零破坏前序 `v2.3-product-closure` 全部功能；
- 严禁改写或删除既有黄金标签（`v2.0-qdc-unified`、`v2.1-slim-clean`、`v2.2-ui-productized`、`v2.3-product-closure`）。
