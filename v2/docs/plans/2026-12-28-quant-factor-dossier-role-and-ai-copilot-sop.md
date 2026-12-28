# 量化工作坊（`05`）因子角色分层、入库固化体检档案与 AI 全链路副驾闭环 SOP（`QF1–QF6`）

- **文档日期**：2026-12-28
- **基线提交**：`main`（`dceb9d0` 基线，已具备全站 `384` 活跃 `/api/v2` 路由、`89` 核心表、`304` 项核心单测、10 年 PIT 底座、26 个统一中文命名的已物化 PIT 内置因子、机构级回测严谨性与多资产组合升级 `QR1–QR6`）
- **需求来源**：2026-12-28 `/grill-me` 5 项共识——解决「因子排座次 vs 排雷用途不分」「每次查看都重跑体检、结论未随入库固化」「AI 仅停留在孤立问答、未接管因子档案解读→策略生成→回测一键改版闭环」三大核心体验瓶颈。
- **核心架构原则**：
  - **0 新增数据库表、0 正式库 DDL 迁移**：核心表严格维持 **`89`**；全部角色标签存于 `quant_factor_v1.source_metadata_json`，固化体检档案与 AI 说明书存于 `quant_factor_version_v1.audit_report_json`，AI 审计复用 `quant_copilot_run_v1`（通过 `sub_task` 兼容既有 `CHECK(task_type IN (...))` 约束，零破表、零迁移）；
  - **最小路由增量（+4 条）**：`quant_studio` 路由 `90 -> 94`，全站活跃 `/api/v2` 路由 **`384 -> 388`**（`QF1` +2 条至 `386`，`QF3` +2 条至 `388`，`sealed = 0`）；既有接口与历史策略 JSON 100% 向后兼容；
  - **严格 ADR-20 零静默付费与因果红线**：所有 0-LLM 体检与因子淘汰闸门 `llm_calls = 0` 且通过截断微扰零前视校验（`max_diff < 1e-12`）；所有 AI 端点必须显式传 `confirm_paid_llm = True`（否则 403），消费 `< 8 KB` 确定性统计摘要，绝不预测个股涨跌、绝不自动上架模拟盘；自动化单测与隔离浏览器验收全程使用 `mock_transport`（`llm_calls = 0`）。

---

## 一、五大设计支柱总览

| 支柱 | 核心能力 | 持久化与边界 |
| :---: | :--- | :--- |
| **1. 四类因子角色分层** | `ranking_alpha`（**排座次主攻**）/ `screening_filter`（**排雷过滤**）/ `risk_style`（**风格风险归因**）/ `thematic_overlay`（**专题辅助增量**）；0-LLM 体检后自动判定，支持用户人工改标 | 存于 `quant_factor_v1.source_metadata_json`（`usage_role` / `usage_role_source` / `usage_role_reason`） |
| **2. 入库即体检固化档案（Factor Dossier）** | 新因子入库自动执行 0-LLM 体检并固化 6 组黄金对照、自动寻峰最优周期 `best_horizon`、最适用股票池、实测有效方向 `empirical_direction`、覆盖率、中性化留存率与 183 维正交参考；绑定 `pit_panel_end_date` 水印，Tab 1/2/3 秒读零等待；PIT 数据更新后仅标 `可刷新`，由用户按需单条/批量刷新 | 存于 `quant_factor_version_v1.audit_report_json["intake_dossier"]`（0 表迁移） |
| **3. Tab 3 通用 PIT 因子排雷闸门（`factor_gates`）** | 在 `declarative_strategy.py` 新增与新国九条硬过滤并存的通用 `factor_gates`：任何被选入排雷槽的因子，每期严格按 $\le t$ 截面剔除最差 `drop_bottom_pct`（如 `20%` / `30%`，支持 `direction` 与 `nan_policy: keep \| drop`），**先排雷、后多因子打分** | 存于策略 `config_json["factor_gates"]`（默认 `[]`，100% 向后兼容） |
| **4. AI 全链路四件套闭环** | ① **AI 因子档案师**（单条或 5–10 因子打包单次 Prompt 省 Token，永久缓存白话说明书）；② **AI 策略架构师**（自然语言目标 + 固化档案与相关性摘要 → 直接生成可执行 Tab 3 策略草案，一键载入表单）；③ **AI 诊断一键改版闭环**（Postmortem 输出 `suggested_config_patch` → 一键带入 Tab 3 生成新版策略）；④ **AI 一条龙入库编排**（`Paper-to-Factor` 可选自动注册 + 0-LLM 体检固化 + 可选 AI 说明书） | 严格 `confirm_paid_llm=True`，复用 `CopilotGateway` DPAPI 凭证池与 `quant_copilot_run_v1` 审计；`ai_memo` 永久缓存于 `audit_report_json["ai_memo"]` |
| **5. 26 因子正式库 0-LLM 档案预热** | Wave 3 全部验收通过后，经用户已授权限，以 0-LLM（`llm_calls = 0`）对正式 `serendipity_app.sqlite` 中现有 26 个内置因子批量生成并固化 `intake_dossier` 与默认角色（含前后 `PRAGMA quick_check=ok`），重启服务即秒看全库档案 | 仅写 `quant_factor_v1.source_metadata_json` 与 `quant_factor_version_v1.audit_report_json`，零改表、零改 `factor_id`、零触碰 `qdc_market.sqlite` |

---

## 二、强制红线与工程不变量

1. **数据库与路由红线**：
   - `v2/db/schema_app_core.sql` 核心表严格维持 **`89`**（`0` 新增表、`0` `DROP TABLE`、`0` DDL 改动）；
   - `quant_copilot_run_v1` 的 `task_type` 列在既有正式库受 `CHECK(task_type IN ('paper_to_factor','postmortem','bl_views_draft','alpha_evolve'))` 约束：**新增 AI 任务落库审计时必须映射至合法 `task_type`（`factor_dossier_memo -> 'postmortem'`，`strategy_architect -> 'bl_views_draft'`），并在 `input_summary_json` 与 `output_json` 中写入真实 `sub_task`**，读取时还原 `display_task_type`，确保零迁移即可在正式库零报错运行；
   - 活跃 `/api/v2` 路由增量严格控制在 **4 条**（`QF1`: `384 -> 386`；`QF3`: `386 -> 388`；`sealed = 0`），同步更新既有路由守卫断言；
   - **Wave 1 与 Wave 2 严禁修改 D 盘正式双库**；仅在 **Wave 3（`QF6`）全部代码与隔离浏览器验收全绿后**，执行用户已明确授权的 **0-LLM 正式库 26 因子档案预热**（迁移前后 `PRAGMA quick_check=ok`，严禁修改 `qdc_market.sqlite`、`QDCData`、`market_cockpit.sqlite` 与 `.env`）。
2. **因果、ADR 与安全红线**：
   - **ADR-01 / ADR-18**：`factor_gates` 截面尾部淘汰严格在每个调仓日 $t$ 使用 $\le t$ 的当日因子截面，必须通过截断微扰零前视测试（`max_diff < 1e-12`）；
   - **ADR-02**：缺失指标一律返 `None`（前端显示 `—`），绝不填 `0`；
   - **ADR-05**：永不反向修改主观个股总分；
   - **ADR-19**：`< 250` 交易日样本继续黄色观察封顶；
   - **ADR-20**：所有 AI 端点必须显式 `confirm_paid_llm=True`（否则 HTTP 403），`AI 策略架构师` 与 `一键改版` 生成的策略仅载入表单/草案，必须由用户审阅点击注册与回测，绝不静默下单或自动上架模拟盘；所有自动化测试与隔离浏览器验收 `llm_calls = 0`。
3. **前端与构建硬指标**：
   - 零新增 npm 依赖；全部新组件置于 `v2/frontend/src/features/quant/` 下归入懒加载的 `QuantStudioView` 分块，严禁修改 `main.tsx` 首屏静态导入；
   - 严格守住 `npx tsc -b` 零错、`npm run build` 零错、**`index-*.js < 500 KB`**、**`0 ': any'`**、量化页 **100% ECharts `renderer: 'svg'`（`0 <canvas>`）** + `ResizeObserver` 防 0 宽塌陷、`dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`，禁用 `&&`/`||`）；
   - `pytest` 与隔离真浏览器临时目录放 `_tmp/` 并在提交前彻底删除；严禁 `git add -A`，显式路径按包原子提交，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

---

## 三、三波次 · 六原子包施工蓝图（`QF1–QF6`）

```mermaid
flowchart LR
  subgraph W1["Wave 1：后端因子固化档案、角色分层与 PIT 排雷闸门"]
    QF1["包 QF1（后端）<br/>factor_dossier.py (角色自动判定/固化档案/水印过期检测)<br/>factor_registry.py 入库自动 0-LLM 固化<br/>+2 路由 (384→386): /role & /dossiers/refresh"]
    QF2["包 QF2（后端）<br/>declarative_strategy.py 通用 PIT 因子底部淘汰闸门 factor_gates<br/>test_quant_factor_dossier_qf1_qf2.py<br/>pytest -m core 全绿"]
    QF1 --> QF2
  end

  subgraph W2["Wave 2：AI 全链路四件套后端 + Tab 1/2 前端档案化"]
    QF3["包 QF3（后端）<br/>copilot_factor_dossier.py (单条 & 5-10 打包省 Token AI 档案师)<br/>copilot_strategy_architect.py (AI 策略架构师)<br/>copilot_postmortem.py (structured suggested_config_patch)<br/>paper_to_factor.py (一条龙入库编排) · +2 路由 (386→388)"]
    QF4["包 QF4（前端）<br/>api/quant.ts + factorDisplay.ts 角色徽章与固化档案类型<br/>FactorRegistryTab.tsx (角色筛选/固化结论/批量刷新/AI 档案师/一条龙入库)<br/>SingleFactorLabTab.tsx (秒读固化档案 + 水印更新提示)"]
    QF3 --> QF4
  end

  subgraph W3["Wave 3：Tab 3-5 角色分流与 AI 闭环 + E2E 总验收 + 26 因子预热"]
    QF5["包 QF5（前端）<br/>StrategyBuilderTab.tsx (排座次槽 + 排雷闸门槽 + AI 策略架构师抽屉)<br/>BacktestLabTab.tsx & AttributionAndOverfitTab.tsx (AI 诊断一键带入改版)<br/>QuantStudioView.tsx 跨 Tab 改版透传"]
    QF6["包 QF6（验收与收官）<br/>隔离真浏览器多视口双主题 E2E (mock_transport 0 LLM)<br/>pytest -m core 全绿 + 正式库 26 因子 0-LLM 档案预热<br/>37 份手册同步 (broken=0)"]
    QF5 --> QF6
  end

  W1 --> W2 --> W3
```

---

### Wave 1：后端因子固化档案、角色分层与 PIT 排雷闸门（包 `QF1` + `QF2`）

#### 包 `QF1`（因子角色分类引擎 + 固化档案 `intake_dossier` + 入库自动体检 + 2 路由）
1. **新建 `v2/backend/app/quant_studio/factor_dossier.py`（纯 0-LLM 只读计算 + 参数化 JSON 固化）**：
   - 定义四类标准角色常量 `FACTOR_USAGE_ROLES = ("ranking_alpha", "screening_filter", "risk_style", "thematic_overlay")` 及中英文映射；
   - 实现确定性角色分类器 `classify_factor_usage_role(factor_row, diagnostic_result) -> tuple[str, str]`：
     * `style_barra` / `style_*` 且非高纯 Alpha 主攻（`style_beta`, `style_size`, `style_resvol`, `style_liquidity`, `style_momentum`）→ 默认建议 `risk_style`（其中 `style_value_bp` / `style_earnings_yield` 在全 A 或宽基强单调正有效时标 `ranking_alpha`）；
     * `serendipity_graph` / `serendipity_news` / `serendipity_event` / `serendipity_flow` 或非空覆盖率 `< 35%` → `thematic_overlay`；
     * 质量/财务稳健类（`quality` / `classic_roic_quality` / `classic_roe_deducted` / `classic_gross_margin` / `classic_low_debt`）或 6 组平均单调性弱于头部但底部 20%（Q1）显著拖累收益（`Q1` 跑输 `Q2-Q5` 均值）→ `screening_filter`；
     * 其余满足截面单调性与有效 ICIR 的因子 → `ranking_alpha`；
     * 若用户已手动改标（`source_metadata_json["usage_role_source"] == "manual"`），自动刷新档案时**保留人工角色不覆盖**，仅更新 `auto_suggested_role` 供对照。
   - 实现 `build_and_persist_factor_dossier(factor_id, *, version=None, include_orthogonality=True, provider=None, force=False) -> dict`：
     * 读取当前 PIT 面板最新交易日作为 `pit_panel_end_date` 水印；
     * 调用现有 `run_single_factor_diagnostic(factor_id, include_orthogonality=include_orthogonality)`，压缩提炼紧凑 `intake_dossier`（含 `pit_panel_end_date`, `computed_at`, `verdict_level`, `verdict_headline`, `best_horizon`, `best_universe_key`, `empirical_direction`, `neutralization_retention`, `coverage_ratio`, `auto_suggested_role`, `auto_role_reason`, `groups_summary`（6 组精简 KPI）, `orthogonality_summary`, `is_traditional_baseline`）；
     * 将 `intake_dossier` 合并写入 `quant_factor_version_v1.audit_report_json["intake_dossier"]`（保留原有 `lookahead` 与 `ai_memo` 字段不覆盖），并同步更新 `quant_factor_v1.source_metadata_json` 中的 `auto_suggested_role`（若无人工覆盖则同步更新 `usage_role`）。
   - 实现 `batch_refresh_factor_dossiers(factor_ids=None, *, include_orthogonality=True, force=False, provider=None)`：共享单次 PIT 面板与 6 期前向收益（禁止重复读盘），高效批量固化全库或指定子集档案。
   - 实现 `update_factor_usage_role(factor_id, usage_role, note="")`（人工改标写入 `source_metadata_json`，设 `usage_role_source="manual"`）与 `get_current_pit_watermark(provider)`（轻量读取最新年份 PIT parquet 最大日期用于计算 `dossier_stale: bool`）。
2. **升级 `v2/backend/app/quant_studio/factor_registry.py`**：
   - `register_factor(...)` 新增可选参数 `auto_build_dossier: bool = True`：在未来函数安检通过且 Parquet 落盘后，自动调用 `build_and_persist_factor_dossier(...)` 完成 0-LLM 体检固化（异常时记录降级告警，绝不阻塞因子注册本身）；
   - `list_factors(...)` 与 `get_factor_detail(...)` 自动解包透出 `usage_role`、`usage_role_source`、`auto_suggested_role`、`intake_dossier`、`dossier_stale`、`pit_watermark` 与 `ai_memo`（向后兼容旧字段）。
3. **升级 `v2/backend/app/api/quant_studio.py`（+2 路由，`quant_studio 90 -> 92`，全站 `384 -> 386`）**：
   - `POST /api/v2/quant/factors/{factor_id}/role`（人工改标，`extra="forbid"`）；
   - `POST /api/v2/quant/factors/dossiers/refresh`（0-LLM 单条或批量刷新固化档案，`extra="forbid"`）。
   - 同步更新既有测试中的活跃路由守卫断言（`384 -> 386`）。

#### 包 `QF2`（`declarative_strategy.py` 通用 PIT 因子底部淘汰闸门 `factor_gates` + 核心单测）
1. **升级 `v2/backend/app/quant_studio/declarative_strategy.py`**：
   - 新增 `FactorGateConfig(BaseModel)`（`extra="ignore"`）：
     * `factor_id: str`
     * `direction: Literal[1, -1] = 1`（`+1` 表示值越小越差、剔除底部；`-1` 表示值越大越差、剔除顶部）
     * `drop_bottom_pct: float = Field(default=0.20, gt=0.0, le=0.80)`（剔除最差百分比，默认 `20%`）
     * `nan_policy: Literal["keep", "drop"] = "keep"`（该因子当日缺失时默认保守保留，可选严格剔除）
   - `DeclarativeStrategyConfig` 新增 `factor_gates: list[FactorGateConfig] = Field(default_factory=list)`（默认空列表，100% 向后兼容）。
   - 在策略选股管线中，于 **PIT 硬过滤（`hard_filters`）之后、多因子合成打分（`combine_factors`）之前**，按调仓日 $t$ 加载各闸门因子的严格 $\le t$ 当日截面值，计算方向对齐后的截面分位并剔除最差 `drop_bottom_pct` 标的；将各闸门过滤统计记录到诊断元数据中，并将闸门因子同时记入策略血缘 `upstream_factors_json`（`strategy_registry.py`）。
2. **新建 `v2/backend/tests/core/test_quant_factor_dossier_qf1_qf2.py`（`@pytest.mark.core`）**：
   - 覆盖四类角色自动分类逻辑 + 人工改标持久化与不被刷新覆盖；
   - 覆盖 `register_factor(auto_build_dossier=True)` 自动生成并持久化 `intake_dossier` + `pit_watermark` 过期检测 `dossier_stale`；
   - 覆盖 `batch_refresh_factor_dossiers` 幂等刷新且保留已有 `ai_memo`；
   - 覆盖 `factor_gates` 底部淘汰精确性（`direction=+1/-1`、`nan_policy=keep/drop`）以及**截断微扰零前视校验（`max_diff < 1e-12`）**；
   - 验证路由 `= 386`（`sealed=0`）、核心表 `= 89`、`llm_calls=0`。

---

### Wave 2：AI 全链路四件套后端 + 前端 Tab 1/2 档案化升级（包 `QF3` + `QF4`）

#### 包 `QF3`（AI 因子档案师 + AI 策略架构师 + Postmortem 改版补丁 + Paper-to-Factor 一条龙 + 2 路由）
1. **升级 `v2/backend/app/quant_studio/copilot_gateway.py`**：
   - 扩展 `record_copilot_run(...)` 支持 `sub_task: str | None = None`：写入 `quant_copilot_run_v1` 时自动将 `factor_dossier_memo -> 'postmortem'`、`strategy_architect -> 'bl_views_draft'` 以 100% 兼容既有正式库 `CHECK` 约束，同时在 `input_summary_json` 中写入 `"sub_task"`，在 `list_copilot_runs(...)` 中同时返回 `sub_task` / `display_task_type`。
2. **新建 `v2/backend/app/quant_studio/copilot_factor_dossier.py`（AI 因子档案师）**：
   - 请求模型 `CopilotFactorDossierMemoRequest`（`extra="forbid"`）：`factor_ids: list[str]`（`1..10` 个，支持单条或 5–10 因子打包单次 Prompt 省 Token）、`provider`、`model`、`confirm_paid_llm: bool = False`、`force_regenerate: bool = False`。
   - 强制 `confirm_paid_llm=True`（否则 403）；提取每个因子的 `< 1 KB` 固化 `intake_dossier`（无档案时先自动跑 0-LLM 固化或报错提示），合并压缩为单次 Prompt 调用 `CopilotGateway`；
   - 解析结构化白话 JSON：`plain_summary`（3 句话白话机理）、`recommended_usage_role`、`role_rationale`、`best_scenarios`（适用池/周期/环境）、`pairing_suggestions`（最佳互补搭配）、`pitfalls`（主要风险与反直觉陷阱）；
   - 将结果连同 `generated_at / model / pit_panel_end_date` 永久写入每个因子的 `quant_factor_version_v1.audit_report_json["ai_memo"]` 并记入 `quant_copilot_run_v1`。
3. **新建 `v2/backend/app/quant_studio/copilot_strategy_architect.py`（AI 策略架构师）**：
   - 请求模型 `CopilotStrategyArchitectRequest`（`extra="forbid"`）：`goal_text: str`（10–2000 字）、`universe_hint: str | None = None`、`risk_preference: Literal["conservative", "balanced", "aggressive"] = "balanced"`、`preferred_factor_ids: list[str] | None = None`、`provider`、`model`、`confirm_paid_llm: bool = False`。
   - 强制 `confirm_paid_llm=True`（否则 403）；自动汇编全库已验证因子的紧凑固化档案摘要（每因子仅 1 行关键统计 + 角色 + 实测方向）及高相关对摘要（总输入严格 `< 8 KB`）；
   - 要求 LLM 返回严格 JSON 草案，并由后端用 `DeclarativeStrategyConfig.model_validate(...)` 做**确定性白名单校验与兜底纠偏**（确保 `factor_id` 全部真实存在、`direction` 合法、`top_n / max_single_weight / max_industry_weight / factor_gates / hard_filters / timing_overlay` 全在安全区间）；
   - 返回：`strategy_name_suggestion`、`strategy_profile`、`rationale_markdown`、`role_assignment_explanation`（解释哪些进排座次、哪些进排雷闸门）、`declarative_config`（可直接载入 Tab 3 表单的完整 JSON）与 `backtest_suggestions`（推荐 `oos_split_date`、止损/停泊建议）。
4. **升级 `v2/backend/app/quant_studio/copilot_postmortem.py`（AI 诊断一键改版闭环）**：
   - 升级输出协议与回退解析，额外返回结构化 `suggested_config_patch: dict[str, Any]`（可选字段：`top_n`, `rebalance_freq`, `max_single_weight`, `max_industry_weight`, `enable_guojiutiao_basic`, `timing_overlay_mode`, `factor_adjustments: [{factor_id, action: 'flip_direction'|'remove'|'move_to_gate'|'adjust_weight', value?}]`, `backtest_risk_patch: {stock_stop_loss_pct?, cash_parking_mode?}`）及 `patch_summary: str`；
   - 附带关联 `strategy_id` 与当前策略配置快照指针，100% 向后兼容旧响应。
5. **升级 `v2/backend/app/quant_studio/paper_to_factor.py`（AI 一条龙入库编排）**：
   - `PaperToFactorRequest` 新增可选字段：`auto_register_and_dossier: bool = False`、`generate_ai_memo: bool = False`、`factor_id_hint: str | None = None`；
   - 当 `auto_register_and_dossier=True` 且确定性 AST/未来函数安检通过时，自动调用 `register_factor(..., auto_promote_if_passed=False, auto_build_dossier=True)` 生成 `draft` 状态因子并固化 0-LLM 体检档案（严守 ADR-20 绝不绕过人工审核自动标 `validated`）；若同时勾选 `generate_ai_memo=True`，顺带生成并缓存 AI 说明书。
6. **升级 `v2/backend/app/api/quant_studio.py`（+2 路由，`quant_studio 92 -> 94`，全站 `386 -> 388`）**：
   - `POST /api/v2/quant/copilot/factor-dossier-memo`
   - `POST /api/v2/quant/copilot/strategy-architect`
   - 同步更新既有路由守卫断言（`386 -> 388`）。
7. **新建 `v2/backend/tests/core/test_quant_ai_copilot_loop_qf3.py`（`@pytest.mark.core`，全程 `mock_transport`，`llm_calls=0`）**：
   - 覆盖 403 `confirm_paid_llm=False` 硬拦截、单条 & 5 因子打包 AI 档案师持久化缓存、AI 策略架构师白名单校验与非法因子自动剔除、Postmortem `suggested_config_patch` 解析、`Paper-to-Factor` 一条龙注册 `draft` + 固化档案，以及 `quant_copilot_run_v1` `CHECK` 约束零报错落库与 `388` 活跃路由验证。

#### 包 `QF4`（前端 API 契约 + Tab 1 因子库档案化/角色改标/AI 档案师/一条龙入库 + Tab 2 秒读固化档案）
1. **升级 `v2/frontend/src/api/quant.ts` & `v2/frontend/src/features/quant/factorDisplay.ts`**：
   - 补齐 `FactorUsageRole`、`QuantFactorIntakeDossier`、`QuantFactorAiMemo`、`QuantFactorGateConfig`、`CopilotStrategyArchitectResponse`、`PostmortemSuggestedConfigPatch` 强类型接口与全部新 API 方法（`0 ': any'`）；
   - `factorDisplay.ts` 新增四类角色色标、徽章文案与白话释义（`排座次` / `排雷过滤` / `风格归因` / `专题增量`）。
2. **升级 `v2/frontend/src/features/quant/FactorRegistryTab.tsx`**：
   - 新增「角色筛选胶囊」（全部 / 排座次 / 排雷过滤 / 风格归因 / 专题增量）与顶部工具条：「🔄 刷新过期/全部 0-LLM 档案」「✨ AI 打包写说明书（按 5–10 因子省 Token，显式标注调用次数与绑定模型）」；
   - 因子表格新增「角色标签（点击行内下拉可直接人工改标）」「固化体检结论列（秒读红黄绿灯 + 最优周期 + 最适用池 + 实测方向 + 过期 `可刷新` 徽章）」「AI 说明书抽屉/展开卡（永久缓存复用，可单条生成/重生成）」；
   - `CopilotPaperFactorDrawer.tsx` 新增可选复选框：「安检通过后自动入库（草稿）并固化 0-LLM 体检档案」与「同时生成 AI 白话说明书」，实现一条龙入库。
3. **升级 `v2/frontend/src/features/quant/SingleFactorLabTab.tsx` & `SingleFactorDiagnosticPanel.tsx`**：
   - 进入 Tab 2 选中某因子时，若该因子已有固化 `intake_dossier`，顶部直接秒显「固化体检摘要卡 + 角色徽章 + AI 白话说明书（若有缓存）」及水印状态（`已对齐最新 PIT` 或 `数据已更新 · 点此重跑刷新`），不再强迫每次等待重新跑完才能看基本结论。

---

### Wave 3：Tab 3–5 角色分流与 AI 闭环 + E2E 总验收 + 26 因子正式库预热（包 `QF5` + `QF6`）

#### 包 `QF5`（Tab 3 角色分流/排雷闸门/AI 策略架构师 + Tab 4/5 一键改版闭环）
1. **新建 `v2/frontend/src/features/quant/CopilotStrategyArchitectDrawer.tsx`**（归入 `QuantStudioView` 异步分块）：
   - 输入自然语言投资目标 + 股票池倾向 + 风险偏好（稳健 / 均衡 / 进取）+ 快捷目标模板胶囊（如「沪深300红利低波质量稳健」「中证500多因子超额增强」「全A严控回撤防守组合」）；
   - 显式提示「将调用 1 次付费 LLM（使用当前绑定模型），仅发送全库因子固化摘要与相关性（`< 8 KB`）」；
   - 展示 AI 生成的「排座次因子 + 方向 + 权重」「排雷闸门」「PIT 硬过滤」「行业上限」「择时外挂」及白话配置理由，点击 **「一键载入策略构建器表单 →」** 直接回填 Tab 3 全部表单控件。
2. **升级 `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`**：
   - 选因子区域按角色分栏/徽章高亮：
     * **排座次主攻槽（`combine_config.factors`）**：自动读取固化档案的实测有效方向（或注册方向）+ 支持一键翻转；
     * **新增「🛡️ 因子底部淘汰排雷闸门（`factor_gates`）」独立槽位**：点击排雷类因子（或任意因子的 `+ 挂入排雷闸门` 按钮）即可配置剔除尾部比例（`10% / 20% / 30% / 40%`）、方向与缺失值策略；若用户把标记为 `排雷过滤` 的因子误放入线性打分槽，给出温和提示并支持「一键移至排雷闸门」；
   - 顶部挂载 **「✨ AI 策略架构师：一句话生成策略草案」** 醒目入口，并支持接收来自 Tab 4/5 的 `pendingAiTuningDraft` 自动预填并弹出变更对比提示条（清晰标出 AI 调整了哪些参数，生成新策略 ID/版本，绝不静默覆盖旧策略）。
3. **升级 `v2/frontend/src/features/quant/CopilotPostmortemCard.tsx`、`BacktestLabTab.tsx`、`AttributionAndOverfitTab.tsx` & `QuantStudioView.tsx`**：
   - 当 AI 投委会诊断返回 `suggested_config_patch` 时，卡片底部清晰列出结构化调优项清单，并提供 **「按 AI 建议带入 Tab 3 生成新版策略 →」** 一键按钮，经 `QuantStudioView` 透传至 Tab 3 预填表单并自动切页，完整打通 `因子档案 → AI 建策略 → 高保真回测 → AI 诊断 → 一键改版` 闭环。

#### 包 `QF6`（隔离真浏览器总验收 + 正式库 26 因子 0-LLM 档案预热 + 37 份手册同步）
1. **产线构建与静态门禁**：
   - `cd v2/frontend; npx tsc -b; npm run build` 零错；确认 **`index-*.js < 500 KB`**、`0 ': any'`。
2. **隔离真浏览器多视口双主题总验收**（`_tmp/quant-dossier-ai-e2e/`，端口 `8776 / 5226`，后端挂载 `mock_transport` 确保 **`llm_calls = 0`**，覆盖 `1920×1080` `dark` + `light`、`1440×900` `dark`）：
   - Tab 1：验证四类角色筛选、固化体检结论列秒显、行内人工改标持久化（刷新不丢）、AI 打包写说明书（mock 零费用）缓存展示、Paper-to-Factor 一条龙开关；
   - Tab 2：验证选中因子秒显固化档案 + 角色与 AI 说明书卡片；
   - Tab 3：验证「排座次槽」与「🛡️ 因子底部淘汰排雷闸门」并存、`✨ AI 策略架构师` 一句话生成草案并一键载入表单、注册策略并跳转 Tab 4；
   - Tab 4/5：验证带 `factor_gates` 的策略成功跑通高保真回测、运行 AI 投委会诊断（mock）并点击「按 AI 建议带入 Tab 3 生成新版策略 →」成功回填 Tab 3；
   - 全程门禁：量化页 **`0 <canvas>`**、全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`、`llm_calls = 0`。
   - 验收后停服并彻底清理 `_tmp/quant-dossier-ai-e2e/`。
3. **后端全量核心回归**：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qf-final` 全绿并删净 `_tmp/`。
4. **正式库 26 因子 0-LLM 档案预热（已获用户明确授权，0 Token 费用）**：
   - 仅在前述全部测试与隔离浏览器验收通过后执行：
     * 对 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` 执行迁移前 `PRAGMA quick_check=ok`；
     * 调用 `batch_refresh_factor_dossiers(include_orthogonality=True, force=True)` 对现有全部 26 个内置因子完成 0-LLM 固化档案计算与角色自动标注（严禁修改 `factor_id`、严禁触碰 `qdc_market.sqlite` / `QDCData` / `market_cockpit.sqlite` / `.env`）；
     * 执行迁移后 `PRAGMA quick_check=ok`，核验 26/26 因子全部具备完整 `intake_dossier` 与合理四类角色分布。
5. **37 份手册同步**：
   - 按 `serendipity-handbook-sync` 静动态分离原则同步 `v2/docs/handbook/00-README.md`、`02-data-layer-and-apis.md`（路由 `384 -> 388`、`quant_studio 90 -> 94`）、`05-status-and-gaps.md`、`modules/09-quant-studio.md`、`modules/11-metrics-and-glassbox-handbook.md`，校验全 37 份手册 `broken = 0`、核心表 `= 89`、活跃路由 `= 388`。

---

## 四、三波 `/goal` 执行提示词

### Wave 1 提示词（包 `QF1` + `QF2`）
```text
/goal 
在 `main` 基线（含 `v2/docs/plans/2026-12-28-quant-factor-dossier-role-and-ai-copilot-sop.md`）上，严格按 SOP 执行「量化工作坊因子角色分层、入库固化体检档案与 AI 全链路副驾闭环」Wave 1 后端施工：依次完成包 `QF1`（四类角色自动分类/人工改标 + `factor_dossier.py` 固化体检档案与 PIT 水印检测 + 入库自动 0-LLM 固化 + 2 条只读/元信息路由）与包 `QF2`（`declarative_strategy.py` 通用 PIT 因子底部淘汰闸门 `factor_gates` + 截断微扰零前视核心单测），经核心测试全绿后按 `QF1` / `QF2` 原子提交到 `main`。

【强制红线】
- 零库迁移 & 零正式库写入：严禁修改 `v2/db/`（核心表严格维持 `89`）、`v2/frontend/`、`.env`、D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）、`D:\数据\QDCData`、`market_cockpit.sqlite` 与正式 `quant_lake/`；`llm_calls = 0`。
- 路由精确控制：仅在 `v2/backend/app/api/quant_studio.py` 新增 2 条路由（`POST /factors/{factor_id}/role`、`POST /factors/dossiers/refresh`），`quant_studio` `90 -> 92`，全站活跃 `/api/v2` 路由 `384 -> 386`（`sealed = 0`）；同步更新既有路由守卫断言。
- 严守 ADR-01/18（`factor_gates` 严格 <= t 因果，通过截断微扰 `max_diff < 1e-12`）、ADR-02（缺值返 `None` 绝不填 0）、ADR-05、ADR-19 与 `datetime.now(timezone.utc)`；SQL 全参数化。
- Windows PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`，禁用 `&&`/`||`）；`pytest` 临时目录放 `_tmp/pytest-qf-w1` 并在提交前彻底清理；严禁 `git add -A`，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

【Wave 1 施工范围（包 QF1 + QF2）】
1. 包 `QF1`：
   - 新建 `v2/backend/app/quant_studio/factor_dossier.py`：实现四类角色（`ranking_alpha` / `screening_filter` / `risk_style` / `thematic_overlay`）确定性分类器、`build_and_persist_factor_dossier`（压缩写入 `quant_factor_version_v1.audit_report_json["intake_dossier"]` 并保留已有 `ai_memo`，同时维护 `source_metadata_json` 角色且不覆盖人工改标）、`batch_refresh_factor_dossiers`（共享 PIT 面板批量刷新）、`update_factor_usage_role` 与 `get_current_pit_watermark`。
   - 升级 `v2/backend/app/quant_studio/factor_registry.py`：`register_factor` 新增 `auto_build_dossier: bool = True` 自动完成 0-LLM 体检固化；`list_factors` / `get_factor_detail` 透出 `usage_role`、`usage_role_source`、`auto_suggested_role`、`intake_dossier`、`dossier_stale`、`pit_watermark` 与 `ai_memo`。
   - 升级 `v2/backend/app/api/quant_studio.py` 暴露 `POST /factors/{factor_id}/role` 与 `POST /factors/dossiers/refresh`（`extra="forbid"`）。
2. 包 `QF2`：
   - 升级 `v2/backend/app/quant_studio/declarative_strategy.py` 与 `strategy_registry.py`：新增 `FactorGateConfig`（`factor_id`, `direction`, `drop_bottom_pct`, `nan_policy`）与 `DeclarativeStrategyConfig.factor_gates`（默认 `[]`，100% 向后兼容）；在 `hard_filters` 之后、`combine_factors` 之前严格按 <= t 截面执行尾部淘汰，并把闸门因子纳入血缘 `upstream_factors_json`。
   - 新建 `v2/backend/tests/core/test_quant_factor_dossier_qf1_qf2.py`（`@pytest.mark.core`）：覆盖角色自动判定、人工改标防覆盖、入库自动固化、`dossier_stale` 水印检测、批量刷新保留 `ai_memo`、`factor_gates` 精确过滤与截断微扰零前视校验（`max_diff < 1e-12`），以及路由 `= 386` 校验。

【验证与退出门禁】
1. `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qf-w1` 全绿（原 304 项 + 新增用例），核验 `create_app()` 活跃 `/api/v2` 路由 `= 386`（`sealed = 0`）、核心表 `= 89`，并删净 `_tmp/pytest-qf-w1`。
2. 显式按文件路径 `git add`（包 `QF1` 含本 SOP 文档）原子提交 `QF1` / `QF2` 到 `main`，输出四级证据回执。
```

### Wave 2 提示词（包 `QF3` + `QF4`）
```text
/goal 
在 Wave 1（`QF1–QF2`）基线上，严格按 `v2/docs/plans/2026-12-28-quant-factor-dossier-role-and-ai-copilot-sop.md` 执行 Wave 2 施工：依次完成包 `QF3`（后端 AI 全链路四件套闭环：AI 因子档案师含 5–10 因子打包省 Token + AI 策略架构师 + Postmortem 结构化改版补丁 + Paper-to-Factor 一条龙入库编排 + 2 路由与离线 Mock 单测）与包 `QF4`（前端 API 契约 + Tab 1 因子库角色筛选/行内改标/固化结论列/批量刷新/AI 档案师/一条龙入库 + Tab 2 秒读固化档案），经核心测试与构建门禁通过后按 `QF3` / `QF4` 原子提交到 `main`。

【强制红线】
- 零库迁移 & 零正式库写入：严禁修改 `v2/db/`（核心表 `89`）、`.env`、D 盘正式双库、`D:\数据\QDCData`、`market_cockpit.sqlite` 与正式 `quant_lake/`；所有单测全程使用 `mock_transport` 确保 **`llm_calls = 0`**。
- 兼容既有正式库 `quant_copilot_run_v1` `CHECK` 约束：`copilot_gateway.py:record_copilot_run` 必须将 `factor_dossier_memo -> 'postmortem'`、`strategy_architect -> 'bl_views_draft'`，并在 `input_summary_json` 中写入真实 `sub_task`，严禁改表 DDL。
- 路由精确控制：仅新增 2 条路由（`POST /copilot/factor-dossier-memo`、`POST /copilot/strategy-architect`），`quant_studio` `92 -> 94`，全站活跃 `/api/v2` 路由 `386 -> 388`（`sealed = 0`）；同步更新路由守卫断言。
- 前端硬指标：零新增 npm 依赖；全部新代码归入 `QuantStudioView` 异步分块（严禁改 `main.tsx` 首屏静态导入）；`npx tsc -b` 零错、`npm run build` 零错、**`index-*.js < 500 KB`**、**`0 ': any'`**、量化页 **100% ECharts SVG（`0 <canvas>`）** + 双主题。
- Windows PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`）；`pytest` 临时目录放 `_tmp/pytest-qf-w2` 并在提交前删净；严禁 `git add -A`，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

【Wave 2 施工范围（包 QF3 + QF4）】
1. 包 `QF3`（后端）：
   - 升级 `v2/backend/app/quant_studio/copilot_gateway.py` 支持 `sub_task` 零迁移兼容审计落库与 `display_task_type` 还原。
   - 新建 `v2/backend/app/quant_studio/copilot_factor_dossier.py`（AI 因子档案师）：强制 `confirm_paid_llm=True`（否则 403），支持 `1..10` 因子打包单次 Prompt，永久缓存 `ai_memo` 至 `quant_factor_version_v1.audit_report_json["ai_memo"]`。
   - 新建 `v2/backend/app/quant_studio/copilot_strategy_architect.py`（AI 策略架构师）：强制 `confirm_paid_llm=True`（否则 403），压缩全库固化档案与相关性摘要（`< 8 KB`），输出经 `DeclarativeStrategyConfig.model_validate` 白名单校验的完整策略草案（含 `factor_gates` / `hard_filters` / `timing_overlay` / 白话理由）。
   - 升级 `v2/backend/app/quant_studio/copilot_postmortem.py`：额外输出结构化 `suggested_config_patch` 与 `patch_summary`（100% 向后兼容）。
   - 升级 `v2/backend/app/quant_studio/paper_to_factor.py`：新增可选 `auto_register_and_dossier` 与 `generate_ai_memo`（严格仅创建 `draft` 状态并固化 0-LLM 档案，绝不跳过人工审核标 `validated`）。
   - 暴露 2 条新路由并新建 `v2/backend/tests/core/test_quant_ai_copilot_loop_qf3.py`（`@pytest.mark.core`，全程 `mock_transport`，`llm_calls=0`）。
2. 包 `QF4`（前端）：
   - 更新 `v2/frontend/src/api/quant.ts` 与 `v2/frontend/src/features/quant/factorDisplay.ts`（四类角色色标/徽章与全套强类型接口，`0 ': any'`）。
   - 升级 `FactorRegistryTab.tsx` 与 `CopilotPaperFactorDrawer.tsx`：新增角色筛选胶囊、行内人工改标下拉、固化体检结论列（含水印过期 `可刷新` 徽章）、顶部「刷新 0-LLM 档案」「AI 打包写说明书（标明调用次数与绑定模型）」、可展开缓存 AI 说明书卡，以及 Paper-to-Factor 一条龙入库复选框。
   - 升级 `SingleFactorLabTab.tsx` 与 `SingleFactorDiagnosticPanel.tsx`：选中因子时默认秒读展示固化体检摘要卡 + 角色与缓存 AI 说明书 + 数据更新提示。

【验证与退出门禁】
1. `cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qf-w2` 全绿，核验活跃 `/api/v2` 路由 `= 388`（`sealed = 0`）、核心表 `= 89`，删净 `_tmp/pytest-qf-w2`。
2. `cd v2/frontend; npx tsc -b; npm run build` 零错，确认 `index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>`。
3. 按 `QF3` / `QF4` 显式路径 `git add` 原子提交到 `main`，输出四级证据回执。
```

### Wave 3 提示词（包 `QF5` + `QF6` 收官）
```text
/goal 
在 Wave 1–2（`QF1–QF4`）基线上，严格按 `v2/docs/plans/2026-12-28-quant-factor-dossier-role-and-ai-copilot-sop.md` 执行 Wave 3 收官施工：依次完成包 `QF5`（Tab 3 角色分流：排座次槽 + 因子底部淘汰排雷闸门槽 + `<CopilotStrategyArchitectDrawer />` 一键载入表单 + Tab 4/5 AI 诊断「一键带入 Tab 3 改版」闭环）与包 `QF6`（产线构建 + 隔离真浏览器多视口双主题总验收 + `pytest -m core` 全量回归 + 经用户已授权的正式库 26 因子 0-LLM 档案批量预热 + 37 份手册同步），全部通过后按 `QF5` / `QF6` 原子提交到 `main`。

【强制红线】
- 零库迁移 & 路由守恒：`v2/db/schema_app_core.sql` 核心表严格维持 `89`，活跃 `/api/v2` 路由严格守恒 `388`（`quant_studio = 94`，`sealed = 0`）；隔离 E2E 全程挂载 `mock_transport`（`llm_calls = 0`）；严禁触碰 `qdc_market.sqlite`、`D:\数据\QDCData`、`market_cockpit.sqlite` 与 `.env`。
- 正式库预热顺序硬门禁：**仅在 `QF5` 构建、隔离真浏览器 E2E 与 `pytest -m core` 全部 100% 通过后**，方可执行用户已明确授权的 **0-LLM 正式库 26 因子档案批量预热**（仅更新 `quant_factor_v1.source_metadata_json` 与 `quant_factor_version_v1.audit_report_json`，零改表、零改 `factor_id`，执行前后必须校验 `PRAGMA quick_check = ok`）。
- 前端硬指标：零新增 npm 依赖；`npx tsc -b` 零错、`npm run build` 零错、**`index-*.js < 500 KB`**、**`0 ': any'`**、量化页 **100% ECharts SVG（`0 <canvas>`）** + `ResizeObserver` + 双主题。
- 隔离浏览器验收使用 `_tmp/quant-dossier-ai-e2e/` 与端口 `8776 / 5226`（后端代理环境变量 `SERENDIPITY_API_PROXY_TARGET=http://127.0.0.1:8776`），验收后停服并彻底清理 `_tmp/`；PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`）；严禁 `git add -A`，严禁触碰 5 个外部未跟踪文件及 15 个黄金标签。

【Wave 3 施工范围（包 QF5 + QF6）】
1. 包 `QF5`（前端）：
   - 新建 `v2/frontend/src/features/quant/CopilotStrategyArchitectDrawer.tsx`：目标输入 + 快捷模板 + 股票池/风险偏好 + 显式标注 1 次付费调用与绑定模型 + 展示排座次/排雷闸门/硬过滤/择时配置与白话理由 + 「一键载入策略构建器表单 →」。
   - 升级 `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`：选因子按角色徽章区分；排座次槽自动采用固化实测方向；新增「🛡️ 因子底部淘汰排雷闸门（`factor_gates`）」配置槽（淘汰比例 10–40%、方向、缺失值策略），排雷因子误入打分槽时提供一键移入排雷闸门提示；接入 AI 策略架构师抽屉与来自 Tab 4/5 的 `pendingAiTuningDraft` 变更对比预填（生成新策略 ID/版本，绝不覆盖旧策略）。
   - 升级 `CopilotPostmortemCard.tsx`、`BacktestLabTab.tsx`、`AttributionAndOverfitTab.tsx` & `QuantStudioView.tsx`：展示结构化 `suggested_config_patch` 清单并提供「按 AI 建议带入 Tab 3 生成新版策略 →」一键直通。
2. 包 `QF6`（总验收 + 26 因子正式库 0-LLM 预热 + 37 份手册同步）：
   - 产线构建：`cd v2/frontend; npx tsc -b; npm run build` 零错，`index-*.js < 500 KB`、`0 ': any'`；
   - 隔离真浏览器多视口双主题验收（`1920×1080` `dark` + `light`、`1440×900` `dark`，挂载 mock LLM，`llm_calls = 0`）：核验 Tab 1 角色筛选/行内改标/固化结论列/AI 打包说明书 → Tab 2 秒读固化档案 → Tab 3 排雷闸门配置 + AI 策略架构师一键载入表单并注册 → Tab 4 跑通带 `factor_gates` 回测 + AI 诊断一键带入 Tab 3 改版；全程 `0 <canvas>`、全 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console/PageError、`0` 意外 HTTP `>= 400`。
   - 后端全量核心回归：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qf-final` 全绿并停服删净 `_tmp/`。
   - 正式库 26 因子 0-LLM 档案批量预热（`SERENDIPITY_APP_DB=D:\数据\SerendipityDATAbase\serendipity_app.sqlite`，前后 `PRAGMA quick_check = ok`，核验 26/26 因子具备 `intake_dossier` 与合理四类角色）。
   - 按 `serendipity-handbook-sync` 静动态分离同步 `v2/docs/handbook/`（`00-README.md`、`02-data-layer-and-apis.md`、`05-status-and-gaps.md`、`modules/09-quant-studio.md`、`modules/11-metrics-and-glassbox-handbook.md`），校验 37 份手册 `broken = 0`、路由总和 `= 388`、核心表 `= 89`。

【最终退出门禁】
1. `npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>`、`pytest -m core` 全绿、37 份手册 `broken = 0`、正式库 26/26 因子 0-LLM 档案固化完成且 `PRAGMA quick_check = ok`。
2. 停服并彻底删净 `_tmp/`，按 `QF5` / `QF6` 显式路径 `git add` 原子提交到 `main`，输出完整四级证据收官回执（附 26 因子自动归类分布与四类角色清单）。
```
