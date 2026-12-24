# Serendipity V2 · 券商研究所级投研终端升级施工 SOP（功能 1–5 + 呈现 1–3）

> **创建日期**：2026-12-25  
> **基线版本**：`main`（`e0fd20d`，含空间排版重构 `L0–L6`、思维导图恢复与优化、日 K 线移动筹码峰、动态板块轮动 `RRG / 日历 / 节奏`、`365` 活跃 `/api/v2` 路由、`253` 核心单测）  
> **目标定位**：补齐 Serendipity 在「基本面纵深、同行横向比价、多股同屏对比、未来催化日历、结构化逻辑证伪、投研级视觉呈现与一页纸交付」上的短板，使系统从“70% 交易/资金/图谱 + 30% 基本面”升级为 **50/50 均衡的机构级全流程投研工作台**。

---

## 一、强制工程红线与底座复用清单

1. **零外部抓取 & 只读零拷贝底座**：
   - 所有新增行情、估值、财务、解禁、财报预约、一致预期读取均**严格只读**：
     - 优先走 `v2/backend/app/platform_data/query_facade.py`（`?mode=ro` 读 `qdc_market.sqlite`：`stock_valuation_daily`、`stock_financial_current`、`stock_daily`、`stock_mainflow_daily`、`stock_industry`）；
     - 深度财务/日历扩展沿用 `E2–E5` 同款 **DuckDB 零拷贝只读 `D:\数据\QDCData` Parquet**（`cn_financial_indicator/full`、`cn_fin_statements/{income,cashflow}`、`cn_revenue_segment/full`、`cn_earnings/{schedule,preann,express}`、`cn_restricted_release/restricted`、`cn_dividend/full`、`cn_estimates/consensus`、`cn_governance/stk_surv`、`imai_macro/policy_events`）。
   - **0 写行情库、0 触发付费 LLM（`llm_calls=0`）**；缺失字段严格遵循 **ADR-02（保持 `null` 不补零）** 与 **ADR-01（三时间分离，严格使用 `notice_date`/`ann_date`）**。
2. **业务表最小化幂等演进**：
   - 仅在 `R4` 涉及两处轻量向后兼容扩展（写入 `v2/db/schema_app_core.sql` 并提供幂等补表/补列逻辑，严禁 `DROP TABLE`）：
     - `user_research_note_v1` 新增可选列 `thesis_json TEXT`（旧纯文本 `note_markdown` 100% 兼容保留）；
     - 新增 `user_catalyst_event_v1`（仅用于存放研究员手动录入的行业大会/调研/新品发布等自定义催化事件，与只读 QDC 自动日历聚合展示）。
3. **前端架构与性能红线**：
   - 所有新增重可视化面板（估值分位带、财务柱折图、多股对比、一页纸弹窗）必须使用 `React.lazy` 独立拆包，确保 `index-*.js < 500 KB`；
   - ECharts 统一 `SVGRenderer` + `ResizeObserver` 防 0 宽塌陷；全面复用 `L0` 沉淀的 `.sp-bento-12` / `.sp-hero-rail` / `.sp-sticky-rail`；严守 `0 ': any'`、`dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **验证与提交纪律**：
   - 每波结束后同步路由总数守卫、跑通 `pytest -m core` + `npx tsc -b && npm run build` + 隔离双库双主题浏览器验收（使用 `_tmp/analyst-w<n>/` 并在提交前彻底清理），按包原子提交到 `main` 并同步 `v2/docs/handbook/02` & `05`。

---

## 二、三波 6 包施工路线图（`R1–R6`）

### Wave 1：个股基本面纵深 + 同行横向比价（最高 ROI，立即可用）

#### 包 `R1` · 个股估值分位带 + 8–12 季财务趋势可视化（对应功能 #2）
- **后端（只读 +1 路由）**：
  - `GET /api/v2/stocks/{symbol}/fundamentals-deep?years=5&quarters=12`
  - **估值分位带（来自 `qdc_market.sqlite` `stock_valuation_daily`）**：
    - 输出近 3 年 / 5 年（可切换）日频 `pe_ttm`、`pb`、`ps_ttm`、`close` 序列；
    - 实算剔除负值/极值后的 **20% / 50% / 80% 历史分位线** 及当前所处历史百分位（如 `PE-TTM 24.6x · 近3年 28% 分位 · 偏低估`），以及以当前每股收益/净资产反推的股价估值通道（Price Valuation Band）。
  - **单季/报告期财务趋势（DuckDB 零拷贝读 `cn_financial_indicator/full` + `cn_fin_statements/cashflow` + `cn_revenue_segment/full`）**：
    - 近 8–12 个报告期：`单季营收 & 同比`、`单季归母/扣非净利 & 同比`、`毛利率 / 净利率 / ROE`、`经营性现金流 / 归母净利（盈利含金量）`、`资产负债率`；
    - 最新一期 **主营业务收入结构拆分**（按产品/行业 Top 6 占比 + 毛利率，缺失时优雅降级提示）。
- **前端**：
  - **K 线原地轻量多周期增强（差异化决议 #3）**：升级 `TradingViewKlineChart.tsx`，在保持日 K + 移动筹码峰默认主图的基础上，增加 **「日 K / 周 K / 当日 1m 分时」** 原地轻切（周 K 纯前端按自然周聚合 OHLCV，1m 分时按需复用现有 `/api/v2/workspace/cockpit/intraday` 只读接口，免跳离个股尽调页），并在日 K 上叠加财报披露日/解禁日锚点标记；同时在 `01 行情与资金深度` 顶栏补充「进入该股深度尽调 →」快捷按钮。
  - 懒加载新组件 `v2/frontend/src/features/research/StockFundamentalsDeepPanel.tsx`，以 `.sp-bento-12` `6:6` 嵌入 `04 个股尽调`（放在 Hero K 线下方、筹码/ETF 面板之前或并列）：
    - 左 6 列：**PE-TTM / PB / PS 估值分位带图**（可切指标与 3Y/5Y 窗口，顶部一行直给估值水位结论）；
    - 右 6 列：**单季营收/净利增速柱折图 + 盈利质量（毛利率/ROE/现金流比）+ 主营结构条**。

#### 包 `R2` · 产业链节点 & 东财板块「同行可比横向对比表（Peer Comps Matrix）」（对应功能 #1）
- **后端（只读 +1 路由）**：
  - `POST /api/v2/stocks/peer-comps`
  - 入参支持 3 种来源任选其一：`symbols: string[]`（最多 60 只）、`domain_id + node_id`（自动携带 M2 `exposure_weight` 业务纯度权重）、`board_code`（东财板块已观测成分股）。
  - 批量只读聚合以下列（严格 ADR-02 缺失返回 `null`）：
    - 基础与纯度：`code6`, `name`, `industry`, `exposure_weight`, `exposure_tier`
    - 估值水位：`market_cap_yuan`, `pe_ttm`, `pe_3y_percentile`, `pb`, `consensus_pe_fy1`（若 `cn_estimates/consensus` 有记录）
    - 成长与盈利：`revenue_yoy_pct`, `netprofit_yoy_pct`, `gross_margin_pct`, `roe_pct`
    - 动量与资金：`pct_1d`, `pct_5d`, `pct_20d`, `main_net_5d_yuan`, `etf_passive_5d_yuan`, `inst_survey_90d_count`
  - 同时计算同行**中位数行（Peer Median）**，让单只标的相对同行贵/便宜、快/慢一目了然。
- **前端**：
  - 懒加载共享组件 `v2/frontend/src/components/research/PeerCompsTable.tsx`：
    - 支持全列排序、中位数基准高亮（优于中位数绿/红微标）、勾选 2–4 只股「**一键同屏对比**」（联动包 `R3`）、点击代码直达个股尽调、一键导出 Markdown 表格。
  - **两处挂载**：
    1. `02 产业图谱 → DomainNodeDetailDrawer` 新增「同行横向对比」Tab（默认展示该节点全部绑定标的 + 业务纯度排序）；
    2. `01 板块发现雷达 → EastmoneySectorWorkbench` 右侧成员区增加「同行估值与基本面对比」切换按钮。

---

### Wave 2：多股同屏对比 + 未来 30 天催化剂日历 + 结构化逻辑证伪

#### 包 `R3` · 多股同屏对比工作台（Compare Mode，对应功能 #3）
- **后端（只读 +1 路由）**：
  - `POST /api/v2/stocks/compare`
  - 入参：`symbols: string[]`（2–4 只），`window_days: 20 | 60 | 120 | 250`，`benchmark: "000300.XSHG" | "none"`，`adjust: "hfq" | "raw"`。
  - 返回对齐交易日的 **归一化净值曲线（起点=100 或相对沪深300超额）**、区间最大回撤/年化波动/夏普粗估、各股最新移动筹码摘要（获利比例 / 平均成本偏离 / 90%集中度）以及 6 维基本面/估值/资金雷达标准化分值。
- **前端**：
  - 在 `04 个股验证` 顶部子导航新增第 4 个轻 Tab **「多股对比」**（`StockCompareWorkbench.tsx`，懒加载），并支持从 `PeerCompsTable` 勾选 2–4 只股携带 `?compare=code1,code2,...` 秒进：
    - 顶部标的胶囊栏（支持随时增删 2–4 只股 + 切周期 20D/60D/120D/250D + 勾选“显示相对沪深300超额”）；
    - 上半区 `.sp-bento-12` `8:4`：左 8 列归一化相对收益多线 SVG ECharts 图，右 4 列 6 维多股雷达叠图（估值便宜度 / 成长性 / 盈利质量 / 动量 / 资金强度 / 筹码获利盘）；
    - 下半区：筹码状态对比条 + 核心估值/财务/资金横向并排表。

#### 包 `R4` · 未来 30 天催化剂日历 + 结构化投资逻辑与证伪红线（对应功能 #4 + #5）
- **后端（+4 路由，含 2 只读 + 2 用户写入）**：
  - **催化剂日历**：
    - `GET /api/v2/workspace/catalyst-calendar?scope=watchlist|domain|all&domain_id=...&symbol=...&days_ahead=30`
      - 自动只读汇聚：① `cn_earnings/schedule`（财报预约披露日）；② `cn_earnings/preann` & `express`（近期业绩预告/快报）；③ `cn_restricted_release/restricted`（未来 30 天大额解禁，默认按占流通股 ≥ 1% 高亮）；④ `cn_dividend/full`（除权除息日）；⑤ `imai_macro/policy_events`（宏观/政策事件）；⑥ `user_catalyst_event_v1`（用户手动录入的行业大会/调研/产品发布）。
    - `POST /api/v2/workspace/catalyst-calendar/custom` & `DELETE /api/v2/workspace/catalyst-calendar/custom/{event_id}`（轻量增删自定义催化事件，写入 `serendipity_app.sqlite`）。
  - **结构化逻辑与证伪红线（升级 `research_notes.py`）**：
    - 扩展 `PUT /api/v2/research-notes` 与 `GET /api/v2/research-notes`，在保留 `note_markdown` 100% 向后兼容的前提下，支持结构化字段 `thesis`：
      ```json
      {
        "core_thesis": ["核心看多假设 1", "核心看多假设 2"],
        "tracking_metrics": ["跟踪验证指标（如季度毛利率 >= 35%）"],
        "target_valuation": "目标 PE 25-30x / 赔率 2.5:1",
        "kill_criteria": ["证伪红线（如单季营收转负或核心客户丢单）"],
        "status": "tracking" // tracking | validated | invalidated
      }
      ```
    - 提供 `scripts/migrate_r4_analyst_tables.py` 幂等迁移脚本（不破坏旧数据，老库自动 `ALTER TABLE user_research_note_v1 ADD COLUMN thesis_json TEXT` + `CREATE TABLE IF NOT EXISTS user_catalyst_event_v1`）。
- **前端**：
  - `CatalystCalendarCard.tsx`（懒加载）：按日期分组的未来 30 天时间轴（红=解禁风险、蓝=财报/分红、紫=宏观/行业大会、金=自定义催化），支持「仅看自选股 / 当前领域 / 全市场」筛选与弹窗快速新增；挂载在 `01 今日驾驶舱` 与 `04 个股尽调`（个股页仅显该股未来催化条）。
  - 升级 `ResearchNoteAndSignalsCard.tsx`：新增「结构化逻辑 & 证伪红线 / 自由备注」切换，支持状态标签（`跟踪中 / 已验证 / 已证伪`）与一键复制到一页纸研报。

---

### Wave 3：买方级视觉呈现升级（去工程术语 + 异常背离引擎 + 一页纸研报）

#### 包 `R5` · 主视觉去工程术语化 + 0-LLM 异常背离信号标签（对应呈现 #1 + #2）
- **去工程术语化（`<DataAuditBadge />` 统一收敛）**：
  - 新建通用轻组件 `v2/frontend/src/components/ui/DataAuditBadge.tsx`：
    - 把散落在卡片标题和副标题中的 `qdc_native_all_a`、`rev=4`、`ADR-02`、`expected_member_count=NULL`、`0 LLM`、`TradingView Lightweight Charts v5`、`SVG 联动` 等工程/架构术语，统一收敛进卡片右上角一枚低调的「**口径**（`Info` 图标）」徽章，悬停/点击展开完整的数据来源、时间口径（ADR-01）与缺失说明（ADR-02）——**零信息丢失，主视觉清爽度跃升一个档次**。
  - 首轮优先净化最高频的 6 个主视图：`今日驾驶舱`、`板块发现雷达`、`领域作战图`、`个股尽调`、`K 线与筹码`、`外部参考`。
- **0-LLM 异常背离信号引擎（`v2/backend/app/stock_research/anomaly_signals.py`）**：
  - 纯确定性规则、0 外部请求、0 LLM，基于个股行情 + 估值分位 + 财务 + 筹码户数 + ETF 被动流 + 主力流 + 热词输出克制的 **Signal Tags**（每只股票最多高亮 3 条高信噪比信号，每条自带可追溯数值依据）：
    - `底部筹码收集`（近 20 日弱势/缩量 + 股东户数连降 + ETF 持续净买入）
    - `高位分歧预警`（近 5 日新高/高位 + 主力资金净流出 + 筹码获利盘 > 85%）
    - `业绩估值错配`（营收/净利高增 > 25% 且 PE-TTM 位于近 3 年 < 35% 低分位）
    - `解禁压制临近`（未来 30 天存在占流通股 ≥ 3% 的大额解禁）
    - `主线启动共振`（所属东财行业 RRG 刚从改善跨入领涨 + 板块轮动速度回落）
  - 展示位：`04 个股尽调` 顶部「一句话投研摘要条」、`PeerCompsTable` 信号列、`今日驾驶舱` 自选股异动提醒。
- **高频重叠模块「保留 + 差异化分工」落地（对应 `/grill-me` 5 项决议）**：
  - **驾驶舱 30 秒摘要卡（决议 #1）**：将 `WorkspaceDeepAccordions.tsx` 里的「东财板块 4 切片」与「跨领域全景脉搏」升级为首屏可扫的紧凑 **30 秒摘要卡**（轮动节奏状态 + Top 3 领涨/退潮、各领域 1 行升温/降温提醒 + 一键深钻专属页），完整深表与编辑操作保留在 `板块发现雷达` 与 `02 产业图谱`。
  - **行情深度 vs 情绪页视角交叉提示（决议 #2）**：保持两页全部核心能力完整，`行情与资金深度` 突出机构/中线资金与 ETF 被动穿透定位，`情绪与连板` 顶部新增一条极简 **「全市场获利盘冰点/过热 + 宽基 ETF 护盘」** 交叉提示条（复读现有只读接口，0 新增后端路由）。
  - **板块发现雷达第 4 子 Tab（决议 #4）**：将 `MarketDiscoveryPanel.tsx` 顶部的 `ChipInstRadarStrip`（全市场个股解禁雷/大宗折价/调研骤增三榜单）收编为第 4 个子 Tab **「个股暗线与排雷」**，让板块热力/轮动直出首屏，与 `R4` 聚焦自选/关注领域时间轴的「未来 30 天催化日历」形成「全市场横排 vs 个人时间轴」互补。
  - **题材快检 vs 量化工作坊（决议 #5）**：保持现状不变，各自维持完整参数与子页结构。

#### 包 `R6` · 一键生成标准化「一页纸研报 / 复盘简报（One-Pager Tear Sheet）」（对应呈现 #3）
- **前端纯静态渲染与打印引擎**：`v2/frontend/src/components/research/TearSheetModal.tsx`（懒加载 + 专属 `@media print` CSS 规则）：
  - **模板 1 · 个股一页纸 Tear Sheet**（在 `04 个股尽调` 顶部新增「生成一页纸」按钮）：
    - 自动汇集：核心结论与异常背离信号 → K 线走势与移动筹码关键位（获利盘/平均成本/主峰）→ 估值水位（3Y PE/PB 分位）与近 4 季财务速览 → 产业链归属与同行中位数排位 → 筹码/ETF/调研暗线 → 个人结构化逻辑与证伪红线 → 未来 30 天催化日历。
    - 支持 **「直接打印 / 另存为 PDF（A4 专业研报排版）」** 与 **「复制结构化 Markdown（兼容 Obsidian / 飞书文档）」**。
  - **模板 2 · 每日复盘一页纸**（在 `01 今日驾驶舱` 顶部新增「生成复盘一页纸」按钮）：
    - 自动汇集：宏观 ERP 与市场风格 → 轮动节奏（轮动速度/拥挤度 + RRG 领涨/改善板块）→ 情绪连板水位 → 自选股异动与未来 7 天重磅催化日历。

---

## 三、各波次验收门禁（四级证据闭环）

| 波次 | 包含包 | 新增活跃路由 | 离线单测验收 | 前端构建验收 | 隔离实数真浏览器验收 |
|---|---|---:|---|---|---|
| Wave 1 | `R1` + `R2` | +2（`365 → 367`） | 新增 `test_analyst_fundamentals_and_comps_r1r2.py` + `pytest -m core` 全绿 | `tsc -b && vite build` 零错、`index-*.js < 500 KB`、`0 ': any'` | `_tmp/analyst-w1/` 隔离双库双主题：验 `600519` 估值分位带+8季财务、`02 产业图谱` 节点同行对比表 |
| Wave 2 | `R3` + `R4` | +4（`367 → 371`） | 新增 `test_analyst_compare_calendar_thesis_r3r4.py` + 幂等迁移单测 + `pytest -m core` 全绿 | 同上 | `_tmp/analyst-w2/` 隔离双库双主题：验 3 股同屏对比、未来 30 天催化日历过滤与新增、结构化证伪红线保存刷新持久 |
| Wave 3 | `R5` + `R6` | +0 或 +1（按需） | 新增 `test_analyst_anomaly_signals_r5.py` + `pytest -m core` 全绿 + 手册内链 `broken=0` | 同上 | `_tmp/analyst-w3/` 隔离双库双主题：验 `<DataAuditBadge />` 净化效果、背离标签高亮、差异化分工收敛、个股与复盘一页纸预览与 Markdown 复制 |

---

## 四、高频重叠模块「保留与差异化分工」权威矩阵（2026-12-25 `/grill-me` 决议）

> **核心设计原则**：高频投研数据允许且应该在多个战区按场景复现以保证各模块完整性，但必须通过 **展示深度（摘要 vs 深钻）** 与 **分析视角（机构资金 vs 短线博弈、横排筛选 vs 个人时间轴）** 形成清晰差异化，而非同构堆砌。

| 业务主题 | 模块 A 定位与呈现深度 | 模块 B 定位与呈现深度 | 落地波次 |
|---|---|---|---|
| **1. 板块轮动 & 跨领域脉搏** | **`01 今日驾驶舱`**：30 秒决策摘要卡（轮动节奏 + Top 3 领涨/退潮；各领域 1 行升温/降温提醒 + 一键深钻） | **`01 板块发现雷达` & `02 产业图谱`**：完整 1,094 板块 Treemap / 多周期矩阵 / 动态 RRG 与完整思维导图 / 节点评分 / 同行对比 | Wave 3（`R5`） |
| **2. 市场温度 & 筹码获利盘** | **`01 行情与资金深度`**：机构与中线资金视角（宽基/ETF 被动穿透与申万行业流向、两融、MA20/60 宽度、筹码获利盘水位、期权 IV） | **`01 情绪、连板与龙虎榜`**：短线博弈视角（涨跌停周期、连板天梯、东财人气四象限、龙虎榜席位）+ 顶部 1 行「获利盘冰点/过热 + 宽基 ETF 护盘」交叉提示 | Wave 3（`R5`） |
| **3. 个股行情与 K 线** | **`04 个股尽调`**：深度研究主图（日 K / 周 K + 移动筹码峰 + 财报/解禁锚点 + 原地轻切当日 `1m` 分时免跳页） | **`01 行情与资金深度`**：全市场盘面复盘终端（指数/ETF/个股多周期、历史任意日钻入 `1m` 回放、分笔主动资金、宏观 ERP 叠加 + 直达个股尽调按钮） | Wave 1（`R1`） |
| **4. 筹码排雷 & 催化风险** | **`01 板块发现雷达` 第 4 子 Tab（个股暗线与排雷）**：全市场横排 Top 榜单（高解禁 / 深折价大宗 / 调研骤增） | **`01 今日驾驶舱` & `04 个股尽调` 未来 30 天催化日历**：面向未来的时间轴排期 + 自选股/关注领域精准提醒 + 手动行业事件 | Wave 2（`R4`）+ Wave 3（`R5`） |
| **5. 组合回测与验证** | **`04 题材快检`**：保持现状完整参数与子页（主观选篮 + M2 纯度 + 静态/定期等权回测与归因） | **`05 量化工作坊`**：保持现状完整结构（因子检验 / 183 维正交 / 多因子策略 / CPCV / 模拟盘） | 保持现状 |
