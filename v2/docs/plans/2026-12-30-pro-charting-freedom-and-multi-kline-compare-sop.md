# 全站看盘自由度升级与多标的 K 线对比体系施工 SOP（`CK1–CK5`）

> **制定日期**：2026-12-30  
> **基线提交**：`main`（`1191f1d`，`396` 活跃路由 / `89` 核心表 / `331` 核心单测 / `index-*.js = 421.36 kB`）  
> **施工范围**：覆盖 `01 盘面总控 → 行情与资金深度`、`04 个股验证 → 个股尽调 & 多标的对比` 与共享图表内核 `v2/frontend/src/components/charts/pro/` + 后端 `universal_compare.py`  
> **核心铁律**：0 新增表（守恒 `89` 核心表）、0 新增路由（守恒 `396` 活跃路由、`sealed=0`）、100% 只读（`writes_performed=False`、`llm_calls=0`）、零新增 npm 依赖、`index-*.js < 500 KB`、`0 ': any'`、严禁修改 D 盘正式双库 / `QDCData` / `.env` / 15 个黄金标签 / 5 个外部未跟踪文件。

---

## 一、设计目标与已拍板口径

1. **全面取消副图数量限制（高自由度看盘核心差异化）**：
   - **K 线模式**：彻底移除 `副图(≤3)` 硬上限，全量 7 项副图（`成交额 / MACD / KDJ / RSI / 主力流 / ETF流 / 宏观锚`）均可自由多选同屏开启；
   - **分时 / 五日 / 多日分时模式**：将单副图升级为多选副图，全量 5 项副图（`成交额 / 主力流 / MACD / KDJ / RSI`）均可自由多选同屏开启（超过 5 日仅自动移除 `主力流` 并温和提示，保留其余已选副图）；
   - **高度自适应护栏**：主图锁定舒适阅读高度（约 `340–380px`），每多勾选 1 个副图自动平滑增高总画布约 `110px`，绝不压扁主图；全部副图严格共享同一垂直十字准星与时间缩放轴。
2. **后端 `/api/v2/stocks/compare` 向后兼容 K 线化补齐**：
   - 每个对比标的向后兼容补充 `open_series / high_series / low_series / volume_series / amount_series`（与 `dates` 等长，缺失严格返 `None` 绝不填 `0`，守 ADR-02）；
   - `adjust` 新增 `"qfq"` 前复权并设为默认（兼容旧 `"hfq" / "raw"`），与个股/行情深度 100% 口径统一；
   - `freq` 统一扩展至 `("1d", "1w", "1M", "1m", "5m", "15m", "30m", "60m")`，新增 `intraday_days`（`1..20`，支持五日/多日连续分时），`preset_window` 对齐 `("6m", "1y", "3y", "5y", "all", "ytd")`；`15m/30m/60m` 由批量查出的 `5m` 分钟线在内存对齐重采样（零 N+1 查盘）。
3. **全新共享多标的 K 线对比引擎 `<ProMultiKlineCompare />`（归入 `pro-chart-kit`）**：
   - **三视图一键切换**：`同屏叠加 K 线`（默认） ↔ `多宫格 K 线` ↔ `经典折线（累计涨跌% / 归一化100 / 相对超额% / 动态回撤% / 收盘价）`；
   - **模式 A · 同屏叠加 K 线**：
     * **智能 Y 轴**：默认「**起点归一化 % 蜡烛图**」（各标的开/高/低/收按区间首个有效基准价折算为累计涨跌 %，共享 `0%` 起跑线直观比强弱，悬停顶部 HUD 同步显示每只标的**真实 OHLC 价格 + 涨跌 %**）；提供一键切换「**独立隐藏多 Y 轴形态拉伸**」；
     * **防混色辨识**：每只标的分配高对比专属辨识色，**阳线空心亮边 / 阴线实心半透明**；鼠标悬停或点击图例高亮当前标的并淡化其余标的；
   - **模式 B · 多宫格同屏 K 线（4 宫格 / 9 宫格）**：
     * **数量自适应**：`2–4` 只用 **2×2 四宫格**，`5–9` 只用 **3×3 九宫格**，`> 9` 只用 **3 列向下滚动**；
     * **单格内容**：经典红涨绿跌蜡烛 + 底部紧凑成交额柱，顶部提供全局联动开关 `MA / BOLL` 均线；
     * **全宫格强联动**：鼠标在任一宫格移动时，所有宫格同步显示**垂直日期虚线 + 各自对应的水平价格虚线 + 顶部紧凑 OHLC 实时读数**，且缩放/平移（`dataZoom`）全局同步。
4. **`01 行情与资金深度` 彻底统一为 K 线为主体系**：
   - 单标的态直接享用无上限副图 `<ProMarketChart />`；
   - 叠加态（`+ 四大宽基` / `+ 大小盘` / `+ 核心行业ETF` / 自由搜索添加任意股指基）彻底替换旧折线模式，复用 `<ProMultiKlineCompare />`（默认同屏叠加 K 线，一键切多宫格或经典折线，取消一切叠加与副图数量限制，保留一键带入 `04 多标的对比`）。
5. **`04 多标的对比` 布局与空间体验重构**：
   - 顶部主图替换为 `<ProMultiKlineCompare />`，周期与时间范围档位与 `ProMarketChart` 100% 对齐；
   - 下方**自由叠加指标图区（`CompareSubChartStack`）改为等宽两列网格（`2-column grid`，`< 1100px` 自动降为 1 列，奇数末项保持半宽对齐，每张图右上角支持一键全屏精读并保持与主图时间轴联动）**；
   - 「相关性热力图」与「全指标对比矩阵表」保持下方通栏展示。

---

## 二、分波分包施工蓝图（2 波 · 5 个原子包）

### Wave 1：后端 K 线对比契约 + 全站无上限副图引擎（包 `CK1` + `CK2`）

| 包号 | 目标文件 | 核心交付与验收点 |
| :--- | :--- | :--- |
| **`CK1`** | `v2/backend/app/stock_research/universal_compare.py`<br>`v2/backend/app/api/stocks.py`<br>`v2/backend/tests/core/test_compare_kline_ck1.py` | 1. `VALID_FREQS` 扩至 `1m/5m/15m/30m/60m/1d/1w/1M`；`VALID_ADJUSTS` 扩至 `qfq/hfq/raw`（默认 `qfq`）；`VALID_PRESET_WINDOWS` 扩至 `6m/1y/3y/5y/all/ytd`；支持 `intraday_days: int = 1`（`1..20`）；<br>2. 每个资产返回 `open_series / high_series / low_series / close_series / volume_series / amount_series`（等长于 `dates`，缺失严格 `None`，`qfq` 按区间末日最新后复权因子精确折算）；<br>3. `15m/30m/60m` 由批量 `5m` 分钟线内存重采样（零 N+1 查盘）；<br>4. 新增 `@pytest.mark.core` 单测覆盖 OHLC 完整性、`qfq/hfq/raw`、分钟重采样、5 日连续分时、ADR-02 缺值 `None`、`writes_performed=False`、`llm_calls=0` 及 `396` 活跃路由守恒。 |
| **`CK2`** | `v2/frontend/src/components/charts/pro/ProKlineCanvas.tsx`<br>`v2/frontend/src/components/charts/pro/ProIntradayCanvas.tsx`<br>`v2/frontend/src/components/charts/pro/ProChartToolbarAndDrawings.tsx`<br>`v2/frontend/src/components/charts/pro/ProMarketChart.tsx`<br>`v2/frontend/src/components/charts/pro/index.ts` | 1. 移除 K 线 `副图(≤3)` 硬上限与 UI 文案，7 项副图全部可同时开启；主图锁高 `~350–380px`，每多 1 个副图自动平滑增高约 `110px`，`ProKlineCanvas` 动态分配 `paneIndex 1..N` 与 `stretchFactor`；<br>2. 升级 `ProIntradayCanvas` 支持多副图数组 `subModes: IntradaySubMode[]`（兼容旧 `subMode`），全 5 项分时副图可同时开启（动态生成多 `grid` + 多 `xAxis`/`yAxis` + `axisPointer.link` + 统一 `dataZoom`；主图锁高，每多 1 副图增高 `~110px`；超 5 日仅自动移除 `intraday_flow` 并回调温和提示，保留其余副图）；<br>3. 工具栏分时副图按钮升级为多选胶囊（显示已选数量如 `副图(3)`，无上限）。 |

### Wave 2：共享多标的 K 线引擎 + `01` / `04` 全面接入 + 总验收与手册同步（包 `CK3` + `CK4` + `CK5`）

| 包号 | 目标文件 | 核心交付与验收点 |
| :--- | :--- | :--- |
| **`CK3`** | `v2/frontend/src/components/charts/pro/ProMultiKlineCompare.tsx`（新建）<br>`v2/frontend/src/components/charts/pro/index.ts` | 1. 新建 `<ProMultiKlineCompare />`（100% ECharts `renderer: 'svg'` + `ResizeObserver` 防 0 宽塌陷，归入 `pro-chart-kit` 分块，不增主包体积）；<br>2. 一键切换 `同屏叠加 K 线`（默认）/ `多宫格 K 线` / `经典折线`；<br>3. 同屏叠加 K 线：默认「起点归一化 % 蜡烛图」（支持一键切「独立隐藏多 Y 轴形态拉伸」），每标的专属辨识色（阳线空心亮边 / 阴线实心半透明），悬停/点图例高亮当前标的，顶部零遮挡 HUD 同步显示真实 O/H/L/C 与涨跌 %；<br>4. 多宫格 K 线：`2–4` 只 `2×2`、`5–9` 只 `3×3`、`>9` 只 `3 列滚动`，每格红涨绿跌蜡烛 + 底部紧凑成交额柱 + 全局联动 `MA / BOLL` 开关；所有宫格共享 `echarts.connect` + 跨实例十字准星联动（任一格移动鼠标，所有格同步显示垂直日期虚线 + 各自水平价格虚线 + 顶部紧凑 OHLC 读数）与全局 `dataZoom` 同步。 |
| **`CK4`** | `v2/frontend/src/api/stocks.ts`<br>`v2/frontend/src/features/workspace/MarketTerminalView.tsx`<br>`v2/frontend/src/features/workspace/TerminalOverlayControls.tsx`<br>`v2/frontend/src/features/research/StockCompareWorkbench.tsx`<br>`v2/frontend/src/features/research/compare/CompareControlStrip.tsx`<br>`v2/frontend/src/features/research/compare/CompareMainChart.tsx`<br>`v2/frontend/src/features/research/compare/CompareSubChartStack.tsx`<br>`v2/frontend/src/features/research/compare/compareUtils.ts` | 1. `api/stocks.ts` 同步 `CK1` 强类型（`0 ': any'`）；<br>2. `01 行情与资金深度`：叠加态彻底替换为 `<ProMultiKlineCompare />`（默认同屏叠加 K 线，一键切多宫格/折线），新增自由添加任意股/指/ETF 搜索入口，取消一切叠加与副图数量限制；<br>3. `04 多标的对比`：周期栏与时间范围档位 100% 对齐 `ProMarketChart`（含 `分时/五日/5m/15m/30m/60m/日K/周K/月K`、`6月/1年/3年/5年/全部/自定义`、`前复权/后复权/不复权`）；主图接入 `<ProMultiKlineCompare />` 并与下方指标图共享 `COMPARE_SYNC_GROUP`；<br>4. `CompareSubChartStack.tsx` 自由叠加指标图改为等宽 2 列网格（`compare-sub-grid`，`< 1100px` 自动降为 1 列，奇数末项保持半宽对齐，每卡自带一键全屏精读），相关性热力图与对比矩阵表保持通栏。 |
| **`CK5`** | `v2/docs/handbook/00-README.md`<br>`v2/docs/handbook/02-data-layer-and-apis.md`<br>`v2/docs/handbook/05-status-and-gaps.md`<br>`v2/docs/handbook/modules/01-market-tracking.md`<br>`v2/docs/handbook/modules/04-stock-research-backtest.md`<br>`v2/docs/handbook/modules/07-visual-and-admin.md` | 1. 产线构建：`npx tsc -b && npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`；<br>2. 隔离真浏览器总验收（`_tmp/chart-freedom-e2e/`，端口 `8779 / 5229`，测 `1920×1080` `dark` + `light`、`1440×900` `dark`、`1024×768` 窄屏降级）：实测 `01` K 线 5+ 副图与分时/五日 4+ 副图、`01` 叠加 4 宽基同屏 K 线 ↔ 4 宫格十字准星联动、`04` 默认 K 线 + 5 标的 9 宫格 + 4 指标双列网格（窄屏降 1 列），跨战区 `KeepAlive` 0 塌陷、`0` ConsoleError / `0` PageError / `0` 意外 HTTP `>= 400`；<br>3. 全量 `pytest -m core` 全绿并删净 `_tmp/`；<br>4. 静动态分离同步手册并验证全 37 份手册 `broken=0`。 |

---

## 三、退出门禁与安全红线

1. **后端门禁**：`cd v2/backend; python -m pytest -m core -q --basetemp ../../_tmp/pytest-ck` 全绿（原 `331` 项 + `CK1` 新增用例），活跃 `/api/v2` 路由 `= 396`（`sealed=0`）、核心表 `= 89`、`writes_performed=False`、`llm_calls=0`。
2. **前端门禁**：`cd v2/frontend; npx tsc -b; npm run build` 零错，主包 `index-*.js < 500 KB`、`0 ': any'`，多标的 K 线与分时副图 100% ECharts SVG + `ResizeObserver` 防 0 宽塌陷，双主题（`dark`/`light`）与 `prefers-reduced-motion` 完整适配。
3. **隔离验收与干净提交**：隔离副本放 `_tmp/chart-freedom-e2e/`（验收后立即停服并彻底删净 `_tmp/`）；PowerShell 5.1 语法（`;` 与 `$LASTEXITCODE`）；显式路径 `git add`（严禁 `git add -A`），严禁触碰 D 盘正式双库、`QDCData`、`.env`、15 个黄金标签与 5 个外部未跟踪文件。
