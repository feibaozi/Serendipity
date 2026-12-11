# 模块 01 · 市场跟踪、机会发现与每日简报

> **前端入口**：`今日工作台`（`/?view=workspace`：今日总览 / 市场状态 / 领域观察）、`市场发现`（`/?view=discovery`：异动雷达 / 候选协同）  
> **核对日期**：2026-12-11（`v2.3-product-closure`：QDC 统一双库切源 + 工作台瘦身抽屉 + 东财 1,094 板块轮动与直出候选）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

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

### 2.2 板块异动雷达、轮动矩阵与反向候选协同
- **QDC 东财 1,094 板块一等发现（`platform_data/queries/sector_rotation.py`、`board_reader.py`）**：
  - 默认以 D 盘 `qdc_market.sqlite` 东财 1,094 板块为雷达主轴：提供 `GET /api/v2/market-discovery/qdc-sector-rotation`（1D/5D/10D/20D 涨幅与相对沪深 300 超额、上涨扩散度、1D/5D 主力净流入及 Top 3 领涨股）、ECharts Treemap 面积热力图、`react-resizable-panels` 可拖拽双栏、TanStack 数据表与多周期资金轮动矩阵；
  - 严格遵守 [ADR-02](../04-decisions-and-glossary.md)：未知历史完整名单分母时固定返回 `expected_member_count=None`、`member_ranking_ready=False`，绝不冒充全体分母。
- **东财板块直出候选 & Choice 可选诊断（`candidates.py`、`readiness.py`）**：
  - 支持直接勾选 1–3 个 QDC 东财板块通过 `POST /api/v2/market-discovery/qdc-candidates` 生成反向发现候选草稿并进入「候选协同」治理流转与领域配置向导；
  - 原 Choice 异动扫描与历史参数对比（`sector_anomaly_rule_v1`、`sector_capital_rule_v1`）退居页面底部默认折叠的「可选源（Choice）低频诊断区」。

### 2.3 每日研究简报（30 秒驾驶舱）与 AI 点评
- **每日简报**（`v2/backend/app/research/daily_brief.py`，`daily_research_brief_v2`）：
  - 纯只读聚合（`writes_performed=False`），严格分离量化截点 `analysis_cutoff`（盘前 15:00 前不返回当日收盘宽度）与独立文本截点 `text_observation_cutoff`，并已捕获板块越界做局部降级（`sector_observations_status="unavailable"`），不击穿整份简报；
  - 前端 `WorkspacePage` + `DailyResearchBriefPanel` 采用 3 层精简架构：首屏 Bento（情绪温度计 + 真实宽度分布 + 成交额与水位）+ 变化 5 格 + Top 3–5 去重 Citations 胶囊（完整原文与宏观共享影响统一收进右侧 `SlideOverDrawer` 抽屉）+ 下半区 `FluidTabs` 收口，且保留草稿日期不吞键不回弹契约。
- **AI 点评**（`daily_brief_comment.py`）：基于已落库简报事实生成结构化点评并持久化缓存至 `daily_brief_comment_v2`。

### 2.4 预期效果
用户每日打开 `今日工作台` 即可在 30 秒内掌握当日市场温度计、全市场宽度、关键水线与 Top 5 高信号新闻溯源；进入 `市场发现` 即可通过东财 1,094 板块 Treemap 与资金轮动矩阵发现主线方向，一键生成反向候选或通过研究动作总线送入回测与单 Agent 实验室。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 市场宽度 / 环境评分 / 东财 1,094 板块 Treemap 与轮动雷达 / 直出候选 | `代码已实现` + `正式双库与隔离浏览器已验` | D 盘 `qdc_market.sqlite` 驱动宽度（`5,302/318`）、环境（`81.23`）、东财 1,094 板块（热启 `390 ms < 500 ms`）及多周期资金轮动；隔离库已实测 `BK1295.DC` 直出候选并在候选协同通过校验 |
| 每日研究简报（30 秒驾驶舱 + 抽屉 + 日期防回弹） | `代码已实现` + `正式双库与隔离浏览器已验` | 包 S3/U1/P1 全链修复并验证：`2026-12-08`↔`2026-12-07`↔越界 `2025-01-02` 不吞键不回弹、局部降级不崩页；`SlideOverDrawer` 与 `FluidTabs` 收口通过 |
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
- **QDC 平台库（只读单轨 `SERENDIPITY_MARKET_DB`）**：`query_facade.py`（`queries/{boards,sector_rotation,breadth}.py`）与 `QdcMarketBoardReader` 只读 `qdc_market.sqlite` 的 `board_{directory,daily,member_set,member}`、`stock_daily`、`stock_mainflow`、`index_daily`（已下线旧 `PublishedBoardReader` 与 `SERENDIPITY_BOARD_FACTS_DB`）。
- **应用库读/写（`serendipity_app.sqlite`）**：`market_environment_snapshot_v2`、`sector_anomaly_snapshot_v2`、`market_discovery_candidate{_message,_revision}_v2`、`candidate_governance_event_v2`、`theme_{score,stage}_snapshot_v2`、`chain_opportunity_snapshot_v2`、`daily_brief_comment_v2`（以及可选 Choice 诊断表）。
- **核心 API 清单**：
  - `GET /api/v2/market-discovery/{readiness,qdc-sector-rotation,anomalies,anomaly-snapshots*,historical-evaluation*,candidates*}`、`POST /api/v2/market-discovery/{qdc-candidates,anomaly-runs,candidates*}`；
  - `GET/POST /api/v2/scores/market-environment`、`GET /api/v2/market/snapshot`；
  - `GET /api/v2/research/daily-brief`、`GET/POST /api/v2/research/daily-brief-comment`。

---

## 六、当前保留的演进边界

1. **东财历史完整成分分母未知**：在未获完整历史名单分母依据前，按 ADR-02 维持 `expected_member_count=None` 与 `member_ranking_ready=False`，不做假全量排名。
2. **正式库真实反向发现建域实战**：隔离库已跑通东财板块直出候选，正式库尚未完成从板块轮动到新建第三领域图谱的全链实战观察。
3. **Choice 历史评估与外部实时报价**：Choice 扫描收拢在折叠诊断区按需使用；`/api/v2/market/snapshot` 历史盘面读 QDC 库，如触发可选实时报价仍受外部接口可用性约束。
