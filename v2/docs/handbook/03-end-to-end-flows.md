# 03 · 跨模块核心端到端链路与当前边界图集

> **文档角色**：串联 Serendipity V2 六条核心跨模块业务闭环，并在图上直接标明**当前已贯通环节与受控/待验边界**  
> **核对日期**：2026-12-23（`v3.0-serendipity-os` 及后续稳固演进核实：5 大认知主战区一体化终端、统一 DPAPI LLM 凭证与 6 通道收敛、M1–M8 QDC 对齐清理、16 线程并行图谱构建、5 个独门开箱 PIT 因子与个人资产在线冷备详见 [modules/01-market-tracking.md](modules/01-market-tracking.md)、[modules/02-domain-and-graph.md](modules/02-domain-and-graph.md)、[modules/04-stock-research-backtest.md](modules/04-stock-research-backtest.md)、[modules/07-visual-and-admin.md](modules/07-visual-and-admin.md) 与 [modules/09-quant-studio.md](modules/09-quant-studio.md)）

---

## 链路一：QDC 本地到货 → 统一双库发布 → 工作台/板块轮动/研究消费

```mermaid
flowchart LR
    A["D盘 QDC 原卷<br/>(外部下载器更新 · 只读)"] -->|"① 手动 sync_qdc_market.py<br/>或管理页 qdc_eod_update (0 LLM)"| B["qdc_market.sqlite 9域统一库<br/>(不可变 publication + amount_yuan + 东财1,094板块)"]
    B -->|"② ?mode=ro 只读门面<br/>query_facade.py + market_pulse.py"| C["单页工作台总控台 / 个人自选池 / 个股 v3 / 题材快检<br/>【正式启用: 9域605万行 · 9宽基/海外宏观/5手风琴 · 0外部行情】"]
    B -->|"③ qdc-sector-rotation<br/>与东财 Treemap"| D["市场发现 1,094 东财板块轮动雷达<br/>【正式上线: 热启<500ms · ADR-02 未知分母不造假】"]
    B -->|"④ published_daily_catalogue"| E["单 Agent prepare_dataset<br/>冻结 publication_id → 审批后容器实算<br/>【包 S8 正式容器实算已验】"]
    B -->|"⑤ ?mode=ro 只读读取"| F["Obsidian 共享图表 live_chart.py<br/>【已切 qdc_market.sqlite · 桌面目视待日常确认】"]

    style B fill:#e6f4ea,stroke:#1e8e3e
    style C fill:#e6f4ea,stroke:#1e8e3e
    style D fill:#e6f4ea,stroke:#1e8e3e
    style E fill:#e6f4ea,stroke:#1e8e3e
    style F fill:#fef7e0,stroke:#f9ab00
```

**已通与边界核实**：
- **已通**：9 域统一建库、单页全站总控驾驶舱（W0–W4：5 项只读指挥条、9 宽基与 2 剪刀差、隔夜海外宏观、个人自选池、5 手风琴折叠与东财 4 切片轮动）、东财 1,094 板块轮动与 Treemap（U2/P4）、个股深度尽调台（S4/P2/R0–R3：`stock_fact_rule_v3` + QDC 4 座免费 Parquet 富矿 + M2 纯度/`rev=4` 一跳传导 + 一键自选/快捷建档 `quick-create`/产业链快检）、清爽研究假设账本（T+5/10/20 `hfq` 结算 + `ResearchEventDrawer` 403 门禁与 `slot_health` + 折叠深度统计）、题材快检（M2 `min_exposure_weight` 纯度选篮 + `hfq/raw` 周/月调仓 + 一键推送研究事件，M4 全程 `qdc_native_all_a` 脱钩旧宇宙表）、`qdc_eod_update` 盘后一键闭环（0 LLM）全部打通。
- **边界**：自动调度保持关闭（`enabled=False`）；东财历史完整分母未知按 ADR-02 固定 `expected_member_count=NULL, member_ranking_ready=False`；2026-12-09 之后新交易日到货待连续多日 `qdc_eod_update` 观察。

---

## 链路二：正向/反向领域创建 → 全局标准对象图谱发布 → 领域/图谱消费

```mermaid
flowchart LR
    U1["正向路径：领域研究→领域配置<br/>(LLM 配置向导 + QDC 只读覆盖核验)"] --> G["统一创建契约与配置闸门<br/>domains/creation.py + configuration.py"]
    U2["反向路径：市场发现→东财板块直出候选<br/>或候选协同治理<br/>(market_discovery/candidates.py)"] --> G
    G -->|"配置落盘 + 异步 domain_creation"| I["身份解析 & 证券末端锚定<br/>object_graph/resolution.py + stock_preparation.py<br/>(歧义→manual.py 人工澄清)"]
    I --> P["版本化母画像 + 分面向量 + 对象简卡<br/>object_profile_snapshot_v2<br/>object_navigation_card_v2 (v3)"]
    P --> R["对象对业务关系 + 图谱 Revision 发布<br/>matching_network_snapshot_v2<br/>【正式已有: 两域90对象/57绑定/196边 (rev 4 · 全量角色补标)】"]
    R -->|"config_hash + 显式绑定 + rev=4 边角色"| V["领域监控 (AnimatedBeam) / 题材 / 个股 / 图谱工作台 (3D·2D·角色着色·深链)"]

    style G fill:#e6f4ea,stroke:#1e8e3e
    style R fill:#e6f4ea,stroke:#1e8e3e
    style V fill:#e6f4ea,stroke:#1e8e3e
    style U2 fill:#fef7e0,stroke:#f9ab00
```

**已通与边界核实**：
- **已通**：正向两域（`ai_server`、`data_center_infrastructure`）`revision 4`（90 对象、57 绑定、196 条全量补标 `role_type/polarity/lag` 业务边）正式运行；`domains/initialization.py` 已对齐只读 QDC 覆盖核验；`validate_current` 按已发布快照域隔离，未发布新域草稿绝不破坏既有领域与 M4 新闻导航；6 个建图阶段已升级为 16 线程并发（CNInfo 资料拉取 8 线程并发）并配 SQLite 30s `busy_timeout`；图谱工作台 `/?tool=visual-workbench` 已升级支持 `rev=4` 边角色/极性着色与过滤、M2 纯度透传、可拖拽三栏、`MagicCard` 与 `domain_id/object_id` 深链定位。
- **边界**：隔离库已验证东财板块直出反向发现候选，正式库新领域建图（含参考节点自动规范化与人工身份澄清）按需持续实战观测。

---

## 链路三：QDC 新闻入库 → 时间守卫 → 手动/批处理轻导航 → 全站投影与按需研究

```mermaid
flowchart LR
    S1["盘后一键更新 qdc_eod_update / POST /news-policy/qdc-import<br/>(imai_news 0-LLM 硬清洗 + 四桶分流 · limit=300)"] --> T["双分支时间精度守卫<br/>intraday_strict=True 硬阻断<br/>mode='eod_research' 盘后放行(intraday_usable=False)"]
    S2["独立入口 ?view=news 四桶收件箱<br/>勾选 1–50 篇 / 单篇失败重试 + 显式确认<br/>(POST /manual-navigate · /retry-failed)"] --> T
    T -->|"通过守卫"| EP["源解析 v4 (source_low)<br/>news_event_profile_v2 → 0-LLM 未入图实体线索反哺 M2"]
    EP -->|"并行分支A"| MD["宏观/市场共享驱动<br/>driver_eligibility → market_driver_reading_v2"]
    EP -->|"并行分支B"| SC["四通道召回 + 有限遍历筛选<br/>(DeepSeek 402自动切槽+slot_health实时上报 / JEV保留)"]
    SC --> NV["文章级轻导航 (article_navigation_v1)<br/>对象简卡 + rev=4 边角色 + 机制分组 (幂等冻结)"]
    NV -->|"零模型只读投影<br/>formal_score_adjustment=False"| UI["右侧一站式深读抽屉 NewsDetailDrawer / 工作台 / 领域 / 个股 / 图谱"]
    NV -->|"confirm_paid_llm=true 触发 /text-research/ask"| QA["按需多轮问答 (默认 Qwen / 可切 DeepSeek)<br/>news_navigation_research_v2 + slot_health 上报"]

    style S1 fill:#e6f4ea,stroke:#1e8e3e
    style EP fill:#e6f4ea,stroke:#1e8e3e
    style NV fill:#e6f4ea,stroke:#1e8e3e
    style UI fill:#e6f4ea,stroke:#1e8e3e
```

**已通与边界核实**：
- **已通**：单篇真实 `imai_news`（`cls_2552569`）已跑通 100% 真模型闭环（`source_low` → `driver_eligibility` → 138 次筛选 → 47 对象 5 组正负因果轻导航 → 跨两域去重投影 → 二次重复 0 调用，实耗 `¥1.07`）；独立「新闻情报」页 `?view=news`、收件箱勾选 1–50 篇手动轻导航、Relay 404 诊断透传及统一 DPAPI 凭证主/备 402/429 自动切槽 + `slot_health` 实时上报均已落地。
- **边界**：默认关闭全量历史补处理与自动定时调用，必须由用户按需勾选并显式 `confirm_paid_llm=true` 触发；外部模型额度与主/备切换统一在管理页 DPAPI LLM 凭证中心维护。

---

## 链路四：单 Agent 量化研究闭环（方案 A 桥接 → 合成试跑 → 审批关口 → Docker 实算 → 人工结项）

```mermaid
flowchart LR
    Q["主前端 /?tool=research-lab<br/>(+新建研究 / 多轮 Composer / 动作总线仅预填)"] -->|"方案 A 受控桥接<br/>single_agent_bridge.py (.venv + 互斥锁)"| EX["开发容器 (Docker · 无网)<br/>挂 /context:ro · /results:ro · /library:rw<br/>【绝不挂 /inputs 或 QDC源】"]
    EX -->|"catalogue / check_coverage<br/>prepare_dataset(仅存schema)"| TR["临时试跑容器 (零宿主机挂载)<br/>合成样例验证 method.py + assertions"]
    TR -->|"试跑通过"| SP["submit_plan 冻结代码与输入选择<br/>plan.json (awaiting_review)"]
    SP -->|"【强制人工关口】<br/>approved=True & start=True"| RUN["一次性私有正式容器<br/>materialize 派生只读副本→/inputs<br/>执行唯一一次 (execution-<plan_id>.json)"]
    RUN -->|"产物写入 /results"| REV["原会话自主 review_execution<br/>交付主前端成果下载 + 人工结项 closure.json"]

    style Q fill:#e6f4ea,stroke:#1e8e3e
    style EX fill:#e6f4ea,stroke:#1e8e3e
    style RUN fill:#e6f4ea,stroke:#1e8e3e
    style REV fill:#e6f4ea,stroke:#1e8e3e
```

**已通与边界核实**：
- **已通**：包 S8 获 G4 批准完成 `qdc-s8-amount-yuan-202612` 无网正式容器唯一执行（6/6 日 `600519` VWAP 落入区间、3 份成果、重复启动 0 重算）；包 P0 完成方案 A 主后端 `.venv` 桥接、并发互斥、脱敏 `turn_status.json`、前端新建/多轮 Composer 与人工结项闭环；封存多 Agent 112 路由默认 0 导入 0 挂载。
- **边界**：方案 A `.venv` 桥接在测试与浏览器验收中走 mock 验证（`llm_calls=0`），真实端到端模型提问联调（FP1）待用户按需触发；既有未结项会话维持 `closed=false` 等待用户人工结项。

---

## 链路五：全站研究动作总线 / 手动收藏 / 动态图表 → 审核提案 → Obsidian 个人知识主库

```mermaid
flowchart LR
    subgraph SRC["受控上游输入（零自动写主库）"]
        K0["全站业务面 &lt;ResearchActionBar /&gt;<br/>+ 工作台完整盘后日报 + 量化工作坊卡片<br/>(纯前端剪贴板复制 Markdown · 零写盘)"]
        K2["手动剪藏与个人收藏<br/>(Web Clipper + PDF 附件)<br/>【正式空分区已建 · 手动触发】"]
        K3["只读动态/固定图表服务<br/>live_chart.py / start_charts.py (8874)<br/>【已切 qdc_market.sqlite · 手动启停】"]
    end

    K0 -.->|"用户手动粘贴"| IN["入口区/Serendipity/ 或<br/>入口区/个人收藏/"]
    K2 -->|"personal_clips.py --formal"| IN
    K3 -->|"不可变 SHA-256 归档"| AR["分区/Serendipity/来源/动态图版本"]

    IN -->|"手动维护"| DIFF["生成维护段差异提案<br/>(四重点页 更新需审核: true)"]
    DIFF -->|"【强制人工审核】<br/>精确提案ID + 页面基线"| APPLY["仅修改 maintained 段<br/>保留手写/历史/固定原件"]
    APPLY --> READ["Obsidian 1.15.1 阅读视图<br/>首页总览 / 待我审核 / PDF原句定位 / 白板"]

    K4["旧后端托管导出器<br/>v2/backend/app/knowledge/*"] -.->|"包 D1 已物理下线 + vault_guard 拦截"| DEAD["已退役"]

    style K0 fill:#e6f4ea,stroke:#1e8e3e
    style K3 fill:#e6f4ea,stroke:#1e8e3e
    style APPLY fill:#e6f4ea,stroke:#1e8e3e
    style DEAD fill:#f1f3f4,stroke:#5f6368
```

**已通与边界核实**：
- **已通**：旧后端 `app/knowledge/*` 已于包 D1 物理下线并加防误写护栏；`live_chart.py` 已切换只读 `qdc_market.sqlite` 并实测 225 日收盘/元成交额与归档去重；主站全业务面（含 `v2.7` 量化投委会诊断卡片与 `v2.8` 工作台 8 段完整盘后日报）均支持纯前端剪贴板 Obsidian Markdown 导出（零写盘）。
- **边界**：常态自动新闻投递保持关闭；`private` 禁读严格执行；Obsidian 1.15.1 桌面端内嵌动态图目视与 2026-12-01 原油待审差异处置标为`未核实`。

---

## 链路六：独立量化工作坊全栈闭环与工作台单向只读桥（`/?view=quant` · `v2.7-quant-ai` → `v2.8-workbench-cockpit`）

```mermaid
flowchart LR
    QDC["D盘 QDCData (109 SKUs)<br/>+ 5m/cn_tick + 本地 Qwen3-Embedding-0.6B"] -->|"DuckDB ASOF JOIN + RTX 5060 离线 NLP"| LAKE["quant_lake/ PIT 面板与缓存<br/>(2022–2026 5年 1,194日 / 628万行 + 8 Lite-Barra + 5独门因子 + 本地NLP)"]
    LEFT["左翼主观投研与单页工作台<br/>(自选池/题材快检/领域/东财板块/冻结情报)"] -.->|"一键导池 + 冻结情报→BL 草案(人工审批)"| QS1["Tab 1-2 · 5 入口因子中心与单因子检验<br/>(Paper-to-Factor/Alpha-Evolve/本地 NLP/未来函数安检门/CAR)"]
    LAKE --> QS1
    QS1 -->|"因果合成 + 血缘 DAG"| QS2["Tab 3 · 策略构建器<br/>(声明式/CVXPY/HRP/BL/SDK/ML·CUDA DL·DFL/因果 HMM/Multi-Pod Bandit)"]
    QS2 -->|"TargetIntent"| QS3["Tab 4-5 · 双引擎回测与深度归因<br/>(向量化/A股高保真/期货对冲/投委会 AI 诊断/DSR·CPCV·Lite-Barra)"]
    QS2 -->|"冻结版本"| QS4["Tab 6 · 手工盘后模拟盘<br/>(Implementation Shortfall + 明日调仓单)"]
    QS4 -.->|"纯前端剪贴板卡片"| OBS["Obsidian 个人知识库"]
    QS1 -.->|"ADR-05/16 单向只读: 8 风格风口 + 因果 HMM 双印证 + 模拟盘快览"| LEFT
```

**已通与边界核实**：
- **已通**：`Q1A–Q6F` + `O1`（5 独门开箱 PIT 因子）全部完成后端（57 模块 / **85** 路由 / 20 张 `quant_*` 表）与前端全 6 Tab（全 SVG `0 <canvas>`）闭环，并经本机 RTX 5060 CUDA 实测（`Qwen3-Embedding-0.6B` / DFL / GRU / GAT，退出显存均归零 `0.0 MB`）与真实 `stocks_5m` / `cn_tick` 流式聚合冒烟；`quant_lake/pit_panels/` 已覆盖 `2022–2026` 5 年 `1,194` 交易日（`6,286,910` 行）；统一副驾网关支持 5 供应商并接入 DPAPI UI 凭证；与单 Agent 实验室保持 0 耦合，严守零自动下单、自动调度关闭与 ADR-05 主观总分零污染。
- **边界**：任意 `< 250` 交易日的窄窗口实验仍受 ADR-19 `Sample-Adequacy Guard` 门禁保护（禁短样本 ML/DL/DFL 直上模拟盘）；真模型副驾调用必须由用户显式勾选 `confirm_paid_llm=true` 触发。
