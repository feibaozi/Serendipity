# 21 · 第十一阶段施工 SOP：个股深度尽调台、研究假设账本激活与题材快检纯度升级（包 `R0–R3` → `v2.12-stock-research-pro`）

> **文档角色**：第十一阶段「个股评价、研究跟踪与题材快检（M4 · `/?view=stock` / `/?view=research` / `/?view=backtest`）」全栈升级与单体拆解 SOP（已获用户拍板：P0–P3 全量打包 + QDC 4 座免费个股富矿全量只读接入 + **选项 A 彻底激活研究跟踪并深度重构拆解巨型单体**）。  
> **建立日期**：2026-12-21（基于 `v2.11-news-intel-pro` 源码、正式双库与 `D:\数据\QDCData` Parquet 实查）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与拍板边界

将 M4 从“基础行情个股页 + 0 行空转的 2,656 行学术研究面板 + 残留 500+ 旧宇宙引用的快检器”升级为**机构级单股深度尽调台 + 真正顺手的投资假设 T+5/10/20 验证账本 + 纯度加权题材快检闭环**：

1. **个股研究页（`/?view=stock`）接入两大王牌免费底座（`0` LLM、`0` 新增表）**：
   - **QDC 4 座本地只读 Parquet 个股富矿**：`cn_revenue_segment`（分产品/分行业营收占比与毛利率）、`imai_events`（CNInfo 实时公告+PDF、`forecast_value` 业绩预告与 `fulfillment` 实际兑现偏差）、`imai_research`（卖方研报评级/评级变动/3 年 EPS/目标价）、`imai_infolayer/panel_news_symbol_daily`（30 日个股新闻声量、新颖度、风险与政策计数）；
   - **M2 图谱资产直连**：展示该股在全部已建领域/产业链节点的归属与 **`exposure_weight` 业务纯度**，以及 `matching_network_snapshot_v2` `rev=4` 一跳上下游传导邻居（`role_type / polarity / lag / mechanism`）；
   - **高频动作闭环**：顶部补齐「加入/移出个人自选池（`user_watchlist_item_v1`）」「一键记一笔研究事件」「一键拉起所属产业链快检」，底部旧规则兼容卡用 `<Accordion />` 默认收纳。
2. **彻底激活「研究跟踪（`/?view=research`）」并深度重构拆解（选项 A）**：
   - 补齐 `POST /api/v2/research/events/{id}/ai-report` 与 `POST /api/v2/research/daily-brief-comment` 的 **`confirm_paid_llm=true` 403 门禁**与 `slot_health` 脱敏回写；
   - 新增统一 0-LLM 快速建档接口 `POST /api/v2/research/events/quick-create`，打通从**个股页 / 题材快检 / 领域作战图**一键冻结记录研究假设并进入 T+5/10/20 自动结算；
   - 彻底拆解 **`2,656` 行 `ResearchTrackingPanels.tsx`** 为模块化组件（清零 `ResearchPage.tsx` 的 `Record<string, any>`），将满屏“样本不足”的学术诊断矩阵收纳进懒加载 `<Accordion />` 默认折叠，首屏聚焦清爽的「假设台账 + 一键结算 + 右侧深读/AI 复盘抽屉」。
3. **题材快检（`/?view=backtest`）纯度选篮联动与单体拆解**：
   - `POST /api/v2/backtests/resolve-basket` 接入 M2 `min_exposure_weight` 最低业务纯度过滤，支持一键对比全概念等权 vs 高纯度核心股收益，并支持快检结果一键推送为研究事件；
   - 彻底拆解 **`1,028` 行 `BacktestPanel.tsx`** 为清晰子组件。
4. **M4 跨模块旧宇宙快照清债（500+ 处引用脱钩）**：
   - 沿用 M2 方案 A：在 `stock_research/`、`backtests/`、`research/`、`signals/` 中将默认范围解析脱钩为 QDC 原生 `qdc_native_all_a`（消除 `scope_missing` 阻断，保留旧参数签名向后兼容），清零前端 `BacktestView.tsx`、`BacktestPanel.tsx`、`ResearchTrackingPanels.tsx` 中无用的旧 `universeScopeId` 透传。

---

## 二、不可触碰的工程红线

1. **0 新增数据库表、0 破坏历史冻结数据**：`v2/db/schema_app_core.sql` 维持 **`84`** 张核心表（完全复用既有 `research_event_v2`、`research_basket_v2`、`user_watchlist_item_v1`、`backtest_*`），永不执行 `DROP TABLE`；全站活跃路由净增 **3 条**（`320 -> 323`，其中 `stocks.py` `3 -> 5`、`research.py` `26 -> 27`）；封存多 Agent 保持 `0` 导入 `0` 挂载。
2. **只读三库与零费用红线**：本程全程 **`llm_calls=0`**，严禁向正式三库（`D:\数据\QDCData`、`data/serendipity_v2.db`、`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）写入任何测试数据；所有单测与真浏览器验收均在 `_tmp/<tag>/` 隔离副本执行并在提交前删净。
3. **费用门禁与口径红线**：`POST /api/v2/research/events/{id}/ai-report` 与 `POST /api/v2/research/daily-brief-comment` 强制校验 `confirm_paid_llm=true`（未确认返 `HTTP 403`，`llm_calls=0`）并接入 `slot_health` 脱敏上报；严守 ADR-01（三时间分离）、ADR-02（局部缺失不填 0）、ADR-05（文本/公告/研报绝不加减个股量化分）、ADR-10（Obsidian 纯剪贴板 0 写盘）；严禁读取或打印 `.env`。
4. **代码与前端红线**：严禁 `datetime.utcnow()`；所有新增及修改前端文件（含 `ResearchPage.tsx`）`0 ': any'`、`0 <canvas>`（全量纯 SVG/CSS，TradingView K 线库内部除外）、主包 `index-*.js < 500 KB`、双主题与 `prefers-reduced-motion` 完整适配；不碰研究 `.venv`、`tmp_pdf2.txt`、`D:\个人知识库` 及既有 12 个黄金标签；不引入新 pip 或 npm 重型依赖。

---

## 三、分包施工蓝图（4 个原子包：`R0–R3`）

### 包 `R0` · 费用门禁补齐、M4 旧宇宙快照脱钩、研究假设快速建档与快检纯度过滤（`+1` 路由 `320 -> 321`）
- **关键改动**：
  1. **补齐付费 LLM 门禁与槽位健康（`v2/backend/app/api/research.py` + `app/research/event_report.py` + 简评生成处）**：
     - `POST /api/v2/research/events/{research_event_id}/ai-report` 与 `POST /api/v2/research/daily-brief-comment` 增加必填确认字段 `confirm_paid_llm: bool = False`，未显式传 `true` 时直接返回 `HTTP 403`（`llm_calls=0`）；核查既有核心单测如有调用此二接口同步补齐 `confirm_paid_llm=True`；
     - 在 `event_report.py` 及简评 LLM 调用后接入 `app.llm.slot_health.record_task_result_slot_status` / `record_runtime_slot_status` 脱敏回写。
  2. **M4 默认范围解析脱钩旧宇宙快照（`stock_research/`、`backtests/`、`research/`、`signals/`）**：
     - 当调用方未显式传入 `universe_snapshot_id` 或旧 `market_universe_snapshot_v2` 表为空时，默认范围解析回落为确定性 QDC 原生标识 `universe_snapshot_id="qdc_native_all_a"` / `scope_status="qdc_native"`（绝不再因旧宇宙表为空报 `scope_missing` 阻断；保留旧参数签名向后兼容）。
  3. **统一研究假设快速建档（`v2/backend/app/research/quick_create.py` + `api/research.py`，`26 -> 27`）**：
     - 新增 `POST /api/v2/research/events/quick-create`（`0` LLM）：支持 `title`、`symbols: list[str]`（1..50）、`hypothesis_note`、`source_surface: 'stock' | 'backtest' | 'domain' | 'manual'`、可选 `domain_id` / `theme_id` / `entry_date`（默认取 `qdc_market.sqlite` 最新交易日）；
     - 只读校验标的在 `qdc_market.sqlite` 中的有效身份与基准价，幂等写入既有 `research_event_v2` 与 `research_basket_v2`（`universe_snapshot_id="qdc_native_all_a"`），确保创建后立即可走 `/events/{id}/settle` 完成 T+5/10/20 `hfq` 结算。
  4. **题材快检纯度权重选篮（`v2/backend/app/backtests/basket_resolver.py` + `api/backtests.py`）**：
     - `POST /api/v2/backtests/resolve-basket` 新增可选参数 `min_exposure_weight: float | None = None`（`0.0..1.0`）：当按领域选篮时依据 `stock_weights` 过滤低于阈值的低纯度概念股，并在返回标的中附带 `exposure_weight` 与 `exposure_tier`。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由 `320 -> 321`；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `R1` · 个股 QDC 4 座免费富矿聚合与 M2 图谱纯度/传导暴露 API（`+2` 路由 `321 -> 323`）
- **关键改动**：
  1. **个股 QDC 4 维免费深度情报引擎（新增 `v2/backend/app/stock_research/qdc_intel.py`，`0` LLM）**：
     - 路由 `GET /api/v2/stocks/{symbol}/qdc-intel`（`stocks.py` `3 -> 4`）：只读 `D:\数据\QDCData`（支持 env/参数覆盖根目录，缺目录或无记录优雅降级返空列表不报错），使用 PyArrow predicate filter 按单只 6 位代码毫秒级聚合：
       - `revenue_segments`（`cn_revenue_segment/full/*.parquet`）：最新报告期分产品/分行业主营构成（`report_date`、`category_type`、`main_business_composition`、`operating_revenue`、`revenue_ratio`、`profit_ratio`、`gross_margin`）；
       - `announcements`（`imai_events/disclosure_rt/full/*.parquet`）：近 20 条 CNInfo 实时公告（`ann_id`、`title`、`category`、`disclosure_time`、`pdf_url`）；
       - `earnings_forecasts`（`imai_events/{forecast_value,fulfillment,revision}/full/all.parquet`）：近 8 期业绩预告与**历史实际兑现偏差**（`report_period`、`forecast_type`、`np_low/high`、`yoy_low/high`、`actual_np`、`within_range`、`gap_pct`、`status`）；
       - `broker_research`（`imai_research/full/*.parquet`）：近 15 篇卖方研报（`title`、`org`、`researcher`、`publish_date`、`rating`、`rating_change`、`eps_y1/2/3`、`aim_price_low/high`）；
       - `news_heat_30d`（`imai_infolayer/panel_news_symbol_daily/full/all.parquet`）：最近 30 个交易日个股声量序列（`trade_date`、`news_cnt`、`novel_cnt`、`title_hit_cnt`、`risk_cnt`、`policy_cnt`）；
       - 显式声明 `formal_score_impact: False`、`llm_calls: 0`（严守 ADR-05）。
  2. **个股 M2 产业链纯度与 `rev=4` 一跳传导服务（新增 `v2/backend/app/stock_research/graph_exposure.py`，`0` LLM）**：
     - 路由 `GET /api/v2/stocks/{symbol}/graph-exposure`（`stocks.py` `4 -> 5`）：只读扫描 `config/chains/*.json` 与最新已发布 `matching_network_snapshot_v2`（`rev=4`），返回：
       - `domain_exposures`：该股全部所属领域、产业链节点名称/层级、**`exposure_weight`、`exposure_tier`（`core/partial/concept`）、`basis`**；
       - `standard_object`：关联的全局标准对象 ID/名称/简卡摘要（若有）；
       - `relation_neighbors`：一跳上下游有向业务关系邻居（含 **`role_type / polarity / lag / mechanism / condition`**，支持一键跳转图谱百科或对应领域作战图）。
  3. **核心单测（`v2/backend/tests/core/test_stock_research_backtest_upgrade.py`）**：全面覆盖 `ai-report` & `daily-brief-comment` 403 门禁、`quick-create` 0-LLM 建档与 T+5/10/20 结算、`resolve-basket` `min_exposure_weight` 过滤、`qdc-intel` 4 维 Parquet 聚合与缺文件优雅降级、`graph-exposure` 纯度与 `rev=4` 邻居输出，以及旧宇宙表为空时的 0 `scope_missing` 回归。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由精确 **`323`** 条（`stocks.py = 5`、`research.py = 27`、`backtests.py = 23`）；封存多 Agent `0` 加载；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `R2` · 前端全面升级与两大巨型单体（2,656L + 1,028L）彻底拆解
- **关键改动**：
  1. **强类型 API 与历史清债（`api/{stocks,research,backtests,client}.ts`）**：
     - 补齐 `qdc-intel`、`graph-exposure`、`quick-create`、`confirm_paid_llm`、`min_exposure_weight` 的严格 TypeScript 类型；
     - 清零 `ResearchPage.tsx`（消除 `type PageContext = Record<string, any>`）及全部 M4 前端文件的 `: any`；清除 `BacktestView.tsx`、`BacktestPanel.tsx`、`ResearchTrackingPanels.tsx` 中无用的旧 `universeScopeId` 透传。
  2. **升级个股深度尽调台（`StockPanel.tsx` + 新增懒加载 `StockQdcIntelPanel.tsx` + `StockGraphExposureCard.tsx`）**：
     - 顶部动作条新增：**「加入/移出个人自选池」**（对接 `/api/v2/workspace/watchlist`）、**「记一笔研究假设」**（弹窗/内联调用 `quick-create`）、**「一键拉起产业链快检」**（带所属领域跳 `/?view=backtest`）；
     - 新增 **「产业链纯度与 `rev=4` 一跳传导卡（`StockGraphExposureCard.tsx`）」**：展示所属领域节点、纯度徽标（核心/兼营/概念）与 `rev=4` 角色色标邻居；
     - 新增 **「QDC 个股深度情报面板（`StockQdcIntelPanel.tsx`，独立 `lazy()` 拆包）」**：5 个清爽子页签/折叠区——① **分产品主营构成**（纯 SVG 水平占比条 + 毛利率徽标）；② **实时公告**（带 PDF 外链）；③ **业绩预告与历史兑现偏差**（直观标出“兑现/超预期/低于下限”）；④ **卖方研报与一致预期**（评级变动 + 3 年 EPS + 目标价）；⑤ **30 日新闻热度/风险脉冲**（纯 SVG 柱图，`0 <canvas>`）；
     - 底部旧规则参考卡与冗长明细统一收纳至 `<Accordion type="multiple" persistKey="serendipity.stock.accordions.v1">`。
  3. **拆解 `1,028` 行 `BacktestPanel.tsx` + 题材快检纯度联动**：
     - 将 `BacktestPanel.tsx` 拆解为 `BacktestBasketForm.tsx`、`BacktestResultSummary.tsx`、`BacktestOrdersTable.tsx` 等模块化组件（保持原导出兼容）；
     - 领域选篮区新增 **「最低业务纯度门槛（全部 / 兼营≥0.5 / 仅核心≥0.8）」** 选择器并展示成分股纯度徽标；
     - 回测结果顶栏新增 **「一键推送为研究事件」**（调用 `quick-create` 直接记入 `/?view=research` 跟踪 T+5/10/20）。
  4. **选项 A 激活并彻底拆解 `2,656` 行 `ResearchTrackingPanels.tsx`**：
     - 将 `2,656` 行巨型单体重构拆解为：
       - `ResearchEventLedger.tsx`（清爽假设台账 + 顶部「+ 新建研究假设」快捷弹层 + 单笔/批量一键 T+5/10/20 结算）；
       - `ResearchEventDrawer.tsx`（复用 `SlideOverDrawer`：点击任意假设事件侧滑展示收益对比纯 SVG 曲线、个股归因、规则解释与 **带 `confirm_paid_llm` 确认勾选和脱敏 `slot_health` 徽标的 AI 复盘报告**）；
       - `ResearchDeepDiagnostics.tsx`（**独立 `lazy()` 拆包**，将原有的样本就绪度、稳健性矩阵、成本敏感度、统计推断、跨领域/时机横向比较等学术深度面板全部收敛进通用 `<Accordion type="multiple" persistKey="serendipity.research.diag.v1">` 默认折叠，彻底解决空样本满屏劝退问题）；
       - 保留 `ResearchTrackingPanels.tsx` 作为薄导出兼容层。
- **验收标准**：`npm run build` 零错、主包 `index-*.js < 500 KB`、`StockQdcIntelPanel` 与 `ResearchDeepDiagnostics` 独立懒加载、全部 M4 文件 `0 ': any'`、新增自绘图表 `0 <canvas>`、旧 `universeScopeId` 透传清零。

---

### 包 `R3` · 全量回归、隔离双主题真浏览器总验收、33 份手册同步与打标 `v2.12-stock-research-pro`
- **验收步骤**：
  1. **后端核心回归与静态审计**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-r3`（跑完即删 `_tmp/pytest-r3`），确认全绿、`323` 活跃路由（`stocks.py=5`、`research.py=27`、`backtests.py=23`）、`84` 核心表、`0` `datetime.utcnow()`、封存多 Agent `0` 加载。
  2. **前端构建与单体瘦身核验**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`StockQdcIntelPanel` 与 `ResearchDeepDiagnostics` 独立懒加载、`ResearchTrackingPanels.tsx` 与 `BacktestPanel.tsx` 均成功拆解瘦身、M4 全文件 `0 ': any'`。
  3. **隔离双库 × 双主题真浏览器总验收**：复制双库至 `_tmp/m4-r3/` 起隔离端口（后端 `18765`、前端 `15215`，`SERENDIPITY_SKIP_DOTENV=1`，`llm_calls=0`），在 **`dark` 与 `light` 双主题**下逐项验收：
     - ① `/?view=stock` 查 `688256`（寒武纪）或 `600519`：验证 QDC 4 维深度面板（分产品主营构成 SVG、公告、业绩预告/兑现、卖方研报、30 日热度 SVG）与 M2 纯度/`rev=4` 传导卡正常渲染，点击「加入自选」成功持久化至隔离库，点击「记一笔研究假设」成功创建研究事件；
     - ② `/?view=backtest` 选择领域 `ai_server` 并切换纯度门槛（`全部` vs `≥0.5`）成功解析选篮、跑通静态/月度回测并点击「一键推送为研究事件」；
     - ③ `/?view=research` 验证清爽假设台账显示新创建的事件、点击「T+5/10/20 结算」成功算出隔离库收益、点开 `ResearchEventDrawer` 看到曲线与归因、验证未勾选 `confirm_paid_llm` 时 AI 复盘按钮禁用/返 `403`（`llm_calls=0`）、学术统计矩阵默认收在折叠手风琴里；
     - ④ 全程 `0` 控制台错、`0` 意外 HTTP >= 400、`0` 写盘 `D:/个人知识库`；验完关停并删净 `_tmp/m4-r3/`。
  4. **三库只读核验、33 份手册同步与打标**：
     - 只读核验正式三库 0 写入（`serendipity_app.sqlite` `165` 表 `rev=4`、`quick_check=ok`、`qdc_market.sqlite` `21` 表 `quick_check=ok`、`data/serendipity_v2.db` `rev=3`）；
     - 按 `serendipity-handbook-sync` 同步 `00/02/03/04/05/06/modules/04-stock-research-backtest.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v2.12-stock-research-pro` 至黄金标签清单），校验全套 **33 份**手册相对内链 `broken=0, abs_file=0`；
     - 按包原子提交至 `main` 并打附注里程碑标签 **`v2.12-stock-research-pro`**。

---

## 四、建议 `/goal` 两阶段切分

| 阶段 | 包含分包 | 核心交付物 | 预计验收闭环 |
| :--- | :--- | :--- | :--- |
| **第一程** | **`R0` + `R1`** | `ai-report`/`daily-brief-comment` `confirm_paid_llm=true` 门禁 & `slot_health` + M4 旧宇宙脱钩 `qdc_native_all_a` + `POST /research/events/quick-create` + `resolve-basket` 纯度过滤 + `GET /stocks/{symbol}/qdc-intel`（4 座免费富矿）+ `GET /stocks/{symbol}/graph-exposure`（M2 纯度与 `rev=4` 传导）+ 核心单测 | `pytest -m core` 全绿 + `323` 路由核验 + `0` `utcnow()` + `llm_calls=0` |
| **第二程** | **`R2` + `R3`** | 个股深度台（QDC 4 维懒加载 + M2 纯度/`rev=4` + 一键自选/建假设/拉快检）+ 拆解 `1,028L` `BacktestPanel` 与纯度选篮/推事件 + 选项 A 彻底拆解 `2,656L` `ResearchTrackingPanels`（清爽台账 + 深读抽屉 + 懒加载学术手风琴 + 0 `: any`）+ 隔离双主题总验收 + 33 份手册同步并打标 **`v2.12-stock-research-pro`** | 全量回归 + `npm run build < 500 KB` + 双主题真浏览器验收 + 三库 0 写入核验 + 33 份手册 `broken=0` + 打标 |
