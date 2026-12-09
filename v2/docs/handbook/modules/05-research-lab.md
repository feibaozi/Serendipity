# 模块 05 · 单 Agent 量化研究实验室（含多 Agent 封存边界）

> **运行入口**：独立 CLI `python -m app.research_lab.single_agent`（在 `v2/backend` 下使用根 `.venv`）及独立 FastAPI Web `single_agent_web.py`（交接期端口如 `8709`）；独立 `.venv` 后台服务由 `start_research_lab.ps1` 启动于 `8704`  
> **核对日期**：2026-12-09（源码静态审计 + 审批 SOP/进度核验）  
> **权威 SOP 与进度**：[../../research-lab/single-agent/approval-compute-sop.md](../../research-lab/single-agent/approval-compute-sop.md) · [../../research-lab/single-agent/approval-compute-progress.md](../../research-lab/single-agent/approval-compute-progress.md)

---

## 一、模块定位与设计初衷

本模块解决**“当用户提出一个开放式量化观察或研究假设（如换手率极值、反转效应、跨市场共振、资金结构对比）时，如何让 AI 自主查库、设计方法、验证代码，同时严格防止大模型偷看/泄露真实数据或在未经批准时擅自跑重计算”**。

架构历经一次根本路线收敛（[ADR-09](../04-decisions-and-glossary.md)）：
- **现行唯一路线（单 Agent 研究闭环）**：由一个具备完整工具与 Docker 沙箱的单 Agent 端到端完成“探索 → 合成试跑 → 提交待审计划 → 批准后正式计算 → 自主读成果交付”，彻底消除旧多 Agent 体系的角色间传话失真、派工开销和状态同步复杂度；
- **历史封存路线（多 Agent 团队协作）**：已明确封存，仅供追溯，绝不再作为运行或开发路线。

---

## 二、基本功能详细介绍与预期效果

### 2.1 单 Agent 审批计算隔离主链
- **核心源码**：`v2/backend/app/research_lab/{single_agent,single_agent_web,single_agent_tools,single_agent_dataset,single_agent_project,single_agent_execution,method_harness,method_sandbox,library_metadata,runtime}.py`
- **Harness 与 10 个研究工具 + 原生文件/Shell 工具**：
  - `method_harness.py`（`RESEARCH_PROFILE='research_lab:single_agent_runtime'`）禁用 `general_purpose_subagent`、`SummarizationMiddleware` 与 `task` 工具，保留 `TodoListMiddleware`，在 `langsmith.tracing_context(enabled=False)` 下强制走受控模型传输（默认 `deepseek-flash` / `deepseek-v4-pro` 思考模式 `thinking=enabled, reasoning_effort='high'`，强校验 `reasoning_content`）。
  - 10 个自定义研究工具：`catalogue`（只读分页查 QDC 目录，首页自动附带 `published_products`）、`published_daily_catalogue`（只读查平台日线产品元数据，不返回数值）、`check_coverage`（PyArrow 仅投影标的与日期列统计命中行数，前后校验源文件未变）、`prepare_dataset`（**仅落盘逻辑选材与推断 schema，绝不复制真实行情**）、`method_capabilities`、`trial_method`、`submit_plan`、`review_execution`、`remember`、`recall`。
- **三类 Docker 容器的严格物理隔离**（镜像 `python:3.12-slim-bookworm`，uid/gid `1000:1000`，`read_only=True`、`network_mode='none'`、`cap_drop=['ALL']`、`no-new-privileges`、2GiB 内存 / 2 vCPU / 120s 超时 / 128 pids，超限即杀）：
  1. **开发/对话容器**（`single_agent_project.py:113-115`）：挂载 `/workspace`（tmpfs 768MiB, rw）、`/tmp`（tmpfs 128MiB, rw）、`/context`（会话上下文，**ro**）、`/results`（批准后产出，**ro**）、`/library`（共享普通经验 `data-notes/` 与 `methods/`，**rw**）。**绝不挂载 `/inputs` 或 QDC 源库**。
  2. **合成试跑容器**（`Project.trial`）：无任何宿主机 bind mount，仅通过 archive 传入 `/workspace/method`、合成样例 `/workspace/inputs/*` 与可选断言脚本；相同 `(method_version, samples, checks)` 成功结果可缓存复用。
  3. **正式私有执行容器**（`single_agent_execution.py:74-75`）：仅在用户明确授权（`approved=True and start=True`）后新建一次性私有容器，**仅只读挂载本次 `materialize` 生成的派生副本到 `/inputs`**（默认字节预算 512MiB，前后双 SHA-256 核验），且不暴露给 Agent 工具。
- **审批关口与防重复执行**：
  - `submit_plan` 强制要求当前 `method.py` 与最新成功合成试跑 `method_version` 及数据集别名完全一致，冻结代码树与输入选择生成 SHA-256 `plan_id`；任何代码修改立即令旧计划失效（`plan_outdated`）。
  - `execute()` 通过排他创建 `execution-<plan_id>.json`（`open('x') + fsync`）防重：已 `succeeded` 直接返回原记录不重算；未完成/异常状态直接抛错要求人工对账，绝不自动重试。
  - 模型传输层同样通过 `pending-request.json` + `requests/<seal>.json` 防止未知运输自动换号重发。
- **SDK 部署硬自检（`runtime.py:require_runtime`）**：任何领取/发送前强校验 6 个精确依赖版本（`deepagents==0.7.43`、`langchain==1.5.2`、`langgraph==1.2.24`、`langgraph-checkpoint-sqlite==3.1.3`、`pydantic==2.13.4`、`pyarrow==24.0.0`）并强制关闭 LangSmith tracing，缺失即报部署阻断，不回退旧循环。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 单 Agent 开发/试跑/审批/Docker 正式执行/复核交付主链 | `代码已实现` + `包 0–4 真实已验` | 茅台 9 月换手率 Top-3 完整跑通：48 次请求到待审计划（含包 3 一次 404→`FileNotFoundError` 平台通用修复），用户批准后唯一正式执行 1 次产出 3 份成果，重复启动 0 重算 0 新请求；**包 4 证据边界追问仅部分通过**（含未取证股权断言与偏强表述），研究未结项 |
| 自主发现并 `prepare` QDC 发布版日线 | `代码已实现` + `真实模型已验（至 prepare）` | 进度第十轮实证真实 Flash 会话自主调用 `prepare_dataset` 选中 `publication_id=1`（`kind=published_daily`）；另 2026-12-08 计划 `289ad20b` 用原生输入正式执行交付 8 份成果（未结项） |
| 发布版日线进入正式 Docker 容器计算 | `代码已实现` · **未实测** | `materialize` 已支持固定发布版，但尚未有获批新计划驱动发布版进入正式容器实算 |
| 主平台 API / 前端统一接入 | **未接入** | `single_agent*` 在 `v2/backend/app/main.py` 中**零引用**，仅作为独立 CLI 与 `single_agent_web.py` 运行 |
| 封存多 Agent 路由清理 | **未清理（仅流程与门禁封存）** | `main.py` 仍挂载 4 个多 Agent 路由模块共 **112 个端点**及 `research_lifespan`，由 `require_local_operator`、提案直发 403 与默认关闭的离线审阅器门控 |

---

## 四、与其他模块的互动边界

- **← QDC 统一事实底座**：单 Agent 通过 `catalogue` / `published_daily_catalogue` 发现数据，在 `prepare_dataset` 冻结 `product_id` 对应的当时 `publication_id`（审批期间产品版本前进不影响已选输入），按三时间口径和局部缺失原则由 Agent 自行判断样本充分性（平台不替 Agent 做研究决定）。
- **≠ 模块 04（对象研究与静态回测）**：实验室面向开放式量化假设验证与自定义 Python 计算；固定规则个股评价、研究篮子结算与静态回测归模块 04。
- **≠ 模块 06（Obsidian 个人知识库）**：当前研究端向 Obsidian 的自动投递保持**关闭**，不将实验草稿或未结项交付写入正式个人知识库。
- **独立辅件 `qdc_review.py`**：挂载于主 API `/api/v2/research-lab/qdc-read-review`，是针对固定 3 股的旧受控人工交接复核模块，不参与单 Agent 自主闭环。

---

## 五、与数据层的交互

- **只读数据输入**：本地 QDC 源目录 `D:/数据/QDCData`（经 PyArrow 按列投影）、QDC 共享日线库 `get_daily_facts_path()`（`daily_product` / `daily_publication` / `daily_revision`）；只读索引缓存落 `data/single_agent/shared/cache/indexes/<version>/qdc_catalogue.sqlite`。
- **会话存储**：`data/single_agent/<session>/` 下存放 `plan.json`、`datasets/<handle>.json`、`datasets/<handle>-files/`（仅批准后物化）、`execution-<plan_id>.json`、`outputs/<plan_id>/`、`context/`、`pending-request.json`、`requests/<seal>.json` 及 SQLite checkpoint。
- **独立接口**：`single_agent_web.py` 暴露 `GET /runtime`、`GET /research/{session}`、`POST /research/{session}/messages`、`POST /research/{session}/execute`、`GET /research/{session}/artifacts/{filename:path}`。
- **主库 `serendipity_v2.db` 零写入**：单 Agent 闭环不写业务主库。

---

## 六、当前面临的真实缺口与建议动作

1. **【P1】证据边界表达稳定性不足（模型行为缺口）**：
   - 包 4 追问与 QDC 进度第八轮均观察到模型输出存在未取证断言（如股权结构推断）与偏强表述（如“唯一还缺交易日历”），且复核通过仅代表结构完整性而非科学独立复算；目前须保持人工终审与结项关口，不自动结项。
2. **【P1】发布版进入正式容器计算未验 & 两项真实研究未结项**：
   - 需由用户决定既有两项研究（`approval-compute` 与 `289ad20b`）是否结项，并在下一个具体获批计划中顺带验收 `published_daily` 进入正式 Docker 容器。
3. **【P1】前后端入口割裂与封存多 Agent 112 路由历史包袱**：
   - 主平台前端 `/?tool=research-lab` 仍对接旧 `/api/v2/research-lab/*`（112 个封存路由），而真正活跃的单 Agent 运行在独立的 `single_agent_web.py`（未挂载 `main.py`）。建议规划明确的收口：停止维护旧多 Agent 路由并在确认历史只读查询需求后逐步下线/隔离，同时将单 Agent Web 接入统一门户入口。
4. **【P2】文档与代码局部漂移**：
   - `v2/backend/research-runtime/README.md` L15 仍写“Authoring and trial containers have no host mounts”（实际开发容器已挂载 `/context:ro`、`/results:ro`、`/library:rw`），L24 提及的 `model_accessible=false` 字段在源码中并不存在，后续应同步修正。
5. **【P2】探索阶段 Token 成本偏高**：
   - 单题探索至交付实测消耗 58 次/159 万 tokens（复用追问另增 33 次/86 万 tokens），主因模型在探索期多次读取原生辅助表；后续可通过优化 `library/data-notes/` 共享经验与目录首屏精简度降低重复探测。
