# 全站专业金融图表体系重构施工 SOP（`V1–V8`）

- **文档日期**：2026-12-25
- **基线提交**：`main`（`758d862`，含 37 份零漂移手册、`377` 活跃路由、`88` 核心表、`272/272` 核心回归、前端主包 `index-*.js = 499.85 kB < 500 KB`）
- **需求来源**：用户 `/grill-me` 6 分支设计共识确认
- **定位**：彻底消除当前全站 31 个图表文件（3 个 `lightweight-charts` + 28 个 `ECharts`）在**交互深度、显示精度、复权口径、防遮挡视觉与双引擎割裂**上的专业度差距，打造兼具 **TradingView / 同花顺级专业看盘手感** 与 **Serendipity 独门投研叠层（筹码演化、估值中枢/证伪锚线、多源事件旗标、测距资金穿透）** 的全站统一金融图表体系。

---

## 一、现状代码级体检摘要（问题锚定）

| 痛点维度 | 源码核验真值（改造前） | 本次 SOP 解决目标 |
| :--- | :--- | :--- |
| **交互断层** | 28 个 ECharts 图中仅 `MarketTerminalView` 1 个配了 `dataZoom`（其余 27 个无法局部缩放）；21 个连十字准星 `cross` 都缺失；全站无区间测距、无画线、无键盘步进 | 全站时序图标配滚轮 + 底部迷你滑块局部缩放、统一十字准星、`Shift+拖拽` 区间测距、`←/→/↑/↓` 键盘操控、3 件套画线持久化、全屏精读与高清 PNG/SVG 导出 |
| **复权与精度** | 全站 K 线仅 `hfq` 后复权 + `raw` 不复权（看茅台显示 12,000+ 元）；未按资产区分小数位（ETF/转债需 3 位、股/指 2 位）；缺 `tabular-nums` 等宽防抖 | 看盘 K 线默认切 **前复权（`qfq`）**（保留 `hfq`/`raw` 切换，回测仍严格 `hfq`）；分资产自动精度 + 全站 `tabular-nums` |
| **遮挡与看盘细节** | 大黑框 Tooltip 遮挡 K 线本体；缺少各窗左上角随动 HUD 读数条、可视区间高低点尖角标、阳线空心切换；`04` 页 `1m` 分时缺昨收虚线与红绿对称双轴 | 主图与每个副图左上角配备 **零遮挡随动彩色 HUD 读数行**；补齐可视区间最高/最低价尖角标、右轴现价标、实心/空心阳线切换与 241 分钟标准对称双轴分时 |
| **双引擎割裂** | `04` 用 `lightweight-charts`（无 MACD/KDJ/RSI 副图，切 `1m` 退回简陋 ECharts）；`01` 用 ECharts（仅单副图、拖拽手感不及 TradingView） | `01` 与 `04` 彻底共用一套 **`<ProMarketChart />`**：K 线全周期统一 `lightweight-charts ^5.4.0` 原生多 `Pane` 60fps 引擎；A 股分时/多指数叠加/全站分析图统一同皮肤 `echarts ^6.1.0` |
| **独门优势未入图** | Serendipity 独有的 3Y 估值中枢、筹码平均成本、目标/证伪红线、财报/解禁/调研/假设建档点、区间主力+ETF 被动流游离在图表之外 | 提供按需点亮的 **「投研叠层」** 开关菜单，将价格锚线、事件旗标、筹码逐日演化与测距资金穿透直接融入专业 K 线 |

---

## 二、强制红线与工程不变量

1. **只读、零 LLM 与正式库红线**：
   - 所有行情增强、事件/价格锚聚合端点严格 **`writes_performed=False`、`llm_calls=0`**；严禁写 `qdc_market.sqlite`、`D:\数据\QDCData`、`market_cockpit.sqlite` 或 `quant_lake/`。
   - 新增个人画线持久化表 `user_chart_drawing_v1` 位于 `serendipity_app.sqlite`（自动纳入 WAL 个人资产冷备）；测试与浏览器验收必须在 `_tmp/<tag>/` 隔离副本执行，**严禁在未获用户明确授权前修改 D 盘正式 `serendipity_app.sqlite`**。
2. **ADR 纪律不降级**：
   - **ADR-01（PIT 截断）**：`chart-overlays` 中的财报公告、限售解禁、大宗交易、机构调研均严格按公告日/披露日 `<= as_of_date` 过滤。
   - **ADR-02（缺失不填 0）**：指数/ETF 缺换手率、主力流、ETF 被动流、PE 中枢价时一律返回 `null`（前端隐去或显示 `—`），绝不填 `0`。
   - **ADR-05（不篡改正式分）**：图表叠层与个人画线纯属客观辅助与主观留痕，不改变任何量化/事实评分；后端回测与假设结算继续严格采用后复权 `hfq`。
3. **前端主包体与可视化硬守线**：
   - 当前主包 `index-*.js` 为 `499.85 kB`（仅余 `0.15 kB` 缓冲）：**必须在 `v2/frontend/vite.config.ts` 的 `codeSplitting.groups` 中新增 `pro-chart-kit` 独立分块组（匹配 `src/components/charts/pro/`）**，且严禁在 `main.tsx` 首屏静态导入任何重图表模块，确保全程 **`index-*.js < 500 KB`**、`0 ': any'`。
   - 全部 ECharts 实例保持 **`renderer: 'svg'`** + `ResizeObserver` 防 0 宽塌陷守卫（兼容 `KeepAlivePane` 切换与 `05 量化工作坊` 全 SVG 门禁）；`lightweight-charts` v5.4 实例挂 `ResizeObserver` 与卸载清理，兼容 `dark`/`light` 双主题与 `prefers-reduced-motion`。
4. **零新增 npm 依赖**：完全基于现有 `lightweight-charts ^5.4.0` 与 `echarts ^6.1.0` 实现，不引入新图表库。
5. **Windows 与 Git 纪律**：PowerShell 5.1 使用 `;` 与 `$LASTEXITCODE`；`pytest` 临时目录放 `_tmp/pytest-<tag>` 并及时删净；严禁 `git add -A`，严禁触碰工作区已有外部未跟踪文件、15 个黄金标签与 `.env`。

---

## 三、总体技术架构

```mermaid
flowchart TB
  subgraph SharedCore["共享专业图表内核 (v2/frontend/src/components/charts/pro/ -> 独立分块 pro-chart-kit)"]
    F1["chartFormatters.ts<br/>分资产小数精度(3位/2位) · tabular-nums · 智能金额 · 前/后/不复权转换"]
    F2["chartTheme.ts<br/>双主题券商色板 · createProEChartsOption(十字准星/缩放/零线/防抖Tooltip)"]
    F3["indicators.ts<br/>自定义参数 MA / BOLL / VWAP / VOL-MA / MACD / KDJ / RSI"]
    F4["ProChartFrame.tsx<br/>极简右上角工具条 (一键全屏精读 / 重置视野 / 导出 2x PNG & 矢量 SVG)"]
  end

  subgraph UnifiedTerminal["统一专业看盘终端 (<ProMarketChart />, 01 与 04 彻底共用)"]
    K1["K 线引擎 (15m/30m/60m/1d/1w/1M)<br/>Lightweight-Charts v5.4 原生多 Pane (主图 + 最多3自由副图)"]
    K2["分时 & 多指数叠加引擎 (1m/5m & Overlay)<br/>同皮肤 ECharts 6.1 (241分钟午间分隔 / 昨收红绿对称双轴)"]
    K3["专业交互层<br/>各窗左上角随动 HUD · 可视高低尖角标 · ←/→ 步进联动筹码峰<br/>Shift+拖拽区间测距(含资金穿透) · 3件套画线(SQLite持久化)"]
    K4["Serendipity 独门投研叠层 (按需开关)<br/>筹码成本线 · 3Y PE中枢价 · 目标/证伪线 · 财报/解禁/调研/假设旗标"]
  end

  subgraph SiteCharts["全站其余 27 个分析与量化图表 (批量接入 ProChartFrame + ProPreset)"]
    S1["04 多标的对比 (CompareMainChart + CompareSubChartStack 联动缩放)"]
    S2["01 宏观/资金/情绪/轮动 + 04 基本面/筹码/转债/回测 + 06 外部参考"]
    S3["05 量化工作坊全套 9 子图 (100% ECharts SVG 保留)"]
  end

  subgraph Backend["后端只读增强 + 个人画线表 (+5 路由 / +1 核心表)"]
    B1["get_instrument_bars 增强 (hfq_factor / turnover_rate / main_net / qfq)"]
    B2["GET /api/v2/stocks/{symbol}/chart-overlays (价格锚 + PIT多源事件 + 假设点)"]
    B3["GET/POST/PUT/DELETE /api/v2/workspace/chart-drawings (user_chart_drawing_v1)"]
  end

  SharedCore --> UnifiedTerminal
  SharedCore --> SiteCharts
  Backend --> UnifiedTerminal
```

---

## 四、分波次施工计划（4 Waves · 8 原子包 `V1–V8`）

### Wave 1：后端专业看盘数据底座与个人画线持久化（包 `V1` + `V2`）

#### 包 `V1`：`user_chart_drawing_v1` Schema、画线 CRUD 与 `get_instrument_bars` 复权/资金增强
1. **个人画线持久化 Schema & 迁移**：
   - 在 `v2/db/schema_app_core.sql` 新增 **`user_chart_drawing_v1`**（核心表 `88 -> 89`）：
     ```sql
     CREATE TABLE IF NOT EXISTS user_chart_drawing_v1 (
         drawing_id INTEGER PRIMARY KEY AUTOINCREMENT,
         symbol TEXT NOT NULL,
         period TEXT NOT NULL DEFAULT '1d',
         drawing_type TEXT NOT NULL CHECK(drawing_type IN ('hline','trendline','price_note')),
         label TEXT NOT NULL DEFAULT '',
         color TEXT NOT NULL DEFAULT '#f59e0b',
         line_style TEXT NOT NULL DEFAULT 'solid' CHECK(line_style IN ('solid','dashed','dotted')),
         points_json TEXT NOT NULL,
         visible INTEGER NOT NULL DEFAULT 1,
         created_at TEXT NOT NULL,
         updated_at TEXT NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_user_chart_drawing_symbol_period
         ON user_chart_drawing_v1(symbol, period, drawing_id ASC);
     ```
   - 新建幂等迁移脚本 `v2/backend/scripts/migrate_chart_drawings_table.py`（支持 `--db-path` 隔离演练，强制 `--confirm-formal-write` 正式库防误写护栏，迁移前后验证 `PRAGMA quick_check=ok`）。
   - 核对 `v2/backend/app/platform_data/personal_backup.py` 将 `user_chart_drawing_v1` 计入个人资产冷备白名单统计。
   - 新建 `v2/backend/app/workspace/chart_drawings.py`（参数化 SQL CRUD，缺表时读接口优雅返回 `items: [], table_ready: False` 不崩主流程；全用 `datetime.now(timezone.utc)`）。
   - 在 `v2/backend/app/api/workspace_cockpit.py` 新增 4 条路由（`workspace` 路由 `26 -> 30`）：
     - `GET /api/v2/workspace/chart-drawings?symbol=...&period=...`（`?mode=ro`、`writes_performed=False`）
     - `POST /api/v2/workspace/chart-drawings`
     - `PUT /api/v2/workspace/chart-drawings/{drawing_id}`
     - `DELETE /api/v2/workspace/chart-drawings/{drawing_id}`
2. **增强 `GET /api/v2/workspace/cockpit/bars`（`market_cockpit/queries.py:get_instrument_bars`）**：
   - 新增可选查询参数 `adjust: str = "qfq"`（支持 `qfq | hfq | raw`，默认对 `stock` 按 `qdc_market.sqlite:stock_adj_factor` 计算 `qfq_factor = hfq_factor / latest_hfq_factor`，并对每根 bar 附带 `hfq_factor` 与 `raw_close`，方便前端瞬时切换前/后/不复权而零重复算错；指数/ETF 保持 `hfq_factor=1.0`）；
   - 新增可选查询参数 `include_flow: bool = False`：当 `resolved_type == "stock"` 且 `period in ("1d", "1w", "1M")` 时，只读批量关联 `qdc_market.sqlite` 的 `stock_mainflow_daily`（`main_net_amount`, `mega_net_amount`, `main_net_ratio`）与 `stock_valuation_daily`（`circulating_shares` 用于确定性计算 `turnover_rate_pct = volume_shares / circulating_shares * 100`）；对指数/ETF 严格返回 `None`（ADR-02）。
   - **向后兼容**：原有请求不传 `adjust` / `include_flow` 时仍返回全部既有字段，零破坏现有测试与前端。

#### 包 `V2`：Serendipity 独门投研叠层只读聚合 API + 核心单测回归
1. 新建 `v2/backend/app/stock_research/chart_overlays.py`（严格只读、`writes_performed=False`、`llm_calls=0`、ADR-01 PIT 过滤、ADR-02 不填 0），并在 `v2/backend/app/api/stocks.py` 新增 1 条路由（`stocks` 路由 `17 -> 18`，全站 `377 -> 382`）：
   - `GET /api/v2/stocks/{symbol}/chart-overlays?start_date=...&end_date=...&as_of_date=...`
   - 返回结构化 JSON：
     - `price_anchors`（可开关水平参考线列表）：
       1. `pe_3y_median_price`：基于 3 年有效 PE-TTM 中位数与当前 EPS（`close / pe_ttm`）推算的 3Y 估值中枢隐含价（仅当 `pe_ttm > 0` 且样本充足时返回，否则 `None`）；
       2. `user_target_price` / `user_kill_price`：只读读取 `user_research_note_v1.thesis_json` 中 `target_valuation` / `kill_criteria` 字段，提取用户写明的明确价格锚（附原文摘录，无法解析出数字时返回 `None` 绝不猜测）。
     - `events`（按交易日排序的多源事件旗标数组，每条含 `date`, `category`, `badge`, `title`, `detail`, `tone`, `meta`）：
       1. `ex_dividend`：来自 `stock_adj_factor` 复权因子跳变日（除权除息）；
       2. `earnings`：来自 `cn_fin_statements` / `imai_events/forecast_value`（严格 `notice_date/ann_date <= as_of_date`）；
       3. `unlock`：来自 `cn_restricted_release`（严格 `ann_date <= as_of_date`，标出解禁占流通股比）；
       4. `inst_survey` / `block_trade`：来自 `cn_governance/stk_surv` 与 `cn_block_trade`（严格 `<= as_of_date`）；
       5. `hypothesis`：来自 `serendipity_app.sqlite` 的 `research_event_v2` + `research_basket_v2` + `research_basket_return_v2`，标出用户对该股历史建档的研究假设日期、逻辑摘要及 `T+5 / T+10 / T+20` 兑现收益！
     - `range_flow_series`（可选轻量按日映射）：`etf_passive_daily`（若请求 `include_etf_flow=true`，复用 `universal_compare._load_etf_passive_batch` 供区间测距卡顺算 ETF 被动流）。
2. 新建 `v2/backend/tests/core/test_pro_chart_backend.py`（`@pytest.mark.core`），覆盖：
   - `user_chart_drawing_v1` 完整 CRUD、参数校验、缺表优雅降级与 `migrate_chart_drawings_table.py` 幂等迁移（含无 `--confirm-formal-write` 阻断测试）；
   - `get_instrument_bars` 的 `qfq / hfq / raw` 数值一致性（末日 `qfq == raw`、区间涨跌幅 `qfq == hfq`）、`include_flow=True` 个股主力/换手与指数 ADR-02 `None`；
   - `chart-overlays` 价格锚（3Y PE 中枢价 + `thesis_json` 解析）、多源事件 PIT 截断与个人假设建档点 `T+5/10/20` 透传；
   - 同步更新全站路由计数与表数断言单测（`382` 活跃路由、`89` 核心表）。

---

### Wave 2：共享专业图表内核 `chartKit/` 与统一专业看盘引擎 `<ProMarketChart />`（包 `V3` + `V4`）

#### 包 `V3`：共享专业图表内核、`<ProChartFrame />` 外壳与 Vite 分块护栏
1. **Vite 主包守线**：在 `v2/frontend/vite.config.ts` 的 `codeSplitting.groups` 新增 `pro-chart-kit`（`test: /[\\/]src[\\/]components[\\/]charts[\\/]pro[\\/]/, priority: 26`），确保新图表内核与 `<ProMarketChart />` 零膨胀 `index-*.js`。
2. 在 `v2/frontend/src/components/charts/pro/` 沉淀 4 个核心基础设施文件（全部严格 TypeScript `0 ': any'`）：
   - `chartFormatters.ts`：
     - `getAssetPricePrecision(assetType, symbol)`：`etf` / `cb` → `3` 位小数，`stock` / `index` → `2` 位小数；
     - `fmtPrice(v, precision)`、`fmtSignedPct(v, digits = 2)`、`fmtAmountCompact(v)`、`fmtSignedFlow(v)`、`fmtVolumeHands(shares)`；
     - `applyPriceAdjustment(bars, mode: 'qfq' | 'hfq' | 'raw')`：统一前端无损复权变换（`qfq` 以最新一根 `hfq_factor` 为分母归一化，保证今日现价对齐真实盘面）。
   - `chartTheme.ts`：
     - 暗夜/浅色双主题专业券商金融色板（A 股红涨 `#ef4444/#f87171`、绿跌 `#16a34a/#34d399`、均线五色、零线/参考线、等宽数字字体族 `'JetBrains Mono', ui-monospace, SFMono-Regular, monospace`）；
     - `createProEChartsOption(baseOption, { isDark, enableZoom, zoomStart, showCrosshair, yFormatter })`：一键给任意 ECharts 图注入高对比网格、十字准星 `cross`、防抖 `tabular-nums` Tooltip 与可选 `inside + slider` 局部缩放。
   - `indicators.ts`：
     - 纯函数确定性指标计算：可配周期 `MA`（默认 `5/10/20/60`，可选 `120/250`）、`BOLL(n=20, k=2)`、`VWAP`、`VOL-MA(5, 10)`、`MACD(12, 26, 9)`、`KDJ(9, 3, 3)`、`RSI(6, 12, 24)`。
   - `ProChartFrame.tsx`：
     - 全站统一专业图表容器：右上角悬浮/内嵌极简工具条（**重置视野**、**一键全屏精读弹窗（支持 `Esc` 退出）**、**导出 2x 高清 PNG**、**导出矢量 SVG**），支持接收 `echarts` 实例 ref 或自定义导出回调（兼容 `lightweight-charts` `takeScreenshot()`），暗夜/浅色双主题与 `prefers-reduced-motion` 全适配。
3. 扩展 `v2/frontend/src/api/workspace.ts` 与 `v2/frontend/src/api/stocks.ts` 对接 `chart-drawings` CRUD 与 `chart-overlays` 只读接口（仅轻量类型与 fetch）。

#### 包 `V4`：统一专业看盘组件 `<ProMarketChart />`（`01` 与 `04` 共用核心）
在 `v2/frontend/src/components/charts/pro/` 下拆分子模块，避免单体膨胀：
1. `ProKlineCanvas.tsx`（**Lightweight-Charts v5.4 原生多 `Pane` 60fps K 线核心**）：
   - **主图（Pane 0）**：
     - 蜡烛 K 线支持 **实心阳线 ↔ 空心阳线** 切换、**前复权（默认）/ 后复权 / 不复权** 切换、**普通坐标 ↔ 对数坐标** 切换；
     - 可配主图叠加：`MA5/10/20/60`（支持展开参数微调 popover）、`BOLL(20,2)`、`VWAP`、`无叠加`；
     - **可视区间最高/最低价尖角指示标**：监听 `subscribeVisibleLogicalRangeChange`，用轻量 `ISeriesPrimitive` 或精准 SVG 叠加层在当前视野最高/最低 K 线上动态标出 `← 最高价` / `最低价 →`；
     - 右侧价格轴现价高亮标签 + 磁吸十字准星（`CrosshairMode.Magnet` 可切 `Normal`）；
     - 像素级联动右侧 `ChipProfileStrip`（`candleSeries.priceToCoordinate(price)` 直接对齐 Pane 0 纵轴）。
   - **多副图自由叠加（Pane 1..3，最多同时 3 个联动副图）**：
     - 顶部紧凑副图勾选条：默认开启 **`成交额/量(含MA5/10)` + `MACD`**，可随时自由增删 `KDJ`、`RSI`、`主力/超大单日频流`（A股）、`ETF 被动流`（A股）、`全市场宏观参考线`（指数/大盘模式）；
     - 每个 Pane 左上角渲染 **零遮挡随动彩色 HUD 读数行**（如主图显示 `2026-12-23 · 开 1480.00 高 1495.50 低 1472.10 收 1492.00 (+0.82% · 振 1.58% · 换 0.41% · 额 42.3亿)` + 均线彩色数值；各副图左上角实时刷新 `VOL` / `MACD` / `KDJ` / `RSI` / `主力` 数值，默认不再弹出大黑框遮住 K 线，保留可选「迷你悬浮详情」开关）。
2. `ProIntradayCanvas.tsx`（**同皮肤 ECharts 6.1 241 分钟标准 A 股分时引擎**）：
   - 锁定 A 股标准 241 分钟时间轴（`09:30–11:30` / `13:00–15:00`，午间 `11:30/13:00` 画竖向分隔虚线），缺失时段自然留白不挤压变形；
   - 昨收水平虚线 + **左价格轴 / 右红绿涨跌幅% 对称双轴** + 分资产小数精度（ETF 3 位、股/指 2 位）+ 现价高亮标签 + 均价黄线（可切 BOLL/MA）；
   - 左上角随动分时 HUD 读数条（时间/现价/涨跌幅/均价/单分钟额/累计额）+ 联动副图（成交额 / MACD / KDJ / RSI / 分笔主动资金流含宽基 ETF 护盘流）。
3. `ProChartToolbarAndDrawings.tsx`（**专业看盘工具箱、区间测距与 SQLite 画线层**）：
   - **键盘精控**（图表聚焦时生效，不劫持输入框）：
     - `← / →` 逐根 K 线步进十字准星，实时刷新所有 HUD 读数并**驱动右侧移动筹码峰 `ChipProfileStrip` 逐日动态演化**；
     - `↑ / ↓` 放大/缩小 K 线密度；`Home / End` 跳转最新；`Esc` 退出画线/测距模式；双击价格轴/时间轴自适应复位。
   - **`Shift + 拖拽`（或点击测距尺）区间框选统计**：
     - 在主图上实时绘制半透明测距矩形与首尾价位连线，浮出紧凑专业区间统计卡：**起止日期（N 交易日）、区间涨跌幅 %、区间振幅 %、最高/最低/均价、累计成交额 & 累计换手率 %**；若为 A 股且已加载资金/筹码数据，同步显示 **区间主力累计净流入、区间 ETF 被动累计流与筹码获利盘变化（`起点% → 终点%`）**。
   - **3 件套画线标注 + 持久化**：
     - 水平支撑/压力线（`hline`）、两点趋势线（`trendline`）、价格文字标注（`price_note`）；
     - 基于 `lightweight-charts` v5.4 `createPriceLine` + 精准坐标同步 SVG 交互层实现绘制、选中删除与隐藏，实时调用 `/api/v2/workspace/chart-drawings` 持久化至 `user_chart_drawing_v1`（若 `table_ready=false` 自动优雅降级提示并回落内存态）。
   - **「投研叠层」开关菜单（Serendipity 独门特色）**：
     - 价格锚开关：`移动筹码平均成本线`、`3Y PE 中枢隐含价`、`我的目标价 / 证伪红线`；
     - 事件旗标分类开关：`财报/预告`、`除权除息`、`限售解禁`、`机构调研/大宗`、`我的研究假设(T+5/10/20)`，点击任意旗标弹出玻璃箱详情气泡。
4. `ProMarketChart.tsx`：统一对外装配入口，包裹在 `<ProChartFrame />` 内，供 `01 行情深度` 与 `04 个股验证` 共同调用。

---

### Wave 3：`01` / `04` 全面切换 `<ProMarketChart />` + 核心分析/对比/大盘/基本面图批量升级（包 `V5` + `V6`）

#### 包 `V5`：`04 个股验证` 与 `01 行情深度` 无缝切换至 `<ProMarketChart />`
1. **`04 个股验证`（`v2/frontend/src/components/charts/TradingViewKlineChart.tsx`）**：
   - 重构为基于 `<ProMarketChart />` 的薄兼容适配层（保持原有 `TradingViewKlineChartProps` 100% 兼容 `StockPanel.tsx`），默认启用前复权 `qfq`、多副图（成交量 + MACD，可自由加主力流/KDJ/RSI）、241 分钟标准对称 `1m` 分时、`←/→` 筹码演化、`Shift` 测距、画线持久化与「投研叠层」菜单（自动接入 `GET /stocks/{symbol}/chart-overlays`）。
2. **`01 盘面总控 → 行情深度`（`v2/frontend/src/features/workspace/MarketTerminalView.tsx`）**：
   - 单标的看盘态（`15m/30m/60m/1d/1w/1M` K 线与 `1m/5m` 分时）无缝切换至 `<ProMarketChart />`（指数默认显示成交额 + MACD + 全市场宏观参考副图，A 股自动开启前复权、主力流副图与投研叠层）；
   - **100% 完整保留 `C5` 原地多指数/ETF 双模式叠加与「带入全功能对比工作台 →」**：
     - 当 `overlaySymbols.length > 0` 时，模式 A（同起点多线对比）与模式 B（主 K 线 + 右轴叠加对比线）均接入统一 `ProChartFrame` + `createProEChartsOption`（补齐 `dataZoom` 局部缩放、随动 HUD 读数、高清导出与全屏精读）。

#### 包 `V6`：全站高频分析与对比图表批量专业升级（Tier-2 第一批 · 14 个文件）
为以下全部组件接入 `<ProChartFrame />` 与 `createProEChartsOption()`（统一十字准星、时序 `dataZoom` 滚轮+滑块缩放、分资产精度、`tabular-nums` 防抖 Tooltip、零线/极值参考线、一键全屏精读与高清 PNG/SVG 导出）：
1. **`04 多标的对比`**（2 文件）：`CompareMainChart.tsx`、`CompareSubChartStack.tsx`（核心增强：**主图与全部副图通过 `echarts.connect('universal-compare-sync')` 实现 `dataZoom` 缩放区间联动**——在主图滚轮放大某 20 天，下方主力流、ETF 穿透、PE 曲线副图同步放大到完全一致的 20 天！）；
2. **`01 盘面总控`**（5 文件）：`MacroErpAnchorCard.tsx`（10 年 ERP 时序补齐 `dataZoom` 缩放 + 历史分位参考线）、`MarketCapitalMatrix.tsx`、`MarketSentimentView.tsx`、`HeatCrowdingQuadrantCard.tsx`（四象限补齐全屏精读与高清导出）、`SectorRotationDynamicsPanel.tsx`（RRG 轨迹与轮动速度补齐缩放/十字准星/高清导出）；
3. **`04 个股深读与回测`**（6 文件）：`StockFundamentalsDeepPanel.tsx`（3–5Y 估值分位带 + 12 季财务补齐 `dataZoom` 与全屏导出）、`StockChipAndInstPanel.tsx`、`StockHeatAndCbPanel.tsx`（正股 vs 转债 1m 联动补齐 241 分钟轴与十字准星）、`BacktestAnalyticsPanel.tsx`、`BacktestIndustryCurvePanel.tsx`、`HistoricalLinkageReplayChart.tsx`；
4. **`06 外部参考`**（1 文件）：`GlobalRefDetailView.tsx`（全球大宗/宏观长周期曲线补齐 `dataZoom` 局部缩放、十字准星与高清导出）。

---

### Wave 4：`05 量化工作坊` 全套 9 子图专业升级 + 全站四级收官验收与手册同步（包 `V7` + `V8`）

#### 包 `V7`：`05 量化工作坊` 全量 9 子图统一专业升级（100% 保持 ECharts SVG）
将以下 9 个量化子图全部接入 `<ProChartFrame />` + `createProEChartsOption()`（严格保持 `renderer: 'svg'` 与 `ResizeObserver` 防 0 宽守卫，不破坏既有量化 E2E 断言）：
1. `SingleFactorLabTab.tsx`（累计 IC / 分层收益 / IC 时序补齐 `dataZoom` 局部缩放、零线、十字准星与高清导出）；
2. `BacktestLabTab.tsx`（策略净值 / 超额 / 回撤 / 换手补齐联动 `dataZoom` 与全屏导出）；
3. `AttributionAndOverfitTab.tsx`（Lite-Barra / Brinson / CPCV / Walk-Forward）；
4. `PaperTradingTab.tsx`（EOD 模拟盘净值与持仓收益）；
5. `EventStudyPanel.tsx`（CAR 事件窗零日参考线与置信带精度精修）；
6. `FrontierNumericalAndBlPanel.tsx`、`HedgeAndAssetPanel.tsx`、`MlModelDrawer.tsx`、`MultiPodPanel.tsx`。

#### 包 `V8`：全站四级验收、清理与静动态手册同步
1. **静态与构建门禁**：`npx tsc -b` 零错、`npm run build` 零错、**`index-*.js < 500 KB`**、`pro-chart-kit-*.js` 独立拆出、`0 ': any'`。
2. **后端核心回归**：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-pro-chart-v8` 全量通过（预期 `>= 280` 项全绿），随即清理临时目录。
3. **全站隔离真浏览器验收**（`_tmp/pro-chart-e2e/` 隔离副本含迁移好 `user_chart_drawing_v1` 的 `serendipity_app.sqlite`、隔离端口 `8768` / `5218`，测 `1920×1080` `dark` + `light`、`1440×900` `dark`、`1100×800` 降级，验收后停服并彻底清理 `_tmp/`）：
   - `04 个股验证`：核验默认前复权 `qfq`（茅台现价对齐真实盘面）↔ `hfq` ↔ `raw` 切换、多副图（成交量 + MACD + 主力流）同屏渲染、各窗左上角随动 HUD 读数、可视高低尖角标、`1m` 241 分钟对称分时、`←/→` 键盘步进驱动右侧筹码峰演化、`Shift+拖拽` 区间测距卡（含主力净流入）、绘制水平支撑线并刷新验证持久化、开启「投研叠层」显示 3Y PE 中枢价与事件旗标；
   - `01 行情深度`：核验共用 `<ProMarketChart />` 体验与 `04` 一致、ETF 3 位小数精度（如 `510300`）、四大宽基原地叠加双模式与一键带入 `04` 不受影响；
   - `04 多标的对比` + `01 宏观/轮动` + `05 量化工作坊`：核验 `dataZoom` 缩放（含对比主副图联动缩放）、一键全屏精读、`Export PNG / SVG` 触发正常、跨 6 战区 `KeepAlive` 来回切换后所有图表 `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`、`llm_calls=0`。
4. **静态/动态手册同步**（遵循 `serendipity-handbook-sync`）：
   - 同步 `v2/docs/handbook/`：`00-README.md`、`01-project-overview.md`、`02-data-layer-and-apis.md`（路由 `377 -> 382`、核心表 `88 -> 89`）、`03-end-to-end-flows.md`、`05-status-and-gaps.md`、`06-operations-and-guardrails.md`、`modules/01-market-tracking.md`、`modules/04-stock-research-backtest.md`、`modules/07-visual-and-admin.md`、`modules/10-data-layer-schema-dictionary.md`（新增 `user_chart_drawing_v1` 字段表）、`modules/11-metrics-and-glassbox-handbook.md`（补充前复权 `qfq` 与区间测距/投研叠层口径），校验全 37 份手册内链 `broken=0`、`stale=0`。
5. **D 盘正式库授权声明**：在收官回执中明确列出 `migrate_chart_drawings_table.py --confirm-formal-write` 待授权命令，等待用户明确授权后再对正式库建表。
