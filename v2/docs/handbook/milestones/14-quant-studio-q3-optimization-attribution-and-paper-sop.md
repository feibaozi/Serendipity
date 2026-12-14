# 14 · 量化工作坊 Q3 施工 SOP：工业级组合优化、深度归因与盘后模拟盘（包 Q3A–Q3E）

> **状态**：待启施工 SOP（第五阶段第二程，承接 [12 · 量化工作坊蓝图与可行性](12-quant-studio-blueprint-and-feasibility.md) 之 Phase Q3；前置基线 [13 · Q1–Q2 SOP](13-quant-studio-q1-q2-foundation-and-backtest-sop.md) 收口标签 `v2.4-quant-core`）  
> **负责范围**：补齐买方机构级四大支柱——**CVXPY 凸优化与 Black-Litterman 主客观融合、Python 事件驱动策略 SDK 与参数敏感性扫描、Lite-Barra 8 风格风险归因与 CPCV/PBO 防过拟合审计、盘后模拟盘（Paper Trading）与 Obsidian 研报卡片出口**，并点亮前端 `/?view=quant` **Tab 5 `防过拟合与归因`** 与 **Tab 6 `盘后模拟盘`**，完成量化工作坊全部 6 大工作台的完整产品闭环（包 `Q3A–Q3E`，收口打标 **`v2.5-quant-pro`**）。  
> **本文权威定义**：分包动作、优化器/SDK/归因/模拟盘契约、人工授权关口（QG4–QG5）、硬验收判据与回滚规范；**本 SOP 不记录动态执行流水**，所有实测与收口回执写入 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[04 决议录](../04-decisions-and-glossary.md)（ADR-01~ADR-19）及 [06 运行与红线](../06-operations-and-guardrails.md) 并行有效。

---

## 一、总体目标、分包全景与红线

### 1.1 分包总览（5 包 · 推荐拆 2 个 `/goal` 阶段推进）

| 推荐阶段 | 包号 | 核心主题 | 交付终态摘要 | 依赖前置 |
| :--- | :--- | :--- | :--- | :--- |
| **阶段 1**（优化器与策略 SDK） | **Q3A** | **Lite-Barra 协方差 + CVXPY 组合优化器 + HRP + Black-Litterman** | 宿主 Python 补装 `cvxpy`；基于 Q1 预置 8 风格 + 申万一级行业构建每日 Lite-Barra 因子协方差与特质风险（+ Ledoit-Wolf 收缩）；落地指数增强 MVO、Risk Parity / HRP、**Black-Litterman 主客观融合器**（消费 Serendipity 主观翼领域/新闻/人工观点） | `v2.4-quant-core` |
| **阶段 1** | **Q3B** | **Python 事件驱动策略 SDK + 参数热力图 + Walk-Forward** | 开放 `initialize / before_trading_start / handle_bar / after_trading_end` 与 `order_target_percent / order_shares` 标准原语（复用 Q1B 子进程隔离 + 只读 `DataAPI` + AST 预检）；落地二维参数敏感性网格扫描与 Walk-Forward 滚动前进检验 | Q3A |
| **阶段 2**（学术审计、模拟盘与全闭环） | **Q3C** | **Lite-Barra 8 风格归因 + CPCV / PBO / Bootstrap 与压力测试** | 每日 WLS 横截面回归拆解市场/申万一级行业/8 大风格/特质 Alpha；落地 CPCV 样本外路径分布、PBO 回测过拟合概率、Block Bootstrap 置信区间与极端行情压力测试框架（强挂 Sample-Adequacy Guard） | Q3B |
| **阶段 2** | **Q3D** | **盘后模拟盘（Paper Trading）+ 主观只读卡片 + Obsidian 导出** | `serendipity_app.sqlite` 幂等追加 `quant_paper_*` 模拟盘表；一键部署策略版本为模拟组合、手动联动 `qdc_eod_update` 一键推进当日记账、生成次日建议调仓单、计算回测 vs 模拟盘执行偏差（Implementation Shortfall）；向主观翼提供只读风格/分位卡片（ADR-05）与纯前端剪贴板 Obsidian 研报卡 | Q3C |
| **阶段 2** | **Q3E** | **`/?view=quant` Tab 5–6 + 全部 6 Tab 总验收打标** | 点亮 **Tab 5 `防过拟合与归因`** 与 **Tab 6 `盘后模拟盘`**，并在 Tab 3/4 接入优化器配置、Python SDK 编辑器与参数热力图；全 6 Tab × 双主题隔离验收并打标 **`v2.5-quant-pro`** | Q3D |

### 1.2 Q3 专属安全与口径红线
1. **非自动下单与关闭自动调度铁律**：盘后模拟盘仅用于盘后手工点击「推进今日记账」与生成「明日建议调仓清单」，**严禁接入任何实盘券商自动下单接口**，**严禁开启后台自动调度**（`scheduler_runtime_v2.enabled=False`）。
2. **主客观单向清晰融合铁律（[ADR-05](../04-decisions-and-glossary.md)）**：
   - Black-Litterman 允许**主观观点流入量化组合权重**（且所有 Views 与置信度 Ω 必须显式审计留痕）；
   - 量化工作坊向主观个股/工作台展示因子分位、风格暴露或模拟持仓状态时，**严禁加减或覆盖 `stock_fact_rule_v3` 主观事实总分**。
3. **Obsidian 零自动写盘铁律（[ADR-10](../04-decisions-and-glossary.md)）**：因子报告、策略档案与模拟盘总结卡片一律纯前端剪贴板 Markdown 复制，严禁任何后端代码写入 `D:/个人知识库`。
4. **短样本诚实性铁律（[ADR-19](../04-decisions-and-glossary.md)）**：CPCV、PBO、Walk-Forward 与压力测试在有效交易日 `< 250` 时必须自动附带 `sample_adequacy="short_sample_prototype"` 警示且禁用“多年历史危机情景”断言，待用户后续补齐历史年卷后自动解除。

---

## 二、人工授权关口（QG4 – QG5）

| 关口 | 涉及包 | 需用户明确确认事项 | 默认安全行为（未获批时） |
| :--- | :--- | :--- | :--- |
| **QG4 · 宿主环境安装 `cvxpy`** | Q3A | 在宿主 Python `C:\veighna_studio\python.exe` 安装 `cvxpy`（含默认 `clarabel`/`scipy` 求解后端），绝不触碰单 Agent `.venv` | 未获批前仅运行 `scipy.optimize` 退化单测 |
| **QG5 · 正式库幂等追加模拟盘表与打标 `v2.5-quant-pro`** | Q3D/Q3E | 隔离验收全通过后，在 D 盘正式 `serendipity_app.sqlite` 幂等创建 `quant_paper_*` 表并打标 `v2.5-quant-pro` | 所有模拟盘读写验收在 `_tmp/quant-q3/` 副本执行 |

---

## 三、分包施工细则（包 Q3A – 包 Q3E）

### 包 Q3A · Lite-Barra 风险协方差模型、CVXPY 凸优化器、HRP 与 Black-Litterman

**目标**：将策略组合构建从简单规则权重升级为买方机构级凸优化与主客观融合框架。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/risk_model_lite_barra.py`（复用 Q1 预置的 8 大风格因子 + 申万历史一级行业，执行每日流通市值平方根加权 WLS 横截面回归，估计纯因子收益率序列、Newey-West/指数半衰期加权因子协方差矩阵 `F` 与个股特质方差对角阵 `Δ`，并支持 `scikit-learn` Ledoit-Wolf 收缩协方差，落盘缓存至 `quant_lake/risk_models/`）
  - `v2/backend/app/quant_studio/optimizer_cvxpy.py`（实现 `max w^T α - λ(w-w_b)^T Σ(w-w_b) - γ‖w-w_prev‖₁`，支持全套硬约束：权重和为 1 且非负、单票上限、申万一级行业偏离 `±δ_ind`、8 风格暴露偏离 `±δ_style`、基准成分股占比下限如 `≥80%`、单期双边换手上限；内置不可行松弛回退诊断信息，不静默失败）
  - `v2/backend/app/quant_studio/optimizer_hrp.py`（Risk Parity 风险平价 + López de Prado **HRP 分层风险平价**，基于相关距离层次聚类 + 准对角化 + 递归二分权重）
  - `v2/backend/app/quant_studio/black_litterman.py`（计算市场均衡先验 `Π = δΣw_mkt` 或多因子先验，支持将 Serendipity 主观翼确认的领域/板块/冻结新闻方向或人工绝对/相对观点编码为 `(P, Q, Ω)`，输出后验预期收益与最优权重及观点敏感性明细）
  - `v2/backend/tests/core/test_quant_optimizers_q3a.py`
- 后端修改：`v2/backend/app/quant_studio/declarative_strategy.py`、`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测核验：MVO 优化解满足全部行业/风格/单票/成分/换手硬约束（误差 `< 1e-5`）；不可行约束返回结构化诊断；HRP 权重和严格为 1 且低波动资产获得更高权重；Black-Litterman 当观点置信度 `Ω→∞` 时退化为先验、置信度提高时组合权重单调向看多观点倾斜。

---

### 包 Q3B · Python 事件驱动策略 SDK、参数敏感性热力图与 Walk-Forward 检验

**目标**：开放类聚宽体验的 Python 策略编写/导入接口，并提供二维参数高原识别与滚动样本外前进检验。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/strategy_sdk.py`（定义标准 `BaseEventStrategy` 与受控上下文 `StrategyContext`：`initialize(ctx)`, `before_trading_start(ctx, day)`, `handle_bar(ctx, bar_slice)`, `after_trading_end(ctx, day)` 及 `order_target_percent`, `order_shares`, `order_value` 原语，底层输出统一 `TargetIntent` 流交给 `AStockExecutionModel` 撮合；复用 Q1B 独立子进程 + AST 预检 + 只读 `DataAPI` + 超时熔断，确保按时间步只暴露 `<= current_day` 数据）
  - `v2/backend/app/quant_studio/param_sweep.py`（二维参数网格扫描，默认走极速向量化引擎并生成 `(param_x, param_y) -> metric` 热力矩阵与「参数高原稳健度评分」，每次扫描全量计入 `quant_trial_ledger_v1` 防偷试）
  - `v2/backend/app/quant_studio/walk_forward.py`（Rolling / Expanding Walk-Forward 滚动前进检验，输出样本内 vs 样本外逐段收益与衰减比）
  - `v2/backend/tests/core/test_quant_sdk_and_sweep_q3b.py`
- 后端修改：`v2/backend/app/quant_studio/strategy_registry.py`、`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：合法 Python 事件驱动策略端到端跑通并产生精确成交；试图读取 `T+1` 未来行情的策略在受控 `DataAPI` 层直接抛 `LookAheadViolationError`；参数网格 4×4 扫描正确记录 `N_trials += 16` 且热力矩阵无缺失。

---

### 包 Q3C · Lite-Barra 8 风格深度归因、CPCV/PBO 与压力测试套件

**目标**：交付学术界与机构级防过拟合审计与多因子收益/风险归因拆解。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/attribution_barra.py`（复用 Q3A 每日 WLS 因子收益率与暴露度，将组合相对基准的超额收益按日分解为：`市场 Beta + 申万一级行业 + 8 大风格因子 + 特质选股 Alpha`，支持区间复利链接 [Carino/Geometric Linking] 与每日主动暴露曲线）
  - `v2/backend/app/quant_studio/overfit_cpcv.py`（实现 **Combinatorial Purged Cross-Validation (CPCV)**：`N` 组切分选 `k` 组测试 + Purge 重叠标签清除 + Embargo 隔离期，输出多条样本外净值路径分布与 **PBO 回测过拟合概率**；配套 stationary/circular Block Bootstrap 夏普与收益置信区间）
  - `v2/backend/app/quant_studio/stress_test.py`（基于可用数据跨度自动匹配历史危机窗口 + 按 Serendipity 市场环境温度计 5 种状态做组合抗压回撤与胜率切片；受 Sample-Adequacy Guard 控制，缺失的历史危机窗口显式标 `data_not_covered` 绝不捏造）
  - `v2/backend/tests/core/test_quant_barra_cpcv_q3c.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：Lite-Barra 归因分解项总和与组合超额收益误差 `< 1e-4`；故意纯做多小市值（`style_size` 暴露 `-2σ`）的测试组合能被精确识别出主要收益来自 `Size` 风格而非特质 Alpha；CPCV 路径数等于组合数 `C(N, k)` 且严格无训练/测试重叠日；短样本（225 日）正确返回 `short_sample_prototype` 警示与历史危机窗口 `data_not_covered`。

---

### 包 Q3D · 盘后模拟盘（Paper Trading）、执行偏差监控与主客观/Obsidian 闭环

**目标**：把通过审核的策略版本送入盘后样本外持续跟踪，并打通 Obsidian 沉淀与主观翼只读参考卡片。

**目标新增与修改文件**：
- 后端修改：`v2/db/schema_app_core.sql`（幂等追加 4 张表：`quant_paper_portfolio_v1`、`quant_paper_nav_v1`、`quant_paper_position_v1`、`quant_paper_order_v1`）
- 后端新增：
  - `v2/backend/app/quant_studio/paper_trading.py`（一键部署冻结策略版本为独立模拟组合；手动点击「推进记账」时，读取最新已更新的 PIT 面板——按当日真实开盘/VWAP 撮合前一日待执行建议调仓单、刷新模拟净值与持仓、生成最新收盘后的明日建议调仓清单；按同一时间窗口重算理论回测净值并输出 **Implementation Shortfall 执行偏差曲线**）
  - `v2/backend/app/quant_studio/subjective_bridge.py`（向主观个股研究与工作台提供**只读**因子分位、风格暴露与模拟盘持仓摘要接口，严格不触碰主观评分表）
  - `v2/backend/tests/core/test_quant_paper_trading_q3d.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：连续 5 个交易日手动推进记账幂等（重复推进同一交易日 0 重复记账）、受涨跌停阻断的次日模拟单准确记入未成交原因、Implementation Shortfall 精确计算；主观桥接接口全程只读且 `stock_fact_rule_v3` 总分零变化。

---

### 包 Q3E · `/?view=quant` Tab 5–6、Obsidian 卡片导出与全 6 Tab 总验收（`v2.5-quant-pro`）

**目标**：点亮「量化工作坊」最后两个工作台，并在前端补齐组合优化配置、Python 策略编辑器与纯剪贴板 Obsidian 研报卡片导出。

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/features/quant/AttributionAndOverfitTab.tsx`（Tab 5：Sample-Adequacy Guard 提示条、CPCV 样本外路径分布与 PBO 仪表盘、Lite-Barra 8 风格暴露与收益分解 SVG 堆叠图、二维参数敏感性热力图、Block Bootstrap 与市场状态抗压卡片）
  - `v2/frontend/src/features/quant/PaperTradingTab.tsx`（Tab 6：在跑模拟组合卡片、一键「推进当日记账」按钮、明日建议调仓清单表格、回测 vs 模拟盘执行偏差 SVG 双曲线、一键复制 Obsidian Markdown 卡片）
  - `v2/frontend/src/utils/quantObsidianCard.ts`（纯前端剪贴板生成因子检验报告、策略档案卡、模拟盘月报 Markdown，零写盘）
- 前端修改：
  - `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`（增配 CVXPY 约束面板、Black-Litterman 主观观点选择器、Python 事件驱动策略编辑器与 `.py` 上传）
  - `v2/frontend/src/features/quant/QuantStudioView.tsx`、`v2/frontend/src/api/quant.ts`、`v2/frontend/src/styles/quant.css`
  - 个股/工作台只读挂载「量化因子分位与风格参考」折叠卡片（不改动主评分）
- 文档同步：[02-data-layer-and-apis.md](../02-data-layer-and-apis.md)、[05-status-and-gaps.md](../05-status-and-gaps.md)，并新建 `modules/09-quant-studio.md`（随 Q3 全 6 Tab 闭环建档）

**总验收判据（`v2.5-quant-pro`）**：
1. 后端 `pytest -m core` 全绿，前端 `tsc -b && vite build` 零错误且主包 `index-*.js < 500 KB`；
2. 隔离双库双主题浏览器验收覆盖全部 **6 个 Tab**（因子注册 → 单因子检验 → 策略构建含 CVXPY/BL/Python SDK → 回测对比 → Lite-Barra/CPCV/热力图 → 盘后模拟盘推进记账 + Obsidian 复制），全站 0 5xx、0 控制台错、0 外部请求、0 LLM 调用、0 写盘 `D:/个人知识库`；
3. 清理 `_tmp/`，在 `main` 创建附注里程碑标签 **`v2.5-quant-pro`**。

---

## 四、回滚规范

- 每包独立原子提交；`quant_paper_*` 表为独立增量表，零影响既有主观与 Q1–Q2 表；
- 若某次 CVXPY 求解出现数值不稳定，可按策略级别一键切回 Q2 规则权重或 `scipy` 求解后端，不影响既有回测与模拟盘历史记录。
