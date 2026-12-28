# 模块 08 · 本地多运行环境与个人云端部署规划

> **入口与规划文档**：[../../2026-11-07-personal-cloud-data-and-deployment-plan.md](../../2026-11-07-personal-cloud-data-and-deployment-plan.md) · 本地运行红线见 [../06-operations-and-guardrails.md](../06-operations-and-guardrails.md)  
> **核对日期**：2026-12-29（`v3.0-serendipity-os` 及后续稳固演进：统一双库 + `quant_lake` 10 年 PIT 底座、方案 A `.venv` 桥接、DPAPI 加密凭证路径、独立官网 `website/` 与十五个黄金里程碑标签就绪）

---

## 一、模块定位与设计初衷

本模块管辖两层基础设施职责：
1. **当前已落地的本地多环境与运维工具链**：通过物理隔离宿主全业务环境、独立研究 `.venv` 与无网 Docker 容器，解决新旧依赖冲突（如 PyArrow 15 vs 24、FastAPI 0.110 vs 0.115、DeepAgents SDK 精确锁版与 CUDA/embedding 栈隔离）及代码执行安全问题。
2. **远期个人云端部署规划**：在“个人跨设备访问 + 减轻本机容量压力 + 可控月费 + 最少运维复杂度”前提下，制定从本地迁至个人云实例的可验证路线图（**严格声明：方案不等于已购置、已部署或正在运行**）。

---

## 二、基本功能详细介绍与预期效果

### 2.1 当前本地三环境与脚本体系（已落地）
- **宿主全业务环境**（根 `requirements.txt`）：承载 `uvicorn app.main:app --port 8703`、Vite 前端 `5173`、本地 `sentence-transformers` 向量模型、AkShare/Tushare/YFinance 与 Choice 适配器（原 V1 `8501` 与 `start_serendipity.cmd` 已于包 D0 清除）。
- **独立研究 `.venv` 环境**（`v2/backend/requirements-research.txt` + `start_research_lab.ps1`）：Python 3.13 独立虚拟环境，不继承宿主 site-packages；主后端已通过方案 A（`single_agent_bridge.py`）受控子进程拉起 CLI 闭环。
- **无网研究容器镜像**（`v2/backend/research-runtime/Dockerfile`）：`python:3.12-slim-bookworm`，承接单 Agent 开发、合成试跑与正式计算。
- **统一双库与运维脚本**：`v2/scripts/{sync_qdc_market,migrate_app_db_selective}.py` 与 `scripts/obsidian_market/`。

### 2.2 个人云端部署规划（设计预期，未施工）
- **推荐配置（方案 B：个人 CPU 云端常驻）**：`4 vCPU / 16 GiB` + 按需对象存储（参考预算 900–1,100 元/月，先短租不包年）；
- **轻量存储底座预期变化**：原方案按 40 GB 单体 SQLite 测算容量；经 S2 选择性迁移后，实际业务双库已压缩至 **约 3.3 GB**（`qdc_market.sqlite` ~1.64 GB + `serendipity_app.sqlite` ~1.60 GB），未来若上云，磁盘占用与每日一致性备份窗口将显著缩小（C0–C8 仍处于未施工状态）。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 本地宿主环境（8703/5173）+ 独立研究 `.venv`（方案 A 桥接为主、旧 `8704` 可选备用）+ Docker 3.12 镜像 | `代码与配置已实现` | `requirements.txt`、`requirements-research.txt`、`start_research_lab.ps1`、`Dockerfile` 均齐备；当前进程存活状态`未核实` |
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

- 本模块直接管理核心路径环境变量：`SERENDIPITY_QDC_ROOT`、`SERENDIPITY_MARKET_DB`、`SERENDIPITY_APP_DB`、`SERENDIPITY_QUANT_LAKE_ROOT`、`SERENDIPITY_BACKUP_DIR`、`SERENDIPITY_LLM_PROFILES_PATH`、`SERENDIPITY_RESEARCH_VENV_PYTHON`、`SERENDIPITY_ENABLE_SEALED_MULTI_AGENT`、`SERENDIPITY_PERSONAL_VAULT_ROOT`；
- 强约束：**本地与云端绝不可长期同时写同一套业务库、同时推进同一新闻水位或同时执行日闭环调度**；迁移切换严格采用“停本地写 → SQLite 一致性备份校验 → 云端先只读后单写 → 本地副本置只读离线”。

---

## 六、当前保留的演进边界

1. **Git 黄金基线已建立**：仓库已在 `main` 建立完整历史与 `v2.0-qdc-unified` 至 `v3.0-serendipity-os` 共 **15 个**黄金里程碑标签；本地已提供 `start_v2.ps1` 与无弹窗 WinForms 桌面启动器 `scripts/launch_serendipity_ui.ps1`（`.NET IPGlobalProperties` 端口检测），另配套独立产品官网 `website/` 与双语 `README.md`/`README.zh-CN.md`。
2. **云端前置依赖尚未验证（C0–C8 暂缓施工）**：数据商云端许可、Choice 无桌面 Linux 可行性及 CPU 向量冻结样本对照在有跨设备刚需时再启动。
