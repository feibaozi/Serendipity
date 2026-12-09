# 03 · 跨模块核心端到端链路与当前断点图集

> **文档角色**：串联 Serendipity V2 五条核心跨模块业务闭环，并在图上直接标明**当前真实已通环节与真实断点位置**  
> **核对日期**：2026-12-09（基于源码静态审计与现行进度页交叉核实）

---

## 链路一：QDC 本地到货 → 共享事实发布 → 工作台/简报/实验室消费

```mermaid
flowchart LR
    A["D盘 QDC 原卷<br/>(外部下载器更新 · 只读)"] -->|"① 显式任务 qdc_daily_publish<br/>或 update_qdc_daily.py"| B["参考日历发布 + 日线短事务发布<br/>(daily_revision + daily_pending + daily_product)"]
    B -->|"② 生产切源路由<br/>SERENDIPITY_DAILY_FACTS_DB<br/>+ production_enabled=1"| C["正常 API 8703 / 前端 5173<br/>个股评价 · 事实卡 · 日线路由<br/>【正式启用: 仅600519 12/1-7】"]
    B -->|"③ 东财板块隔离发布<br/>SERENDIPITY_BOARD_FACTS_DB"| D["市场发现 eastmoney readiness<br/>与每日简报 sector_observations<br/>【断点1: 简报日期控件 + 越界未捕获】"]
    B -->|"④ 正常目录发现<br/>published_daily_catalogue"| E["单 Agent prepare_dataset<br/>冻结 publication_id<br/>【断点2: 发布版进正式容器计算未验】"]
    B -->|"⑤ 固定图表绑定<br/>source_mode=published_daily"| F["Obsidian 共享图表服务<br/>【断点3: 仅隔离浏览器实显，未入正式库】"]

    style C fill:#e6f4ea,stroke:#1e8e3e
    style D fill:#fce8e6,stroke:#d93025
    style E fill:#fef7e0,stroke:#f9ab00
    style F fill:#fef7e0,stroke:#f9ab00
```

**已通与断点核实**：
- **已通（正式启用，窄范围）**：`600519.XSHG` `2026-12-01~12-07` 完成首次自然新增（1→5 条）与正式切源（`pub2/ref2`），正常 `8703`/`5173` 读回且旧日线 SQL/供应商 API 调用为 0。
- **断点 1（当前主线阻点 · QDC 包 7）**：隔离 API 200 读回 `BK0145.DC` 2026-11-04（447/446/1）已通，但前端 `DailyResearchBriefPanel.tsx` `<input type="date">` 即时 `onChange + disabled={loading}` 截断输入，且后端 `daily_brief.py:1796` 未捕获 `board_reader.py:22` 的 `Observation outside published board dates`，导致整份简报失败。
- **断点 2**：单 Agent 已实证自主发现并 `prepare_dataset` 选出发布版（9 月样本），但尚未有获批新计划将发布版送入正式 Docker 计算容器。
- **断点 3**：成交额 `amount` 单位未明存 `NULL`；自然改值、自然开市缺行、多轮持续日更与全市场范围均未实测。

---

## 链路二：正向/反向领域创建 → 全局标准对象图谱发布 → 领域/个股消费

```mermaid
flowchart LR
    U1["正向路径：领域研究→领域配置<br/>(LLM 配置向导 config/chat)"] --> G["统一创建契约与配置闸门<br/>domains/creation.py + configuration.py<br/>(YAML/链JSON/stock_basic_v2核验)"]
    U2["反向路径：异动雷达→候选协同<br/>(market_discovery/collaboration.py)<br/>【断点1: 正式库无真实候选实跑】"] --> G
    G -->|"配置落盘 + 异步 domain_creation"| I["身份解析 & 证券末端锚定<br/>object_graph/resolution.py + stock_preparation.py<br/>(歧义→manual.py 人工澄清)<br/>【断点2: 正式两域无待审实例】"]
    I --> P["版本化母画像 + 分面向量 + 对象简卡<br/>object_profile_snapshot_v2<br/>object_navigation_card_v2 (v3)"]
    P --> R["对象对业务关系 + 图谱 Revision 发布<br/>matching_network_snapshot_v2<br/>【正式已有: 两域90对象/57绑定/196边】"]
    R -->|"config_hash + 显式绑定"| V["领域监控 / 题材 / 节点 / 个股 / 3D·2D 工作台"]

    style R fill:#e6f4ea,stroke:#1e8e3e
    style U2 fill:#fef7e0,stroke:#f9ab00
    style I fill:#fef7e0,stroke:#f9ab00
```

**已通与断点核实**：
- **已通**：正向两域（`ai_server`、`data_center_infrastructure`）已完成联合图 revision 2 发布（90 对象、57 绑定、196 边、90 简卡、363 分面向量）并接入只读投影与 3D/2D 工作台。
- **断点 1**：反向发现建域代码与契约完备，但正式库两域均为主动创建，尚无真实业务异动候选走完“雷达→治理→反向建域→图谱发布”全链。
- **断点 2**：人工身份澄清（`object_graph/manual.py`）仅在隔离夹具通过；新第三领域从零全自动生成至简卡/关系全通尚未实测。

---

## 链路三：新闻采集 / QDC 入库 → 时间守卫 → 筛选与轻导航 → 消费投影与按需研究

```mermaid
flowchart LR
    S1["传统多源增量采集<br/>(AkShare/Datahubco/Relay)<br/>【断点1: Relay 3端点404且上层吞kind】"] --> T["时间精度与可用时点守卫<br/>news_policy/batch.py + news_import.py"]
    S2["QDC imai_news 隔离入库<br/>(qdc_news_version/current/pending)<br/>【断点2: 来源时区未知→published_at=NULL】"] --> T
    T -->|"通过守卫"| EP["源解析 v4 (source_low)<br/>news_event_profile_v2"]
    EP -->|"并行分支A"| MD["宏观/市场共享驱动<br/>driver_eligibility → market_driver_reading_v2"]
    EP -->|"并行分支B"| SC["四通道召回 + 有限遍历筛选<br/>(DeepSeek非思考对象相邻装包 / JEV保留)"]
    SC --> NV["文章级轻导航 (article_navigation_v1)<br/>对象简卡 + 机制分组(无A/B与数值分)"]
    NV -->|"零模型只读投影<br/>formal_score_adjustment=False"| UI["领域/节点/个股/每日简报展示"]
    NV -->|"用户触发 /text-research/ask"| QA["按需多轮问答 (Qwen/DeepSeek)<br/>news_navigation_research_v2"]
    QA -.->|"断点3: 同篇QDC新闻→报告未贯通"| RP["研究事件 AI 报告 / 受控知识提案"]

    style EP fill:#e6f4ea,stroke:#1e8e3e
    style UI fill:#e6f4ea,stroke:#1e8e3e
    style S1 fill:#fce8e6,stroke:#d93025
    style S2 fill:#fce8e6,stroke:#d93025
    style RP fill:#fef7e0,stroke:#f9ab00
```

**已通与断点核实**：
- **已通**：阶段二成本收敛后的“源解析 `low` → DeepSeek 非思考对象相邻装包筛选 → `article_navigation_v1` 轻导航 → 只读投影 → `/text-research/ask` 按需问答”已在限定正式小样本验证通过；旧文本加减分已退出正式量化调用。
- **断点 1**：Relay 三端点返回伪 200 `"404 Not Found!"`，底层 `tushare_relay_client.py` 虽已识别 `kind="endpoint_not_found"`，但 `news_incremental.py` 吞掉了 `kind` 详情。
- **断点 2（QDC 包 8 核心阻点）**：QDC `imai_news` 缺少来源时区声明，实入库样本被时间守卫安全阻断在解读门口（零模型调用），盘中可用性未建立。
- **断点 3**：尚无同一篇真实 QDC 新闻走通“原文入库 → 源解析 → 筛选/导航 → 对象消费 → 完整研究报告”；自动调度与全量历史补处理保持关闭。

---

## 链路四：单 Agent 量化研究闭环（探索 → 合成试跑 → 审批关口 → Docker 真实计算 → 交付）

```mermaid
flowchart LR
    Q["自然语言研究问题<br/>(single_agent CLI / single_agent_web)"] --> EX["开发容器 (Docker · 无网)<br/>挂 /context:ro · /results:ro · /library:rw<br/>【绝不挂 /inputs 或 QDC源】"]
    EX -->|"catalogue / check_coverage<br/>prepare_dataset(仅存schema)"| TR["临时试跑容器 (零宿主机挂载)<br/>合成样例验证 method.py + assertions"]
    TR -->|"试跑通过"| SP["submit_plan 冻结代码与输入选择<br/>plan.json (awaiting_review)"]
    SP -->|"【强制人工关口】<br/>approved=True & start=True"| RUN["一次性私有正式容器<br/>materialize 派生只读副本→/inputs<br/>执行唯一一次 (execution-<plan_id>.json)"]
    RUN -->|"产物写入 /results"| REV["原会话自主 review_execution<br/>读成果分析并交付前端<br/>【断点1: 证据边界追问仅部分通过】"]
    REV -.->|"断点2: 未接入 main.py 主API<br/>且旧多Agent 112路由仍挂载"| WEB["主平台前端统一入口"]

    style EX fill:#e6f4ea,stroke:#1e8e3e
    style RUN fill:#e6f4ea,stroke:#1e8e3e
    style REV fill:#fef7e0,stroke:#f9ab00
    style WEB fill:#fef7e0,stroke:#f9ab00
```

**已通与断点核实**：
- **已通**：包 0–4 完整审批隔离与计算主链已真验（含 1 次通用 404 异常修复），重复启动零重算、零新增模型调用，开发容器无真实输入旁路。
- **断点 1**：包 4 证据边界追问仅部分通过（模型夹带未取证的股权结构及偏强表述），需保持人工审阅边界；已验两项研究均尚未结项。
- **断点 2**：单 Agent 仍运行在独立 `single_agent_web.py` / CLI，尚未整合进主平台 `main.py`；反倒是已封存的多 Agent 112 个路由仍挂在 `main.py`。

---

## 链路五：受控知识出口 / 手动收藏 / 动态图表 → 审核提案 → Obsidian 个人知识主库

```mermaid
flowchart LR
    subgraph SRC["三类上游输入"]
        K1["Serendipity 平台新闻/工作流<br/>(queue_news / deliver_research)<br/>【默认关闭 · 仅合成隔离库】"]
        K2["手动剪藏与个人收藏<br/>(Web Clipper + PDF 附件)<br/>【正式空分区已建 · 手动触发】"]
        K3["只读动态/固定图表服务<br/>start_charts.py (8874)<br/>【正式已启 · 手动启停】"]
    end

    K1 -->|"S5限批已永久关闭"| IN["入口区/Serendipity/ 或<br/>入口区/个人收藏/"]
    K2 -->|"personal_clips.py --formal"| IN
    K3 -->|"不可变 SHA-256 归档"| AR["分区/Serendipity/来源/动态图版本"]

    IN -->|"手动调用 Codex 维护"| DIFF["生成维护段差异提案<br/>(四重点页 更新需审核: true)"]
    DIFF -->|"【强制人工审核】<br/>精确提案ID + 页面基线"| APPLY["仅修改 maintained 段<br/>保留手写/历史/固定原件"]
    APPLY --> READ["Obsidian 1.15.1 阅读视图<br/>首页总览 / 待我审核 / PDF原句定位 / 白板"]

    K4["旧后端托管导出器<br/>v2/backend/app/knowledge/*<br/>(01_Sources/02_Knowledge)"] -.->|"严禁指向 D:/个人知识库"| LEG["旧托管 Vault 体系"]

    style K3 fill:#e6f4ea,stroke:#1e8e3e
    style APPLY fill:#e6f4ea,stroke:#1e8e3e
    style K1 fill:#fce8e6,stroke:#d93025
    style LEG fill:#fef7e0,stroke:#f9ab00
```

**已通与断点核实**：
- **已通**：正式库 `D:/个人知识库` 骨架、四重点页基线、手动动态图（8874）、空「个人收藏」独立分区、`《昇腾产业链》`白板、首页阅读与 PDF 原句回查已部署；S5 AKShare 央视单日试运行与 Web Clipper 正式单批均已验收并关闭。
- **断点 1**：平台常态自动新闻投递（生产 hook/开关）与研究端输入保持关闭；`private` 禁读为规则/路径级软隔离，非操作系统级硬隔离。
- **断点 2**：QDC `published_daily` 共享日线图表仅通过隔离浏览器实显，尚未做 Obsidian 应用内嵌与正式库交付；2026-12-01 正式原油待审差异的用户最终处置状态**未核实**。
