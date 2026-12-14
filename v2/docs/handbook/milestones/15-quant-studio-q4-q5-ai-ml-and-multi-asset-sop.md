# 15 · 量化工作坊 Q4–Q5 施工 SOP：金融 AI/GPU 建模与多频多资产插件（包 Q4A–Q5D）

> **状态**：待启施工 SOP（第五阶段第三程，承接 [12 · 量化工作坊蓝图与可行性](12-quant-studio-blueprint-and-feasibility.md) 之 Phase Q4 + Phase Q5 联程；前置基线 [14 · Q3 SOP](14-quant-studio-q3-optimization-attribution-and-paper-sop.md) 收口标签 `v2.5-quant-pro`）  
> **负责范围**：在不重构 Q1–Q3 核心底座的前提下，扩展两套前沿研究域——**Phase Q4（防泄漏表格金融 ML、本机 RTX 5060 CUDA 深度学习与产业链 GAT、受限 GP 符号回归挖因子、Multi-Pod 多策略组合管理）** 与 **Phase Q5（分钟/逐笔日内聚合微观结构因子、Event Study 事件研究 CAR 专项、ETF/可转债/股指期货对冲与期权 IV 择时插件）**（包 `Q4A–Q4D` + `Q5A–Q5D`，收口打标 **`v2.6-quant-frontier`**）。  
> **本文权威定义**：分包动作、防泄漏金融 ML/GPU 纪律、Q5 实证数据口径边界（含 `cn_tick` 无 L2 盘口约束）、人工授权关口（QG6–QG7）、硬验收判据与回滚规范；**本 SOP 绝不记录动态执行流水**，所有实测回执统一写入 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[04 决议录](../04-decisions-and-glossary.md)（ADR-01~ADR-19）及 [06 运行与红线](../06-operations-and-guardrails.md) 并行有效。

---

## 一、总体目标、分包全景与前置条件

### 1.1 分包总览（8 包 · 推荐拆 2–3 个 `/goal` 阶段推进）

| 推荐阶段 | 包号 | 核心主题 | 交付终态摘要 | 依赖前置 |
| :--- | :--- | :--- | :--- | :--- |
| **阶段 1**（AI/ML 与 Multi-Pod） | **Q4A** | **防泄漏滚动金融 ML 引擎 + SHAP 漂移归因** | 宿主 Python 补装 `lightgbm`+`shap`（复用已装 `scikit-learn 1.9.1`）；强制 Rolling/Expanding + **Purged & Embargoed CV**（杜绝随机 K-Fold）；支持 Ridge/Lasso/ElasticNet 与 LightGBM（回归/分类/**LambdaRank 排序目标 / 自定义 IC Loss**）+ SHAP 特征贡献时间漂移监控 | `v2.5-quant-pro` |
| **阶段 1** | **Q4B** | **RTX 5060 CUDA 深度学习轨道（含产业链 GAT）** | 直接复用宿主已装 `torch 2.13.0+cu130` 与本机 `RTX 5060 8 GB`；实现防泄漏滚动训练器（显存安全上限 6 GB、混合精度 AMP、断点续训），支持 **MLP / GRU / Transformer** 时序截面模型及**读取 Serendipity 产业链有向图的 GAT 图注意力网络** | Q4A |
| **阶段 1** | **Q4C** | **受限 GP 符号回归自动挖因子 + Multi-Pod 多策略组合** | 基于 Q1B DSL 安全算子空间实现遗传规划（GP）低相关正交因子搜索（强制串过「未来函数安检门 + 现有库去重 + 样本外检验」入候选审核队列）；落地 **Multi-Pod（Strategy-of-Strategies）**子策略相关性矩阵、动态风险预算分配与组合级最大回撤阶梯减仓 | Q4A |
| **阶段 1** | **Q4D** | **Q4 前端 AI 模型工坊与 Multi-Pod 集成验收** | 在 `StrategyBuilderTab` / `FactorRegistryTab` 扩展 AI 模型训练抽屉（含 GPU 状态/显存监控、SHAP 漂移图、样本跨度门禁强拦截提示）、GP 候选审阅队列与 Multi-Pod 组合配置 | Q4B + Q4C |
| **阶段 2**（多频、事件与多资产插件） | **Q5A** | **分钟/逐笔日内聚合微观结构因子插件（`1m_to_1d`）** | 基于 Q1A `DataPanelProvider` 新增 `MinuteTickAggregator` 直读 `stocks_1m/5m` 与 `cn_tick`（严格按 `code,trade_date,seq` 排序、剔除 `bs=8` 竞价零量行、仅基于 `bs` 计算主买/主卖成交失衡而非盘口 OFI），借助宿主已装 `numba 0.65.1` 产出日频聚合因子无缝接入 Q1–Q3 | `v2.5-quant-pro` |
| **阶段 2** | **Q5B** | **事件研究专项工作台（Event Study / CAR）与事件驱动策略** | 直连 `imai_events`、`cn_earnings`、`cn_equity_events`、`cn_lhb` 与 Serendipity 冻结新闻轻导航（严守 `available_date`/`disclosure_date`）；计算事件窗口 `[-10, +20]` **CAR 累计异常收益曲线与置信带**，并提供事件驱动策略注册模板 | Q5A |
| **阶段 2** | **Q5C** | **ETF / 可转债 / 股指期货对冲与期权 IV 择时插件** | 按 Q1A `ExecutionModel` 契约挂载 `ETFExecutionModel`（`cn_etf_1d/nav/pcf`，免印花税）、`CBExecutionModel`（`cn_cb_1d` 可转债双低）与 `FuturesExecutionModel`（`cn_futures_1d/aux/spot_basis` IF/IC/IM/IH 保证金、展期成本与多头组合市场中性对冲），新增 `cn_opt_*` 期权 IV 择时信号 | Q5A |
| **阶段 2** | **Q5D** | **Q5 前端扩展视图与 Q4–Q5 总验收打标（`v2.6-quant-frontier`）** | 在 `SingleFactorLabTab` 集成 Event Study (CAR) 子模式，在 `StrategyBuilderTab`/`BacktestLabTab` 挂载多资产与期货对冲开关；全量回归 + 隔离双主题验收 + 打标 **`v2.6-quant-frontier`** | Q4D + Q5B + Q5C |

### 1.2 Q4–Q5 专属红线与纪律
1. **短样本防过拟合铁律（[ADR-19](../04-decisions-and-glossary.md)）**：
   - 在仅 225 个交易日（1 年）的数据条件下，Q4 机器学习、深度学习与 GP 挖因子**仅允许在 `prototype_pipeline_check` 模式下联调代码链路与显存稳定**，产出模型强制标 `not_for_live_paper` 且禁止一键部署至盘后模拟盘；
   - 待用户通过 QDC 下载器补齐 **≥ 3–5 年历史日频年卷** 并刷新 `quant_lake/pit_panels/` 后，Sample-Adequacy Guard 自动解锁正式跨周期训练与模拟盘部署资格。
2. **防信息泄漏金融 ML 铁律（《AFML》标准）**：
   - 严禁对任何金融面板使用 `sklearn.model_selection.KFold(shuffle=True)`；
   - 必须通过统一 `PurgedEmbargoSplitter` 按时间严格切分，清除跨界预测持有期 `H` 重叠样本并加隔离期 `embargo_days ≥ H`，预处理标准化参数（均值/方差/分位数）必须严格仅在训练集拟合再应用到验证/测试集。
3. **本机 GPU 资源安全红线**：
   - `torch` 训练任务必须在独立工作进程运行，限制单任务最大 GPU 显存占用（默认 `≤ 6.0 GB`，给 Windows 桌面与浏览器留足 2 GB 余量），支持前端取消任务并立即释放 `torch.cuda.empty_cache()`。
4. **`cn_tick` 与衍生品口径诚实红线（[ADR-04](../04-decisions-and-glossary.md) / [ADR-19](../04-decisions-and-glossary.md)）**：
   - `cn_tick` 严格遵循《数据字典》：读前必按 `(code, trade_date, seq)` 排序、剔除 `bs=8` 竞价撮合零量行、`volume` 单位为手（×100 为股）、`0` 为主买 / `1` 为主卖、**绝不伪造五档盘口价差或委托簿 OFI**；
   - 期货主连移仓换月必须按 `cn_futures_1m/main_map` 或 `cn_futures_1d/bars` 真实合约切换并扣除换月基差与保证金占用，不得拿未复权主连直接算收益。

---

## 二、人工授权关口（QG6 – QG7）

| 关口 | 涉及包 | 需用户明确确认事项 | 默认安全行为（未获批时） |
| :--- | :--- | :--- | :--- |
| **QG6 · 宿主环境增量装包（`lightgbm` / `shap`）** | Q4A | 在宿主 Python `C:\veighna_studio\python.exe` 安装 `lightgbm` 与 `shap`（可选 `xgboost`/`catboost`）；`torch 2.13.0+cu130`、`scikit-learn 1.9.1`、`numba 0.65.1` 均已就绪无需重装 | 未获批前仅使用已装 `scikit-learn` 线性正则模型验证管道 |
| **QG7 · 多年度历史年卷补拉与总验收打标 `v2.6-quant-frontier`** | Q4/Q5D | 若需解锁 Q4 正式跨周期 ML/DL 实证评估，由用户自行通过 QDC 下载器补拉 2018–2025 日频核心 Parquet 至 `D:\数据\QDCData` 并执行 `pit_builder` 增量刷新；收口后打标 `v2.6-quant-frontier` | 225 天现有卷下全部以 `short_sample_prototype` 模式完成代码/GPU 联调与验收 |

---

## 三、分包施工细则（包 Q4A – 包 Q5D）

### 包 Q4A · 防泄漏滚动表格金融 ML 引擎与 SHAP 归因

**目标**：交付符合学术顶刊与买方实操标准的滚动机器学习多因子合成引擎。

**目标新增与修改文件**：
- 后端修改：`v2/db/schema_app_core.sql`（幂等追加 `quant_ml_model_v1`、`quant_ml_train_run_v1`）
- 后端新增：
  - `v2/backend/app/quant_studio/ml_splitter.py`（实现严格 `PurgedEmbargoSplitter` 与 `RollingWindowTrainer`；内建静态与运行时泄漏守卫，断言 `max(train_label_end_day) < min(val_signal_day)`）
  - `v2/backend/app/quant_studio/ml_tabular.py`（支持 Ridge / Lasso / ElasticNet 与 LightGBM[Regression / Binary / **LambdaRank 横截面排序** / 自定义 RankIC 评估早停]，特征矩阵直接拼接 `quant_lake/factors/` 缓存，预测打分输出为标准因子面板存入 `quant_lake/models/<id>/<ver>/pred.parquet` 并可注册为合成因子）
  - `v2/backend/app/quant_studio/ml_shap.py`（基于 `TreeExplainer`/`LinearExplainer` 计算各滚动窗口的 SHAP 特征贡献度与时间漂移曲线）
  - `v2/backend/tests/core/test_quant_ml_tabular_q4a.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：`PurgedEmbargoSplitter` 对持有期 `H=5`、隔离期 `E=5` 严格消除所有跨边界标签重叠；验证集标准化仅使用训练集统计量；合成非线性数据上 LightGBM LambdaRank 样本外 RankIC 显著高于随机基线，SHAP 正确识别真实信号特征与纯噪声特征。

---

### 包 Q4B · RTX 5060 CUDA 深度学习轨道（MLP / GRU / Transformer / 产业链 GAT）

**目标**：充分释放本机 `RTX 5060 8 GB` 算力，并把 Serendipity 独有的产业链有向图升级为可训练的图注意力网络（GAT）。

**目标新增文件**：
- `v2/backend/app/quant_studio/dl_worker.py`（独立子进程 PyTorch CUDA 训练执行器：自动检测 `torch.cuda.is_available()`、应用 `torch.cuda.set_per_process_memory_fraction` 限流、支持 AMP 混合精度、每 epoch 落盘指标与 checkpoint、支持安全中止信号并清理显存）
- `v2/backend/app/quant_studio/dl_models.py`（标准轻量横截面模型族：
  - `CrossSectionMLP`（残差层 + LayerNorm + Dropout）；
  - `StockSeqGRU` / `StockSeqTransformer`（过去 `L=20` 日量价/因子序列编码）；
  - **`IndustryChainGAT`**（纯 PyTorch 实现轻量双层图注意力网络，无需笨重外部图编译包：直接读取 `serendipity_app.sqlite` 发布版产业链有向边 + 个股映射构建稀疏邻接矩阵，沿产业链上下游做特征消息传递，并输出可解释的邻居注意力权重！））
- `v2/backend/app/quant_studio/dl_trainer.py`（复用 Q4A `PurgedEmbargoSplitter`，支持 IC Loss / Cosine Rank Loss，输出预测打分 Parquet 无缝接入 Q2–Q3 组合优化与回测）
- `v2/backend/tests/core/test_quant_dl_models_q4b.py`（CPU/CUDA 双模单测，确保无 GPU 环境下核心单测也可快速稳定运行）

**验收判据**：
- CPU 迷你张量单测验证 4 种网络前向/反向传播、IC Loss 下降、`IndustryChainGAT` 在产业链边为空时优雅退化为自环注意力；
- 本机 RTX 5060 实测跑通 1 轮 `StockSeqGRU` + `IndustryChainGAT` 端到端冒烟训练，峰值显存 `< 4 GB`、结束后显存归零释放。

---

### 包 Q4C · 受限 GP 符号回归自动挖因子与 Multi-Pod 多策略组合

**目标**：交付可控防过拟合的符号因子探索工具，以及实盘级多策略风险预算组合管理。

**目标新增与修改文件**：
- 后端修改：`v2/db/schema_app_core.sql`（幂等追加 `quant_gp_job_v1`、`quant_multipod_v1`）
- 后端新增：
  - `v2/backend/app/quant_studio/gp_miner.py`（基于 Q1B `dsl_engine` 60+ 算子树的受限深度遗传规划搜索器：适应度函数采用「训练集 RankICIR − 复杂度惩罚 − 与现有因子库最大相关度惩罚」，每轮搜索结束后自动过 Q1B 未来函数安检门与样本外留出集校验，结果进入 `candidate` 队列供人工审核转正，严禁自动转正）
  - `v2/backend/app/quant_studio/multi_pod.py`（将 2–10 个独立策略/运行合成 Multi-Pod 组合：计算子策略日超额收益相关性矩阵、支持固定权重 / 逆波动率 / 风险平价 / 最大分散化分配、支持**组合级最大回撤阶梯减仓**与合并资金暴露统计）
  - `v2/backend/tests/core/test_quant_gp_multipod_q4c.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：GP 挖掘在受限树深 `<= 4` 下产出合法可复现 DSL 表达式并自动过滤高相关重复因子；Multi-Pod 组合合并净值、子策略相关性矩阵与回撤阶梯减仓触发点精确无误。

---

### 包 Q4D · Q4 前端 AI 模型工坊、GP 候选审阅与 Multi-Pod 验收

**目标**：将 Q4 能力平滑整合进既有 6 Tab 信息架构（不新增冗余顶级 Tab 破坏简洁度）。

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/features/quant/MlModelDrawer.tsx`（在 `StrategyBuilderTab` 内呼出：配置滚动窗口/Purged+Embargo 参数、选模型[Ridge/LightGBM/MLP/GRU/Transformer/产业链GAT]、显示 RTX 5060 GPU 状态与显存、渲染 SHAP 特征漂移 SVG 图与样本门禁强提示）
  - `v2/frontend/src/features/quant/GpCandidatesPanel.tsx`（在 `FactorRegistryTab` 内审阅 GP 候选表达式、相关性与样本外指标，一键采纳或丢弃）
  - `v2/frontend/src/features/quant/MultiPodPanel.tsx`（在 `StrategyBuilderTab` 内配置多策略风险预算与查看子策略相关性热力图）
- 前端修改：`v2/frontend/src/api/quant.ts`、`v2/frontend/src/styles/quant.css`

**验收判据**：`tsc -b && vite build` 零错误且主包 `< 500 KB`；隔离双主题浏览器完整验证 AI 抽屉、GP 候选队列与 Multi-Pod 组合视图。

---

### 包 Q5A · 分钟/逐笔日内聚合微观结构因子插件（`1m_to_1d`）

**目标**：在不把几十 GB 高频数据搬进 SQLite 的前提下，按日流式流处理 `stocks_1m/5m` 与 `cn_tick` 生成高质量日频微观结构因子。

**目标新增文件**：
- `v2/backend/app/quant_studio/intraday_aggregator.py`（按 Q1A `DataPanelProvider` 契约注册 `1m`/`5m`/`tick` 加载器，严格按月/日分卷逐日流式聚合控制内存 `< 2 GB`；借助 DuckDB + `numba 0.65.1` 预置 10 个经典学术日内聚合因子：尾盘 30 分钟动量、开盘 30 分钟收益、分钟收益偏度与峰度、上下行波动率比、分钟量价相关性、以及基于 `cn_tick`[排序 + 剔除 `bs=8` + `volume*100`] 的主买/主卖成交失衡占比、大单净主买比与成交笔均规模；输出标准 `(trade_day, instrument_id, value)` Parquet 直接注册进 Q1 因子库！）
- `v2/backend/tests/core/test_quant_intraday_q5a.py`

**验收判据**：
- 合成乱序 Tick 含 `bs=8` 零量行与 `09:25` 集合竞价 `bs=2` 行的单测精确验证：排序正确、`bs=8` 严格剔除、主买(`0`)/主卖(`1`)方向无反转、`volume` 乘以 100 精确折算成交额；
- 对真实 `D:\数据\QDCData\stocks_5m` 与 `cn_tick` 单月分卷做只读流式聚合冒烟，峰值内存 `< 2 GB`。

---

### 包 Q5B · 事件研究专项工作台（Event Study / CAR）与事件驱动策略

**目标**：把 A 股强 Alpha 的离散脉冲事件（财报超预期/业绩预告修正、回购/大股东增减持、龙虎榜席位、Serendipity 冻结新闻轻导航）纳入标准计量检验与回测。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/event_study.py`（对接 `imai_events`、`cn_earnings`、`cn_equity_events`、`cn_lhb` 与 `serendipity_app.sqlite` 冻结新闻事件流，严格以 `available_date` / `disclosure_date` 作为事件日 `t=0`；支持市场调整模型与 CAPM 残差模型计算事件窗口 `[-10, +20]` 的平均异常收益 AAR、**累计异常收益 CAR 曲线**、跨截面 t 检验与 95% 置信带、按事件子类型与市场温度计分组对比）
  - `v2/backend/app/quant_studio/event_strategy.py`（实现 `StrategyContract` 的事件驱动声明式模板：事件触发过滤 → 次日开盘建仓 → 持有 `N` 个交易日或止盈止损离场 → 等权/上限仓位资金池管理，直接复用 Q2 `AStockExecutionModel` 撮合）
  - `v2/backend/tests/core/test_quant_event_study_q5b.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：盘后公告事件最早在 `T+1` 建仓（零盘中穿越）；合成事件窗口 CAR 曲线与手工解析解误差 `< 1e-6`；事件驱动策略在 `AStockExecutionModel` 下严格受涨停买不进与 T+1 约束。

---

### 包 Q5C · ETF / 可转债 / 股指期货对冲与期权 IV 择时插件

**目标**：验证并兑现 Q1 预留的 `ExecutionModel` 多资产插拔能力，实现股指期货对冲市场中性组合与跨资产轮动回测。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/execution_multi_asset.py`（按 `asset_class` 实现三大规则器：
    - `ETFExecutionModel`：直连 `cn_etf_1d`/`cn_etf_adj`/`cn_etf_nav`，免印花税、支持跨境/债券 ETF T+0 标记与 ETF 轮动策略；
    - `CBExecutionModel`：直连 `cn_cb_1d`/`cn_cb_adj`，T+0、免印花税、按张交易（10 张/手），支持可转债双低轮动；
    - `FuturesExecutionModel`：直连 `cn_futures_1d/bars`、`cn_futures_1m/main_map`、`cn_futures_aux/settle_unified` & `contract`、`cn_spot_basis`，支持 IF/IC/IM/IH 真实合约乘数、保证金冻结与每日盯市盈亏、按主力切换日真实移仓换月与基差成本核算，支持挂接至任意股票多头策略构建 **股票多头 + 股指期货空头市场中性对冲组合**！）
  - `v2/backend/app/quant_studio/options_iv_timing.py`（读取 `cn_opt_etf_1d` / `cn_opt_index_1d` 计算平值隐含波动率 IV 期限结构与历史分位，注册为宏观择时序列因子供策略仓位缩放器调用）
  - `v2/backend/tests/core/test_quant_multi_asset_q5c.py`
- 后端修改：`v2/backend/app/quant_studio/backtest_event.py`（支持多资产混合账户与期货保证金盯市结算）、`v2/backend/app/api/quant_studio.py`

**验收判据**：
- 单测验证：ETF 交易印花税严格为 0；可转债支持 T+0；股指期货空头按 `Beta × 组合市值 / (合约价 × 乘数)` 动态计算对冲手数，保证金冻结准确、换月日真实结算展期基差、组合净 Beta 显著收敛至 `0 ± 0.1`。

---

### 包 Q5D · Q5 前端集成与 Q4–Q5 总验收打标（`v2.6-quant-frontier`）

**目标**：在不增加主界面视觉负担的前提下，无缝呈现高频因子、Event Study (CAR) 与多资产对冲配置，完成量化工作坊全部 Q1–Q5 宏伟蓝图收口！

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/features/quant/EventStudyPanel.tsx`（在 `SingleFactorLabTab` 顶部提供「横截面因子检验 / 事件研究 CAR」双模式切换，SVG 渲染 `[-10, +20]` CAR 曲线与置信带）
  - `v2/frontend/src/features/quant/HedgeAndAssetPanel.tsx`（在 `StrategyBuilderTab` 与 `BacktestLabTab` 挂载资产类型切换[A股/ETF/可转债]与「股指期货对冲开关（IF/IC/IM/IH + 对冲比例 + 贴水成本拆解）」）
- 前端修改：`v2/frontend/src/api/quant.ts`、`v2/frontend/src/styles/quant.css`、`v2/frontend/src/features/quant/*`
- 文档同步：[01-project-overview.md](../01-project-overview.md)、[02-data-layer-and-apis.md](../02-data-layer-and-apis.md)、[03-end-to-end-flows.md](../03-end-to-end-flows.md)、[05-status-and-gaps.md](../05-status-and-gaps.md)、[06-operations-and-guardrails.md](../06-operations-and-guardrails.md) 与 `modules/09-quant-studio.md`

**总验收判据（`v2.6-quant-frontier`）**：
1. 后端 `pytest -m core`（含全部 Q1–Q5 测试）全绿，0 `utcnow()` 告警；
2. 前端 `tsc -b && vite build` 零错误，主包 `index-*.js < 500 KB`；
3. 隔离双库 + 隔离 `quant_lake` 浏览器双主题总验收覆盖：AI 模型抽屉 + SHAP 漂移 + GP 候选审阅 + Multi-Pod 相关性 + `1m_to_1d` 高频聚合因子 + Event Study CAR 曲线 + ETF/可转债/股指期货对冲回测全通，0 5xx、0 控制台错、0 外部请求、0 LLM 调用；
4. 清理全部 `_tmp/`，在 `main` 创建附注里程碑标签 **`v2.6-quant-frontier`**。

---

## 四、回滚规范

- 每包独立原子提交；Q4 AI/DL 与 Q5 多资产插件全部以增量扩展表和独立模块挂载，任意模块回滚或关闭均**零影响 `v2.5-quant-pro` 日频多因子与盘后模拟盘核心主链**；
- 宿主 Python 增量安装的 `lightgbm`/`shap` 仅在 Q4 模块内按需导入（缺失时优雅返回能力未启用提示），不阻断主后端 `8703` 启动。
