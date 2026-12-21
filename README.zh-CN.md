<div align="center">

# Serendipity OS

**面向 A 股的个人一体化投研与量化操作系统**

[English](README.md) · [开发者速查手册](v2/README.md) · [系统设计与工程手册 (Handbook)](v2/docs/handbook/00-README.md)

[![前端栈](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite%20%2B%20Tailwind%20v4-0ea5e9)](#系统架构与数据拓扑)
[![后端栈](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite%20%2B%20DuckDB%2FPolars-10b981)](#系统架构与数据拓扑)
[![安全护栏](https://img.shields.io/badge/默认付费%20LLM-0%20调用%20(人类在环)-f59e0b)](#安全边界与治理原则)

<br />

![Serendipity OS — 今日驾驶舱](v2/docs/assets/screenshots/01-cockpit.png)

</div>

> **定位声明**：Serendipity OS 是面向 A 股的个人投研辅助、证据留痕与点时（Point-in-Time）量化验证工作台。本系统**不是**自动交易执行系统，亦**不构成**任何投资建议。

---

## 为什么做 Serendipity OS？

个人在做 A 股题材、产业与基本面研究时，通常会遇到四个反复踩坑的结构性痛点：信息碎片化导致研究依据无法回溯、不同数据源口径混杂导致历史回看存在未来函数、大模型逐条扫新闻导致费用失控并暗箱污染量化评分，以及“盘面跟踪—产业研究—量化验证—知识沉淀”彼此割裂。

Serendipity OS 围绕四条核心原则，把整个个人投研过程串成一条**证据可回溯、时间无泄漏、事实与推演分离**的闭环：

1. **客观事实与文本推演严格分离** — 市场态势、宽度、板块轮动、个股五维事实分与量化因子全部只读本地核验事实；大模型对新闻的传导解析与机制解读独立冻结保存，**绝不**向客观量化总分做暗箱加减分。
2. **三时间纪律与局部缺失透明降级** — 严格区分事件时间、发布时间与市场可见时间；单股或单字段缺失显式标为 `partial` / `blocked`，绝不静默补零，也绝不伪造完整分母。
3. **一张全局产业链标准对象图谱贯通全站** — 用统一标准对象、公司业务纯度权重和有向业务边（需求拉动 / 成本挤压 / 技术替代 / 公司暴露），打通日常产业链热力、盘后新闻传导、个股深度尽调与图谱扩散量化因子。
4. **人类在环与零意外费用** — 默认关闭后台自动调度、`llm_calls = 0`；所有付费大模型调用须显式确认，单 Agent 量化实验须经人工审批方案后才拉起离线 Docker 容器，个人资产支持一键 WAL 在线冷备。

---

## 产品全景 · 五大认知战区

Serendipity OS 将全栈投研能力收敛为 **5 大认知主战区**，配合全局 `Ctrl+K` 命令直达面板、盘后 4 步动线指引、最近足迹条以及顶部按需展开的「工具与运维」菜单，让日常看盘与深度研究各得其所：

| 主战区 | 包含视图与核心能力 | 回答的核心投研问题 |
| --- | --- | --- |
| **1. 盘面总控** | **今日驾驶舱**（`?view=workspace`）· **板块发现雷达**（`?view=discovery`）— 每日指挥条、市场情绪温度计与因果 HMM 双印证、9 大宽基与 Lite-Barra 8 风格、个人自选池、下半区 5 手风琴深读、东财 1,094 板块 Treemap 与多周期资金轮动矩阵 | *今天市场处于什么环境？资金正在向哪些主线轮动？* |
| **2. 产业图谱** | **领域作战图** · **全局对象百科** · **领域配置与编辑**（`?view=domain`）— QDC 分层产业链实时热力（等权 / 纯度加权）、0-LLM 领域快照刷新与回填、`rev=4` 有向边一跳传导漫游、可视化树形纯度编辑器与 DeepSeek 单槽建域向导 | *产业链上中下游哪个环节在走强或出现瓶颈？哪些标的纯度最高？* |
| **3. 新闻情报** | **四桶盘后收件箱** · **一站式深读抽屉** · **未入图实体线索**（`?view=news`）— 0-LLM 清洗与四桶分流（直接点名 / 间接命中图谱 / 宏观政策海外 / 其余原文）、勾选 1–5 篇手动盘后轻导航（盘中严格硬阻断）、多轮按需精读问答，以及高频未入图实体反哺图谱生长 | *今天海量资讯中哪些真正影响我的领域与自选？它们如何沿产业链传导？* |
| **4. 个股验证** | **个股尽调**（`?view=stock`）· **假设账本**（`?view=research`）· **题材快检**（`?view=backtest`）— TradingView v5 复权 K 线、五维客观事实雷达、QDC 4 维扩展富矿面板、M2 纯度与图谱暴露、快捷记一笔假设与 `T+5 / T+10 / T+20` 结算跟踪、纯度选篮与周/月调仓快检 | *基本面、主力资金与历史走势是否支撑我的判断？过往假设兑现得如何？* |
| **5. 量化工作坊** | **六大独立量化模块**（`?view=quant`）— 5 年全 A 股 PIT 列式数据湖、5 个 Serendipity 独门开箱因子 + 414+ QDC 原生因子 + GP/本地 GPU NLP/AI 副驾挖因子、单因子 IC 与 CAR 事件研究、CVXPY / HRP / Black-Litterman / Python SDK / Purged ML & CUDA DL 策略构建、双引擎回测、Lite-Barra / CPCV / PBO 归因与盘后模拟盘 | *这套选股或扩散逻辑，在严格无未来函数的 5 年历史样本中是否真的有效？* |

### 界面实景速览

<table>
  <tr>
    <td width="50%">
      <strong>产业图谱 · 领域作战图与分层实时热力</strong><br />
      <img src="v2/docs/assets/screenshots/02-domain-graph.png" alt="产业图谱领域作战图" />
      <br /><sub>按产业链层级实时聚合 QDC 涨跌、成交占比与主力净额，支持等权/纯度加权切换与一键送入量化池或单 Agent 实验室。</sub>
    </td>
    <td width="50%">
      <strong>新闻情报 · QDC 四桶盘后收件箱</strong><br />
      <img src="v2/docs/assets/screenshots/03-news-intel.png" alt="新闻情报四桶收件箱" />
      <br /><sub>0-LLM 自动清洗分桶并高亮预命中对象，盘中绝对硬阻断，盘后手动勾选 1–5 篇触发精准图谱传导。</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>个股验证 · TradingView v5 K 线与五维雷达</strong><br />
      <img src="v2/docs/assets/screenshots/04-stock-research.png" alt="个股尽调台" />
      <br /><sub>后复权/不复权 K 线、MA5/MA20/VWAP 与除权标记、五维客观事实雷达，以及全站统一研究动作总线。</sub>
    </td>
    <td width="50%">
      <strong>量化工作坊 · 5 年 PIT 数据湖与独门因子库</strong><br />
      <img src="v2/docs/assets/screenshots/05-quant-studio.png" alt="量化工作坊" />
      <br /><sub>覆盖 2022–2026 全 A 股点时面板，内置需求拉动扩散、成本承压、纯度资金共识、业绩兑现率与新颖度声量 5 大独门因子。</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>点击展开：3D / 2D 图谱工作台与独立专业工具</strong></summary>
<br />

![3D 力导向图谱工作台](v2/docs/assets/screenshots/06-visual-workbench.png)

通过顶部 **工具与运维** 菜单按需打开，不占用日常看盘注意力：
- **图谱工作台**（`?tool=visual-workbench`）：3D 力导向 / 2D 分层拓扑 / 聚焦子图漫游，支持按 `rev=4` 边角色（需求拉动、成本挤压、技术替代、供应瓶颈、公司暴露）与极性（`+1` / `-1`）着色筛选。
- **单 Agent 研究实验室**（`?tool=research-lab`）：基于独立 `.venv` 桥接的自由探索实验室，坚持“先审 `submit_plan`、后放行无网 Docker 容器真实计算”的审批隔离机制。
- **系统管理与个人资产冷备**（`?view=admin`）：盘后 5 步总控台、真·双库只读数据浏览器、脱敏 LLM 槽位健康监控，以及基于 SQLite WAL + SHA-256 校验的一键个人资产冷备。

</details>

---

## 日常投研闭环（Daily Ritual）

Serendipity OS 围绕一条固定可复用的盘后闭环设计，避免每天打开终端不知从何下手：

```mermaid
flowchart LR
    A["1. 盘后 5 步更新<br/>0 LLM · 同步事实与分桶"] --> B["2. 盘面总控驾驶舱<br/>30 秒定调市场与自选"]
    B --> C["3. 产业图谱 & 新闻情报<br/>看链上热力 · 挑 1-5 篇轻导航"]
    C --> D["4. 个股尽调 & 假设账本<br/>基本面核验 · 记一笔跟踪"]
    C --> E["5. 量化工作坊 / 实验室<br/>PIT 因子检验 · 组合回测"]
    D --> F["6. T+5/10/20 结算复盘<br/>复制 Obsidian 研究卡片"]
    E --> F
    F -.->|定期一键冷备| G["个人数字资产保护<br/>SQLite WAL + SHA-256"]
```

1. **盘后同步事实（0 LLM）** — 在「工具与运维 → 系统管理」手动执行盘后 5 步更新，同步 9 大市场域、领域快照与四桶新闻。
2. **30 秒把握全局** — 打开「今日驾驶舱」扫一眼情绪温度计、全市场涨跌宽度、9 宽基 / 8 风格与自选池异动。
3. **产业与情报交叉印证** — 在「产业图谱」查看分层热力与纯度主线，在「新闻情报」扫完高信号桶后手动勾选 1–5 篇重磅新闻触发盘后轻导航。
4. **验证、记录与沉淀** — 进入「个股验证」核对 K 线/财务/图谱暴露并记一笔研究假设（自动跟踪 `T+5 / T+10 / T+20` 表现），或在「量化工作坊」做严格 PIT 检验；有价值的结论一键复制为 Markdown 卡片沉淀到 Obsidian。

---

## 系统架构与数据拓扑

```mermaid
flowchart TB
    subgraph SRC["本地只读原始数据源"]
        QDC["本地 QDC Parquet 分卷<br/>(平台全程严格只读)"]
    end

    subgraph STORAGE["统一双 SQLite + PIT 列式量化湖"]
        MDB["qdc_market.sqlite<br/>9 大市场核心域 · 元口径成交额<br/>(业务查询统一 ?mode=ro)"]
        ADB["serendipity_app.sqlite<br/>领域图谱 rev=4 · 新闻冻结结论<br/>研究账本 · 量化元数据与自选池"]
        LAKE["quant_lake/ (DuckDB + Polars)<br/>5 年 PIT 面板 · 8 风格 · ML 产物"]
    end

    subgraph API["FastAPI 后端服务 (/api/v2)"]
        CORE["盘面总控与板块发现 · 领域与全局对象图谱<br/>新闻四桶与传导 · 个股尽调/假设/快检<br/>量化工作坊 · 盘后运维与 WAL 冷备"]
    end

    subgraph ISOLATED["独立受控运行环"]
        LAB["单 Agent 研究实验室<br/>(.venv 受控桥接 -> 无网 Docker 容器)"]
        LLM["多槽位 LLM 路由<br/>(显式付费确认门 · 脱敏槽位健康)"]
        OBS["Obsidian 个人知识主库<br/>(前端纯剪贴板卡片 · 零后端写盘)"]
    end

    UI["React + TypeScript + Vite + Tailwind v4<br/>暗夜/浅色双主题 · 5 大战区 · Ctrl+K 命令直达"]

    QDC -->|幂等增量同步| MDB
    QDC -->|DuckDB/Polars 零拷贝直读| LAKE
    MDB -->|"?mode=ro"| CORE
    ADB <--> CORE
    LAKE <--> CORE
    CORE <--> UI
    CORE <-->|人工审批后执行| LAB
    CORE -.->|人工确认后调用| LLM
    UI -.->|纯剪贴板 Markdown| OBS
```

---

## 快速启动

### 环境要求

- **操作系统**：Windows 10 / 11（主力支持环境）
- **Python**：Python 3.11+（仓库默认宿主解释器：`C:\veighna_studio\python.exe`）
- **Node.js**：Node.js 20+ 与 `npm`
- **可选依赖**：Docker Desktop（仅在使用单 Agent 研究实验室离线计算容器时需要）

### 1. 准备环境变量

在仓库根目录复制 [.env.example](.env.example) 为 `.env`，按本地实际目录填写数据库路径与可选大模型密钥：

```powershell
Copy-Item .env.example .env
```

核心路径配置项：
- `SERENDIPITY_MARKET_DB`：`qdc_market.sqlite` 市场事实只读库路径
- `SERENDIPITY_APP_DB`：`serendipity_app.sqlite` 业务应用库路径
- `SERENDIPITY_QUANT_LAKE_ROOT`：`quant_lake/` PIT 列式量化湖目录
- 模型槽位、并发与路由策略统一维护在 [config/llm_routing.yaml](config/llm_routing.yaml)。

### 2. 安装依赖

```powershell
# 安装后端依赖（仓库根目录）
pip install -r requirements.txt

# 安装前端依赖
cd v2/frontend
npm ci
```

### 3. 一键启动

运行根目录启动脚本（或直接双击 [start_serendipity.cmd](start_serendipity.cmd)）：

```powershell
# 同时拉起后端 (8703) 与前端 (5173)
.\start_v2.ps1

# 可选：仅做启动前环境自检，不拉起进程
.\start_v2.ps1 -CheckOnly
```

- **前端工作台**：`http://127.0.0.1:5173`
- **后端健康检查**：`http://127.0.0.1:8703/api/v2/health`

*（可选）* 如需单独启动单 Agent 研究实验室独立后台（`127.0.0.1:8704`），请参见 [v2/README.md](v2/README.md) 中的 `.venv` 部署说明并执行 `.\start_research_lab.ps1`。

---

## 仓库目录结构

```text
Serendipity/
├── v2/
│   ├── backend/          # FastAPI 后端、QDC 只读查询门面、图谱/新闻/个股/量化引擎与测试集
│   ├── frontend/         # React + TypeScript + Vite + Tailwind v4 单页应用（5 大战区 + 懒加载重型图表）
│   ├── db/               # 核心表结构 schema_app_core.sql 与按需兼容 schema_legacy_compat.sql
│   ├── docs/
│   │   ├── handbook/     # 权威 35 篇工程手册（静动分离：长期设计 + 唯一动态台账）
│   │   ├── assets/       # 产品界面截图资源
│   │   └── audits/       # 历史不可变验收回执归档
│   ├── scripts/          # 数据同步、历史回填、PIT 数据湖与质量审计脚本
│   └── README.md         # 开发者与运维速查手册
├── config/               # LLM 路由配置与领域/图谱配置
├── scripts/              # 独立个人知识库辅助脚本（obsidian_market/）
├── start_v2.ps1          # 主系统一键启动脚本（后端 8703 + 前端 5173）
├── start_serendipity.cmd # Windows 双击快捷入口（自动调用 start_v2.ps1）
├── start_research_lab.ps1# 独立 .venv 单 Agent 研究实验室入口（8704）
└── AGENTS.md             # 仓库工程规范与安全红线
```

---

## 开发测试与构建

```powershell
# 后端核心快速回归
cd v2/backend
python -m pytest -m core

# 前端类型检查与生产构建
cd ..\frontend
npm run build
```

---

## 安全边界与治理原则

- **密钥隔离**：`.env` 永不纳入版本控制，遥测接口仅输出脱敏状态与布尔值，严禁暴露密钥或前缀。
- **市场源严格只读**：原始 QDC 数据目录与 `qdc_market.sqlite` 在业务侧强制以 `?mode=ro` 只读访问。
- **零自动偷跑**：后台自动定时调度默认关闭；所有付费 LLM 端点受显式确认参数（`confirm_paid_llm=true`）保护。
- **封存多 Agent 隔离**：历史多 Agent 源码保留在仓库中但默认零挂载，仅当显式开启 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时懒加载。

---

## 文档导航

深度架构设计、接口契约、已拍板决策与最新实现状态，统一维护在严格执行“静动分离”的 **Engineering Handbook** 中：

| 文档 | 核心职责 |
| --- | --- |
| [v2/docs/handbook/00-README.md](v2/docs/handbook/00-README.md) | 手册总索引、推荐阅读顺序与九大业务模块说明书（`M1–M9`） |
| [v2/docs/handbook/01-project-overview.md](v2/docs/handbook/01-project-overview.md) | 项目设计初衷、架构分层与九大模块全景 |
| [v2/docs/handbook/02-data-layer-and-apis.md](v2/docs/handbook/02-data-layer-and-apis.md) | 双库 Schema、5 年 PIT 列式湖契约与全量 `/api/v2` 接口清册 |
| [v2/docs/handbook/03-end-to-end-flows.md](v2/docs/handbook/03-end-to-end-flows.md) | 六条跨模块端到端核心业务链路与边界 |
| [v2/docs/handbook/04-decisions-and-glossary.md](v2/docs/handbook/04-decisions-and-glossary.md) | 已拍板架构决议录（`ADR-01` – `ADR-20`）与核心术语表 |
| [v2/docs/handbook/05-status-and-gaps.md](v2/docs/handbook/05-status-and-gaps.md) | **唯一动态台账**（模块真实成熟度、里程碑索引与已知缺口） |
| [v2/docs/handbook/06-operations-and-guardrails.md](v2/docs/handbook/06-operations-and-guardrails.md) | 运行环境拓扑、环境变量、运维脚本与人工授权关口 |
| [v2/README.md](v2/README.md) | 精简版开发者与日常运维命令速查表 |

---

## 许可证

仓库目前尚未添加正式开源 `LICENSE` 文件。在明确发布许可证之前，默认保留所有权利，不视为允许公开再分发。
