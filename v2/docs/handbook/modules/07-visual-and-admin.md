# 模块 07 · 可视化工作台与系统管理 / 调度编排

> **前端入口**：独立工具 `图谱工作台`（`/?tool=visual-workbench`：匹配网络 / 产业链 / 新闻流程 / 实时流水线）、`系统管理`（`/?view=admin&admin_page=...`：4 组 10 模块）  
> **核对日期**：2026-12-09（源码静态审计 + 权威文档核验）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块包含两项紧密耦合的平台级支撑能力：
1. **可视化工作台（纯只读透视层）**：把平台已发布的标准对象图谱、产业链层级、新闻历史处理回执与实时处理光点直观呈现给用户，帮助验证“一条新闻到底是怎么流经召回、筛选、导航并落到哪些节点上的”。核心原则：**图表展示纯只读（零写盘、零模型调用），且展示本身绝不自动证明数据完整或结论正确**。
2. **系统管理与调度编排（运行中枢与质量治理）**：将 21 阶段日闭环、显式 QDC 日线发布、数据源审计、质量/覆盖诊断、个股异常库与受控修复统一收口到管理员入口，不要求普通用户在日常研究中逐一点击底层工具；同时严守**“日常页面直读业务结果、全库历史审计仅主动触发、自动调度默认关闭”**三条边界。

---

## 二、基本功能详细介绍与预期效果

### 2.1 可视化工作台（V0–V5 全只读架构）
- **后端**：`v2/backend/app/api/workbench.py`、`v2/backend/app/news_policy/{workbench_trace,workbench_activity,live_snapshot}.py`
- **前端**：`v2/frontend/src/pages/VisualWorkbench.tsx`、`api/workbench.ts`、`components/workbench/{GraphCanvas,GraphCanvas2D,WorkflowView,LiveWorkflow,PipelineLanes}.tsx`
- **四大全只读投影能力**（全部强制 SQLite `?mode=ro` + `PRAGMA query_only=ON`，`writes_performed=False`）：
  1. **文章列表**（`GET /workbench/articles`）：分页读取已存新闻处理记录（20 条/页）。
  2. **全球匹配网络与产业链分层**（`GET /workbench/graph?run_key=`）：不传 `run_key` 返回当前发布图谱（`scope="published"`），传入返回新闻冻结图谱（`scope="frozen_run"`，严格校验冻结图/画像/领域配置哈希一致，不一致返回 `unavailable` 绝不用当前配置替代历史）；支持 3D（`GraphCanvas`）与 2D（`GraphCanvas2D`）画布切换；新闻模式按方向着语义色（正向红、负向绿、双向紫、中性蓝灰、未确认关联/待研究赭黄），正负机制并列保留不净额抵消。
  3. **V3 历史回执 + V4 租约只读刷新**（`GET /workbench/trace`）：展示 6 阶段（`ingest/source/recall/screening/navigation/consumption`）与并行宏观共享分支 `shared`，显式隐藏原答/提示词/账号并诚实标出未记录字段；V4 仅在 `status='running' AND lease_until > now` 存在有效租约时开启 3 秒只读轮询（轻量解读仅有新闻级租约，归入 `unverified_running` 不驱动自动刷新），页面隐藏自动暂停。
  4. **实时光点流水线**（`GET /workbench/live`）：只读独立观测库 `news_observation.sqlite3`（读者永不初始化），拼接配置拓扑与 1024 条环形状态转移事件（`news_transitions_v1`），前端 `LiveWorkflow.tsx` 每 1 秒轮询并由 `PipelineLanes` 渲染光点转移，遇裁剪或缺口停止补造动画。

### 2.2 系统管理与调度编排
- **后端**：`v2/backend/app/scheduler/{runs,runtime,rollout,quality_contract,reading}.py`、`api/{scheduler,data_sources,data_history,data_browser,overseas_facts}.py`
- **前端**：`v2/frontend/src/pages/AdminPage.tsx`、`features/admin/DataSourcesPanel.tsx`、`hooks/useAdminNavigation.ts`（4 组 10 模块：运行中枢 `operations/routes`、数据质量 `quality/ledger`、来源治理 `governance/evidence`、数据资产 `browser/sectors/crosswalk/overseas`）。
- **核心编排能力**：
  - **调度运行时（`scheduler/runtime.py` & `reading.py`）**：默认 `enabled=False, mode="manual_until_validated"`（推荐收盘后 17:30，跳过周末）；读接口全走 `?mode=ro` 不触发状态修复，陈旧进程清理（`psutil` 核对 `pid + create_time`）仅在明确写入口触发。
  - **21 阶段日闭环（`DAILY_CLOSEOUT_TASKS`）**：串联源审计 → 市场宇宙日更 → 市场宽度 → 宇宙质量扫描 → Choice 板块 → 海外事实（非阻断） → 新闻日更 → 个股/财务/快照 → 质量缺口复核 → 市场环境 → 题材/阶段/产业链/信号 4 快照 → 质量汇总 → 每日简报；上线评估（`rollout.py`）硬编码 `auto_enable_allowed: False`。
  - **显式 `qdc_daily_publish`**：不属于默认或日闭环 profile，必须显式传入 `tasks` 与完整 `DailyUpdateSettings`（`full_market=False`），缺月卷或空记录即阻断并保留旧版，绝不联网补抓。
  - **统一质量契约与受控修复**（`quality_contract.py`）：统一 8 态词表（`passed / usable_with_proxy / warmup / source_incomplete / source_not_ready / known_exception / blocked / not_applicable`）与去重 `root_causes`，支持 13 种受控修复动作（单次 `MAX_REPAIR_ATTEMPTS=3`）。
  - **主动历史审计边界**：两年全库质量扫描、源审计、历史市场上下文修复/基线审批、历史联动审计全部须管理员显式触发，绝不在页面打开或任务结束后自动扫描；历史调度 profile 强制 `text_observation_cutoff == analysis_cutoff` 防未来泄漏。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 可视化 V0–V5（3D/2D 图谱、产业链分层、V3 历史回执、V4 租约刷新、V5 性能） | `代码已实现` + `当前规模已验` | 正式 8703/5173 只读加载与 90 对象/196 边 600 秒切换观察通过（软件渲染 rAF 约 59.76/s，堆稳定 46.9MiB，中位 GET 851ms） |
| 实时光点流水线（R0–R5） | `代码已实现` + `空闲与隔离已验` | 正式接口与页面空闲状态联合确认通过；**真实并发活动、槽位流动与长时负载未实测** |
| 调度只读分离与显式 `qdc_daily_publish` 作业 | `代码已实现` + `真实隔离已验` | 第 15/16/25 轮实测经 `POST /api/v2/scheduler/runs` 提交 `qdc_daily_publish` 跑通正常新增与缺月卷阻断终态 |
| 21 阶段自动定时日闭环（`daily_closeout`） | `代码已实现` · **默认关闭、未全链验收** | 历史仅完成限定非新闻子集与单日分析快照收口；完整含新闻匹配与无人值守连续多日运行未验收 |
| 前端单体架构现状 | `代码现状` | 无独立 `App.tsx`，`v2/frontend/src/main.tsx` 单文件达 8,419 行，全站基于 URL query 参数切换视图 |

---

## 四、与其他模块的互动边界

- **← 全业务模块（01–04）**：可视化工作台只读投影模块 02 的发布图谱与模块 03 的新闻流水线；系统管理负责调度编排 01–04 的数据刷新、质量诊断与修复，但不替代任何模块的业务判断。
- **→ QDC 底座**：仅通过显式 `qdc_daily_publish` 任务驱动单次指定范围发布，不擅自更改生产切源开关。
- **≠ 模块 05 / 模块 06**：不自动拉起单 Agent 研究计算，不自动触发 Obsidian 正式库投递或内部迭代。

---

## 五、与数据层的交互

- **主库读写表**：`scheduler_runtime_v2`、`pipeline_run_v2`、`data_source_{audit_run,audit_item,audit_job,baseline}_v2`、`data_exception_case_v2`、`llm_task_run_v2`、及 15 张各类 `*_job_v2` 异步作业表；可视化只读主库图谱/新闻表。
- **独立库**：`news_observation.sqlite3`（可视化 `/workbench/live` 只读，新闻工作流写入）。
- **核心 API**：
  - `/api/v2/workbench/{live,articles,graph,trace}`（4 端点，全只读）；
  - `/api/v2/scheduler/*`（30 端点：运行时、任务运行/重试/修复、上线评估、18 个历史回放与物化接口）；
  - `/api/v2/data-sources/*`（6）、`/api/v2/data-browser/*`（2）、`/api/v2/history/*`（67）、`/api/v2/universe/*`（72）。

---

## 六、当前面临的真实缺口与建议动作

1. **【P1】真实并发活动与异常恢复动态未自然实测**：
   - 可视化实时光点、DeepSeek 32 槽/方舟 8 槽实际排队、补答/回退/暂挂/恢复与调度器 `stale/待核实` 提示均仅完成静态或隔离验证，尚待自然运行观测（不建议为验收人工制造付费任务）。
2. **【P1】前端 `main.tsx` 超大单体（8,419 行）维护风险高**：
   - 大量跨页状态（如第 29 轮暴露的每日简报日期状态、`useEffect` 异步覆盖、多页加载态）集中耦合在 `main.tsx`，极易牵一发而动全身；建议在修复具体缺陷时逐步把页面级状态抽离到各 `features/` 或自定义 hook。
3. **【P2】大规模图谱与物理 GPU 性能未实测**：
   - 当前 V5 性能验收仅覆盖 90 对象/196 边；随着未来领域扩张至数百上千对象，需另行验证 3D 聚簇与大 JSON 响应开销。
4. **【P2】完整无人值守日闭环仍待条件齐备后验收**：
   - 依赖 QDC 多域持续到货、新闻时区/成本收口及连续 3 交易日稳定评估，目前保持 `enabled=False` 手动运行。
