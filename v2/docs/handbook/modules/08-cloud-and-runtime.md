# 模块 08 · 本地多运行环境与个人云端部署规划

> **入口与规划文档**：[../../2026-11-07-personal-cloud-data-and-deployment-plan.md](../../2026-11-07-personal-cloud-data-and-deployment-plan.md) · 本地运行红线见 [../06-operations-and-guardrails.md](../06-operations-and-guardrails.md)  
> **核对日期**：2026-12-09（静态核对启动脚本、依赖清单、运维脚本及云端部署专项方案）

---

## 一、模块定位与设计初衷

本模块管辖两层基础设施职责：
1. **当前已落地的本地多环境与运维工具链**：通过物理隔离宿主全业务环境、独立研究 `.venv` 与无网 Docker 容器，解决新旧依赖冲突（如 PyArrow 15 vs 24、FastAPI 0.110 vs 0.115、DeepAgents SDK 精确锁版与 CUDA/embedding 栈隔离）及代码执行安全问题。
2. **远期个人云端部署规划**：在“个人跨设备访问 + 减轻本机容量压力 + 可控月费 + 最少运维复杂度”前提下，制定从本地迁至个人云实例的可验证路线图（**严格声明：方案不等于已购置、已部署或正在运行**）。

---

## 二、基本功能详细介绍与预期效果

### 2.1 当前本地三环境与脚本体系（已落地）
- **宿主全业务环境**（根 `requirements.txt`）：承载 `uvicorn app.main:app --port 8703`、Vite 前端 `5173`、本地 `sentence-transformers` 向量模型、AkShare/Tushare/YFinance 与 Choice 适配器（另保留 V1 Streamlit `8501` 启动脚本 `start_serendipity.cmd`）。
- **独立研究 `.venv` 环境**（`v2/backend/requirements-research.txt` + `start_research_lab.ps1`）：Python 3.13 Windows x64 独立虚拟环境，不继承宿主 site-packages，启动前强制运行 `python -m app.research_lab.runtime` 校验 6 个核心包精确版本与禁 LangSmith tracing，监听 `127.0.0.1:8704`（支持 `-CheckOnly` 纯自检）。
- **无网研究容器镜像**（`v2/backend/research-runtime/Dockerfile`）：`python:3.12-slim-bookworm`，预装 `numpy`/`pandas`/`pyarrow==24.0.0`/`scipy`，承接单 Agent 开发、合成试跑与正式计算。
- **运维脚本工具链**：`v2/scripts/`（16 个：源审计、宇宙日更、QDC 日线发布、历史回补与物化）+ `v2/backend/scripts/`（19 个：Choice 探针/审计/导入/回补、空表重建与封存续跑）+ `scripts/obsidian_market/`（图表、剪藏与个人主库维护）。

### 2.2 个人云端部署规划（设计预期，未施工）
- **推荐配置（方案 B：个人 CPU 云端常驻）**：
  - `4 vCPU / 16 GiB` 普通 CPU 云实例 + `60 GiB` 系统盘 + `300 GiB` 工作盘 + 按量增长标准对象存储（以 500 GB 为月度预算情景，非预买）；
  - 参考预算 **900–1,100 元/月**（不含 LLM、数据套餐、GPU、Choice/Windows 授权与域名备案）；策略为**先短租验收、不包年、不买 GPU、不上传全量 L2**。
- **架构与容量设计**：
  - **保留 SQLite 单写端**：继续使用现有约 40GB SQLite（不迁 PostgreSQL、不跨网打开、不放对象存储），研究元数据用独立 SQLite；大规模分析数据以版本化 Parquet 存私有对象存储 + 工作盘按需缓存（不建 Iceberg/K8s/消息总线）。
  - **16 GiB 内存起步预算**：OS 2 GiB + 业务后端 3 GiB + CPU 向量单副本 4 GiB + 单重研究任务 4 GiB + 余量 3 GiB；磁盘空闲 <20% 告警、<10% 拒大任务。
  - **网络安全与备份**：全路由认证 HTTPS 或私网访问（8703 不裸露公网，前端走静态生产构建不用 5173 dev server）；每日一次 SQLite 一致性备份（留 7 日 + 4 周，拟定目标 RPO≈24h / RTO≈4h，须首次演练后方可宣称达标）。
- **C0–C8 九阶段施工路径**：
  - `C0` 范围/预算/数据商云端许可确认 → `C1` 核实 Choice 目标 OS、CPU 向量正式入口、Vault 边界与真实依赖 → `C2` 本地显式路径与 CPU 向量隔离适配（空路径报错，禁静默建库） → `C3` 短租 4C16G 与预算告警（700/900/1100 元） → `C4` 单一日频小样本 Parquet 走通 → `C5` 单域/限定新闻 + CPU 向量容量与账单实测 → `C6` 停本地写 + 一致性备份校验切换云端单写 → `C7` 可选本地 Vault 领取交付工具 → `C8` 文档与运维交接。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 本地宿主环境（8703/5173）+ 独立研究 `.venv`（8704）+ Docker 3.12 镜像 | `代码与配置已实现` | `requirements.txt`、`requirements-research.txt`、`start_research_lab.ps1`、`Dockerfile` 均齐备；当前进程存活状态`未核实` |
| 35 个 V2/Choice 运维脚本 | `代码已实现` | 分布于 `v2/scripts/`（16）与 `v2/backend/scripts/`（19），具体已运行历史见各专项审计 |
| 个人云端部署（C0–C8） | **`仅设计规划（未施工）`** | 未开通云资源、未迁移主库、未改云端代码；方案中拟新建的 `v2/deploy/personal-cloud/` 与 `test_cloud_runtime_paths.py` 均尚未创建 |

---

## 四、与其他模块的互动边界

- **支撑而非改变业务契约**：运行环境与云部署规划仅为模块 01–07 提供计算、存储与隔离载体，**不得因上云或切环境而扩大数据许可、改变评分/时间口径或自动开启定时调度**。
- **三大强约束外部依赖**：
  1. **Choice**：Excel 插件桥依赖桌面客户端，不适合无桌面 Linux 云机；未核实云端 OS/SDK 许可前不得承诺“完全脱离本机”。
  2. **CPU 向量模型**：必须显式配置设备与路径（CPU 采用 `float32`），禁止 GPU 失败静默降级 CPU；上云前须做 CPU/GPU 冻结样本召回对照。
  3. **Obsidian Vault**：个人知识库保留在本机，不开 SMB 或公网直连，云端阶段仅保留平台变更集待本地工具按需领取。

---

## 五、与数据层的交互

- 本模块直接管理核心路径环境变量：`SERENDIPITY_QDC_ROOT`、`SERENDIPITY_DAILY_FACTS_DB`、`SERENDIPITY_BOARD_FACTS_DB`、`SERENDIPITY_OBSIDIAN_VAULT_PATH`、`SERENDIPITY_PERSONAL_VAULT_ROOT`；
- 强约束：**本地与云端绝不可长期同时写同一套业务库、同时推进同一新闻水位或同时执行日闭环调度**；迁移切换严格采用“停本地写 → SQLite 一致性备份校验 → 云端先只读后单写 → 本地副本置只读离线”。

---

## 六、当前面临的真实缺口与建议动作

1. **【P0 · 工程治理】仓库当前缺少可用 Git 基线**：
   - QDC 施工进度（第 21 轮等）与文档治理进度（包 5/6）均明确记录当前目录无法正常调用 Git 做逐字 diff；在后续频繁代码施工前，建议用户优先确认是否恢复/初始化 Git 仓库以保障回滚与变更审计。
2. **【P1】双环境依赖版本割裂 & 根目录旧 V1 `app.py` 遮蔽风险**：
   - 宿主环境（`FastAPI 0.110` / `PyArrow 15`）与研究 `.venv`（`FastAPI 0.115` / `PyArrow 24`）版本跨度大，且项目根存在 V1 `app.py` 导致在根目录运行 `python -m app.*` 必报导入遮蔽；开发脚本与启动说明需始终强制显式指定解释器与工作目录（`v2/backend`）。
3. **【P2】云端前置依赖尚未验证（暂缓施工）**：
   - `C1` 所需的三项前置（数据商云端存储/外发合同许可、Choice 无桌面 Linux 可行性、CPU 向量冻结样本对照）均未开展；另 DuckDB 虽在 `requirements.txt` 声明但实测本地以 PyArrow 为主。建议在本地 QDC 底座（包 7–11）基本稳定后再按 C0–C8 评估上云。
4. **【P2】`.env.example` 与源码环境变量未完全同步**：
   - 源码实际引用的 `SERENDIPITY_QDC_ROOT`、`SERENDIPITY_DAILY_FACTS_DB`、`SERENDIPITY_BOARD_FACTS_DB`、`SERENDIPITY_PERSONAL_VAULT_*`、`AGNES_API_KEY`、`CHOICE_QUANTAPI_*` 等变量尚未全部补入 `.env.example`，后续建议补全示例注释（严禁写真实值）以降低新环境搭设成本。
