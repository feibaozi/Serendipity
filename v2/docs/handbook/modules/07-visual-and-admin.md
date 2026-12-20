# 模块 07 · 可视化工作台与系统管理 / 调度编排

> **前端入口**：独立工具 `图谱工作台`（`/?tool=visual-workbench`：3D 力导向 / 2D 分层拓扑 / 聚焦子图 + `rev=4` 边角色/极性着色与筛选 + M2 纯度暴露 + 可拖拽三栏 + `MagicCard` + 深链聚焦）、`系统管理`（`/?view=admin&admin_page=...`：QDC 9 域与 `quant_lake` 水位 + 盘后 5 步总控 + 脱敏槽位与全站任务门禁总览 + 真·双库只读数据浏览器 + 折叠历史诊断）  
> **核对日期**：2026-12-21（`v2.13-workbench-admin-pro`：图谱工作台 `rev=4` 角色着色/筛选/纯度透传与拆解 `1,067L -> 430L` `VisualWorkbench.tsx`、盘后 5 步总控含默认关 `include_quant_pit_refresh=False` 与 `quant_lake_status`、真·双库 `?mode=ro` 数据浏览器、脱敏 `task_routing_summary` 任务门禁一览与 `main.tsx` 守线 `756L < 760L`）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块包含两项紧密耦合的平台级支撑能力：
1. **可视化工作台（纯只读透视层）**：把平台已发布的标准对象图谱（`rev=4` 含结构化边角色、正负极性与时滞及节点 M2 纯度暴露）、产业链层级、新闻历史处理回执与实时处理光点直观呈现给用户，帮助验证“一条新闻到底是怎么流经召回、筛选、导航并落到哪些节点上的”。核心原则：**图表展示纯只读（零写盘、零模型调用），且展示本身绝不自动证明数据完整或结论正确**。
2. **系统管理与调度编排（双库运维总控与质量治理）**：将 QDC 9 域增量同步、`quant_lake` PIT 列式湖水位、盘后 5 步一键更新、脱敏 LLM 槽位与任务门禁总览、真·双库只读数据浏览及受控修复统一收口到管理员入口；同时严守**“进入管理页严格 `non-GET=0`、全库历史审计仅主动触发、自动调度默认关闭”**三条边界。

---

## 二、基本功能详细介绍与预期效果

### 2.1 可视化图谱工作台（V0–V5 全只读 + `rev=4` 角色着色与模块化拆解）
- **后端**：`v2/backend/app/api/workbench.py`、`v2/backend/app/news_policy/{workbench_trace,workbench_activity,live_snapshot}.py`
  - `project_graph()` 向后兼容透传 `rev=4` 边角色字段 `role_type / polarity / lag`（旧边缺省返 `None`）及只读扫描 `config/chains/*.json` 聚合的节点 M2 业务纯度 `exposure_weight / exposure_tier / domain_exposures`（严格 `writes_performed=False`）。
- **前端**：`v2/frontend/src/pages/VisualWorkbench.tsx`（已由 `1,067` 行拆解瘦身至 **`430` 行**）+ `components/workbench/{edgeSemantics,WorkbenchToolbar,WorkbenchSidebar,WorkbenchStage,WorkbenchInspector,GraphCanvas,GraphCanvas2D,WorkflowView,LiveWorkflow,PipelineLanes}.tsx`
- **产品化布局与全只读能力**（全部强制 `?mode=ro` + `PRAGMA query_only=ON`，`writes_performed=False`）：
  1. 玻璃态顶栏：展示图谱版本号 `rev=4`、`FluidTabs` 切换 **3D 力导向 / 2D 分层拓扑 / 聚焦子图**、**边着色切换「边类型 ↔ 传导角色/极性」**（`demand_pull/+1` 绿、`cost_input/-1` 橙红、`substitute/-1` 紫、`bottleneck/+1` 蓝、`company_exposure` 金）、领域选择、节点检索、暗/亮双主题、减弱动效与全屏沉浸切换；
  2. `react-resizable-panels` 可拖拽三栏：左栏支持对象类型与 **`rev=4` `role_type / polarity`** 双重过滤并展示公司纯度百分比；中栏全高画布 + 悬浮 HUD；右栏 `MagicCard` 分段详情卡展示 **M2 业务纯度徽标**、`rev=4` 上下游边角色/正负极性/时滞徽章、盘后新闻 Citations 与 `<ResearchActionBar />`；
  3. 完整保留 V3 历史回执、V4 租约只读刷新与 `news_observation.sqlite3` 实时光点流水线。

### 2.2 系统管理与双库运维总控
- **后端**：`v2/backend/app/scheduler/{runs,qdc_runs,runtime,rollout,quality_contract,reading}.py`、`v2/backend/app/platform_data/eod_update.py`、`api/{scheduler,data_history,data_browser,market_universe,overseas_facts}.py`、`app/llm/slot_health.py`
- **前端**：`v2/frontend/src/pages/AdminPage.tsx`、`features/admin/{DataSourcesPanel,ResearchRoutesPanel}.tsx`、`components/admin/{AdminWorkspaceNav,QdcWatermarkPanel,LlmSlotHealthCard,AdminQualityContextBar,HistoricalLinkageReplayResults}.tsx`、`components/DataBrowserPanel.tsx`
- **核心职责（进入管理页严格 `non-GET=0`）**：
  - **运行与盘后 5 步总控**：QDC 9 域只读水位 + `quant_lake_status`（PIT 列式湖分区/年份/容量/风格与 NLP 因子数只读卡片）+ 显式 `qdc_platform_sync` + **「今日盘后一键更新」（`qdc_eod_update` 5 步流光工作台：9 域同步 → 领域快照刷新（默认开）→ `imai_news` 四桶清洗（默认开）→ 简报只读校验（默认开）→ 量化 PIT 面板刷新（`include_quant_pit_refresh=False` 默认关、按需勾选），全程 `llm_calls=0`）**；
  - **任务路由与槽位体检**：`LlmSlotHealthCard` 展示脱敏槽位状态 + **`task_routing_summary` 全站 8 项核心 LLM 任务生效主槽位、单槽无 fallback 策略与 `confirm_paid_llm=true (403)` 门禁一览表**（严守零密钥泄露）；
  - **真·双库只读数据浏览器（`DataBrowserPanel`）**：强制 `?mode=ro` + `PRAGMA query_only=ON` 白名单只读浏览，支持 **「行情参考库 (`qdc_market`)」↔「业务应用库 (`serendipity_app`)」** 胶囊切换，覆盖 `qdc_market.sqlite` 9 域 14 张真实表（`stock_daily`、`stock_valuation_daily`、`stock_mainflow_daily`、`stock_financial_current`、`index_daily`、`board_daily`/`board_member`、`stock_limit_status`、`stock_st`/`stock_suspend` 等）与 `serendipity_app.sqlite` 最新活跃核心表（`matching_network_snapshot_v2`、`standard_object_v2`、`user_watchlist_item_v1`、`quant_*` 等，旧空表折叠归入「历史兼容表」），暗/亮双主题全适配；
  - 消除空旧宇宙表引起的 `scope_missing` 诊断噪点（默认 `qdc_native_all_a`）；自动调度维持 `enabled=False`。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 图谱工作台（`rev=4` 边角色着色/筛选、M2 纯度、3D/2D/子图、可拖拽三栏、模块化拆解） | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | `VisualWorkbench.tsx` 由 `1,067L` 瘦身至 `430L`；隔离浏览器验通 `rev=4`（90 对象 / 196 边）、着色切换、`demand_pull` 过滤（118 边）、`寒武纪` 纯度 `核心 Core · 100%` 与 `rev=4` 边角色/时滞徽章 |
| 系统管理盘后 5 步总控 + `quant_lake` 水位 + 脱敏槽位/任务门禁总览 | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | 进入管理页严格 `non-GET=0`；9/9 域（`6,806,471` 行）+ `quant_lake` `2026 年 (222.09 MB)` 正常渲染；`include_quant_pit_refresh` 默认未勾选；8 项核心任务门禁一览零密钥泄露 |
| 真·双库只读数据浏览器（`qdc_market` ↔ `serendipity_app`） | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | `qdc_market` `14/14` 表（`stock_daily` `1,298,445` 行含 `amount_yuan`）与 `serendipity_app` `55/55` 表（`matching_network_snapshot_v2` `4` 行含 `rev=4`）切换预览全通，SQLi 白名单拒收，暗夜/浅色双主题样式已对齐 |
| 前端单体守线与懒加载 | `已完成（D2–A2）` | `VisualWorkbench.tsx` **`430L < 450L`**、`main.tsx` **`756L < 760L`**、`client.ts`（11L）/`styles.css`（10L）薄出口；主包 `index-*.js = 397.25 kB < 500 KB`，17 个 M7 文件 `0 ': any'` |
| 实时光点并发活动与大规模图谱 GPU 压测 | `空闲与隔离已验` · **真实高并发未实测** | 空闲状态确认通过，真实高并发排队与上千对象图谱性能待按需实测 |

---

## 四、与其他模块的互动边界

- **← 全业务模块（01–04 / 09）**：可视化工作台只读投影模块 02 的发布图谱（`rev=4`）与 M2 纯度权重、模块 03 的新闻流水线；系统管理统一观测 QDC 9 域、`quant_lake` PIT 湖与全站 LLM 槽位/任务门禁，但不替代任何模块的业务判断。
- **→ QDC 底座与量化列式湖**：仅通过显式 `qdc_platform_sync` 与 `qdc_eod_update`（0 LLM，量化 PIT 刷新默认关闭按需勾选）驱动更新，不擅自更改生产切源开关。
- **≠ 模块 05 / 模块 06**：不自动拉起单 Agent 研究计算，不自动触发 Obsidian 正式库投递或内部迭代。

---

## 五、与数据层的交互

- **双库只读透视**：`workbench.py` 与 `data_browser.py` 强制 `?mode=ro` + `PRAGMA query_only=ON` 读取 `qdc_market.sqlite`（9 域 14 白名单表）与 `serendipity_app.sqlite`（活跃核心表 + 历史兼容表）。
- **主库运维表**：`scheduler_runtime_v2`、`pipeline_run_v2`、`data_source_{audit_run,audit_item,audit_job,baseline}_v2`、`data_exception_case_v2`、`llm_task_run_v2` 及异步作业表。
- **独立库与列式湖**：`news_observation.sqlite3`（可视化 `/workbench/live` 只读）；`D:\数据\SerendipityDATAbase\quant_lake\`（`get_quant_lake_status` 只读文件系统扫描）。
- **核心 API（0 新增路由，全站维持 `323` 条）**：
  - `/api/v2/workbench/{live,articles,graph,trace}`（4 端点，全只读）；
  - `/api/v2/scheduler/*`（31 端点：含 `GET /qdc-watermarks` 附带 `quant_lake_status`、`qdc_platform_sync`、`qdc_eod_update` 5 步总控）；
  - `/api/v2/data-browser/{catalog,records}`（2 端点，支持 `db_target=app|market`）、`/api/v2/history/*`（7）、`/api/v2/universe/*`（8）、`/api/v2/text-research/slot-health`（1，含 `task_routing_summary`）。

---

## 六、当前保留的演进边界

1. **真实并发活动与异常恢复动态未自然实测**：实时光点高并发槽位流动及连续多日 `qdc_eod_update` 运维观察待日常使用中验证。
2. **大规模图谱物理 GPU 性能未实测**：当前图谱验收为 90 对象/196 边规模，未来扩展至上千对象时需按需压测。
3. **自动后台调度保持关闭**：`scheduler_runtime_v2.enabled=False`，量化 PIT 刷新在盘后一键更新中默认关闭（`include_quant_pit_refresh=False`），均仅支持管理员手动勾选触发。
