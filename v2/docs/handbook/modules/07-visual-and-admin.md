# 模块 07 · 可视化工作台与系统管理 / 调度编排

> **前端入口**：顶栏「工具与运维」下拉菜单统一收口（100% 保留全部独立 URL 直达）：`图谱工作台`（`/?tool=visual-workbench`）、`单 Agent 研究实验室`（`/?tool=research-lab`）、`系统管理`（`/?view=admin&admin_page=...`：QDC 9 域与 `quant_lake` 10 年 PIT 水位 + 盘后 5 步总控 + 个人数字资产一键冷备 `PersonalBackupCard` + **DPAPI 加密统一 LLM 凭证池 & 4-Tab 图谱式节点路由** + 简化 2-Tab 脱敏槽位体检 + 真·双库只读数据浏览器）；全站应用壳另配备顶栏 **`←/→/历史下拉` 导航栈（`Alt+←/→`）、9 大主视图 + 4 处二级子 Tab `<KeepAlivePane>` 两级保活与 `<BackgroundTaskTray />` 后台任务中心（`N0–N4`）**  
> **核对日期**：2026-12-30（同步全站导航历史/Keep-Alive/后台任务中心 `N0–N4`、空间排版 `L0–L6`、`<DataAuditBadge />` / `TearSheetModal`、通用多标的对比 `C1–C6`、全站专业金融图表体系重构 `V1–V8`、多日连续分时与分时多标的叠加 `M1–M4`、量化工作坊全栈增强 `QU1–QU4` / `QD1–QD4` / `QR1–QR6` / `QF1–QF6` / `AE1–AE5` / `QH1–QH4`、全站看盘自由度与多标的 K 线对比 `CK1–CK5`、DPAPI `context_window` 双轨预算、App 根级+9 主视图 `<ErrorBoundary />` 防白屏、**全站界面减负与 `04 投资检验` 升级 `UD1–UD2` / `SV1–SV3`**、全站 **`397`** 活跃路由及 `EG1`/`R4`/`C1` 正式库幂等补表闭环）  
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
- **前端空间排版底座（`tokens.css` / `layout.css` / `responsive.css`）**：
  - 左侧导航固定 `--sidebar-width: 200px`（`repeat(6, minmax(54px, 1fr))` 均分 6 大认知主战区，收紧 `OrbitalBrandCard` 与 `.api-state` 至 `200px` 零溢出），宽屏画布按 `1440 / 1680 / 1920px` 阶梯放宽 `--content-max` 至 `1480 / 1640 / 1760px`；
  - 统一沉淀 4 套空间布局原语：`.sp-bento-12`（`.sp-col-3..12` 12 列非对称网格）、`.sp-workbench-split`（左 `332px`/`360px` 粘性参数/编辑器控台 + 右结果画布）、`.sp-hero-rail`（左主内容滚动列 + 右粘性研究/读数/EOD 核对轨）、`.sp-master-detail`（主从分栏）与 `.sp-sticky-rail`（`top: var(--sp-sticky-top, 104px)`），在 `< 1280px` 视口下于 `responsive.css` 统一降级为单列并解除 sticky；
  - 系统管理运维页（`DataSourcesPanel` `operations`）采用 `.sp-bento-12` `8:4` 分栏：左 8 列 `QdcWatermarkPanel`（9 域水位与盘后 5 步总控），右 4 列 `.sp-sticky-rail` 常驻 `PersonalBackupCard`。
- **核心职责（进入管理页严格 `non-GET=0`）**：
  - **运行与盘后 5 步总控**：QDC 9 域只读水位 + `quant_lake_status`（PIT 列式湖分区/年份/容量/风格与 NLP 因子数只读卡片）+ 显式 `qdc_platform_sync` + **「今日盘后一键更新」（`qdc_eod_update` 0-LLM 工作台：9 域同步 → 五维市场环境快照持久化 → `imai_news` 四桶清洗 → 领域快照刷新 → 简报只读校验 → 量化 PIT 面板刷新（默认关、勾选时自动联动刷新 Lite-Barra 8 风格缓存）→ 盘面派生库同步）**；
  - **统一 LLM 凭证中心与任务路由（ADR-21）**：`ResearchRoutesPanel.tsx` 提供 DPAPI 加密凭证 CRUD（含可配输入上下文上限 `context_window`，联动新闻双轨预算）、连通性实测（403 门禁）及 **4-Tab 图谱式 22 节点主/备凭证绑定**（402/429 自动故障切换 + `💡 推荐` 提示）；`LlmSlotHealthCard` 收敛为简洁 2-Tab 脱敏健康体检（总览与节点路由门禁一览，严守零密钥泄露）；
  - **真·双库只读数据浏览器（`DataBrowserPanel`）**：强制 `?mode=ro` + `PRAGMA query_only=ON` 白名单只读浏览，支持 **「行情参考库 (`qdc_market`)」↔「业务应用库 (`serendipity_app`)」** 胶囊切换，覆盖 `qdc_market.sqlite` 9 域 14 张真实表（`stock_daily`、`stock_valuation_daily`、`stock_mainflow_daily`、`stock_financial_current`、`index_daily`、`board_daily`/`board_member`、`stock_limit_status`、`stock_st`/`stock_suspend` 等）与 `serendipity_app.sqlite` 最新活跃核心表（`matching_network_snapshot_v2`、`standard_object_v2`、`user_watchlist_item_v1`、`quant_*` 等，旧空表折叠归入「历史兼容表」），暗/亮双主题全适配；
  - **运维导航减负收敛（`UD1`）**：`AdminWorkspaceNav.tsx` 与 `DataSourcesPanel.tsx` 已下线原 `optionalDiagnosticItems` 4 项历史/可选诊断入口（「旧证据入口（兼容）」「全市场板块（Choice）」「口径对照」「海外事实」）及顶部冗余 `<DailyWorkflowLinks />`，左侧仅保留 **3 个核心运维 Tab**（`operations` 运行与闭环 / `routes` 任务路由与槽位体检 / `browser` 数据只读浏览）+「前往新闻情报中心 →」外链；`useAdminNavigation.ts` 对旧 URL 参数（如 `?admin_page=evidence|sectors|crosswalk|overseas`）自动优雅回落至 `operations`（不删旧后端 API，确保 100% 契约向后兼容）；
  - **多级 `<ErrorBoundary />` 防白屏免疫**：`v2/frontend/src/components/ui/ErrorBoundary.tsx` 在应用根级与全部 9 大 `<KeepAlivePane>` 主视图分层挂载（含「重试渲染 / 返回首页 / 展开技术细节」自愈卡），配合后端空日期 `facts: {}` 契约守卫与全站 `Object.values/entries/keys(x ?? {})` 防御，杜绝单卡片异常导致全站白屏；
  - 消除空旧宇宙表引起的 `scope_missing` 诊断噪点（默认 `qdc_native_all_a`）；自动调度维持 `enabled=False`。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 图谱工作台（`rev=4` 边角色着色/筛选、M2 纯度、3D/2D/子图、可拖拽三栏、模块化拆解） | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | `VisualWorkbench.tsx` 由 `1,067L` 瘦身至 `430L`；隔离浏览器验通 `rev=4`（90 对象 / 196 边）、着色切换、`demand_pull` 过滤（118 边）、`寒武纪` 纯度 `核心 Core · 100%` 与 `rev=4` 边角色/时滞徽章 |
| 系统管理盘后 5 步总控 + `quant_lake` 水位 + 脱敏槽位/任务门禁总览 | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | 进入管理页严格 `non-GET=0`；9/9 域（`6,806,471` 行）+ `quant_lake` `2026 年 (222.09 MB)` 正常渲染；`include_quant_pit_refresh` 默认未勾选；8 项核心任务门禁一览零密钥泄露 |
| 真·双库只读数据浏览器（`qdc_market` ↔ `serendipity_app`） | `代码已实现` + `隔离双库双主题真浏览器已验` + `离线单测全绿` | `qdc_market` `14/14` 表（`stock_daily` `1,298,445` 行含 `amount_yuan`）与 `serendipity_app` `55/55` 表（`matching_network_snapshot_v2` `4` 行含 `rev=4`）切换预览全通，SQLi 白名单拒收，暗夜/浅色双主题样式已对齐 |
| 前端单体守线、空间排版原语、防白屏边界与懒加载 | `已完成（D2–E7+ / L0–L6 / R1–R6 / C1–C6 / V1–V8 / M1–M4 / QU–QH / CK1–CK5 / UD1–UD2 / SV2 / 301a363）` | `VisualWorkbench.tsx` **`430L < 450L`**、`client.ts`/`styles.css` 薄出口；完成 App 根级 + 9 视图 `<ErrorBoundary />` 防白屏隔离、全站 6 战区与系统管理 `L0–L6` 空间排版重构、`UD1–UD2` 全站减负（含 `NewsIntelligencePage` 懒拆 `StandardProcessingRecords`）、`SV2` 投资检验全 SVG 图表懒拆、**共享专业图表内核 `pro-chart-kit`（`140.19 kB`）**及 **`QuantStudioView` 分块（`473.06 kB`）**，主包 `index-C29MRzyL.js = 406.22 kB < 500 KB`，`0 ': any'` |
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
- **核心 API（全站 `397` 条活跃路由）**：
  - `/api/v2/workbench/{live,articles,graph,trace}`（4 端点，全只读）；
  - `/api/v2/scheduler/*`（**33** 端点：含 `GET /qdc-watermarks` 附带 `quant_lake_status`、`qdc_platform_sync`、`qdc_eod_update` 5 步总控及 `GET /personal-backups` / `POST /personal-backups/create` 个人冷备）；
  - `/api/v2/data-browser/{catalog,records}`（2 端点，支持 `db_target=app|market`）、`/api/v2/history/*`（7）、`/api/v2/universe/*`（8）、`/api/v2/text-research/*`（**13** 端点：含 `slot-health` 及 7 条 DPAPI LLM 凭证与节点路由端点）。

---

## 六、当前保留的演进边界

1. **真实并发活动与异常恢复动态未自然实测**：实时光点高并发槽位流动及连续多日 `qdc_eod_update` 运维观察待日常使用中验证。
2. **大规模图谱物理 GPU 性能未实测**：当前图谱验收为 90 对象/196 边规模，未来扩展至上千对象时需按需压测。
3. **自动后台调度保持关闭**：`scheduler_runtime_v2.enabled=False`，量化 PIT 刷新在盘后一键更新中默认关闭（`include_quant_pit_refresh=False`），均仅支持管理员手动勾选触发。
