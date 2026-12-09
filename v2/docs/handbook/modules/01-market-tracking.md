# 模块 01 · 市场跟踪、机会发现与每日简报

> **前端入口**：`今日工作台`（`/?view=workspace`：今日总览 / 市场状态 / 领域观察）、`市场发现`（`/?view=discovery`：异动雷达 / 候选协同）  
> **核对日期**：2026-12-09（源码静态审计 + 权威文档核验）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md) · QDC 包 7 进度见 [../../qdc-platform-database-construction-progress.md](../../qdc-platform-database-construction-progress.md)

---

## 一、模块定位与设计初衷

本模块回答个人投研日常的第一个问题——**“今天市场发生了什么、哪些板块/方向出现异动、哪些变化值得进一步研究”**。它将市场宽度、市场环境状态、板块异动雷达、反向候选协同与每日研究简报整合为每日开工起点，避免用户每天在多张行情软件与零散图表之间手动拼接上下文。

与相邻模块的职责边界：**QDC 提供共享市场事实，但绝不替本模块决定排名或机会判断**；本模块发现的反向候选必须经统一领域创建契约交给[模块 02](02-domain-and-graph.md)，不另建一套孤立配置。

---

## 二、基本功能详细介绍与预期效果

### 2.1 市场宽度与市场环境
- **市场宽度**（`v2/backend/app/data_history/market_breadth.py`、`market_breadth_adapter.py`）：
  - 基于已通过/已验证的 `stock_daily_v2` 聚合全市场上涨/下跌/涨停/跌停家数与成交额；炸板数严格由 `stock_limit_events.py` 提供，日线 OHLC 绝不伪造炸板数（缺则保持 `NULL` 并标 `partial`）。写入前强制过基线闸门 `require_approved_baseline`。
- **市场环境评分**（`v2/backend/app/scoring/market_environment.py`）：
  - 规则版 `market_regime_rule_score_v1`，按 5 因子加权：`market_breadth (0.30)`、`liquidity (0.20)`、`risk_appetite (0.20)`、`index_trend (0.15)`、`sentiment_cycle (0.15)`（流动性分位数至少需 5 日历史），输出 `total_score`、`regime_label`、`quality_status`、`confidence`。

### 2.2 板块异动雷达、归因与反向候选协同
- **就绪检查（Readiness）**（`v2/backend/app/market_discovery/readiness.py`）：
  - 按精确 `trade_date` 分别核验 **Choice 路径**（目录、严格点位成分、确认空板块、停牌剔除、规范板块日线、成分日线、资金流）与 **QDC 东财路径**（显式指定 `sector_source_id="eastmoney"` 且配置 `SERENDIPITY_BOARD_FACTS_DB` 时走 `PublishedBoardReader`，绝不隐式接管默认/Choice 请求）。
- **板块异动与资金雷达**（`anomaly.py`、`capital.py`、`snapshots.py`）：
  - `sector_anomaly_rule_v1`（6 因子：相对强弱、宽度、成交放量、持续性、龙头一致性、离散度，支持 4 套权重 profile）+ `sector_capital_rule_v1`（6 因子资金流规则）。
- **归因与反向候选治理**（`attribution.py`、`candidates.py`、`candidate_chain_builder.py`、`candidate_validation.py`、`collaboration.py`）：
  - 支持单快照或多快照合并生成反向候选草稿（禁止 `future_data_used=True`），在异动雷达页面内直接完成多轮 LLM 协同修订（锁死源快照/得分/扩散等不可变键）与 `approve/reject/keep` 治理流转，不要求用户跳转到正向领域向导。
- **历史评估**（`evaluation.py`）：支持多 profile × 多阈值的反向发现历史回测与统计对照。

### 2.3 每日研究简报与 AI 点评
- **每日简报**（`v2/backend/app/research/daily_brief.py`，`daily_research_brief_v2`）：
  - 纯只读聚合（`writes_performed=False`），严格分离量化截点 `analysis_cutoff`（盘前 15:00 前不返回当日收盘宽度）与独立文本截点 `text_observation_cutoff`；
  - 汇总：市场环境、市场宽度、可选 QDC 板块观察（`sector_observations`）、按当前 `config_hash` 与严格 `universe_snapshot_id` 过滤的 `top_themes` / `top_opportunities`、只读文本影响（`formal_score_adjustment=False`）、海外上下文（不入正式评分）、优先信号、前一日对比、研究事件与风险标记。
- **AI 点评**（`daily_brief_comment.py`）：基于已落库简报事实生成结构化点评并持久化缓存至 `daily_brief_comment_v2`。

### 2.4 预期效果
用户每日打开 `今日工作台` 即可在同一版事实口径下查看当日市场状态、重点领域异动、QDC 板块走势及成员覆盖状态（单成员缺行不隐藏全板块）、新增文本影响与研究事件；进入 `市场发现` 即可对照 Choice 异动与 QDC 东财观察，将高价值异动一键沉淀为合规反向领域候选。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 市场宽度 / 环境评分 / Choice 异动雷达 / 候选协同 / 历史评估 | `代码已实现` + `历史隔离已验` | 后端 `market_discovery/`、`scoring/market_environment.py` 与前端 `MarketDiscoveryPanel.tsx` 完整实现；历史上 11-03 Choice 893/893 板块收口通过；当前产品整体运行态`未核实`（无独立进度页） |
| Choice 与 QDC 东财板块显式分流 | `代码已实现` + `隔离 API 已验` | `api/market_discovery.py:125-143` + `readiness.py:266-268` 已严格分流；隔离 API 200 读回 `BK0145.DC` 2026-11-04（行情 +3.21% / 目录 -1.46% / 447 观察 / 446 匹配 / 1 未匹配）；定向测试 6 项通过 |
| 每日研究简报（API + 前端展示） | `代码已实现` · **包 7 前端未通过** | 隔离 API 在指定 `2026-11-04` 时 200 返回同版板块观察；但前端日期控件无法保留输入且后端未隔离越界报错（详见第六节） |
| QDC 东财成员全体排名 | `未实现/受阻` | 历史预期名单分母未知（`expected_member_count=None`），`member_ranking_ready=False`、`can_compute_base_anomaly=False`、`can_compute_capital_score=False` |
| 异动/历史评估多来源扩展 | `未实现` | `api/market_discovery.py` 中 `/anomalies`、`/anomaly-snapshots`、`/historical-evaluation*` 均正则硬限定 `pattern="^choice/sector$"` |

---

## 四、与其他模块的互动边界

- **→ 模块 02（领域配置与图谱）**：
  - 反向发现经 `approve` 治理后的候选通过 `domains/creation.py` 共用契约创建正式领域；
  - 每日简报按 `object_graph/service.py:domain_context` 的 `config_hash` 读取当前有效领域题材/机会快照。
- **← 模块 03（新闻与事件分析）**：
  - 简报 `domain.text_impact` 只读调用 `news_policy/projections.py:brief_impacts`，零模型调用、零写盘、不加减量化总分；工作台共享区调用 `/api/v2/object-graph/shared-impacts` 展示宏观/市场共享解释。
- **→ 模块 04（研究跟踪）**：
  - 从今日工作台或领域监控可将重点题材经 `/api/v2/research/theme-push-preview` → `/theme-push` 推送为正式研究事件与固定篮子。
- **← 模块 07（系统管理与调度）**：
  - 21 阶段 `daily_closeout` 在末尾串联市场宽度 → Choice 板块 → 市场环境 → 4 类分析快照 → 每日简报；当前自动调度关闭。

---

## 五、与数据层的交互

### 主要读写表与存储
- **主库读/写**：`stock_daily_v2`、`stock_limit_event_v2`、`market_breadth_daily_v2`、`market_snapshot_daily_v2`、`market_environment_snapshot_v2`、`choice_sector_{registry,membership,observation}_v2`、`sector_daily_canonical_v2`、`sector_anomaly_snapshot_v2`、`market_discovery_candidate{_message,_revision}_v2`、`candidate_governance_event_v2`、`theme_{score,stage}_snapshot_v2`、`chain_opportunity_snapshot_v2`、`overseas_fact_context_link_v2`、`daily_brief_comment_v2`。
- **QDC 平台库（只读注入）**：
  - 经 `SERENDIPITY_BOARD_FACTS_DB` 注入 `platform_data/board_runtime.py:configured_published_board_reader()`，只读 `board_{publication,directory,price,member_set,member}`，并可选左接 `SERENDIPITY_DAILY_FACTS_DB` 批量（400 股/批）读成员日线。
- **核心 API 清单**：
  - `GET /api/v2/market-discovery/{readiness,anomalies,anomaly-snapshots*,historical-evaluation*,candidates*}`、`POST /api/v2/market-discovery/{anomaly-runs,candidates*}`；
  - `GET/POST /api/v2/scores/market-environment`、`GET /api/v2/market/snapshot`；
  - `GET /api/v2/research/daily-brief`、`GET/POST /api/v2/research/daily-brief-comment`。

---

## 六、当前面临的真实缺口与建议动作

1. **【P0 · 已定位源码根因】包 7 每日简报前端日期控件失效 + 后端越界击穿整份简报**：
   - **前端根因**：`v2/frontend/src/components/DailyResearchBriefPanel.tsx:203-211` 的 `<input type="date" value={tradeDate || brief?.trade_date || ''} onChange={(e) => onSelectTradeDate(e.target.value)} disabled={loading} />` 联动 `main.tsx:5981,6023-6027`——用户分段输入 `2026-11-04` 时，中间合法日期立刻触发 `loadDailyBrief -> setDailyBriefLoading(true)` 导致控件 `disabled` 失焦吞键；清空分段返回 `""` 时被 `if (!tradeDate) return;` 拒绝从而回弹旧值；`useEffect([selectedDomain])` 回包也会覆盖输入。
   - **后端根因**：`v2/backend/app/research/daily_brief.py:1796` 直接调用 `published_board_reader(trade_date=effective_date)` 且**未捕获 `board_reader.py:21-23` 抛出的 `ValueError('Observation outside published board dates')`**，一旦配置了 `SERENDIPITY_BOARD_FACTS_DB` 而简报默认日或输入日落在单日试点窗之外，整份简报直接返回 `ok=False, data=None`（对比 `MarketDiscoveryPanel.tsx:520-528` 已独立捕获并隔离到卡片告警）。
   - **建议**：前端将简报日期改为草稿态 + 显式触发（失焦/回车/查询按钮），后端在 `daily_brief.py` 将越界异常转为 `sector_observations` 局部 `unavailable/out_of_window` 结构，不击穿整份简报，随后完成隔离前端刷新验收。
2. **【P1】东财板块历史成员分母未知与异动链路未切源**：
   - 当前东财板块缺少历史完整成员分母依据，全体排名与异动雷达仍锁定 Choice；需在数据合同补齐历史名单依据后，再决定是否将异动/历史评估开放多分类体系。
3. **【P1】实时盘面快照仍存在既有外部请求**：
   - 首次切源执行回执记录到 `GET /api/v2/market/snapshot` 会触发既有 Tencent `realtime_quote` 请求（属于未切源的实时报价数据类），后续如需离线全闭环需明确该路径的边界或开关。
4. **【P2】模块缺少独立权威进度页**：
   - 当前除 QDC 数据底座外，市场跟踪与机会发现没有独立产品进度页，日常运行状态需在 [../05-status-and-gaps.md](../05-status-and-gaps.md) 中持续跟踪。
