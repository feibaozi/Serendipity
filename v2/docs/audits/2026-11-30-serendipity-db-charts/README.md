# Serendipity V2 数据库动态图只读接入

状态：S4 真实数据库只读图表已按授权嵌入 D 盘三张行情页；Obsidian 1.15.1 实际显示通过，市场页图框高度调整至600px。服务仅手动启动并监听 `127.0.0.1`；没有写数据库、启动调度或改动 Serendipity 的采集/新闻路由。D 盘动态图历史归档目录尚未创建，需另行授权。

## 实际绑定

| 页面 | 表和精确来源 | 2026-11-30 数据覆盖 | 口径限制 |
|---|---|---|---|
| 市场环境 | 沪深300：`benchmark_daily_v2 / 000300.SH / datahubco/index_daily` | 2026-09-30—11-03，20点 | 不与其他供应商拼接 |
| 市场环境 | 宽度：`market_breadth_daily_v2 / derived/stock_daily_v2+limit_list_d / historical-real-backfill-v1` | 2024-09-02—2026-11-03，516条总记录；511通过、5条部分质量被过滤；近一年图231通过、5条过滤 | `100 × up_count / total_stock_count`；保留每点版本，不能推断11月4日之后的宽度 |
| 黄金 | `overseas_commodity_daily_v2 / GC / akshare/futures_foreign_hist` | 2026-07-01—10-27，50点 | COMEX GC、数据库 `source_native`；不是国际现货或SGE报价 |
| 原油 | `overseas_commodity_daily_v2 / CL / akshare/futures_foreign_hist` | 2026-07-01—10-27，50点 | NYMEX CL、`source_native`；库中未证明合约月/连续换月规则 |
| 外部利率参照 | `macro_series_daily_v2 / DGS10 / fred/DGS10` | 2026-07-01—09-11，48点 | 美国10年期收益率，不能替代中国10年期 |

质量状态不是 `passed` 或 `verified` 的点以空值断点显示，不使用其数值绘线；过滤点及日期、版本、质量状态、原始指纹保存在当次版本 JSON/Markdown中。历史快照按内容指纹命名，索引列出记录时间和版本链接。数据库没有 XAU/USD、SGE Au99.99、USD/CNY、中国10年期、Brent、WTI、INE SC 或昇腾可信数值序列；不得以已有序列代替。

## 隔离预览

在 Serendipity 项目根执行以下命令，留在当前终端，结束时 Ctrl+C。该命令将版本文件写在本审计目录；尚未获准写入D盘的历史归档目录。

```powershell
python -m scripts.obsidian_market.live_chart --source-mode serendipity-v2 --database data\serendipity_v2.db --archive v2\docs\audits\2026-11-30-serendipity-db-charts\versions --library v2\frontend\node_modules\echarts\dist\echarts.min.js
```

浏览器访问 `/chart/market`、`/chart/gold`、`/chart/crude`。市场图可切换沪深300、A股上涨家数占比和美国DGS10；每图可切近一年/近五年。页面显示精确来源、有效截止日、距今天数、质量过滤数和版本指纹。

在 D 盘 Serendipity 笔记中使用的手动命令和计划归档路径见候选区 README。当前Obsidian页面可显示图表，但页面中的动态版本索引链接尚无D盘目标文件。归档器只在数据内容变化时创建固定版本；索引是由脚本管理的固定名称文件，其余历史版本不覆写。服务停止后无法取实时数据，但正文和工作区已写入版本仍可读。

合成图表的更新/缺失/更正/恢复以及 Obsidian 1.13.7 桌面显示已在 [2026-11-29回执](../2026-11-29-live-charts/desktop-receipt.md)验收；真实DB三页实显和安装状态见[本包验收回执](acceptance.md)；不重跑已通过合成项。
