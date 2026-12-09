# 06 · 运行环境、红线清单与人工授权关口手册

> **文档角色**：接手开工前的**必读防踩坑手册**（环境拓扑、端口分工、环境变量清单、LLM 路由配置、运维脚本、安全红线与人工授权边界）  
> **核对日期**：2026-12-09（静态核对 `v2/README.md`、`start_research_lab.ps1`、`requirements*.txt`、`.env.example`、`config/llm_routing.yaml`、`v2/scripts/`、`v2/backend/scripts/` 及核心门禁源码；**未读取 `.env` 密钥**）

---

## 一、运行环境与端口拓扑（三大隔离运行环）

Serendipity V2 实际存在 **3 套独立运行环境**，**严禁混用 Python 解释器或混淆端口职责**：

| 运行环 | Python / 依赖来源 | 启动方式 | 端口与访问路径 | 职责与硬性边界 |
|---|---|---|---|---|
| **1. 宿主全业务 V2 环境** | 宿主 Python（如 `C:\veighna_studio\python.exe`）+ 根 `requirements.txt`（含 FastAPI 0.110、PyArrow 15、Sentence-Transformers、AkShare/Tushare/YFinance） | 后端（在 `v2/backend`）：`python -m uvicorn app.main:app --host 127.0.0.1 --port 8703`（加载根 `.env` 用 `--env-file ../../.env`）<br>前端（在 `v2/frontend`）：`npm run dev` | 后端 `127.0.0.1:8703`（`/api/v2/health`）<br>前端 `127.0.0.1:5173`（Vite 代理 `/api -> 8703`） | 主工作台、行情/新闻采集、本地 embedding 向量、Choice 适配器。**切源后 8703 启动常用 `--lifespan off` 避免自动拉起封存研究 worker**。 |
| **2. 独立研究 `.venv` 环境** | 项目根 `.venv/Scripts/python.exe`（Windows x64 Python 3.13，不继承宿主包）+ `v2/backend/requirements-research.txt`（精确锁定 `deepagents==0.7.43`、`langchain==1.5.2`、`langgraph==1.2.24`、`langgraph-checkpoint-sqlite==3.1.3`、`pydantic==2.13.4`、`pyarrow==24.0.0`、`docker==7.2.0`） | 根目录 `./start_research_lab.ps1 -CheckOnly`（只读自检）或 `./start_research_lab.ps1`（启动 8704）<br>单 Agent CLI：`python -m app.research_lab.single_agent`（须在 `v2/backend` 工作目录，防根 `app.py` 遮蔽） | `127.0.0.1:8704`（独立后台，前端代理未切至此）<br>单 Agent 独立 Web 交接期曾运行于 `8707`/`8708`/`8709` | 专供研究实验室 SDK、受控 Docker 调度与本地 QDC。**不含 CUDA/embedding 栈、AkShare/YFinance 或 Choice SDK，绝不能替代宿主全业务环境**。 |
| **3. 受控研究 Docker 容器** | `v2/backend/research-runtime/Dockerfile`（`python:3.12-slim-bookworm`，内置 `numpy`/`pandas`/`pyarrow==24.0.0`/`scipy`） | 由 `method_sandbox.py` 通过本机 Docker 引擎动态拉起 | **完全无网（`network_mode='none'`）** | 非 root `1000:1000`、根文件系统只读、2GiB 内存 / 2 vCPU / 120s 超时 / 128 pids，超时即杀容器。 |
| **辅助独立端口** | 宿主/隔离 Python | `python -m scripts.obsidian_market.start_charts`（加 `--isolation-root` 切隔离）<br>隔离工作台验收曾临时启 `8716`/`5186` | 图表正式 `127.0.0.1:8874` / 隔离 `8896`<br>隔离验收曾用 `8716`/`5186` | 图表服务手动启停，只读 SQLite 与本地 QDC；不可依据历史文档中的陈旧 PID 重启服务。 |

> **关键运行提示**：
> - 仓库根目录存在旧 V1 `app.py`（Streamlit 8501 入口 `start_serendipity.cmd`），从项目根直接 `python -m app.*` 会触发模块名遮蔽；启动 V2 后端或单 Agent CLI 必须将工作目录设为 `v2/backend`。
> - Windows 沙箱下 FastAPI `TestClient` 偶发 `socketpair` 挂起，属已知环境现象，不可误判为业务代码故障。

---

## 二、安全红线清单（严禁触碰）

1. **绝不写入 D 盘只读源目录**：`D:\数据\QDCData` 全程只读；所有平台库、临时件、快照与索引必须落在源目录之外（`daily_update.py` 与 `platform_data/` 已有路径护栏）。
2. **绝不读取或泄露密钥与隐私区**：
   - 不读取、打印或向文档/回执抄录 `.env` 中的任何 API Key / Token / 密码；
   - 严格遵守 `D:/个人知识库/分区/private` 及后代目录**禁读规则**：不读取、不列目录、不搜索、不索引、不根级递归枚举后过滤。
3. **绝不绕过切源守卫与旧源隔离**：
   - 已切源范围（当前为 `600519.XSHG` 2026-12-01~12-07）缺数或错版时，**严禁**关闭 `production_enabled` 悄悄回退旧表或联网补取；
   - 严禁把旧后端托管导出器（`v2/backend/app/knowledge/*`）指向新个人主库 `D:/个人知识库`。
4. **绝不伪造时间、单位、分母或研究结论**：
   - 严禁把 `fetched_at` / 导入时间写成市场可见时间；严禁把日级或无时区新闻补成午夜进入盘中；
   - 严禁猜填 QDC 日线 `amount` 单位；严禁把已知部分成员冒充全体分母；
   - 严禁工程人员代研究 Agent 选择数据、修改研究代码、修补研究结论，或用旧审批重跑已修改的方法；
   - 严禁重发已成功的模型请求或对未知状态的付费请求换号自动重发（先核原票 `pending-request.json` / `requests/<seal>.json`）。
5. **绝不改写历史证据与受保护数据**：
   - `v2/docs/audits/**`、`v2/docs/evidence/**` 与既有已关闭批次状态文件（`trial-state.json`、`permit.json`）保持原样；临时测试产物统一放项目 `_tmp/` 并在收口后清理；
   - 鉴于当前仓库无可用 Git 基线，任何修改前须先确认影响文件清单并在必要时对目标 SQLite 做一致性备份。

---

## 三、强制人工授权关口（必须先得用户明确批准）

任何文档、SOP、脚本或历史批准**都不能自动扩大或继承授权**。以下 7 类动作必须逐项、按明确范围获得用户当次批准：

| 授权关口 | 必须明确的范围要素 | 严禁的越权行为 |
|---|---|---|
| **1. QDC 生产切源 / 扩大范围** | 具体数据类、市场/证券、起始与结束日期、允许用途、对旧全市场任务的影响 | 擅自将 `daily_product.production_enabled` 置 1 或修改 `.env` 的 `SERENDIPITY_DAILY_FACTS_DB` |
| **2. 付费 LLM 外发与模型路由变更** | 具体任务、样本范围/条数、选用模型通道 | 擅自触发全量 1475+ 篇历史新闻匹配、重跑已完成模型调用、开放未验证模型组合 |
| **3. 单 Agent 正式研究计算启动** | 具体 `plan_id`、代码快照、输入选择与预算 | 代用户提交 `approved=True, start=True` 或绕过 `submit_plan` 直接物化真实副本 |
| **4. 单 Agent 研究结项** | 明确会话 ID 与最终交付审阅结果 | 自动置 `closed=True` |
| **5. Obsidian 正式主库写入 / 核心页采纳** | 精确来源/日期/条数（投递批次），或精确提案 ID + 页面基线（四重点页采纳） | 重开已 `closed` 的 S5/Clipper 批次、不经审核修改 `更新需审核: true` 正文、自动执行到期清理 |
| **6. 开启自动后台调度** | 明确目标 profile（`daily_closeout`）与运维窗口 | 未获批准将 `scheduler_runtime_v2.enabled` 置为 True |
| **7. 云端资源采购与正式迁库** | 实例规格、月费预算、数据商云端许可确认 | 未经批准开通收费云资源或切换主库写端 |

---

## 四、环境变量清单（仅变量名与用途，不含任何值）

### `.env.example` 声明项
- **Tushare 与新闻网关**：`TUSHARE_TOKEN`、`TUSHARE_PROXY_TOKEN`、`TUSHARE_OFFICIAL_TOKEN`、`TUSHARE_API_URL`、`TUSHARE_FALLBACK_API_URL`、`TUSHARE_TIMEOUT_SECONDS`、`TUSHARE_POINTS`、`TUSHARE_RATE_LIMIT_PER_MINUTE`；`DATAHUBCO_NEWS_BASE_URL`、`DATAHUBCO_NEWS_API_KEY`、`DATAHUBCO_NEWS_TIMEOUT_SECONDS`；`TUSHARE_RELAY_BASE_URL`、`TUSHARE_RELAY_KEY`、`TUSHARE_RELAY_TIMEOUT_SECONDS`；`FRED_API_KEY`、`NEWSAPI_KEY`。
- **LLM 供应商与多槽位**：`DEEPSEEK_API_KEY`（支持 `_2...` 编号轮询）、`ZHIPU_API_KEY`、`DASHSCOPE_API_KEY`、`NVIDIA_API_KEY`、`VOLCENGINE_API_KEY`、`MISTRAL_API_KEY`、`UPSTAGE_API_KEY`、`JEV_API_KEY` 及 `_2/_3/_4`、`TYPESAFE_API_KEY` 及 `_2/_3/_4`、`ARK_READING_API_KEY`、`ARK_READING_MESSAGES_URL`、`ARK_READING_MODEL`。
- **旧托管知识库**：`SERENDIPITY_OBSIDIAN_VAULT_PATH`。

### 源码与配置额外引用项（未全列于 `.env.example`）
- **QDC 与共享事实库**：`SERENDIPITY_QDC_ROOT`（默认 `D:/数据/QDCData`）、`SERENDIPITY_DAILY_FACTS_DB`（共享日线库路径，切源关键开关之一）、`SERENDIPITY_BOARD_FACTS_DB`（东财发布板块库路径）。
- **Choice 适配器**：`CHOICE_QUANTAPI_USERNAME`、`CHOICE_QUANTAPI_PASSWORD`、`CHOICE_QUANTAPI_PYTHON3`。
- **LLM 补充**：`AGNES_API_KEY`、`XFYUN_API_KEY`。
- **个人知识库隔离门控**：`SERENDIPITY_PERSONAL_VAULT_ROOT`、`SERENDIPITY_PERSONAL_VAULT_SYNTHETIC`（非 `'1'` 时自动阻断工作流自动投递）。
- **研究沙箱与审阅器**：`DOCKER_HOST`（拒绝非本机）、`SERENDIPITY_SANDBOX_TEST_IMAGE`、`RESEARCH_TEAM_LOCAL_OLLAMA`、`RESEARCH_TEAM_LOCAL_OLLAMA_DIGEST`、`LANGSMITH_TRACING` / `LANGCHAIN_TRACING_V2`（由 `runtime.py` 强制置 `false`）。

---

## 五、LLM 路由配置结构（`config/llm_routing.yaml` 与专用通道）

1. **模型注册与预算**：共注册 **19 个模型（9 个 `active: true`、10 个 `active: false`）**；月度预算配置 `monthly_budget_cny: 30`、`over_budget_policy: degrade_to_free`。
2. **三套规则链**：`r_default`（默认，对象建图 3 任务固定走 `ark-deepseek`）、`r_budget_saver`（免费降级）、`r_premium`（顶配），覆盖 `L0a`–`L11` 与 7 个 V2 语义任务。
3. **通用槽位与缓存（`llm_runtime`）**：4 个 `key_slots`（`ark_domain` 并发 1/10 RPM、`agnes_primary` 并发 2/40 RPM、`deepseek_flash` 并发 1/20 RPM、`glm_batch` 并发 1/20 RPM）、16 个 `task_preferences`、默认缓存 TTL 900s；通用 V2 路由始终将每次调用持久化至 `llm_task_run_v2`（YAML 无独立 `audit_enabled` 开关），对象建图 3 任务禁用网关自动 fallback。
4. **新闻与研究专用直连通道（绕过通用 fallback）**：
   - `news_policy/model_transport.py` 与 `research_lab/model_channel.py` 使用独立 `AccountPool`（DeepSeek 每账户上限 16 并发、Typesafe 每账户 8 并发/4 RPS/80K TPM、Ark 全局 `BoundedSemaphore(8)`）；
   - **思考模式硬编码边界**：
     - 单 Agent（`single_agent.py`）：`thinking=enabled` + `reasoning_effort='high'`，强校验返回 `reasoning_content`；
     - 新闻源解析：`thinking=enabled` + `reasoning_effort='low'`；
     - 新闻 DeepSeek 筛选：`thinking=disabled`；
     - 新闻 Qwen 按需精读：`enable_thinking=false`。

---

## 六、常用运维与验证脚本速查（共 35 个）

- **V2 平台与 QDC 脚本（`v2/scripts/`，16 个）**：
  - 审计与扫描：`audit_data_sources.py`、`audit_object_graph_inputs.py`、`scan_daily_universe_quality.py`；
  - 日更与 QDC 发布：`run_daily_universe_update.py`、`run_market_universe_pipeline.py`、`update_qdc_daily.py`；
  - 历史回补与物化：`backfill_market_universe.py`、`run_history_state_backfill.py`、`backfill_corporate_actions.py`、`backfill_financial_bulk.py`、`backfill_stock_valuation.py`、`backfill_market_environment.py`、`backfill_overseas_facts.py`、`backfill_chain_history_mapping.py`、`materialize_historical_analysis.py`、`seed_historical_linkage_fixture.py`。
- **Choice 与维护脚本（`v2/backend/scripts/`，19 个）**：
  - Choice 探针/审计（8 个）：`probe_choice_{excel,quantapi,sector_catalog,time_coverage}.py`、`audit_choice_{cutover,historical_industry,stability,stock_mapping}.py`；
  - Choice 导入/回补/物化（8 个）：`import_choice_sector_facts.py`、`backfill_choice_{sector_history,missing_history_state,missing_stock_daily,suspension_state,zero_volume_state}.py`、`materialize_choice_sector_canonical.py`、`register_choice_industry_source_boundary.py`；
  - 维护与封存续跑（3 个）：`cleanup_legacy_sector_facts.py`、`rebuild_empty_stock_score_snapshot.py`、`continue_sealed_team_review.py`。
- **Obsidian 维护脚本（`scripts/obsidian_market/`）**：`start_charts.py`（正式 8874 / 隔离 8896）、`live_chart.py`、`personal_clips.py`（加 `--formal` 才写正式库）、`clipper.py`（仅隔离）、`preparation.py`（只读 S4 预检）；`limited_trial.py` 与 `clipper_permit.py` 均已永久关闭。
- **常规测试与构建命令**（写操作脚本执行前必先 `--help` 并确认目标库为隔离副本）：
  - 后端单测（`v2/backend`）：`python -m pytest <定向测试文件>`；
  - 前端类型检查与生产构建（`v2/frontend`）：`npm run build`（构建失败视为发布阻断）。
