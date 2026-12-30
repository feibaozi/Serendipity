# 模块 01 · 市场跟踪、机会发现与每日简报

> **前端入口**：`01 盘面总控`（`/?view=workspace`，6 大主战区第 1 入口，4 子视图「今日驾驶舱 / 行情与资金深度 / 资金矩阵与大盘结构 / 市场情绪与涨停生态」+「板块发现雷达」，100% 兼容旧 `?view=discovery` 与 `?view=workspace&section=market|domain`；顶栏集成 `←/→/历史下拉`、`Ctrl+K` 全局直达、`盘后 4 步动线` 与后台任务胶囊）  
> **核对日期**：2026-12-30（同步盘面总控 M1-P1~P4 + `E1–E4` + 东财动态板块轮动 `RRG/日历/节奏` + 券商研究所级投研终端 `R1–R6` + 全站专业金融图表体系重构 `V1–V8` + 多日连续分时与分时多标的叠加 `M1–M4` + 全站看盘自由度升级与多标的 K 线对比体系 `CK1–CK5`：`workspace_cockpit.py` 共 **`30`** 路由、`market_discovery.py` 共 **`19`** 路由、`market_cockpit.sqlite` 共 **`6`** 业务表）  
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
- **QDC 东财 1,094 板块一等发现与动态轮动实验室（`platform_data/queries/sector_rotation.py`、`board_reader.py`）**：
  - 默认以 D 盘 `qdc_market.sqlite` 东财 1,094 板块为雷达主轴，前端收编为 **4 个清晰子 Tab**：① `面积热力图 & 成员`（ECharts Treemap + 可拖拽双栏 + `R2` 东财成分同行对比 `PeerCompsTable`）；② `多周期资金轮动矩阵`（`GET /api/v2/market-discovery/qdc-sector-rotation`：1D/5D/10D/20D 涨幅与相对沪深 300 超额、上涨扩散度、1D/5D 主力净流入及 Top 3 领涨股）；③ `动态轮动（RRG / 日历 / 节奏）`（`GET /api/v2/market-discovery/qdc-sector-rotation/dynamics`：默认东财行业板块且支持切全部/概念，内置宽基/属性伪概念过滤，提供 JdK Z-score 标准化四象限 RRG 相对旋转图、日历 N 日排位/热力矩阵、全池 Spearman 轮动速度 × Top 5 成交额拥挤度双曲线及 0-LLM 节奏规则建议）；④ `个股暗线与排雷`（原顶部 `ChipInstRadarStrip` 解禁/大宗/调研三榜单收编至此，让板块视图直出首屏）；
  - 严格遵守 [ADR-02](../04-decisions-and-glossary.md)：未知历史完整名单分母时固定返回 `expected_member_count=None`、`member_ranking_ready=False`，绝不冒充全体分母。
- **东财板块直出候选 & Choice 可选诊断（`candidates.py`、`readiness.py`）**：
  - 支持直接勾选 1–3 个 QDC 东财板块通过 `POST /api/v2/market-discovery/qdc-candidates` 生成反向发现候选草稿并进入「候选协同」治理流转与领域配置向导；
  - 原 Choice 异动扫描与历史参数对比（`sector_anomaly_rule_v1`、`sector_capital_rule_v1`）退居页面底部默认折叠的「可选源（Choice）低频诊断区」。

### 2.3 盘面总控 4 子视图、宏观 ERP 定价锚与全市场深度看盘（`M1-P1~P4` + `E1–E4`）
- **后端总控聚合、盘面派生库与自选池（`v2/backend/app/workspace/{cockpit_service,watchlist_service}.py`、`app/market_cockpit/{store,queries,sync_engine,macro_erp,etf_passive_flow,heat_crowding}.py`、`api/workspace_cockpit.py`）**：
  - **`workspace_cockpit.py` 共 `30` 条 `/api/v2/workspace/*` 接口**（涵盖原 9 条脉搏/自选/全局检索/盘后动线接口、盘面总控 M1-P1~P4 与 `E1–E4` 的 14 条只读看盘/派生同步/玻璃箱端点、`R4` 未来 30 天催化日历 3 条端点及 `V1` 个人图表画线 CRUD 4 条端点，`llm_calls=0`）：
    - `GET /command-strip`：5 项只读待办脉冲（QDC 日线水位比对 `<50ms`、近 7 日新闻待导航条数、到期未结算研究篮子数、量化模拟盘活跃与待推进 EOD 记账数、单 Agent `awaiting_approval` 待审批与未结项数，0 启 `.venv`）；
    - `GET /market-pulse`、`GET /cross-domain-pulse`、`GET /quant-pulse`、`GET/POST /watchlist`、`DELETE /watchlist/{item_id}`、`GET /global-search`、`GET /daily-ritual-status`；
    - **`E1` 宏观股债定价锚（`GET /macro-erp`、`market_cockpit.sqlite:market_macro_erp_panel`）**：同步 `2016-01-04..2026-12-22`（`2,797` 行），计算沪深 300 市值加权盈利收益率减中债 10Y 收益率（ERP）及 5Y/10Y 分位、股息率利差、期限/信用/中美利差、汇率与政策气候，全部附带玻璃箱公式与当日原始值代入；
    - **行情与资金深度（`GET /cockpit/{bars,intraday,...}` + `V5`/`M1–M4`/`CK2–CK4` 统一 `<ProMarketChart />` 与 `<ProMultiKlineCompare />`）**：单标的看盘态与 `04 个股验证` 彻底共用无上限副图 `<ProMarketChart />`（Lightweight-Charts v5.4 原生多 Pane 60fps 蜡烛 K 线覆盖 `5m/15m/30m/60m/1d/1w/1M`，全部 7 项 K 线副图均可自由多选同屏开启，主图锁高 `360px+` 每多 1 副图自动平滑增高 `110px`；ECharts 6.1 SVG 分时引擎同时支持 **241 分钟单日对称双轴分时** 与 **`1–60` 日多日连续分时**，全部 5 项分时副图均可自由多选同屏开启、超 5 日仅自动移出 `intraday_flow` 保留其余副图，内置 `五日` 一键入口、`当日/连续` 双口径 VWAP、不限数量 `+ 叠加标的`、超 20 日自动降采样 `5m`、移动筹码峰演化与 3 件套画线持久化；右侧「底盘读数」全部 6 张卡片均可直接点击切换叠加对应宏观副图含 `total_amount_yuan`，移除重复脱节的右栏指标按钮）；叠加态彻底替换为共享 `<ProMultiKlineCompare />`（保留时间范围与 `五日` 切换，默认「同屏叠加 K 线（起点归一化 % / 独立轴拉伸 + 空心亮边阳线/实心半透明阴线 + 零遮挡真实 OHLC HUD）」，一键切换「多宫格 K 线（2×2 四宫格 / 3×3 九宫格全联动横纵双十字准星与缩放）」或「经典折线」，支持快速指数/ETF 包、自由全市场搜索添加任意股指基无数量限制，并保留「带入全功能对比工作台 →」）；
    - **资金矩阵与情绪生态（`GET /cockpit/{capital-overview,etf-flows,etf-passive-leaders,sentiment-ladder,heat-crowding,chip-inst-radars}`）**：汇总六路资金流、龙虎榜、两融、连板天梯、ETF 每日 PCF 被动买盘 Top 20 与申万行业汇总（`E3`）、东财人气拥挤度四象限与概念 Top 15（`E4`，顶部增补「获利盘冰点/过热 + 宽基 ETF 护盘」跨视角印证条），以及解禁/大宗/调研排雷三榜单（`E2`）；
    - **`R4` 未来 30 天催化日历（`GET /catalyst-calendar`、`POST/DELETE /catalyst-calendar/custom*`）**：DuckDB 零拷贝只读汇聚财报预约/预告/大额解禁/分红除权/宏观政策事件 + `user_catalyst_event_v1` 用户自定义行业大会/调研催化，支持按 `watchlist/domain/all/symbol` 精准过滤。
- **前端 4 子视图 + 发现雷达（`WorkspacePage.tsx`、`features/workspace/{MacroErpAnchorCard,MarketTerminalView,MarketCapitalMatrix,MarketSentimentView,HeatCrowdingQuadrantCard,WorkspaceDeepAccordions}.tsx`、`components/research/{CatalystCalendarCard,TearSheetModal}.tsx`）**：
  - **今日驾驶舱**：Layer 1 指挥条 + 每日复盘一页纸 `TearSheetModal` → Layer 2 全市场每日决策简报（`DailyResearchBriefPanel`，情绪温度计 × 因果 HMM 双印证 + 全市场宽度 + 两市成交额 + Top 5 高信号新闻溯源）+ `MacroErpAnchorCard` 宏观股债 ERP 玻璃箱卡 + 9 宽基纯 SVG → Layer 3 自选池 & 量化模拟盘快览 + **未来 30 天催化日历** → 下半区精简手风琴矩阵（东财轮动与跨领域脉搏升级为 **30 秒摘要卡** + 一键深钻专属页，工程口径收纳进 `<DataAuditBadge />`）+ 右侧快查/新闻抽屉 + Obsidian 完整日报纯剪贴板卡片；
  - **行情与资金深度 / 资金矩阵与大盘结构 / 市场情绪与涨停生态 / 板块发现雷达**：均接入 `<KeepAlivePane>` 保活切换，切子视图不丢图元与筛选态，全量遵循 ADR-22 玻璃箱透明规范。

### 2.4 预期效果
用户每日打开 `今日工作台` 即可在 30 秒内完成全站待办扫描、市场温度与因果 HMM 双印证、宏观股债 ERP 赔率锚、宽基/8 风格风口、个人自选异动、盘后模拟盘状态与 Top 5 高信号新闻溯源；向下按需展开精简手风琴即可串联 8 风格、跨领域主线、东财 4 切片轮动、五维环境拆解与规则判断/AI 短评（海外资产与商品统一收口至独立一级菜单 `06 外部参考`），并一键复制 Obsidian 盘后完整日报或通过右侧快查与研究动作总线送入投资检验、量化工作坊与单 Agent 实验室。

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
- **QDC 平台库与盘面派生库（只读 `SERENDIPITY_MARKET_DB` + `SERENDIPITY_COCKPIT_DB`）**：`query_facade.py`（`queries/{boards,sector_rotation,market_cross_section,market_pulse}.py`）与 `market_cockpit/queries.py` 只读 `qdc_market.sqlite`、`market_cockpit.sqlite`（6 业务表含 `market_macro_erp_panel` `2,797` 行）及 `D:\数据\QDCData`（`stocks_1m`/`stocks_5m`/`cn_tick`/`cn_index_1m`/`cn_etf_1m`/ETF PCF/人气榜 Parquet）；另通过 ADR-05/16/19/20 单向只读读取 `quant_lake` 8 风格与因果 HMM 摘要。
- **应用库读/写（`serendipity_app.sqlite`）**：`user_watchlist_item_v1`、`user_catalyst_event_v1`、`market_environment_snapshot_v2`、`sector_anomaly_snapshot_v2`、`market_discovery_candidate{_message,_revision}_v2`、`candidate_governance_event_v2`、`theme_{score,stage}_snapshot_v2`、`chain_opportunity_snapshot_v2`、`daily_brief_comment_v2`（以及可选 Choice 诊断表）。
- **核心 API 清单**：
  - `/api/v2/workspace/*`（**30** 端点：含 9 条总控脉搏/自选/跨库检索/盘后动线端点 + 14 条盘面深度 K 线/分时指标/资金矩阵/情绪天梯/宏观 ERP/ETF 被动流/东财人气四象限/筹码雷达端点 + 3 条 `R4` 未来 30 天催化日历端点 + 4 条 `V1` 个人图表画线 CRUD 端点）；
  - `GET /api/v2/market-discovery/{readiness,qdc-sector-rotation,qdc-sector-rotation/dynamics,anomalies,anomaly-snapshots*,historical-evaluation*,candidates*}`、`POST /api/v2/market-discovery/{qdc-candidates,anomaly-runs,candidates*}`（**19** 端点）；
  - `GET/POST /api/v2/scores/market-environment`、`GET /api/v2/market/snapshot`；
  - `GET /api/v2/research/daily-brief`、`GET/POST /api/v2/research/daily-brief-comment`。

---

## 六、当前保留的演进边界

1. **东财历史完整成分分母未知**：在未获完整历史名单分母依据前，按 ADR-02 维持 `expected_member_count=None` 与 `member_ranking_ready=False`，不做假全量排名。
2. **正式库真实反向发现建域实战**：隔离库已跑通东财板块直出候选，正式库尚未完成从板块轮动到新建第三领域图谱的全链实战观察。
3. **Choice 历史评估与外部实时报价**：Choice 扫描收拢在折叠诊断区按需使用；`/api/v2/market/snapshot` 历史盘面读 QDC 库，如触发可选实时报价仍受外部接口可用性约束。
