# 多日连续分时与分时多标的叠加施工 SOP（`M1–M4`）

- **文档日期**：2026-12-26
- **基线提交**：`main`（`9275afb` 之后基线，已具备 `<ProMarketChart />` 专业看盘终端、`5m` 蜡烛 K 线、日 K 双击直钻 1m 分时、全周期宽默认跨度与自定义日期选择器、`382` 活跃路由、`89` 核心表）
- **需求来源**：用户 `/grill-me` 5 分支设计共识确认
- **定位**：补齐专业看盘软件高频刚需能力——**多日连续分时（Multi-Day Continuous Intraday）**，在同一套 `<ProMarketChart />` 上同时赋能 **`01 盘面总控 → 行情深度`** 与 **`04 个股验证 → 个股尽调`**，支持 **1–60 日自由选范围（含智能降采样护栏）**、**每日重置 / 跨日连续双口径 VWAP 均价线 + MA/BOLL 技术线**，以及 **单日/多日通用的不限数量多标的叠加对比**。

---

## 一、现状实测与设计共识摘要

### 1. 本机 QDCData 1m 分钟源只读实测（`600519.XSHG`）
- 磁盘分区：`stocks_1m`（39 文件 / `29.9 GB`）、`cn_index_1m`（39 文件 / `6.1 GB`）、`cn_etf_1m`（39 文件 / `2.7 GB`），时间覆盖 `2017 ~ 2026-12-25`（历史按年、当年按月、当月按日）。
- DuckDB 精准分区实测：
  - `5` 交易日（`1,205` 点）：**`29.8 ms`**
  - `10` 交易日（`2,410` 点）：**`25.0 ms`**
  - `20+` 交易日（跨越月分区，`9,640` 点）：**`45.9 ms`**

### 2. `/grill-me` 锁定的 5 项设计契约

| 设计分支 | 最终锁定方案 |
| :--- | :--- |
| **1. 叠加线范围** | **两者都要**：既支持本标的均价线（VWAP）/ MA / BOLL 技术叠加线，也支持叠加任意其他标的（指数 / ETF / 个股）的分时累计涨跌对比线 |
| **2. 入口与组织** | 在 `<ProMarketChart />` 周期栏 **`分时` 旁新增 `五日` 一键快捷入口**；进入分时后复用统一时间范围条切换 `1日 / 3日 / 5日 / 10日 / 20日 / 自定义`；**`01 行情深度` 与 `04 个股尽调` 完全同步** |
| **3. 金融与双轴口径** | 单日保持对称双轴；多日采用 **左轴主标的真实价格 + 右轴锚定首日昨收（`base_pre_close`）的区间累计涨跌%**（水平 `0%` 虚线，叠加标的共享右轴）；动态 HUD 同时展示 **区间累计%** 与 **当日涨跌%**；VWAP 默认 **每日开盘重置**，支持一键切换 **跨日连续 VWAP** |
| **4. 多标的叠加交互** | 在 `<ProMarketChart />` 分时工具栏内置 **`+ 叠加标的`** 弹窗（预置宽基快捷胶囊 + 全市场股票/ETF/指数即时搜索 + 色标可删胶囊），单日/多日通用、`01`/`04` 一致、**不设数量硬上限** |
| **5. 跨度与副图护栏** | **`1–20` 交易日全量保持 `1m` 逐分钟精度**；自定义 **`21–60` 交易日自动切换 `5m` 连续分时折线**并显示降采样角标；超过 `60` 交易日截断保留最近 60 日并提示；`成交额/MACD/KDJ/RSI` 全跨度支持，逐笔 `主力/ETF资金流` 在 **`1–5` 交易日**启用，超过 5 日自动切回成交额并温和提示 |

---

## 二、强制红线与工程不变量

1. **严格只读与零 LLM**：
   - `GET /api/v2/workspace/cockpit/intraday` 及所有关联查询严格 **`writes_performed=False`、`llm_calls=0`**，严禁写入 `D:\数据\QDCData`、`qdc_market.sqlite`、`serendipity_app.sqlite`、`market_cockpit.sqlite` 或 `quant_lake/`。
   - **路由数守恒**：采用向后兼容方式扩展现有 `/api/v2/workspace/cockpit/intraday`，活跃 `/api/v2` 路由数维持 **`382`**（`sealed=0`）、核心表维持 **`89`**。
2. **ADR 纪律**：
   - **ADR-02（缺失不填 0）**：停牌日/缺失分钟/缺失某叠加标的昨收或分钟点时严格返回 `null`（前端折线断点或省略），绝不填 `0`；超过 5 日的 `intraday_flow` 显式返回 `ready: False, disabled_reason: "flow_days_limit_exceeded"`。
   - **ADR-01（PIT 复盘一致）**：当 `01 行情深度` 指定了历史 `replayDate` 或日 K 双击钻入某历史日 `D` 时，多日分时以 `D` 为截止日向前取 `N` 个交易日，绝不泄露未来交易日数据。
3. **前端硬指标**：
   - 新增/改动文件 **`0 ': any'`**；生产构建 **`index-*.js < 500 KB`**（新增代码留在 `pro-chart-kit` 或异步页面分块中，严禁抬高主入口体积）；
   - `ProIntradayCanvas` 严格保持 ECharts **`renderer: 'svg'`** + `ResizeObserver` 防 0 宽塌陷守卫，完整兼容 `dark` / `light` 双主题、`prefers-reduced-motion` 与 `KeepAlivePane` 跨战区保活；
   - 零新增 npm 依赖。
4. **Windows & Git 纪律**：
   - PowerShell 5.1 统一使用 `;` 与 `$LASTEXITCODE`；`pytest` 使用 `--basetemp ../../_tmp/pytest-<tag>` 并在结束后删净；
   - 隔离真浏览器验收使用 `_tmp/multiday-intraday-e2e/` 副本与隔离端口，结束后彻底关闭进程并删除 `_tmp/`；
   - 严禁 `git add -A`，严禁触碰工作区已有外部改动/未跟踪文件、15 个黄金标签与 `.env`。

---

## 三、总体数据与组件架构

```mermaid
flowchart LR
  subgraph API["GET /api/v2/workspace/cockpit/intraday (向后兼容扩展)"]
    Q["参数: symbol, trade_date, start_date, end_date,<br/>days(1..60), freq(1m/5m), overlay_symbols, include_flow"]
    R1["1. 日线交易日历定位 trade_dates(≤60日)<br/>+ base_pre_close + day_pre_closes"]
    R2["2. 智能精度护栏<br/>1–20日 -> 1m | 21–60日 -> 自动5m | >60日截断"]
    R3["3. 单次 DuckDB 批量读主标的 + 预热65根<br/>计算每日重置VWAP + 跨日连续VWAP + 双涨跌% + 指标"]
    R4["4. 按资产分组一次 IN(...) 批量读 overlay_symbols<br/>各自按首日昨收归零%"]
    R5["5. Tick主动资金流 (include_flow)<br/>1–5日逐日聚合拼接 | >5日自动降级提示"]
    Q --> R1 --> R2 --> R3 --> R4 --> R5
  end

  subgraph FE["<ProMarketChart /> (01 行情深度 & 04 个股尽调共用)"]
    T1["周期栏: 分时 | 五日 | 5分..月K"]
    T2["分时范围条: 1日/3日/5日/10日/20日/自定义<br/>+ 跨度读数 + 降采样/截断角标"]
    T3["+ 叠加标的弹窗: 6宽基快捷胶囊 + 全市场搜索<br/>+ 不限数量色标胶囊"]
    T4["均价口径切换: 当日均价(默认) / 连续均价"]
    C1["ProIntradayCanvas (ECharts SVG)<br/>左价格/右首日昨收累计%双轴 · 日间虚线+MM-DD<br/>动态双涨跌HUD · 副图自动感知5日流上限"]
    T1 --> C1
    T2 --> C1
    T3 --> C1
    T4 --> C1
  end

  R5 --> FE
```

---

## 四、分波次施工计划（2 Waves · 4 原子包 `M1–M4`）

### Wave 1：后端多日分时聚合与批量叠加底座（包 `M1`）

#### 包 `M1`：`get_instrument_intraday` 多日连续化、批量叠加与智能降采样
1. **API 路由扩展（`v2/backend/app/api/workspace_cockpit.py`）**：
   - 在 `GET /api/v2/workspace/cockpit/intraday` 新增可选查询参数（不改变原参数默认值）：
     - `days: int = Query(default=1, ge=1, le=60)`
     - `start_date: str | None = Query(default=None, max_length=10)`
     - `end_date: str | None = Query(default=None, max_length=10)`
     - `overlay_symbols: str | None = Query(default=None, max_length=600)`（逗号分隔，后端按规范化后的 symbol 去重且自动排除主标的自身）
2. **查询内核升级（`v2/backend/app/market_cockpit/queries.py`）**：
   - **交易日窗口解析**：
     - 校验 `start_date <= end_date`（违规则抛 `ValueError` 返回 `400`）；
     - 截止日 `resolved_end = end_date or trade_date`（缺省取主标的日线最新交易日）；
     - 若传入 `start_date`：查主标的日线 Parquet 得到 `[start_date, resolved_end]` 间全部有序交易日 `all_days`；若 `len(all_days) > 60`，设 `truncated = True` 并截取 `trade_dates = all_days[-60:]`；
     - 否则：查 `<= resolved_end` 的最近 `days` 个交易日 `trade_dates`；
     - 同时取 `trade_dates[0]` 的前 1 个交易日收盘价作为 **`base_pre_close`**，以及每个 `d in trade_dates` 的前 1 个交易日收盘价构成 **`day_pre_closes: dict[str, float]`**；单日时保持 `pre_close == base_pre_close`、`prev_trade_date` / `next_trade_date` 语义 100% 不变。
   - **智能降采样护栏**：
     - 常量 `INTRADAY_1M_MAX_DAYS = 20`、`INTRADAY_HARD_MAX_DAYS = 60`、`INTRADAY_FLOW_MAX_DAYS = 5`；
     - 若请求 `freq == "1m"` 且 `len(trade_dates) > 20`：自动将 `effective_freq = "5m"`、`auto_downsampled = True`；否则 `effective_freq = freq`、`auto_downsampled = False`。
   - **单次 DuckDB 批量查询与双 VWAP / 双涨跌幅计算**：
     - 使用 `_resolve_minute_kline_parquet_files(root, intraday_dataset, trade_dates[-1], start_date=trade_dates[0], max_files=65)` 精准命中所覆盖分区，单次查询 `[trade_dates[0] 00:00, trade_dates[-1] + 1d)`；
     - 保留 `trade_dates[0]` 前一个交易日末尾 65 根预热数据用于连续计算 `MA / BOLL / MACD / KDJ / RSI`；
     - 逐点维护两套累加器：
       - **每日重置累加器**（遇到新 `date` 归零）→ `avg_price`（当日 VWAP）；
       - **跨日连续累加器**（不归零）→ `cum_avg_price`（跨日连续 VWAP）；
     - 逐点输出：
       - `date`（`YYYY-MM-DD`）、`time`（单日保持 `HH:MM`，兼容旧调用；并新增 `slot_label`: 多日 `MM-DD HH:MM` / 单日 `HH:MM`）；
       - `pct_chg`：相对 `base_pre_close` 的累计涨跌%（单日即为当日涨跌%，多日即为区间累计涨跌%）；
       - `intraday_pct_chg`：始终相对 `day_pre_closes[date]` 的当日涨跌%。
     - 记录 `day_boundaries: list[int]`（每个新交易日首个槽位或起点索引，便于前端绘制日间垂直虚线）。
   - **批量多标的叠加查询（`overlay_symbols`）**：
     - 将去重后的叠加标的按 `resolved_type` 分组（`stock` / `index` / `etf`），每组用一条 `WHERE symbol IN (...) AND ts >= $t0 AND ts < $t1` 批量查出分钟数据 + 一条日线查询取各自首日前一日 `base_pre_close` 与每日 `day_pre_closes`；
     - 构造 `overlay_series: list[dict]`，每项含 `symbol`、`name`、`asset_type`、`base_pre_close`、`points: [{ date, time, close, pct_chg, intraday_pct_chg }]`（按 `date + time` 对齐；缺失点自然省略、前端对齐为 `null`，绝不填 0）。
   - **多日分笔主动资金流（`include_flow=True`）**：
     - 当 `len(trade_dates) <= 5`：逐日复用 `_compute_intraday_tick_flow` 后按时间顺序拼接为连续流，每点附加 `date`（`YYYY-MM-DD`）与跨日连续累计 `cum_main_net / cum_mega_net / ...`（单日返回结构 100% 不变）；
     - 当 `len(trade_dates) > 5`：跳过 tick 聚合，返回：
       ```json
       {
         "ready": false,
         "disabled_reason": "flow_days_limit_exceeded",
         "max_flow_days": 5,
         "scope": "...",
         "scope_label": "...",
         "tick_count": 0,
         "summary": null,
         "points": [],
         "methodology_note": "逐笔主动资金流仅支持 ≤5 个交易日，超过 5 日已自动切换为成交额副图以保证响应流畅。"
       }
       ```
   - **响应新增字段（全向后兼容）**：
     - `days_count`、`trade_dates`、`start_date`、`end_date`、`base_pre_close`、`day_pre_closes`、`effective_freq`、`auto_downsampled`、`truncated`、`max_days_cap`（`60`）、`overlay_series`。
3. **核心离线单测（新建 `v2/backend/tests/core/test_multi_day_intraday.py`）**：
   - `@pytest.mark.core` 覆盖 6 组核心场景：
     1. 单日调用无新参数 100% 向后兼容；
     2. 5 日连续分时：`trade_dates` 顺序、`base_pre_close` 与 `day_pre_closes`、每日重置 `avg_price` vs 跨日连续 `cum_avg_price` 数值校验、双涨跌 `pct_chg` vs `intraday_pct_chg` 精确校验；
     3. 多标的混合批量叠加（stock + index + etf 同查）：各自首日昨收归零%、缺失点不填 0；
     4. 智能降采样与截断：`25` 交易日自动切 `effective_freq="5m"` + `auto_downsampled=True`；`65` 交易日触发 `truncated=True` 并保留最近 60 日；倒置日期抛 `ValueError`；
     5. 分笔资金流：`<= 5` 日正常拼接，`6` 日触发 `disabled_reason="flow_days_limit_exceeded"`；
     6. 只读与路由守恒：`writes_performed=False`、`llm_calls=0`、活跃路由仍为 `382`。

---

### Wave 2：前端多日分时引擎、范围/叠加交互、双页接入与全站验收（包 `M2` + `M3` + `M4`）

#### 包 `M2`：前端 API 类型与多日连续分时引擎（`api/workspace.ts` + `ProIntradayCanvas.tsx`）
1. **`v2/frontend/src/api/workspace.ts`**：
   - 扩展 `CockpitIntradayPoint`（`date?: string`、`slot_label?: string`、`cum_avg_price?: number | null`、`intraday_pct_chg?: number | null`）、新增 `CockpitIntradayOverlaySeries` 与 `CockpitIntradayOverlayPoint`；
   - 扩展 `CockpitIntradayFlowData`（`disabled_reason?: string | null`、`max_flow_days?: number`）与 `CockpitIntradayData`（`days_count`、`trade_dates`、`start_date`、`end_date`、`base_pre_close`、`day_pre_closes`、`effective_freq`、`auto_downsampled`、`truncated`、`max_days_cap`、`overlay_series`）；
   - 扩展 `fetchCockpitIntraday` 支持 `days?`, `startDate?`, `endDate?`, `overlaySymbols?: string[]`（编码为逗号分隔 `overlay_symbols`）。
2. **`v2/frontend/src/components/charts/pro/ProIntradayCanvas.tsx`**：
   - 新增 props：`vwapMode?: 'daily' | 'continuous'`（默认 `'daily'`）、`onAutoFallbackSubMode?: (next: IntradaySubMode, reason: string) => void`；
   - **单日 vs 多日时间轴构建**：
     - `isMultiDay = (data?.days_count ?? 1) > 1`；
     - 单日：沿用 `buildStandardSlots(effectiveFreq)` 241 分钟（或 48 根 5m）标准交易时段 + 午间 `11:30` 虚线；
     - 多日：按 `trade_dates` 依次拼接每日标准槽位（`effectiveFreq === '5m'` 时每天 48 槽，`1m` 时每天 241 槽），自然消除隔夜空白；记录每个交易日首槽索引 `dayBoundaryIndices` 绘制 **垂直虚线分割 + 顶部/底部 `MM-DD` 日期锚标**；
   - **双轴与叠加曲线映射**：
     - 主标的走势折线走左轴（真实价格）；
     - 均价线（`overlayMode === 'avg'`）：根据 `vwapMode` 选用 `p.avg_price`（每日重置，且在日边界处按日断开或平滑过渡，视觉上每日开盘重新起算）或 `p.cum_avg_price`（跨日连续累计）；
     - 右轴严格按 `base_pre_close` 换算区间累计涨跌%（与左轴精确线性锁定，`yAxis[1].min/max = (yAxis[0].min/max - base) / base * 100`），并在 `base_pre_close` 处画水平 `0%` 虚线；
     - 多标的 `overlay_series` 逐条绑定 `yAxisIndex: 1`（按各标的 `pct_chg` 直接映射到右轴累计%），使用高区分度调色板（循环分配不封顶），悬停不遮挡；
     - 为确保 `20日`（`4,820` 点）SVG 流畅渲染：启用合理的 ECharts `animation: false`（`> 500` 点）与轻量 `showSymbol: false`、`sampling: 'lttb'`（仅在超大点数且未放大时对辅助折线/背景面积温和降采样，主线与悬停数据保持精确）。
   - **零遮挡动态双涨跌 HUD**：
     - 主图左上角 HUD 实时显示：
       - 时间（单日 `HH:MM` / 多日 `MM-DD HH:MM`）
       - 现价（分资产 2/3 位小数 + `tabular-nums`）
       - **区间累计%**（多日时醒目标注 `区间 +X.XX%`）+ **当日涨跌%**（`当日 +Y.YY%`，基于 `intraday_pct_chg`）
       - 均价（`日均` 或 `连均`）+ 分钟成交额
     - 当存在 `overlay_series` 时，主图 HUD 第二行紧凑横排各叠加标的的「色点 + 简称 + 当刻累计%」。
   - **副图联动与 5 日资金流自动降级**：
     - `成交额 / MACD / KDJ / RSI` 全跨度连续渲染（带 `dataZoom` 内置滚轮缩放 + 多日底部迷你缩略滑块）；
     - 若 `subMode === 'intraday_flow'` 且 `data?.intraday_flow?.disabled_reason === 'flow_days_limit_exceeded'`：自动回退渲染成交额柱图并通知上层展示温和提示条（不报错不白屏）。

#### 包 `M3`：工具栏 `五日` 入口、分时范围条、VWAP 口径切换与内置 `+ 叠加标的` 弹窗
1. **`v2/frontend/src/components/charts/pro/rangePresets.ts`**：
   - 新增分时范围预设 `PRO_INTRADAY_RANGE_PRESETS`：`1D (1日)`、`3D (3日)`、`5D (5日)`、`10D (10日)`、`20D (20日)`，类型 `ProIntradayRangeKey = '1D' | '3D' | '5D' | '10D' | '20D' | 'CUSTOM'` 与 `resolveIntradayRangeQuery(...)` 解析器。
2. **`v2/frontend/src/components/charts/pro/ProChartToolbarAndDrawings.tsx` & `ProMarketChart.tsx`**：
   - **周期栏新增 `五日` 快捷按钮**：放在 `分时` 右侧（`分时 | 五日 | 5分 | 15分 | 30分 | 60分 | 日K | 周K | 月K`）；
     - 点击 `分时`：切到 `1m` 且 `intradayRangeKey = '1D'`；
     - 点击 `五日`：切到 `1m` 且 `intradayRangeKey = '5D'`；
     - 高亮逻辑：`period === '1m' && intradayRangeKey === '5D'` 时高亮 `五日`，其余分时档位高亮 `分时`。
   - **分时范围条（复用 Row 1.5 位置）**：
     - 展示 `1日 / 3日 / 5日 / 10日 / 20日` + `自定义（起~止）` 弹窗；
     - 右侧展示已加载跨度读数（如 `已加载 2026-12-19 ~ 2026-12-25 · 5日 · 1,205点`）；
     - 当 `auto_downsampled === true` 时显示蓝色/琥珀色角标 `超20日已自动降采样 5m`；当 `truncated === true` 时显示 `已封顶 60 交易日`。
   - **均价线口径切换**：在分时主图叠层组（`均价线 / MA / BOLL / 纯净`）旁，当 `isMultiDay && intradayOverlay === 'avg'` 时显示紧凑双态按钮 **`当日均价` / `连续均价`**。
   - **内置 `+ 叠加标的` 弹窗（单日 & 多日通用，不限数量）**：
     - 工具栏右侧新增 **`+ 叠加标的`** 按钮（带已叠加数量徽标）；
     - 点击弹出浮层：
       1. **宽基快捷胶囊**（6 个）：`上证指数 (000001.XSHG)`、`沪深300 (000300.XSHG)`、`深证成指 (399001.XSHE)`、`创业板指 (399006.XSHE)`、`科创50 (000688.XSHG)`、`中证1000 (000852.XSHG)`（自动排除当前主标的）；
       2. **全市场即时搜索框**（防抖 220ms 调用 `fetchGlobalSearch(q, 12)`，过滤出 `stock` + 搜索 `/cockpit/instruments` 的指数/ETF），点击任意候选项即加入叠加列表；
       3. **已叠加标的胶囊条**（在工具栏或范围条下方紧凑呈现）：色点 + 名称 + `×` 删除按钮 + `清空全部`；不设数量硬上限。

#### 包 `M4`：`01 行情深度` & `04 个股尽调` 接入 + 隔离真浏览器验收 + 手册同步
1. **`v2/frontend/src/features/workspace/MarketTerminalView.tsx`（`01 行情深度`）**：
   - 增加 `intradayRangeKey`（默认 `'1D'`）、`intradayCustomRange`、`intradayOverlaySymbols` 状态并接入 `fetchCockpitIntraday`；
   - 保留现有 `← 前一日分时` / `后一日分时 →` / `← 返回日K` 导航条（多日模式下显示 `正在查看 2026-12-19 ~ 2026-12-25 连续 5 日分时` 并保留 `← 返回日K`）；
   - 双击日 K 线钻入某历史日 `D` 时设置 `intradayDate = D`、`intradayRangeKey = '1D'`，随后用户在分时范围条点击 `5日` / `10日` 即以 `D` 为截止日向前拉取连续多日分时；
   - 与右侧标的快切器/叠加栏兼容：在单标的 `<ProMarketChart />` 模式下内置 `+ 叠加标的` 直接在分时图内多线叠加。
2. **`v2/frontend/src/components/charts/TradingViewKlineChart.tsx`（`04 个股尽调`）**：
   - 增加完全对等的 `intradayRangeKey`、`intradayCustomRange`、`intradayOverlaySymbols` 状态并接入 `fetchCockpitIntraday` 与 `<ProMarketChart />`；
   - 双击日 K 钻入当日分时后同样支持一键展开 `3日 / 5日 / 10日 / 20日` 与 `+ 叠加标的`（例如把个股与沪深300/创业板指/同业个股叠在 5 日分时上同屏对比）。
3. **验证与手册同步**：
   - 静态与构建：`npx tsc -b`、`npm run build`（验证 `index-*.js < 500 KB`、`0 ': any'`）；
   - 后端回归：`pytest -m core --basetemp ../../_tmp/pytest-multiday-intraday` 全绿并清理临时目录；
   - 隔离真浏览器验收（`_tmp/multiday-intraday-e2e/` 隔离副本，后端 `127.0.0.1:8772` / 前端 `127.0.0.1:5222`，测 `1920×1080` `dark` + `light` 与 `1440×900` `dark`）：
     - `01 行情深度`：点击 `五日` 验证 5 日连续分时（日间虚线 + 双轴 + 当日/连续 VWAP 切换 + 双涨跌 HUD）、切 `10日` 验证分笔流自动降级提示、在 `+ 叠加标的` 添加 `沪深300` + 搜 `600519` 叠加多线共屏、自定义超 20 日区间（如 `2026-11-01 ~ 2026-12-25`）验证自动降采样 `5m` 角标；
     - `04 个股尽调`（如 `600519`）：双击日 K 进当日 1 日分时 → 一键切 `五日` → `+ 叠加标的` 叠加 `沪深300` + `000858`（五粮液）同屏多日分时对比；
     - 跨战区 `KeepAlive` 切换后核验所有 SVG ECharts `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP >= 400；
     - 关闭进程并彻底清理 `_tmp/multiday-intraday-e2e/`。
   - 按 `serendipity-handbook-sync` 静动态分离原则同步：
     - `v2/docs/handbook/02-data-layer-and-apis.md`（补充 `/api/v2/workspace/cockpit/intraday` 多日与叠加扩展契约）；
     - `v2/docs/handbook/03-frontend-architecture.md`（补充多日连续分时与内置多标的叠加架构）；
     - `v2/docs/handbook/05-status-and-gaps.md`（记录 `M1–M4` 收官状态与四级验证回执）；
     - 校验 `v2/docs/handbook/` 全量内链 `broken=0`。

---

## 五、退出门禁（Definition of Done）

1. **后端契约与单测**：`test_multi_day_intraday.py` 与 `pytest -m core` 全量通过；活跃路由仍为 `382`（`sealed=0`）、核心表 `89`；QDCData 只读实测 `5日`/`10日`/`20日`/`30日(自动5m)`/`多标的批量叠加` 均满足延迟与数据契约且 `writes_performed=False, llm_calls=0`。
2. **前端类型与产线构建**：`npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`。
3. **隔离真浏览器验收**：`01` 与 `04` 双页、`dark` + `light` 双主题、`1920×1080` + `1440×900` 视口全部核验通过，无白框/零宽/横向溢出/Console Error/PageError/意外 HTTP >= 400，且 `_tmp/` 清理干净。
4. **文档与 Git 收官**：静态/动态手册已同步且内链 `broken=0`；按包 `M1` / `M2` / `M3` / `M4` 原子提交到 `main`，工作区未触碰用户已有未跟踪或无关修改文件。
