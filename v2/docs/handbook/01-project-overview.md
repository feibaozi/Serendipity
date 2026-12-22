# 01 · Serendipity V2 项目整体设计

> **文档角色**：项目级架构总纲（设计初衷、问题定义、预期效果、数据底座总览与九大模块设计方案）  
> **核对日期**：2026-12-23（`v3.0-serendipity-os` 及后续稳固演进：Serendipity OS 5 大认知主战区一体化终端 + React Bits Pro 交互壳与独立官网 `website/` + 中英双语产品 `README` + DPAPI 加密统一 LLM 凭证与 6 通道收敛 + 解除人为成本硬帽 + M1–M8 QDC 双库对齐与 16 线程并行建图 + 5 个独门开箱 PIT 因子 + 个人资产 WAL 在线冷备 + `quant_lake` 2022–2026 5 年 `1,194` 交易日 PIT 底座）  
> **实时进度与缺口**：不在此文堆叠，统一查阅 [05-status-and-gaps.md](05-status-and-gaps.md)

---

## 一、项目设计初衷与解决的核心问题

**Serendipity** 是一个面向 **A 股题材投资研究**的**个人投研工作台**（定位为投研辅助与证据留痕系统，**不是交易执行系统，也不构成投资建议**）。

在传统的个人 A 股题材研究中，存在四个结构性痛点：
1. **信息碎片与口头叙事不可追溯**：看到一条产业新闻或板块异动，很快忘记当时为什么看好、依据是什么、后来到底涨没涨。
2. **数据源口径混乱与未来函数污染**：不同免费/付费源的复权、停牌、板块名单、财报披露期与时间精度混杂，回看历史时极易用“今天才知道的数据”污染“当时的判断”。
3. **LLM 文本解读成本失控且易被误当作量化分数**：逐篇新闻对每个产业链节点/个股反复调用大模型既昂贵又充满重复判断，且将主观文本打分直接加减到量化总分上会破坏可解释性。
4. **“日常监控”“深度假设验证”与“长期个人沉淀”割裂**：日常看板、临时量化实验和个人 Obsidian 知识库各自为战，要么互相覆盖，要么无法复用同一份事实底座。

因此，Serendipity V2 的设计目标是将整套个人投研过程串成一条**证据可回溯、时间无泄漏、判断与事实分离**的闭环，系统性回答四个核心问题：

> **发生了什么**（市场环境 / 东财板块轮动 / 新闻事件） → **可能影响谁**（领域产业链 / 全局标准对象图谱 / 个股映射） → **依据是什么**（QDC 5 域量化事实 / 冻结文本导航 / 原文出处） → **之后表现如何**（研究篮子 T+5/T+10/T+20 结算 / 定期再平衡回测 / 单 Agent 容器定量验证）

---

## 二、核心设计原则与预期效果

### 2.1 六大设计支柱
1. **双入口归于同一领域契约**：
   - **正向研究路径**：用户主动在 `领域研究 → 领域配置` 提出研究方向 → 共用契约校验建域 → 构建标准对象图谱 → 持续监控与推送研究事件。
   - **反向发现路径**：从 `市场发现` 捕捉 QDC 东财 1,094 板块轮动与异动 → 直接生成候选或经候选协同治理 → 通过同一套创建契约与配置闸门生成领域。
2. **量化事实与文本解释并列、互不污染**：
   - 基础量化（市场环境、题材主线分、产业链机会分、QDC 5 域个股事实分 `stock_fact_rule_v3`、动作信号）严格基于已落库客观事实；
   - 新标准文本链（源解析 v4 → DeepSeek/JEV 筛选 → 对象简卡 + 轻导航 → 用户按需问答）输出方向、路径、条件与原文依据，**不向量化总分直接加减分**（`formal_score_adjustment=False`、`numeric_evaluation=not_configured`）。
3. **全局标准对象复用、领域视角保留**：
   - 同一本质对象（如“高速铜缆”“AI 服务器整机”）在全局标准对象图谱中只保留一份稳定身份、版本化母画像、对象简卡和首次冻结判断；多个领域节点通过**显式绑定**完整引用其影响，但各自保持本链研究视角与权重，同名不等于同物，结构分组不强造对象。
4. **三时间分离与点时可见性**：
   - 严格区分**平台更新日**、**数据所属日/期间**与**市场可见时间**；导入时间不等于市场可知时间；首次成功模型判断冻结，后续不每日重判，历史回放绝不使用事后解释倒签过去。日级/未知时区 `imai_news` 允许盘后轻导航（显式标 `intraday_usable=False`），严格盘中继续硬阻断（[ADR-14](04-decisions-and-glossary.md)）。
5. **局部缺失显式透明、不静默造值**：
   - 单股、单日或单字段缺失只标记受影响项（`partial` / `blocked` / `known_exception`），不阻断无依赖关系的其他数据展示，也不静默填 0（`stock_fact_rule_v3` 支持局部缺失重归一化权重）或伪造完整分母（东财 `expected_member_count=NULL`）。
6. **三大系统各自闭环、受控连接**：
   - **Serendipity 主平台**：负责日常事实、图谱、量化、轻量文本导航、研究跟踪与快捷动作总线；
   - **单 Agent 研究实验室**：负责高自由度量化假设检验，采用“方案 A `.venv` 受控桥接交互 → 自主探索与合成试跑 → 用户审批具体计划 → 隔离容器真实计算 → 交付复核 → 人工结项”强审批边界；
   - **Obsidian 个人知识主库**：负责长期可读文档、主动收藏与人工沉淀，前端仅提供纯剪贴板 Markdown 卡片复制（零自动写盘），`D:/个人知识库` 由 `scripts/obsidian_market/` 手动维护，**绝不反向污染平台评分或自动覆盖用户手写内容**。

### 2.2 预期目标体验（Target State）
- **日常盘后**：在管理页手动执行一次 `qdc_eod_update`（0 LLM），同步 9 域最新事实与本地 `imai_news` 去转发入库；打开「今日工作台」30 秒看清市场温度计、宽度、板块与 Top 5 高信号 Citations（完整原文/宏观影响按需滑出右侧抽屉）。
- **发现与精选解读**：在「市场发现」通过 Treemap 与多周期资金轮动矩阵捕捉主线板块，一键生成候选或导入回测；在「新闻情报」扫标题后勾选 1–50 篇重磅新闻手动触发盘后轻导航，自动刷新全站图谱传导（`AnimatedBeam`）与简报引用。
- **验证与沉淀**：通过全站「研究动作总线」一键将任意对象/板块/个股送入「单 Agent 实验室」（预填命题、不偷跑 LLM）、「题材快检」（交互净值图 + 周/月定期调仓）或「量化工作坊」（5 入口因子检验、CVXPY/BL 组合优化、双引擎高保真回测、AI/ML 与多资产对冲），或一键复制 Obsidian Markdown 研究卡片沉淀入库。

---

## 三、总体技术架构与数据层铺设总览

### 3.1 系统全景架构图

```mermaid
flowchart TB
    subgraph SRC["本地只读数据源（平台全程只读）"]
        QDC["D:/数据/QDCData<br/>(Parquet 分卷 · 数据字典 · .sku.json)"]
        EXT["可选辅助源<br/>(Choice 板块可选 / Tushare Relay / 海外宏观)"]
    end

    subgraph DATA["D 盘统一双库 + 量化列式湖 (D:/数据/SerendipityDATAbase/)"]
        M_DB["qdc_market.sqlite (~1.68 GB)<br/>9 核心域 · 605万+修订行 · amount_yuan · 东财 1,094 板块<br/>写: platform_data/sync/ · 读: platform_data/queries/ (?mode=ro)"]
        A_DB["serendipity_app.sqlite (~1.64 GB)<br/>默认 schema_app_core.sql (84核心表 · 含20张quant_*与自选池)<br/>按需 schema_legacy_compat.sql (74兼容表/1视图)"]
        PARQ["quant_lake/ + QDC Parquet 直读<br/>(DuckDB+Polars PIT面板/8风格/本地NLP因子/回测流水/ML产物)"]
    end

    subgraph CORE["核心引擎与服务层 (FastAPI /api/v2 · 23 活跃模块 / 336 默认路由)"]
        MKT["① 盘面总控、机会发现与全局导航 (含9条workspace路由)<br/>宽度/环境/简报/指挥条/9宽基/HMM双印证/自选池/东财1,094板块/全局跨库检索/盘后4步动线"]
        GRP["② 产业图谱与标准对象图谱<br/>统一创建/纯度权重/rev=4 边角色/量化扩散矩阵/QDC 0-LLM 快照"]
        NEWS["③ 新闻情报与事件分析<br/>QDC 0-LLM 四桶收件箱/时间守卫/v4解析/DeepSeek&JEV筛选/一站式深读抽屉/未入图实体线索"]
        STK["④ 个股验证：深度尽调、假设账本与题材快检<br/>QDC 5域 v3评价+4座免费富矿+M2纯度/rev=4传导/快捷建档与T+5·10·20结算/纯度选篮与周·月调仓"]
        QUANT["⑨ 独立量化工作坊 Quant Studio (85路由)<br/>5入口因子+5独门开箱PIT因子/单因子与CAR/CVXPY·BL·Python SDK/双引擎/Lite-Barra·CPCV/ML·CUDA DL/AI副驾·本地NLP·因果HMM·DFL·Bandit/模拟盘"]
        VIS["⑦ 可视化投影、个人冷备与系统运维 (scheduler 33路由)<br/>3D·2D图谱/实时光点/QDC 9域水位/盘后一键更新/个人资产WAL在线冷备/LLM 槽位健康"]
    end

    subgraph ISOLATED["独立受控运行环"]
        LAB["⑤ 单 Agent 量化研究实验室<br/>(主后端方案 A 受控桥接 .venv → Docker 无网容器)"]
        OBS["⑥ Obsidian 个人知识主库 D:/个人知识库<br/>(scripts/obsidian_market · 动态图8874 / 剪藏 / 人工审核)"]
    end

    UI["React 19 + Vite 8 + Tailwind v4 双主题前端工作台 (127.0.0.1:5173 → 8703)<br/>5 大认知主战区 (100% 旧 URL 兼容) + 工具运维菜单 + React Bits 视觉壳 + 研究动作总线 + Ctrl+K"]

    QDC -->|sync_engine 幂等发布| M_DB
    QDC -->|DuckDB/Polars 零拷贝直读| PARQ
    EXT -.->|受控可选辅助| A_DB

    M_DB -->|"?mode=ro" 全域直读| MKT
    M_DB -->|"?mode=ro" 5域直读| STK
    M_DB -->|"?mode=ro" 覆盖核验| GRP
    M_DB -->|只读快照/目录| LAB
    M_DB -->|live_chart.py ?mode=ro| OBS
    PARQ --> QUANT
    PARQ --> LAB
    PARQ --> OBS

    A_DB --> MKT
    A_DB --> GRP
    A_DB --> NEWS
    A_DB --> STK
    A_DB --> QUANT
    A_DB --> VIS

    GRP -->|发布图谱/config_hash| MKT
    GRP -->|发布图谱/简卡/向量| NEWS
    NEWS -->|只读投影/零评分加减| MKT
    NEWS -->|只读投影| GRP
    NEWS -->|只读投影| STK
    QUANT -.->|ADR-05 只读风格分位卡| STK

    MKT --> UI
    GRP --> UI
    NEWS --> UI
    STK --> UI
    QUANT --> UI
    VIS --> UI
    LAB <-->|方案 A 桥接 API| UI
    UI -.->|纯剪贴板 Markdown 复制| OBS
```

### 3.2 数据层铺设方式（统一双库 + 量化列式湖三层架构）

详细表结构、API 清单与特殊规则见 [02-data-layer-and-apis.md](02-data-layer-and-apis.md)，总体铺设分四类存储：

1. **QDC 统一市场事实库（`D:\数据\SerendipityDATAbase\qdc_market.sqlite`，约 1.68 GB）**：
   - `platform_data/market_store.py` + `sync/`（7 子模块）+ `queries/`（7 业务查询子模块含 `market_pulse.py` + `common.py`）统一管辖 **9 大核心域**（证券身份/日历、参考事件/复权/ST/停牌、股票日线含 `amount_yuan`、指数日线、涨跌停状态、东财 1,094 板块与内容寻址成员、估值与主力资金、当前财务、海外宏观）；
   - 全站行情/基准/板块/估值/财务只读读取强制走 `?mode=ro` + `PRAGMA query_only=ON`，保持精简（0 量化膨胀表），绝不回退旧 SQL 或外部行情 API。
2. **精简业务应用库（`D:\数据\SerendipityDATAbase\serendipity_app.sqlite`，约 1.64 GB）**：
   - 由原 `40.1 GB` 历史库经包 S2 选择性迁移 28 张白名单核心表压缩而来（早期 `data/serendipity_v2.db` 已于 2026-12-22 经授权退役删除，容灾由 `D:\数据\SerendipityDATAbase\backups\` 与 `v3.0` 个人资产冷备承接）；
   - 默认 `init_db()` 仅建 `v2/db/schema_app_core.sql`（**84 张核心表**：含 20 张量化工作坊 `quant_*` 元数据/账本/模拟盘/AI/副驾表与 1 张个人自选池表 `user_watchlist_item_v1`）；`schema_legacy_compat.sql`（74 兼容表 + 1 视图）仅在开启封存多 Agent 或兼容标记时按需加载。
3. **量化派生列式湖（`D:\数据\SerendipityDATAbase\quant_lake/`）**：
   - 经 `SERENDIPITY_QUANT_LAKE_ROOT` 配置，通过进程内 DuckDB + Polars 零拷贝直读只读 `D:\数据\QDCData`（109 SKUs / 29.92 GB Parquet），落盘按年分区 PIT 面板（`pit_panels/2026.parquet`）、8 大 Lite-Barra 风格缓存、风险协方差、回测明细流水与 AI/ML 模型产物（ADR-17）。
4. **实验室与实时观测独立存储**：
   - 单 Agent 会话目录 `data/single_agent/<session>/` 存放独立检查点 `checkpoint.sqlite`、`plan.json`、`turn_status.json`、`closure.json` 及审批后物化的不可变成果；
   - 可视化实时流水线只读独立观测库 `news_observation.sqlite3`，避免阻塞业务主库锁。

---

## 四、前端主导航与九大模块设计全景

前端入口位于 [v2/frontend/src/main.tsx](../../frontend/src/main.tsx)（基于 URL query 参数分发，采用 Tailwind v4 + Motion + React Bits Pro 暗夜金融终端 / 浅色专业研报双主题、主包 `<500 KB`；含 `CoverLanding` 封面入口、`OrbitalBrandCard` 侧栏装饰与自适应 `RibbonTitleBanner`），布局重组为 **5 大认知主战区（100% 兼容旧 URL）+ 顶栏「工具与运维」菜单 + `Ctrl+K` 全局直达 + 全站研究动作总线**（另配套独立产品官网 `website/` 与双语 `README.md`/`README.zh-CN.md`）：

| 导航入口 / URL | 对应模块文档 | 核心功能概览 | 当前实现与启用概况（摘要） |
|---|---|---|---|
| **盘面总控** (`?view=workspace`)<br>双切：今日驾驶舱 ↔ 板块发现雷达（兼容 `?view=discovery`） | [M1 市场跟踪与机会发现](modules/01-market-tracking.md) | 单页全站总控驾驶舱（5 项只读指挥条 + 情绪温度计与因果 HMM 双印证 + 9 宽基纯 SVG + 个人自选池 + 量化模拟盘快览 + 下半区 5 手风琴含折叠 Lite-Barra 8 风格 + 快查/新闻抽屉 + Obsidian 完整日报剪贴板）；东财 1,094 板块 Treemap + 多周期资金轮动矩阵 + 直出反向候选 | **正式上线（`v3.0-serendipity-os`）**：全 QDC 东财一等驱动、0 付费 LLM 偷跑；`qdc-sector-rotation` 热启 `<500 ms`；`workspace_cockpit.py` 共 `9` 路由含 `/global-search` 与 `/daily-ritual-status` |
| **领域图谱** (`?view=domain`) | [M2 领域配置与图谱](modules/02-domain-and-graph.md) | 模式 A 零重叠三 Tab：**领域作战图**（QDC 产业链等权/纯度加权实时热力 + 0 LLM 快照刷新/30 日回填 + 主线排行 + 右侧深读抽屉 + 手风琴）、**全局对象百科**（对象筛选与 `rev=4` 边角色色标一跳传导漫游）、**领域配置与编辑**（可视化树形纯度编辑器 + Diff 预览 + 东财种子股 + QDC 原生覆盖核验 + 参考节点自动规范化 + 16 线程并行建图） | **正式上线**：两域联合图 `revision 4`（90 对象/57 绑定/196 边，全量角色补标）；已实现跨领域 `validate_current` 发布域隔离、6 阶段 `object_graph/` 16 线程并行与 CNInfo 8 线程补齐 |
| **新闻情报** (`?view=news`) | [M3 新闻与事件分析](modules/03-news-and-events.md) | QDC `imai_news` 0-LLM 四桶收件箱（`direct/graph/macro/rest` + `failed`）、勾选 1–50 篇手动盘后轻导航、一站式 `NewsDetailDrawer`（`rev=4` 边角色/单篇断点重试/多轮按需精读 `<= 32,000` 字符）与懒加载未入图高频实体线索反哺 M2 向导 | **正式上线**：0-LLM 四桶分流接入 `eod_update`，单篇真模型 `imai_news` 闭环已验，盘中硬阻断 0 泄漏 |
| **个股验证** (`?view=stock`)<br>三 Tab：个股尽调 ↔ 假设账本 ↔ 题材快检（兼容 `?view=research` / `?view=backtest`） | [M4 个股评价、研究与题材快检](modules/04-stock-research-backtest.md) | `stock_fact_rule_v3`（TradingView K 线 + 3D 五维雷达 + QDC 4 座免费富矿懒加载面板 + M2 纯度/`rev=4` 传导卡 + 自选/快捷假设/产业链快检动作条）；清爽研究假设台账 + `ResearchEventDrawer`（403 门禁与 `slot_health`）+ 折叠深度统计矩阵；题材快检 M2 纯度过滤 + 周/月调仓 + 一键推送研究事件与导池至量化工作坊（原冗余 `signals` 子页已退役） | **正式上线**：彻底拆解两大历史单体（`2,656L -> 233L` / `1,028L -> 238L`），全面完成 M4 旧宇宙 `qdc_native_all_a` 脱钩与 QDC `industry_curve` 对齐 |
| **量化工作坊** (`?view=quant`) | [M9 独立量化工作坊](modules/09-quant-studio.md) | 6 大工作台全 SVG 懒加载：5 入口因子中心（含 5 个独门开箱 PIT 因子 / Paper-to-Factor 副驾最多 5 轮自修复 / Alpha-Evolve 最多 100 轮 / 本地 RTX 5060 NLP 因子）、单因子检验 & Event Study CAR & 微观结构、声明式/CVXPY/HRP/BL/Python SDK/Purged ML & CUDA DL & DFL/因果 HMM/GP/Multi-Pod（含 Bandit）、双引擎回测 & 多资产对冲 & 投委会诊断、Lite-Barra/CPCV/PBO 归因、手工盘后模拟盘 | **全栈收官（`v3.0-serendipity-os`）**：后端 57 模块 / **85** 路由、5 年 `2022–2026`（`1,194` 交易日）PIT 面板与 5 供应商统一副驾网关；全 6 Tab 全 SVG |
| **独立工具：研究实验室** (`?tool=research-lab`) | [M5 单 Agent 研究实验室](modules/05-research-lab.md) | 方案 A 受控 `.venv` 桥接：新建研究 + 模板/URL 预填 + 多轮对话 + `submit_plan` 审批卡 + 无网 Docker 计算 + 人工结项（已接入统一 DPAPI UI LLM 凭证配置） | **主前端正式上线**：支持完整前后端闭环（并发互斥、脱敏报错）；与量化工作坊零耦合，多 Agent 112 路由默认 0 挂载 |
| **Obsidian 个人知识主库** (`D:/个人知识库`) | [M6 Obsidian 知识库](modules/06-obsidian-knowledge.md) | 个人主库四重点页与差异审核、`live_chart.py` 动态图（已切 `qdc_market.sqlite`）、剪藏、开源项目分区受控导入、前端纯剪贴板 Markdown 卡片复制 | **隔离与手动维护运行**：旧后端 `app/knowledge/*` 已物理下线，前端卡片复制零自动写盘 |
| **独立工具：图谱工作台** (`?tool=visual-workbench`)<br>**系统管理** (`?view=admin`) | [M7 可视化与系统管理](modules/07-visual-and-admin.md) | 图谱工作台（`rev=4` 边角色/极性着色与过滤、M2 纯度透传、3D/2D/子图、可拖拽三栏、`MagicCard` 与深链聚焦）；盘后 5 步总控 + 个人数字资产 WAL 一键冷备 + 真·双库只读数据浏览器 + **DPAPI 加密统一 LLM 凭证池与 4-Tab 图谱式节点路由（含主/备 402/429 切换与 22 节点推荐提示）** | **正式上线**：`VisualWorkbench.tsx=430L`、进入管理页 `non-GET=0`；全站 6 条外部 LLM 通道已收敛至统一 DPAPI UI 配置中心（零密钥明文泄露） |
| 本地三运行环 + 云端规划 | [M8 云端与运行环境](modules/08-cloud-and-runtime.md) | 宿主 8703/5173（含量化工作坊与桌面启动器）vs 独立 `.venv`（方案 A 桥接）vs Docker 3.12 无网容器；云端 4C16G 方案 C0–C8 | 本地三环已全量贯通；**个人云端 C0–C8 保持仅设计规划，未施工** |

---

## 五、当前系统整体成熟度与留存演进边界

经过 `v2.0-qdc-unified` → `v3.0-serendipity-os` 十五个黄金里程碑及后续稳固演进（DPAPI 统一 LLM 凭证路由中心、全站 M1–M8 历史遗留深度清理、16 线程并行图谱构建、独立官网与双语 README），**主客观产业投研翼、独立量化工作坊 Q1–Q6 + O1 全栈与单 Agent 探索环已全部建成收口**。当前仅保留以下受控边界与按需演进项（明细见 [05-status-and-gaps.md](05-status-and-gaps.md)）：

1. **人为保留的常驻安全开关**：自动后台调度保持关闭（`scheduler_runtime_v2.enabled=False`）；付费 LLM（所有写/对话/建图/导航/副驾/单 Agent 入口）均须显式 `confirm_paid_llm=true` 门禁确认；盘后模拟盘严禁接入自动下单；多 Agent 源码与 492 测试保持物理封存隔离。
2. **数据跨度与日常实操观察**：`quant_lake` 已扩充至 2022–2026 5 年 `1,194` 交易日 PIT 底座（ADR-19 `Sample-Adequacy Guard` 仍对 `<250` 日窄窗实验生效）；LLM 密钥统一由管理页 DPAPI 加密凭证池管理（支持节点级主/备 402/429 自动容灾），无需手改 `.env`；正式 `8703/5173` 日常使用与 Obsidian 桌面内嵌目视持续按需观察确认。
3. **远期可选演进**：更多领域从零建图实战、个人云端部署（C0–C8）。
