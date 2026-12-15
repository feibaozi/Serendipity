# 模块 07 · 可视化工作台与系统管理 / 调度编排

> **前端入口**：独立工具 `图谱工作台`（`/?tool=visual-workbench`：3D 力导向 / 2D 分层拓扑 / 聚焦子图 + 可拖拽三栏 + `MagicCard` + 深链聚焦）、`系统管理`（`/?view=admin&admin_page=...`：核心运维 + 折叠历史诊断）  
> **核对日期**：2026-12-16（`v2.8-workbench-cockpit`：前端拆分、图谱工作台翻新、管理页瘦身、`qdc_eod_update`、`LlmSlotHealthCard` 实时槽位健康、新增通用 `<Accordion />` 与工作台懒加载拆包）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块包含两项紧密耦合的平台级支撑能力：
1. **可视化工作台（纯只读透视层）**：把平台已发布的标准对象图谱、产业链层级、新闻历史处理回执与实时处理光点直观呈现给用户，帮助验证“一条新闻到底是怎么流经召回、筛选、导航并落到哪些节点上的”。核心原则：**图表展示纯只读（零写盘、零模型调用），且展示本身绝不自动证明数据完整或结论正确**。
2. **系统管理与调度编排（运行中枢与质量治理）**：将 21 阶段日闭环、显式 QDC 日线发布、数据源审计、质量/覆盖诊断、个股异常库与受控修复统一收口到管理员入口，不要求普通用户在日常研究中逐一点击底层工具；同时严守**“日常页面直读业务结果、全库历史审计仅主动触发、自动调度默认关闭”**三条边界。

---

## 二、基本功能详细介绍与预期效果

### 2.1 可视化图谱工作台（V0–V5 全只读 + P1 产品化终端）
- **后端**：`v2/backend/app/api/workbench.py`、`v2/backend/app/news_policy/{workbench_trace,workbench_activity,live_snapshot}.py`
- **前端**：`v2/frontend/src/pages/VisualWorkbench.tsx`、`api/workbench.ts`、`components/workbench/{GraphCanvas,GraphCanvas2D,WorkflowView,LiveWorkflow,PipelineLanes}.tsx`
- **产品化布局与全只读能力**（全部强制 `?mode=ro` + `PRAGMA query_only=ON`，`writes_performed=False`）：
  1. 玻璃态顶栏（返回主站、领域选择、节点检索、`FluidTabs` 切换 **3D 力导向 / 2D 分层拓扑 / 聚焦子图**、暗/亮双主题、减弱动效、全屏沉浸切换）；
  2. `react-resizable-panels` 可拖拽三栏（左对象树筛选、中全高画布 + 悬浮 HUD、右 `MagicCard` 分段详情卡，含 `<ResearchActionBar />`）并支持 `?tool=visual-workbench&domain_id=...&object_id=...` 深链自动聚焦；
  3. 完整保留 V3 历史回执、V4 租约只读刷新与 `news_observation.sqlite3` 实时光点流水线。

### 2.2 系统管理与 QDC 运维中枢
- **后端**：`v2/backend/app/scheduler/{runs,qdc_runs,runtime,rollout,quality_contract,reading}.py`、`api/{scheduler,data_history,data_browser,market_universe,overseas_facts}.py`、`app/llm/slot_health.py`
- **前端**：`v2/frontend/src/pages/AdminPage.tsx`、`features/admin/{DataSourcesPanel,ResearchRoutesPanel}.tsx`（`DataSourcesPanel` 强类型 6 props，`: any = 0`）、`components/admin/{AdminWorkspaceNav,QdcWatermarkPanel,LlmSlotHealthCard}.tsx`
- **精简后核心职责（进入管理页严格 `non-GET=0`）**：
  - **运行与闭环**：QDC 9 域只读水位看板 + 显式 `qdc_platform_sync` + 「今日盘后一键更新」（`qdc_eod_update`，串联 9 域同步 → 水位 → `imai_news` 入库 → 简报校验，默认 0 LLM）；
  - **任务路由与槽位体检**：模型路线切换 + `LlmSlotHealthCard`（脱敏展示 DeepSeek/Qwen/Ark 槽位状态，与 `deepseek_screening.py` 402/403/429/healthy 实时联动，0 密钥泄露）；
  - **数据只读浏览**（`DataBrowserPanel`）；原旧 Choice 板块、口径对照与海外事实收归默认折叠的「历史 / 可选源诊断」分组，原「证据与文本」已独立为一级页面 `?view=news`；自动调度维持 `enabled=False`。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 图谱工作台（3D/2D/子图、可拖拽三栏、`MagicCard`、深链聚焦） | `代码已实现` + `正式双库与隔离浏览器双主题已验` | 90 对象/196 边两域联合图 `revision 3` 与暗夜/浅色双主题、深链 `object_id` 定位全部通过 |
| 系统管理 QDC 9 域水位 + `qdc_eod_update`（0 LLM）+ 脱敏槽位健康 | `代码已实现` + `隔离浏览器与单测已验` | 进入管理页 `non-GET=0`；`qdc_eod_update` 4 步流光工作台全链 `succeeded`（`llm_calls=0`）；`slot_health` 零密钥泄露且实时响应 402 切槽 |
| 前端单体拆解与懒加载 | `已完成（D2/U0–U5/P0–P5/Q1–Q6/W0–W4）` | `main.tsx` 已拆至 `<800` 行、`client.ts`（11 行）/`styles.css`（10 行）保持薄出口；新增通用 `<Accordion />` 原语；主包 `index-*.js = 455.29 kB < 500 KB`，`QuantStudioView`（`193.54 kB`）、`WorkspaceDeepAccordions`（`30.13 kB`）、`GraphCanvas` 与重图全部懒加载 |
| 实时光点并发活动与大规模图谱 GPU 压测 | `空闲与隔离已验` · **真实高并发未实测** | 空闲状态确认通过，真实高并发排队与上千对象图谱性能待按需实测 |

---

## 四、与其他模块的互动边界

- **← 全业务模块（01–04）**：可视化工作台只读投影模块 02 的发布图谱与模块 03 的新闻流水线；系统管理负责调度编排 01–04 的数据刷新、质量诊断与修复，但不替代任何模块的业务判断。
- **→ QDC 底座**：仅通过显式 `qdc_platform_sync` 与 `qdc_eod_update`（0 LLM）驱动增量同步，不擅自更改生产切源开关（旧 `qdc_daily_publish` 已于包 D1 下线）。
- **≠ 模块 05 / 模块 06**：不自动拉起单 Agent 研究计算，不自动触发 Obsidian 正式库投递或内部迭代。

---

## 五、与数据层的交互

- **主库读写表**：`scheduler_runtime_v2`、`pipeline_run_v2`、`data_source_{audit_run,audit_item,audit_job,baseline}_v2`、`data_exception_case_v2`、`llm_task_run_v2`、及 15 张各类 `*_job_v2` 异步作业表；可视化只读主库图谱/新闻表。
- **独立库**：`news_observation.sqlite3`（可视化 `/workbench/live` 只读，新闻工作流写入）。
- **核心 API**：
  - `/api/v2/workbench/{live,articles,graph,trace}`（4 端点，全只读）；
  - `/api/v2/scheduler/*`（31 端点：含 `GET /qdc-watermarks`、`qdc_platform_sync`、`qdc_eod_update` 与历史回放接口）；
  - `/api/v2/data-browser/*`（2）、`/api/v2/history/*`（7）、`/api/v2/universe/*`（8）、`/api/v2/text-research/slot-health`（1）。

---

## 六、当前保留的演进边界

1. **真实并发活动与异常恢复动态未自然实测**：实时光点高并发槽位流动及连续多日 `qdc_eod_update` 运维观察待日常使用中验证。
2. **大规模图谱物理 GPU 性能未实测**：当前图谱验收为 90 对象/196 边规模，未来扩展至上千对象时需按需压测。
3. **自动后台调度保持关闭**：`scheduler_runtime_v2.enabled=False`，仅支持管理员手动触发闭环。
