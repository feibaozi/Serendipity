# 模块 05 · 单 Agent 量化研究实验室（含多 Agent 封存边界）

> **前端入口**：主平台工具页 `/?tool=research-lab`（方案 A 受控 `.venv` 桥接，10 个 `/api/v2/single-agent/*` 端点）；独立 CLI `python -m app.research_lab.single_agent`（工作目录 `v2/backend`，使用 `.venv`）与 `single_agent_web.py`  
> **核对日期**：2026-12-23（在 `v2.3-product-closure` 基础上完成：`model_channel.py` 接入统一 DPAPI UI LLM 凭证池，完整尊重用户配置的 `max_tokens`/`thinking` 与主/备 402/429 自动容灾，并清理 `ResearchLab.tsx` 过时 `8704 独立进程` 提示文案）  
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
  - `method_harness.py`（`RESEARCH_PROFILE='research_lab:single_agent_runtime'`）禁用 `general_purpose_subagent`、`SummarizationMiddleware` 与 `task` 工具，保留 `TodoListMiddleware`，在 `langsmith.tracing_context(enabled=False)` 下经 `model_channel.py` 走受控模型传输（已接入统一 DPAPI UI 凭证池 `single_agent_lab` 节点，支持主/备 402/429 切换并完整尊重用户配置的 `max_tokens` 与 `thinking` 模式；默认推荐 `Thinking 开 · max_tokens ≥ 32768`）。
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
| 单 Agent 开发/试跑/审批/Docker 正式执行/复核交付主链 | `代码已实现` + `包 S8 正式容器实算已验` | 茅台 9 月换手率样本 + 包 S8 `qdc-s8-amount-yuan-202612`（`qdc.stock_daily` `publication_id=3`，6/6 交易日 VWAP 落入 `[low, high]`，3 份不可变成果，重复启动 0 重算，`closed=false`）全部通过 |
| 主平台方案 A 受控 `.venv` 桥接与前端交互闭环 | `代码已实现` + `离线单测与隔离浏览器已验（mock 0 调用）` | `single_agent_bridge.py` + `api/single_agent.py`（10 端点）+ `ResearchLab.tsx` 打通「+ 新建研究（含 3 个示例模板与动作总线 URL 预填不自动提交）」「多轮 Composer」「ThinkingOrbs 轮询」「人工结项 `closure.json`」，并发互斥锁与脱敏报错通过（真实端到端模型联调 FP1 待按需实测） |
| 封存多 Agent 路由物理隔离 | `已完成（零删除）` | `main.py` 条件内真懒加载，默认 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 下 0 导入、0 路由（原 112 路由不挂载），`492` 封存测试 100% 保留于 `tests/sealed_multi_agent/` |

---

## 四、与其他模块的互动边界

- **← QDC 统一事实底座**：单 Agent 通过 `catalogue` / `published_daily_catalogue` 发现数据，在 `prepare_dataset` 冻结 `product_id` 对应的当时 `publication_id`（审批期间产品版本前进不影响已选输入），按三时间口径和局部缺失原则由 Agent 自行判断样本充分性（平台不替 Agent 做研究决定）。
- **≠ 模块 04（对象研究与静态回测）**：实验室面向开放式量化假设验证与自定义 Python 计算；固定规则个股评价、研究篮子结算与静态回测归模块 04。
- **≠ 模块 06（Obsidian 个人知识库）**：当前研究端向 Obsidian 的自动投递保持**关闭**，不将实验草稿或未结项交付写入正式个人知识库。
- **独立辅件 `qdc_review.py`**：挂载于主 API `/api/v2/research-lab/qdc-read-review`，是针对固定 3 股的旧受控人工交接复核模块，不参与单 Agent 自主闭环。

---

## 五、与数据层的交互

- **只读数据输入**：`single_agent_dataset.py` 已接入 `qdc_market.sqlite`（`SERENDIPITY_MARKET_DB`，暴露 `qdc.stock_daily` 等目录与 `amount_yuan`/`volume_shares`）及本地只读 `D:/数据/QDCData`；只读索引缓存落 `data/single_agent/shared/cache/indexes/<version>/qdc_catalogue.sqlite`。
- **会话存储**：`data/single_agent/<session>/` 下存放 `plan.json`、`turn_status.json`、`closure.json`、`datasets/<handle>.json`、`datasets/<handle>-files/`（仅批准后物化）、`execution-<plan_id>.json`、`outputs/<plan_id>/`、`context/`、`pending-request.json`、`requests/<seal>.json` 及 SQLite checkpoint。
- **主平台与独立接口**：主平台 `api/single_agent.py` 暴露 10 个端点（`catalogue`、`runtime-status`、`sessions`、`messages`、`turn-status`、`close`、`artifacts`、`execute`）；独立 `single_agent_web.py` 仍保留作为备用。
- **业务库零写入**：单 Agent 闭环不写 `serendipity_app.sqlite` / `qdc_market.sqlite`。

---

## 六、当前保留的演进边界

1. **证据边界人工终审与人工结项**：模型交付仍保持人工审阅与手动结项（当前 `qdc-s8-amount-yuan-202612` 等会话保持 `closed=false` 等待用户决定）。
2. **方案 A 真实端到端模型提问联调（FP1）**：主前端新建与多轮 Composer 在离线与浏览器中以 mock 验证通过（`llm_calls=0`），真实大模型联调按需由用户触发确认。
3. **探索阶段 Token 成本优化**：后续可通过优化 `library/data-notes/` 共享经验继续压降探索轮次。
