# 模块 01 · 市场跟踪、机会发现与每日简报

> **前端入口**：`盘面总控`（`/?view=workspace`，5 大主战区第 1 入口，顶部轻量双切「今日驾驶舱」↔「板块发现雷达」，100% 兼容旧 `?view=discovery` 与 `?view=workspace&section=market|domain`；首屏减负为指挥条 + 市场气候/9 宽基 + 自选池/模拟盘，Lite-Barra 8 风格收入默认折叠手风琴；顶栏集成懒加载 `Ctrl+K` 全局直达、`盘后 4 步动线` 与 `最近足迹`）  
> **核对日期**：2026-12-23（`v3.0-serendipity-os` 及后续稳固演进：`workspace_cockpit.py` 共 `9` 路由含 `/global-search` 与 `/daily-ritual-status` + 驾驶舱首屏减负 + 5 大主战区合并双切 + `useDailyBriefState` 补齐 `confirm_paid_llm` 门禁）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块回答个人投研日常的第一个问题——**“今天市场发生了什么、哪些板块/方向出现异动、哪些变化值得进一步研究”**。它将市场宽度、市场环境状态、板块异动雷达、反向候选协同与每日研究简报整合为每日开工起点，避免用户每天在多张行情软件与零散图表之间手动拼接上下文。

与相邻模块的职责边界：**QDC 提供共享市场事实，但绝不替本模块决定排名或机会判断**；本模块发现的反向候选必须经统一领域创建契约交给[模块 02](02-domain-and-graph.md)，不另建一套孤立配置。

---

## 二、基本功能详细介绍与预期效果

### 2.1 市场宽度与市场环境
- **市场宽度**（`v2/backend/app/data_history/market_breadth.py`、`platform_data/queries/`）：
  - 直连 D 盘 `qdc_market.sqlite`（`stock_daily` + `limit_status`）聚合全市场上涨/下跌/涨停/跌停/炸板家数与元口径成交额（`amount_yuan`），0 外部行情请求；缺炸板事实时保持 `NULL` 并标 `partial`，绝不伪造。
- **市场环境评分**（`v2/backend/app/scoring/market_environment.py`）：
  - 规则版 `market_regime_rule_score_v1`，按 5 因子加权：`market_breadth (0.30)`、`liquidity (0.20)`、`risk_appetite (0.20)`、`index_trend (0.15)`、`sentiment_cycle (0.15)`（流动性分位数至少需 5 日历史），输出 `total_score`、`regime_label`、`quality_status`、`confidence`。

### 2.2 板块异动雷达、轮动矩阵与反向候选协同
- **QDC 东财 1,094 板块一等发现（`platform_data/queries/sector_rotation.py`、`board_reader.py`）**：
  - 默认以 D 盘 `qdc_market.sqlite` 东财 1,094 板块为雷达主轴：提供 `GET /api/v2/market-discovery/qdc-sector-rotation`（1D/5D/10D/20D 涨幅与相对沪深 300 超额、上涨扩散度、1D/5D 主力净流入及 Top 3 领涨股）、ECharts Treemap 面积热力图、`react-resizable-panels` 可拖拽双栏、TanStack 数据表与多周期资金轮动矩阵；
  - 严格遵守 [ADR-02](../04-decisions-and-glossary.md)：未知历史完整名单分母时固定返回 `expected_member_count=None`、`member_ranking_ready=False`，绝不冒充全体分母。
- **东财板块直出候选 & Choice 可选诊断（`candidates.py`、`readiness.py`）**：
  - 支持直接勾选 1–3 个 QDC 东财板块通过 `POST /api/v2/market-discovery/qdc-candidates` 生成反向发现候选草稿并进入「候选协同」治理流转与领域配置向导；
  - 原 Choice 异动扫描与历史参数对比（`sector_anomaly_rule_v1`、`sector_capital_rule_v1`）退居页面底部默认折叠的「可选源（Choice）低频诊断区」。

### 2.3 今日工作台单页总控驾驶舱（30 秒首屏 + 5 手风琴深度矩阵 + Obsidian 完整日报）
- **后端总控聚合与自选池（`v2/backend/app/workspace/{cockpit_service,watchlist_service}.py`、`platform_data/queries/market_pulse.py`、`api/workspace_cockpit.py`）**：
  - **9 条** `/api/v2/workspace/*` 接口中，7 路脉搏/检索/动线端点全量只读（`writes_performed=False`、`llm_calls=0`）且子块独立容错（另含 `GET /global-search` 跨库毫秒检索与 `GET /daily-ritual-status` 盘后 4 步动线状态）：
    - `GET /command-strip`：5 项只读待办脉冲（QDC 日线水位比对 `<50ms`、近 7 日新闻待导航条数、到期未结算研究篮子数、量化模拟盘活跃与待推进 EOD 记账数、单 Agent `awaiting_approval` 待审批与未结项数，0 启 `.venv`）；
    - `GET /market-pulse`：直连 `qdc_market.sqlite`（`?mode=ro`）读取 9 大核心宽基当日/1D/5D/近 10 日序列与大小盘/价值科创剪刀差，以及 `overseas_market_daily` 外盘股指（`GSPC/IXIC/DJI/HSI/N225/GDAXI`）与商品期货（`GC/CL/BZ/HG/NG`），缺失保持 `null` 不填 0，外盘逐项附带 `trade_day` 与 `formal_score_impact=False`；
    - `GET /cross-domain-pulse`：枚举全部已建领域并汇总当前 `config_hash` 下头部题材分、升温/降温题材数、优先动作数与近 7 日冻结文本引用；
    - `GET /quant-pulse`：严守 ADR-05/16/19/20 单向只读，聚合 `quant_lake` Lite-Barra 8 风格 1D/5D 强弱、缓存版因果前向滤波 HMM 隐状态概率与 `sample_adequacy` 短样本标识（严禁 Viterbi/Smoother）及活跃盘后模拟盘摘要；
    - `GET/POST /watchlist`、`DELETE /watchlist/{item_id}`：基于 `user_watchlist_item_v1`（`UNIQUE(group_name, stock_code)`）提供分组/置顶/排序/备注幂等 CRUD，读时实时只读富集 QDC 行情、主力资金、`stock_fact_rule_v3` 总分评级与近 7 日冻结新闻命中。
- **前端单页收敛与 3+5 层次（`WorkspacePage.tsx`、`DailyResearchBriefPanel.tsx`、`features/workspace/*`、`components/ui/Accordion.tsx`）**：
  - 移除工作台顶部重复二级 Tab（`sectionOptions.workspace = []`），保留 `?view=workspace&section=market|domain` 深链自动展开对应手风琴兼容；
  - **上半区 30 秒总控首屏**：Layer 1 `CommandStripBar`（5 枚只读胶囊一键跳目标模块）→ Layer 2 全市场 Bento（情绪温度计内嵌 **规则 × 因果 HMM 双印证徽章**、涨跌宽度、成交额/水位与防回弹日期控件）+ `MarketIndicesAndStylesBar`（9 宽基纯 SVG 迷你折线 + 2 剪刀差 + Lite-Barra 8 风格 1D/5D 双向纯 SVG 条，全页 `0 <canvas>`）→ Layer 3 精简 Top 5 新闻溯源 + 左右并排 `PersonalWatchlistCard`（分组自选 CRUD + 跳转 K 线/题材快检/右侧快查）与 `QuantPaperPulseCard`；
  - **下半区 5 手风琴深度折叠矩阵（`WorkspaceDeepAccordions`，`localStorage` 记忆 `serendipity.workspace.accordions.v1`）**：① 跨领域全景脉搏与当前领域核心信号（默认展开，点击域卡切换聚焦域）；② 东财主线板块 4 切片轮动（直连 `qdc-sector-rotation`，显式保留 ADR-02 分母声明）；③ 隔夜海外宏观与大宗商品脉搏（逐项来源观测日 + ADR-01/05 声明）；④ 五维环境拆解、历史复盘与公共快照（工程证据折叠入 `<details>`）；⑤ 今日判断依据与受控手动触发「AI 辅助短评」（`daily_brief_comment_v2`，**不含个人盘后日记录入框**）；
  - **右侧抽屉与 Obsidian 完整日报**：保留「全部新闻与宏观影响抽屉」，新增轻量 `WorkspaceQuickInspectDrawer`（自选股/板块侧滑快查 + `<ResearchActionBar />`）；顶栏挂载 `buildDailyWorkbenchObsidianMarkdown` **「复制今日盘后完整日报（Obsidian）」**（纯前端剪贴板复制、零磁盘写入、零触碰 `D:/个人知识库`）。

### 2.4 预期效果
用户每日打开 `今日工作台` 即可在 30 秒内完成全站待办扫描、市场温度与因果 HMM 双印证、宽基/8 风格风口、个人自选异动、盘后模拟盘状态与 Top 5 高信号新闻溯源；向下按需展开 5 个记忆手风琴即可串联跨领域主线、东财 4 切片轮动与隔夜海外宏观，并一键复制 Obsidian 盘后完整日报或通过右侧快查与研究动作总线送入题材快检、量化工作坊与单 Agent 实验室。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 市场宽度 / 环境评分 / 东财 1,094 板块 Treemap 与轮动雷达 / 直出候选 | `代码已实现` + `正式双库与隔离浏览器已验` | D 盘 `qdc_market.sqlite` 驱动宽度（`5,302/318`）、环境（`81.23`）、东财 1,094 板块（热启 `390 ms < 500 ms`）及多周期资金轮动；隔离库已实测 `BK1295.DC` 直出候选并在候选协同通过校验 |
| 今日工作台单页总控驾驶舱（指挥条 + 宽基/8 风格/HMM 双印证 + 自选池 + 5 手风琴 + 快查抽屉 + Obsidian 日报） | `代码已实现` + `隔离双主题浏览器已验` + `WG1 正式补表核验` | SOP 17（`W0–W4` → `v2.8-workbench-cockpit`）全栈落地：7 条 `/api/v2/workspace/*` 路由 + `user_watchlist_item_v1` + 通用 `<Accordion />`；双主题实测单页 0 二级导航重影、旧 `?section=market` 自动定位、自选池 CRUD 刷新持久化、5 手风琴记忆、东财 4 切片与海外宏观、快查/新闻抽屉及纯剪贴板 Obsidian 日报全通（`0 <canvas>`、0 控制台错、0 HTTP >= 400、`llm_calls=0`） |
| QDC 东财成员全体排名 | `按 ADR-02 刻意限制` | 历史预期名单分母未知（`expected_member_count=None`），固定 `member_ranking_ready=False`，只做已观测成员统计与展示 |
| 全站研究动作总线挂载 | `代码已实现` + `隔离浏览器已验` | 简报题材/催化与东财板块详情均已挂载 `<ResearchActionBar />`（送单 Agent 仅预填 / 导入回测 / 复制 Obsidian 卡片） |

---

## 四、与其他模块的互动边界

- **→ 模块 02（领域配置与图谱）**：
  - 反向发现经 `approve` 治理后的候选通过 `domains/creation.py` 共用契约创建正式领域；
  - 每日简报按 `object_graph/service.py:domain_context` 的 `config_hash` 读取当前有效领域题材/机会快照。
- **← 模块 03（新闻与事件分析）**：
  - 简报 `domain.text_impact` 只读调用 `news_policy/projections.py:brief_impacts`，零模型调用、零写盘、不加减量化总分；工作台 `SlideOverDrawer` 统一收拢标准对象影响与共享宏观/市场解释。
- **→ 模块 04 / 05 / 06（回测 / 单 Agent / Obsidian）**：
  - 通过 `<ResearchActionBar />` 支持一键导入回测篮子、预填单 Agent 命题或复制 Obsidian 卡片。

---

## 五、与数据层的交互

### 主要读写表与存储
- **QDC 平台库（只读单轨 `SERENDIPITY_MARKET_DB`）**：`query_facade.py`（`queries/{boards,sector_rotation,market_cross_section,market_pulse}.py`）与 `QdcMarketBoardReader` 只读 `qdc_market.sqlite` 的 `board_{directory,daily,member_set,member}`、`stock_daily`、`stock_mainflow`、`index_daily`、`overseas_market_daily`（已下线旧 `PublishedBoardReader` 与 `SERENDIPITY_BOARD_FACTS_DB`）；另通过 ADR-05/16/19/20 单向只读读取 `quant_lake` 8 风格与因果 HMM 摘要。
- **应用库读/写（`serendipity_app.sqlite`）**：`user_watchlist_item_v1`、`market_environment_snapshot_v2`、`sector_anomaly_snapshot_v2`、`market_discovery_candidate{_message,_revision}_v2`、`candidate_governance_event_v2`、`theme_{score,stage}_snapshot_v2`、`chain_opportunity_snapshot_v2`、`daily_brief_comment_v2`（以及可选 Choice 诊断表）。
- **核心 API 清单**：
  - `GET /api/v2/workspace/{command-strip,market-pulse,cross-domain-pulse,quant-pulse,watchlist,global-search,daily-ritual-status}`、`POST /api/v2/workspace/watchlist`、`DELETE /api/v2/workspace/watchlist/{item_id}`；
  - `GET /api/v2/market-discovery/{readiness,qdc-sector-rotation,anomalies,anomaly-snapshots*,historical-evaluation*,candidates*}`、`POST /api/v2/market-discovery/{qdc-candidates,anomaly-runs,candidates*}`；
  - `GET/POST /api/v2/scores/market-environment`、`GET /api/v2/market/snapshot`；
  - `GET /api/v2/research/daily-brief`、`GET/POST /api/v2/research/daily-brief-comment`。

---

## 六、当前保留的演进边界

1. **东财历史完整成分分母未知**：在未获完整历史名单分母依据前，按 ADR-02 维持 `expected_member_count=None` 与 `member_ranking_ready=False`，不做假全量排名。
2. **正式库真实反向发现建域实战**：隔离库已跑通东财板块直出候选，正式库尚未完成从板块轮动到新建第三领域图谱的全链实战观察。
3. **Choice 历史评估与外部实时报价**：Choice 扫描收拢在折叠诊断区按需使用；`/api/v2/market/snapshot` 历史盘面读 QDC 库，如触发可选实时报价仍受外部接口可用性约束。
