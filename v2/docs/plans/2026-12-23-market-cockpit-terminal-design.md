# 盘面总控（M1）深度看盘与复盘终端设计方案（方案 A + 方案 S1）

> **日期**：2026-12-23  
> **状态**：已获用户确认（方案 A · 4 子视图 + 方案 S1 · 独立派生库 `market_cockpit.sqlite` + DuckDB 分时直读 · 3 期分步实施）  
> **安全红线**：`D:\数据\QDCData` 100% 只读；零改动 `qdc_market.sqlite` 9 域契约与 `serendipity_app.sqlite` 表结构；`llm_calls=0`；自动调度维持关闭；严格遵循 ADR-01（三时间分离）、ADR-02（不静默造值）、ADR-04（北向成交额/净买入分口径标注）。

---

## 一、存储与查询架构（方案 S1：冷热分层）

1. **热聚合层：`D:\数据\SerendipityDATAbase\market_cockpit.sqlite`**（通过 `SERENDIPITY_COCKPIT_DB` 可覆盖，隔离测试自动落于临时目录）：
   - 纯派生加速库（~20–40 MB，可随时删库幂等重建），WAL 模式写入、Web 读面强制 `?mode=ro` + `PRAGMA query_only=ON`，查询 `< 5 ms`；
   - 包含 4 张高内聚业务表 + 1 张同步水位表 `cockpit_sync_watermark`：
     - `market_daily_macro_panel`（PK `trade_day`）：全市场主力分层资金、两融、沪深港通（诚实区分 `north_metric`/`north_unit`）、全市场筹码获利盘分布、全市场 MA20/MA60 & MACD/KDJ 技术广度、打板情绪周期（涨停/跌停/炸板率/最高连板/晋级率/昨涨停溢价/封单额）、集合竞价情绪、指数期权 ATM IV；
     - `etf_daily_flow_panel`（PK `(trade_day, code)`）：ETF 日线 + `imai_etf` 每日份额变化估算净申赎资金 + `cn_etf_nav` 折溢价率；
     - `limit_ladder_daily`（PK `(trade_day, symbol)`）：每日涨停/炸板/跌停明细、连板高度、首封/末封、封单额、涨停原因、所属板块与题材；
     - `lhb_daily_detail`（索引 `(trade_day, symbol)` / `(trade_day, branch_name)`）：龙虎榜机构专用席位与营业部买卖明细。
   - 接入 `qdc_eod_update`（`include_cockpit_sync=True`，盘后增量同步回溯 5 日重叠窗口保指标连续性，0 LLM）。
2. **高频直读层：DuckDB 零拷贝直读 `D:\数据\QDCData`**：
   - `cn_index_{1d,weekly,monthly,1m,5m}`、`cn_etf_{1d,weekly,monthly,1m,5m}`、`cn_sw_index` 零复制按日/月/年分区直读，实测任意历史单日（2017–2026-12-22）240 根 1m 分时查询 `~11–15 ms`。

---

## 二、前端信息架构（方案 A：盘面总控 4 聚焦子视图 + 全局复盘时空轴）

保持 `盘面总控` 作为 5 大主战区第 1 入口，顶部 `ZoneSubNav` 扩展为 4 切标签（100% 兼容旧 URL `?view=workspace`、`?view=discovery`、`?view=workspace&section=market|domain`）：

1. **今日驾驶舱**（`?view=workspace`）：指挥条 + 宽基快览（支持点击任意宽基一键切入大图看盘）+ 情绪温度计 × 因果 HMM + 今日底盘 4 徽标 + 自选池/模拟盘 + 5 手风琴。
2. **行情与资金深度**（`?view=workspace&section=terminal`）：
   - 多周期交互主图（9 大宽基 / 核心 ETF / 申万行业指数，`分时(1m/5m) ↔ 日K ↔ 周K ↔ 月K`，支持 MA / BOLL / MACD / KDJ / 成交量）；
   - **时空穿越交互**：在日 K 线上点击任意历史交易日，立即钻入该日完整 1m/5m 分时图，并支持 `< 前一日分时 | 后一日分时 >` 切换及同步整页复盘日期；
   - 副图叠加全市场底盘曲线（筹码获利盘% / 站上 MA20% / 主力净流 / 两融净买 / 炸板率）；
   - 6 路大盘资金矩阵（主力分层 / 两融 / 南北向分口径 / ETF 净申赎 / 集合竞价）。
3. **情绪、连板与龙虎榜**（`?view=workspace&section=sentiment`）：
   - 打板情绪周期双轴图（涨跌停/炸板率/连板高度/昨涨停溢价/晋级率）；
   - 连板天梯瀑布（按连板高度分层 + 首封/封单/涨停原因，点击直通快查/个股尽调/自选）；
   - 龙虎榜机构净买榜、营业部净额榜与个股席位明细。
4. **板块发现雷达**（`?view=discovery`）：保留既有东财 1,094 板块 Treemap + 多周期资金轮动 + 反向建域候选。

---

## 三、三期原子交付路线

- **第 1 期（M1-P1）**：`market_cockpit.sqlite` 建库/增量同步引擎 + 接入 `qdc_eod_update` + 方案 A 4 切导航壳 + 后端行情/历史分时/宏观宽表只读 API + 「行情与资金深度」主图（多指数/ETF、分时↔日/周/月K、日K 点击任意历史日钻入分时、MA/BOLL/MACD/KDJ 与底盘副图叠加）+ 离线单测与 D 盘实库验证。
- **第 2 期（M1-P2）**：6 路大盘资金矩阵前端与聚合 API（主力分层、两融余额与融资加仓榜、南北向分口径、ETF 净申赎榜单、9:25 集合竞价抢筹/核按钮榜）+ 全市场筹码获利盘/均线广度深度卡片 + 总览驾驶舱 4 徽标联动。
- **第 3 期（M1-P3）**：打板情绪周期双轴曲线 + 连板天梯瀑布图 + 龙虎榜机构/游资营业部透视 + 全站快查抽屉/自选/个股尽调/Obsidian 复盘卡片全打通。
