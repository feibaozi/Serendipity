# 06 · 运行环境、红线清单与人工授权关口手册

> **文档角色**：接手开工前的**必读防踩坑手册**（环境拓扑、端口分工、环境变量清单、LLM 路由配置、运维脚本、安全红线与人工授权边界）  
> **核对日期**：2026-12-21（`v3.0-serendipity-os` 源码、`.env.example`、`config/llm_routing.yaml`、`v2/scripts/` 及安全门禁核验；**未读取 `.env` 密钥**）

---

## 一、运行环境与端口拓扑（三大隔离运行环）

Serendipity V2 实际存在 **3 套独立运行环境**，**严禁混用 Python 解释器或混淆端口职责**：

| 运行环 | Python / 依赖来源 | 启动方式 | 端口与访问路径 | 职责与硬性边界 |
|---|---|---|---|---|
| **1. 宿主全业务 V2 环境** | 宿主 Python（`C:\veighna_studio\python.exe`，3.13.8）+ 根 `requirements.txt`（已实证含 FastAPI、PyArrow、NumPy/Pandas/SciPy、`duckdb 2.0.1`、`polars 2.2.0`、`cvxpy 1.9.4`、`lightgbm 4.7.0`、`shap 0.54.1`、`scikit-learn 1.9.1`、`statsmodels 0.14.6`、`numba 0.65.1`、`torch 2.13.0+cu130` 适配本机 RTX 5060 8 GB、Sentence-Transformers、AkShare/Tushare/YFinance） | 后端（在 `v2/backend`）：`python -m uvicorn app.main:app --host 127.0.0.1 --port 8703`（`main.py` 已支持安全自动加载根 `.env`，也可显式 `--env-file ../../.env`）<br>前端（在 `v2/frontend`）：`npm run dev`（或双击桌面 `Serendipity V2.lnk` 无弹窗启动） | 后端 `127.0.0.1:8703`（`/api/v2/health`）<br>前端 `127.0.0.1:5173`（Vite 代理 `/api -> 8703`） | 主工作台、QDC 双库读面、新闻筛选/问答、Choice 适配器，以及已收官的**量化工作坊（`/?view=quant`，增量依赖仅装在宿主环境、绝不碰研究 `.venv`）**。**默认 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0` 下封存多 Agent 路由与后台线程真正懒加载 0 启动**。 |
| **2. 独立研究 `.venv` 环境** | 项目根 `.venv/Scripts/python.exe` 或 `v2/backend/.venv/Scripts/python.exe`（Python 3.13，不继承宿主包）+ `v2/backend/requirements-research.txt`（锁定 `deepagents==0.7.43`、`langchain==1.5.2`、`langgraph==1.2.24`、`langgraph-checkpoint-sqlite==3.1.3`、`pydantic==2.13.4`、`pyarrow==24.0.0`、`docker==7.2.0`） | **方案 A（默认）**：主前端 `/?tool=research-lab` 经 `single_agent_bridge.py` 受控子进程拉起 CLI<br>独立自检：`./start_research_lab.ps1 -CheckOnly` / 单 Agent CLI：`python -m app.research_lab.single_agent`（工作目录 `v2/backend`） | 主平台统一入口 `5173 -> 8703`；独立旧调试口 `127.0.0.1:8704` / `8709` | 专供研究实验室 SDK、受控 Docker 调度与本地 QDC。**不含 CUDA/embedding 栈、AkShare/YFinance 或 Choice SDK，绝不能替代宿主全业务环境**。 |
| **3. 受控研究 Docker 容器** | `v2/backend/research-runtime/Dockerfile`（`python:3.12-slim-bookworm`，内置 `numpy`/`pandas`/`pyarrow==24.0.0`/`scipy`） | 由 `method_sandbox.py` 通过本机 Docker 引擎动态拉起 | **完全无网（`network_mode='none'`）** | 非 root `1000:1000`、根文件系统只读、2GiB 内存 / 2 vCPU / 120s 超时 / 128 pids，超时即杀容器。 |
| **辅助独立端口** | 宿主/隔离 Python | `python -m scripts.obsidian_market.start_charts`（加 `--isolation-root` 切隔离） | 图表正式 `127.0.0.1:8874` / 隔离 `8896` | 图表服务手动启停，只读 `qdc_market.sqlite` 与本地 QDC。 |

> **关键运行提示**：
> - 根目录 V1 遗产（原 `app.py`、`start_serendipity.cmd` 等 470 文件）已于包 D0 物理清除，但启动 V2 后端或单 Agent CLI 仍须将工作目录设为 `v2/backend`（确保 `app.*` 相对导入正确）。
> - Windows 沙箱下 FastAPI `TestClient` 偶发 `socketpair` 挂起，属已知环境现象；沙箱内只跑纯单测（`pytest -m core --basetemp ../../_tmp/pytest-<tag>`），HTTP/浏览器验收使用隔离本地进程。
> - 若 Git 写操作在沙箱内遇到 `.git/*.lock` 冲突，仅重跑该单条 Git 写命令；仓库已有完整 Git 历史与 `v2.0-qdc-unified`、`v2.1-slim-clean`、`v2.2-ui-productized`、`v2.3-product-closure`、`v2.4-quant-core`、`v2.5-quant-pro`、`v2.6-quant-frontier`、`v2.7-quant-ai`、`v2.8-workbench-cockpit`、`v2.9-domain-graph-pro`、`v2.10-graph-quant-ready`、`v2.11-news-intel-pro`、`v2.12-stock-research-pro`、`v2.13-workbench-admin-pro`、`v3.0-serendipity-os` 十五个里程碑标签，**严禁改写或删除既有黄金标签**。

---

## 二、安全红线清单（严禁触碰）

1. **绝不写入 D 盘只读源与正式库**：
   - `D:\数据\QDCData` 全程只读（`?mode=ro`）；早期 `data/serendipity_v2.db`（37.35 GB）已于 2026-12-22 经用户授权退役删除，现由 D 盘 `backups/2026-12-10-pre-g2` 与 `v3.0` 一键个人资产冷备承接容灾；
   - 严禁向 D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）写入测试数据或执行 `DROP TABLE`；所有测试/浏览器写验收必须在 `_tmp/<tag>/` 副本执行并在提交前删净。
2. **绝不读取或泄露密钥与隐私区**：
   - 不读取、打印或向文档/回执/API 抄录 `.env` 中的任何 API Key / Token / 密码（`slot_health.py` 仅允许返回脱敏槽位号、配置布尔值与状态）；
   - 严格遵守 `D:/个人知识库/分区/private` 及后代目录**禁读规则**：不读取、不列目录、不搜索、不索引。
3. **绝不绕过切源守卫与旧导出隔离**：
   - 统一市场读取单轨走 `SERENDIPITY_MARKET_DB`（`qdc_market.sqlite`），**严禁**在缺数或故障时静默回退旧表或联网补取；
   - 旧后端 `v2/backend/app/knowledge/*` 已物理下线，前端 Obsidian 卡片导出仅允许纯剪贴板复制，**绝不自动写盘 `D:/个人知识库`**。
4. **绝不伪造时间、单位、分母或研究结论**：
   - 严禁把 `fetched_at` 写成市场可见时间；日级/未知时区新闻 `intraday_strict=True` 仍硬阻断，盘后放行必须显式标 `intraday_usable=False`；
   - 严禁把东财已观测部分成员冒充全体分母（保持 `expected_member_count=NULL, member_ranking_ready=False`）；
   - 严禁工程人员代研究 Agent 修改研究代码/答案，或绕过 `submit_plan` + `approved=True & start=True` 审批链。
5. **绝不改写历史证据与封存多 Agent 资产**：
   - `v2/docs/audits/**`、`v2/docs/evidence/**` 保持原样；封存多 Agent 源码（`research_lab/` 非 `single_agent*`、`api/research_*`、`tests/sealed_multi_agent/`、`pages/Research*.tsx`）保持 **0 删除、默认 0 导入**。

---

## 三、强制人工授权关口（必须先得用户明确批准）

| 授权关口 | 必须明确的范围要素 | 严禁的越权行为 |
|---|---|---|
| **1. QDC 正式双库建库/切源与正式库变更** | 目标库路径、一致性备份留证、验证回执 | 未经授权直接切换正式 `.env` 或修改 D 盘正式库 |
| **2. 付费 LLM 外发与模型路由变更** | 具体任务、样本范围/条数、选用模型通道（如 `manual-navigate` 勾选 1–5 篇、`retry-failed` 单篇断点重试、`/text-research/ask` 按需精读、`/research/events/{id}/ai-report` 事件 AI 复盘与 `/research/daily-brief-comment` AI 简评、`single-agent` 发起对话、量化副驾 `confirm_paid_llm=true` 写端点） | 擅自触发全量历史新闻匹配、动作总线自动提交单 Agent 提问、绕过 `confirm_paid_llm=true` 调起按需精读/重试/AI 复盘/AI 简评/量化副驾、重跑已完成模型调用、自动化测试中 `llm_calls > 0` |
| **3. 单 Agent 正式研究计算启动** | 具体 `plan_id`、代码快照、输入选择与预算 | 代用户提交 `approved=True, start=True` 或绕过 `submit_plan` 直接物化真实副本 |
| **4. 单 Agent 研究结项** | 明确会话 ID 与最终交付审阅结果 | 未经用户确认自动置 `closed=True` |
| **5. Obsidian 正式主库写入 / 核心页采纳** | 精确来源/日期/条数，或精确提案 ID + 页面基线 | 不经审核修改 `更新需审核: true` 正文、自动写入 `D:/个人知识库` |
| **6. 开启自动后台调度** | 明确目标 profile 与运维窗口 | 未获批准将 `scheduler_runtime_v2.enabled` 置为 `True` |
| **7. 云端资源采购与正式迁库** | 实例规格、月费预算、数据商云端许可确认 | 未经批准开通收费云资源或切换主库写端 |

---

## 四、环境变量清单（仅变量名与用途，不含任何值）

- **统一双库、只读源与量化列式湖（核心）**：`SERENDIPITY_QDC_ROOT`（默认 `D:/数据/QDCData`）、`SERENDIPITY_MARKET_DB`（指向 `D:\数据\SerendipityDATAbase\qdc_market.sqlite`）、`SERENDIPITY_APP_DB`（指向 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite`）、`SERENDIPITY_QUANT_LAKE_ROOT`（已正式生效，默认 `D:\数据\SerendipityDATAbase\quant_lake`，严禁指向 `QDCData` 内）、`SERENDIPITY_BACKUP_DIR`（可选覆盖个人资产冷备目录，默认 `D:\数据\SerendipityDATAbase\backups`，严禁指向 `QDCData` 或 `D:\个人知识库`）、`SERENDIPITY_INCLUDE_LEGACY_SCHEMA`（仅建库兼容开关）。
- **封存隔离与研究沙箱**：`SERENDIPITY_ENABLE_SEALED_MULTI_AGENT`（默认 `0`）、`SERENDIPITY_RESEARCH_VENV_PYTHON`（可选覆盖方案 A 桥接 `.venv` Python 路径）、`SERENDIPITY_SINGLE_AGENT_ROOT`、`DOCKER_HOST`（拒绝非本机）、`SERENDIPITY_SANDBOX_TEST_IMAGE`、`LANGSMITH_TRACING` / `LANGCHAIN_TRACING_V2`（由 `runtime.py` 强制置 `false`）。
- **LLM 供应商与多槽位**：`DEEPSEEK_API_KEY`（支持 `_2/_3/_4` 编号轮询）、`ZHIPU_API_KEY`、`DASHSCOPE_API_KEY`、`NVIDIA_API_KEY`、`VOLCENGINE_API_KEY`、`MISTRAL_API_KEY`、`UPSTAGE_API_KEY`、`JEV_API_KEY`（支持 `_2/_3/_4`）、`TYPESAFE_API_KEY`（支持 `_2/_3/_4`）、`ARK_READING_API_KEY`、`ARK_READING_MESSAGES_URL`、`ARK_READING_MODEL`、`AGNES_API_KEY`、`XFYUN_API_KEY`。
- **外部行情/新闻网关与 Choice（可选辅助）**：`TUSHARE_TOKEN`、`TUSHARE_PROXY_TOKEN`、`TUSHARE_OFFICIAL_TOKEN`、`TUSHARE_API_URL`、`TUSHARE_FALLBACK_API_URL`、`TUSHARE_TIMEOUT_SECONDS`、`TUSHARE_POINTS`、`TUSHARE_RATE_LIMIT_PER_MINUTE`；`DATAHUBCO_NEWS_BASE_URL`、`DATAHUBCO_NEWS_API_KEY`、`DATAHUBCO_NEWS_TIMEOUT_SECONDS`；`TUSHARE_RELAY_BASE_URL`、`TUSHARE_RELAY_KEY`、`TUSHARE_RELAY_TIMEOUT_SECONDS`；`FRED_API_KEY`、`NEWSAPI_KEY`；`CHOICE_QUANTAPI_USERNAME`、`CHOICE_QUANTAPI_PASSWORD`、`CHOICE_QUANTAPI_PYTHON3`。
- **个人知识库隔离门控**：`SERENDIPITY_PERSONAL_VAULT_ROOT`、`SERENDIPITY_PERSONAL_VAULT_SYNTHETIC`（非 `'1'` 时阻断工作流自动投递）。

---

## 五、LLM 路由配置结构（`config/llm_routing.yaml` 与专用通道）

1. **模型注册与预算**：共注册 **19 个模型（9 个 `active: true`、10 个 `active: false`）**；月度预算配置 `monthly_budget_cny: 30`、`over_budget_policy: degrade_to_free`。
2. **三套规则链**：`r_default`（默认，领域向导与对象建图 5 任务 `L0a_domain_wizard`、`object_identity_resolve_v1`、`object_profile_extract_v1`、`object_relation_proposal_v1`、`object_edge_role_classify_v1` 统一走 DeepSeek 官方单槽 `deepseek-flash`/`deepseek_flash` 且禁用其他模型 fallback）、`r_budget_saver`（免费降级）、`r_premium`（顶配），覆盖 `L0a`–`L11` 与 8 个 V2 语义任务。
3. **通用槽位、缓存与脱敏健康看板**：4 个通用 `key_slots`、`16` 个 `task_preferences`、默认缓存 TTL `900s`、全量持久化 `llm_task_run_v2`；`app/llm/slot_health.py` 汇总 7 日 DB 统计 + 运行时内存态（`deepseek_screening.py` 命中 402/401&403/429/成功时实时回写）对外提供脱敏健康状态。
4. **新闻与研究专用直连通道（绕过通用 fallback）**：
   - `news_policy/model_transport.py` 与 `research_lab/model_channel.py` 使用独立 `AccountPool`（DeepSeek 每账户上限 16 并发、Typesafe 每账户 8 并发/4 RPS/80K TPM、Ark 全局 `BoundedSemaphore(8)`）；
   - **思考模式硬编码边界**：单 Agent（`thinking=enabled, reasoning_effort='high'`）；新闻源解析（`thinking=enabled, reasoning_effort='low'`）；新闻 DeepSeek 筛选（`thinking=disabled`）；新闻 Qwen 按需精读（`enable_thinking=false`）。

---

## 六、常用运维、验证与测试命令速查

- **QDC 统一双库脚本（`v2/scripts/`）**：
  - `sync_qdc_market.py`：9 域全量/增量幂等同步至 `qdc_market.sqlite`；
  - `migrate_app_db_selective.py`：选择性迁移 28 张白名单表至 `serendipity_app.sqlite`（已于包 S2 建成）。
- **Obsidian 维护脚本（`scripts/obsidian_market/`）**：`start_charts.py`（正式 8874 / 隔离 8896）、`live_chart.py`（已切 `qdc_market.sqlite`）、`personal_clips.py`（加 `--formal` 才写正式库）、`clipper.py`（仅隔离）、`preparation.py`（只读 S4 预检）。
- **标准回归与构建命令**（严格遵守 [AGENTS.md](../../../AGENTS.md)）：
  - 后端核心回归（`v2/backend`，`<35s`）：`python -m pytest -m core -q --basetemp ../../_tmp/pytest-<tag>`（跑完即删 `_tmp/pytest-<tag>`）；
  - 前端类型检查与构建（`v2/frontend`）：`npm run build`（要求 `tsc -b && vite build` 零错、主包 `index-*.js < 500 KB`）；
  - 手册内链校验：检查 `v2/docs/handbook/` 全量相对 Markdown 链接 `broken=0`。
