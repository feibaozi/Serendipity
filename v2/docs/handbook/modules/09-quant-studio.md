# M9 · 独立量化工作坊（`/?view=quant`）设计、契约与边界

> **定位**：Serendipity OS 6 大主战区第 5 入口「量化工作坊」（`/?view=quant`，ADR-16），与主观研究翼双向解耦、单向清晰融合（ADR-05），承载多因子研究（内置 **26 个开箱 PIT 因子**：8 大 Lite-Barra 风格 + **6 个 Serendipity 独门因子** + **12 个全正向经典预制 PIT 因子 `classic_*`**，覆盖质量/红利/估值/低波/反转/拥挤/景气/成长/筹码，前后端统一 `维度 · 短中文名` 与 `↑越大越买`/`↓越小越买` 方向标识，并具备 **`QF1–QF6` 四类因子角色分层 + 0-LLM 入库固化体检档案与 PIT 水印检测**；**`E7` 高频微观结构 6 特征日频蒸馏与 `cn_factor_daily` 183 维防换皮正交照妖镜**；以及 **`QD1–QD4` 一键单因子 6 组黄金对照体检与全库因子一键赛马**，`quant_studio.py` 共 **`102`** 路由）、声明式（含排座次与通用 PIT `factor_gates` 排雷闸门双槽分流、4 分组策略版本库含「⭐ 成熟精选」/角色备注徽章与 Multi-Pod 自动入库、因子/策略/Multi-Pod 三道护栏安全物理删除）与 Python SDK 策略构建、向量化/A股高保真双引擎回测（含 **`AE1–AE5` A 股 10 年历史剧本档案馆、Adaptive Verdict v2 双轨客观评价与反向剧本选将/定向区间回测**）、Lite-Barra 8 风格风险与归因、CPCV/PBO/DSR 防过拟合审计、手工盘后模拟盘、Q4 防泄漏金融 ML/RTX 5060 CUDA DL/GP/Multi-Pod、Q5 分钟逐笔微观结构/Event Study CAR/多资产对冲与期权 IV 择时，以及 Q6 + `QF3/QF5` 受控 LLM 量化全链路副驾、本地 RTX 5060 零费用金融文本 NLP 因子工厂与前沿因果数值 AI 全栈能力。  
> **阅读边界**：本文为静态架构与接口契约页；实时测试数据、构建体积与施工流水仅记录于 [05-status-and-gaps.md](../05-status-and-gaps.md)；后续改良与拓展构想暂存于 [backlog/quant-studio.md](../backlog/quant-studio.md)。

---

## 一、模块架构与数据流

```mermaid
flowchart LR
    QDC["D:/数据/QDCData (只读)"] -->|DuckDB ASOF JOIN| PIT["quant_lake/pit_panels/*.parquet"]
    APP["serendipity_app.sqlite (20 张 quant_* 表)"] -.->|只读桥接| PIT
    PIT --> F5["Tab 1-2 · 5 入口因子库与单因子检验<br/>QDC 414+ / DSL 60+ / Python 子进程 / Parquet / Serendipity"]
    F5 -->|不可变 SHA-256 + 未来函数安检门| ST["Tab 3 · 策略构建器与血缘 DAG<br/>声明式 / CVXPY MVO / HRP / Black-Litterman / Python SDK"]
    ST -->|TargetIntent| BT["Tab 4 · 双引擎回测实验室<br/>Vectorized / AStockExecutionModel (T+1/涨跌停/分红/冲击)"]
    BT -->|Parquet 落盘 runs/| OV["Tab 5 · 防过拟合与深度归因<br/>Trial Counter·DSR / Brinson / Lite-Barra / CPCV·PBO / 2D 热力图 / 压力测试"]
    ST -->|冻结版本部署| PT["Tab 6 · 盘后模拟盘 (手工 EOD)<br/>Implementation Shortfall + 明日建议单 + Obsidian 纯剪贴板"]
    F5 -.->|ADR-05 只读风格分位卡| SUBJ["主观翼个股研究 (零修改总分)"]
```

---

## 二、核心目录与后端模块清单（`v2/backend/app/quant_studio/`）

| 层级 | 核心模块 | 职责与核心不变量 |
|---|---|---|
| **底座与 4 套抽象契约** | `config.py`, `contracts.py`, `pit_builder.py`, `data_provider.py` | 4 套前向兼容契约（`DataPanelProvider`, `FactorSpec`, `StrategyContract`/`TargetIntent`, `ExecutionModel`）；DuckDB `ASOF JOIN`（财报 `notice_date <= trade_day`、一致预期 `visible_from <= trade_day`、申万历史行业、宽基成分 `month_end_ffill`） |
| **5 入口因子中心与检验** | `factor_catalog_qdc.py`, `dsl_engine.py`, `python_runner.py`, `external_import.py`, `serendipity_factors.py`, `factor_auditor.py`, `factor_registry.py`, `factor_dossier.py`, `preprocessing.py`, `factor_evaluator.py`, `factor_diagnostic.py` | 414+ QDC 原生基准 + 8 大 Lite-Barra 风格 + 12 全正向经典预制 PIT 因子（`classic_*`，通过 `POST /factors/seed-lite-barra?scope=classic\|all` 幂等物化）；60+ 算子零 `eval()` DSL；Python 独立子进程 + AST 预检 + 超时/内存熔断；截断微扰未来函数检测（`max_abs_diff > 1e-9` 红牌拦截）；`factor_dossier.py`（`QF1`，四类角色 `ranking_alpha`/`screening_filter`/`risk_style`/`thematic_overlay` 确定性判定、入库自动 0-LLM 固化体检档案至 `audit_report_json["intake_dossier"]`、PIT 水印过期检测、人工改标防覆盖与共享面板批量刷新）；OLS 行业/市值/风格中性化、Newey-West HAC、分层净值与成本衰减；`factor_diagnostic.py`（`QD1`，只读共享 PIT 面板 + FWL 向量化中性化 + 6 组黄金对照 + 6 周期自动寻峰 + 全库因子赛马与内存相关性矩阵） |
| **多因子、优化器与策略 SDK** | `strategy_capabilities.py`, `factor_combiner.py`, `declarative_strategy.py`, `timing_overlays.py`, `strategy_registry.py`, `risk_model_lite_barra.py`, `optimizer_cvxpy.py`, `optimizer_hrp.py`, `black_litterman.py`, `strategy_sdk.py` | **策略多态能力单一事实源 `strategy_capabilities.py`**：在不改 SQLite `CHECK` 约束下确定性归一化 5 种规范形态（`declarative_stock` / `multi_pod` / `multi_asset_etf` / `futures_hedge` / `python_event`）并随 `/strategies*` 与 `/backtests*` 统一透出 `capabilities`，驱动统一回测直跑（含 `multi_asset_etf` 剧本定向区间）、统一信号预览与单股归因 422 语义守卫；因果滚动 IC/ICIR（`<= T` 零前视）、对称/施密特正交、Rank Buffer 降换手；**`QF2` 通用 PIT 因子底部淘汰排雷闸门 `factor_gates`**（在 `hard_filters` 后、`combine_factors` 前严格 `<= t` 截面剔除尾部并纳入血缘 `upstream_factors_json`，截断微扰 `< 1e-12`）；PIT 新国九条硬过滤/申万行业硬上限/两阶段行业→龙头选股/空仓月；5 合 1 严格因果择时外挂（温度计 / 因果 HMM / 成交量加权右偏 RSRS / 全市场 MA20 宽度 / 宏观 ERP 分位）；Lite-Barra WLS + CVXPY MVO / HRP / Risk Parity / Black-Litterman；Python 事件驱动 SDK（`LookAheadViolationError` 防未来） |
| **双引擎回测、自适应评价与剧本库** | `backtest_vectorized.py`, `execution_astock.py`, `backtest_event.py`, `regime_archive.py`, `adaptive_eval.py`, `overfit_basic.py`, `attribution_brinson.py`, `capacity_analyzer.py`, `param_sweep.py`, `walk_forward.py`, `attribution_barra.py`, `overfit_cpcv.py`, `stress_test.py` | 向量化 + A 股高保真事件撮合（T+1、100 股整手、真实涨跌停与一字板拦截、停牌顺延、双层脏分红护栏、成分离池全市场补齐、个股固定止损/移动跟踪止盈/昨日涨停续持/闲置现金停泊、平方根冲击、最低 5 元佣金 + 印花税）；**`AE1–AE2` 历史剧本档案馆与自适应客观评价**：9 段权威主周期（`R01–R09`）+ 3 段压力/脉冲窗（`S01–S03`）+ QDC 实数四大宽基指纹 + `regime_archive_user.json` 原子笔记/自定义区间 + 反向选将榜 `rank_strategies_on_regime` + 同期基准对照/双窗切片/剧本通关单/精选组合 20% 混仓互补雷达（全只读 `writes_performed=False`、`llm_calls=0`）；不可删 `quant_trial_ledger_v1` + DSR + 2D 参数热力图 + Walk-Forward + Brinson/Barra + CPCV/PBO + 压力测试 |
| **盘后模拟盘与主观桥** | `paper_trading.py`, `subjective_bridge.py` | 手工 EOD 推进记账（同日严格幂等）、Implementation Shortfall 执行偏差跟踪、次日建议调仓单（附 20 日均额/占 ADV、TWAP/VWAP 拆单算法建议与预估冲击 bps）与持仓成本/最高价止损预警线（纯提示零自动下单）；向主观个股页提供只读 8 风格分位与模拟持仓参考 |
| **Q4 金融 ML / CUDA DL / GP / Multi-Pod** | `ml_splitter.py`, `ml_shap.py`, `ml_tabular.py`, `dl_models.py`, `dl_worker.py`, `dl_trainer.py`, `gp_miner.py`, `multi_pod.py` | `PurgedEmbargoSplitter` 零重叠防泄漏与训练集独占缩放；Ridge/Lasso/ElasticNet/LightGBM LambdaRank + SHAP 漂移；RTX 5060 独立子进程 AMP 训练（`<= 6 GB` 显存封顶）；安全 GP 符号挖掘；2–10 子策略 Multi-Pod（默认 `causal_monthly` 严格因果月末滚动协方差重平衡零前视 + 降仓避险计息 + 股票/ETF 轮动/期货对冲异构三轨合舱 + 动态权重演化轨迹 + 自动写入 `quant_backtest_run_v1` `bt_mp_*` 标准镜像并支持 Tab 4/Tab 5 CPCV 统一回测与防过拟合审计）；ADR-19 硬阻断 `< 250` 日短样本 ML 部署模拟盘 |
| **Q5 / E7 高频微观结构 / 183 维正交照妖镜 / 事件研究 / 多资产对冲** | `intraday_aggregator.py`, `microstructure_builder.py`, `factor_orthogonality.py`, `event_study.py`, `event_strategy.py`, `execution_multi_asset.py`, `options_iv_timing.py` | DuckDB 流式聚合 `stocks_1m` / `stocks_5m` / `cn_tick`（`< 2 GB` 峰值内存，严守时区无关 `epoch_ms + 8h`、剔除 `bs=8`/识别 `bs=2`/手×100/零伪造五档 OFI），增量蒸馏 6 组可解释高频转低频日频微观结构特征落 `quant_lake/microstructure/YYYY.parquet`；`factor_orthogonality.py` 只读直查 `cn_factor_daily` 全部 181 个数值因子列，计算向量化 Spearman Top 5 与 Top 3 截面 Rank-OLS 剥离前后 RankIC/ICIR/R²（透明玻璃箱、零黑箱评语）；Event Study `[-10, +20]` AAR/CAR；ETF 轮动（严格收盘定信号、T+1 次日开盘换仓零前视）/转债/全跨度多分区期货对冲执行模型与期权 ATM IV 择时 |
| **Q6 / QF3 受控 AI 副驾 / 本地 GPU NLP / 因果数值 AI** | `copilot_gateway.py`, `copilot_factor_dossier.py`, `copilot_strategy_architect.py`, `paper_to_factor.py`, `copilot_postmortem.py`, `copilot_bl_views.py`, `alpha_evolve.py`, `nlp_alpha_worker.py`, `nlp_alpha_factors.py`, `regime_hmm.py`, `dfl_portfolio.py`, `multipod_bandit.py` | 统一受控副驾网关（接入 DPAPI UI 凭证池，支持 5 供应商与节点主/备 402/429 自动切换，强制 `confirm_paid_llm=true` 否则 403、`slot_health` 脱敏回写、零迁移兼容 `quant_copilot_run_v1` `CHECK` 约束落库）；**`QF3` AI 因子档案师**（1–10 因子打包省 Token 并永久缓存 `audit_report_json["ai_memo"]`）与 **AI 策略架构师**（`< 8 KB` 固化档案与相关性摘要压缩，输出经 `DeclarativeStrategyConfig.model_validate` 白名单消毒的排座次+`factor_gates` 完整草案）；Paper-to-Factor 支持可选一条龙 `draft` 入库与 0-LLM 固化（绝不跳过人工标 `validated`）；`< 4 KB` 摘要投委会诊断同步输出结构化 `suggested_config_patch` 一键带入 Tab 3 生成新版策略；冻结 `article_navigation_v1` → BL 观点草案；Alpha-Evolve 精确记入 `quant_trial_ledger_v1`；本地 RTX 5060 + `Qwen3-Embedding-0.6B` 离线零费用另类因子；因果 HMM / DFL / Multi-Pod Bandit（全量受 ADR-19 短样本门禁守护） |

---

## 三、前端 6 大工作台、0-LLM 体检体系与安全红线

- **独立懒加载壳**：`v2/frontend/src/features/quant/QuantStudioView.tsx`（含 PIT 水位条 + ADR-19 `Sample-Adequacy Guard` 门禁条 + 跨 Tab 持久化至 `localStorage` 的「因子候选篮 Factor Cart」胶囊条），维持 **6 个顶级 Tab 零冗余**并保留全部高阶功能（不做基础/专家模式隐藏）：`FactorRegistryTab`（含四类角色筛选胶囊、行内人工改标、固化体检结论列与水印过期 `可刷新` 徽章、顶部批量 0-LLM 刷新与 1–10 因子 AI 打包写说明书抽屉、可展开缓存 AI 说明书卡，以及 `CopilotPaperFactorDrawer` 一条龙 `draft` 入库 / `AlphaEvolvePanel` / `NlpAlphaPanel`）、`SingleFactorLabTab`（选中因子默认秒读固化体检摘要卡与缓存 AI 说明书，内置 4 子模式：`⚡ 一键全维度体检`、`🏆 全因子一键赛马`、`🎛 高级自定义单因子` 及 `📊 相关性与事件研究`）、`StrategyBuilderTab`（接入 `<CopilotStrategyArchitectDrawer />` 一键载入表单、排座次槽自动采用固化实测方向、独立 `🛡️ 因子底部淘汰排雷闸门（factor_gates）` 槽、误放排雷因子一键移入闸门提示、策略版本库角色定位徽章与学习备注、以及承接 Tab 4/5 投委会诊断 `pendingAiTuningDraft` 变更对比预填生成新版策略 ID，绝不覆盖旧策略）、`BacktestLabTab`（顶部提供 `🔬 策略回测与体检` | `📚 A 股历史剧本库 & 剧本选将` 双子视图：正向集成 Adaptive Verdict v2 核心/卫星视角切换、全策略定向起止日与 `<BacktestAdaptiveEvalCard />`；反向集成 `<MarketRegimeArchivePanel />` QDC 指纹/笔记/自定义区间/全库策略选将榜/一键定向回测）、`AttributionAndOverfitTab`（含 2D 参数热力图扫描与投委会诊断一键带入 Tab 3 改版）与 `PaperTradingTab`（均挂载 `CopilotPostmortemCard`）。
- **纯前端 0-LLM 确定性双层体检体系**：
  - `quantVerdictEngine.ts` + `QuantVerdictBanner.tsx` + `QuantMetricHint.tsx` + `quantPresets.ts` + `factorDisplay.ts`（26 因子统一 `维度 · 短中文名` 与 `↑越大越买`/`↓越小越买` 展示元信息，策略构建器自动按因子注册方向预填并支持一键翻转）全部留在 `QuantStudioView` 懒加载分块内（零后端改动、零新增依赖、`llm_calls=0`）；
  - Tab 2（融合单因子 + 183 维正交留存/R²；其中 `style_*` / `classic_*` / `style_barra` / `qdc_native` / `paid_vendor` 传统基础与经典预制因子自动豁免「疑似换皮」红牌，正交指标标示 `⚪ 参考` 仅供多因子共线性排查）、Tab 4（Adaptive Verdict v2 四底线 + 核心/卫星双轨动态标尺，且单指标 KPI 徽章/警告标签与顶部横幅严格对齐同期基准相对门槛；查看精选旗舰 Multi-Pod 自身时互补雷达自动跳过其自有子腿并标示 `flagship_self` `👑 当前精选旗舰基准`）、Tab 5（融合 CPCV/PBO + Barra + Brinson + 参数高原）、Tab 6（融合执行偏差 Shortfall + 实测偏离 + 受阻单）顶部统一挂载红/黄/绿/灰综合体检结论卡，支持一键展开玻璃箱规则依据与完整三档参考阈值表；核心 KPI 卡片挂载内联状态灯与参考区间 `<MetricBenchmarkBadge />`（次级紧凑徽章带 `胜率` / `t值` 语义前缀），严格遵守 ADR-02（缺失/`null` 显式标灰绝不填 0）与 ADR-19（有效交易日 `< 250` 结论强制封顶黄色观察）；
  - **跨 Tab 流水线直通 + 后台任务接入 + `04` 双联动**：打通 Tab 2→3（`+ 加入策略候选篮` / `带入策略构建器`）、Tab 4→5（精准带入 `run_id` 送入归因体检）、Tab 5→6（预选 `strategy_id` 部署模拟盘）3 处断点；回测/2D 扫描/CPCV/ML 训练/NLP 构建统一接入 `useBackgroundTasks` 任务中心；Tab 4 持仓/成交与 Tab 6 持仓/明日建议调仓单支持点击单股直达 `04 个股验证` 及「批量带入 `04 多标的对比`」（自动将 `.XSHE`/`.XSHG`/`.XBSE`/`.XBEI`/`.BSE` 映射为 `.SZ`/`.SH`/`.BJ`，并支持 `←` 保活退回）。
- **全量 SVG 图表与前端防竞态基础设施**：所有量化 ECharts 实例强制传 `'svg'`（`SVGRenderer`），量化工作坊内容区 `0 <canvas>`，完整适配 `dark`/`light` 双主题与 `prefers-reduced-motion`；全站异步量化组件统一接入零依赖 `useLatestAsync.ts`（`useRequestGuard` 防过期响应覆盖），全面消费后端 `capabilities` 声明并在后端发生可降级异常时渲染透明 `degraded_warnings` 黄色告警条；核心 9 个后端计算模块受 AST 静态门禁守护（零无日志宽泛 `except Exception`、零单年 `2026*.parquet` 硬编码）。
- **五大硬红线**：
  1. **零自动下单与关闭后台调度**：模拟盘仅人工点击「推进今日记账」，严禁接实盘自动下单或开启 `scheduler_runtime_v2`；
  2. **ADR-05 单向融合**：Black-Litterman 主观观点草案强制人工勾选确认后方可入优化器；主观个股页挂载的 `StockQuantReferenceCard` 纯只读，绝不加减或覆盖 `stock_fact_rule_v3` 总分；
  3. **ADR-10 Obsidian 零自动写盘**：`quantObsidianCard.ts`（含投委会诊断段并入）仅纯前端剪贴板复制 Markdown，绝不写入 `D:/个人知识库`；
  4. **ADR-19 短样本诚实门禁**：有效交易日 `< 250` 强挂 `short_sample_prototype` 且阻断短样本 ML/DL/DFL 一键部署模拟盘，未覆盖历史危机显式标 `data_not_covered`；
  5. **ADR-20 副驾与因果红线**：绝不让 LLM 预测个股涨跌、绝不无人值守全自动上架模拟盘、所有付费写端点强制 `confirm_paid_llm=true`、HMM 仅用因果前向滤波 `P(S_t | x_{1:t})`。
