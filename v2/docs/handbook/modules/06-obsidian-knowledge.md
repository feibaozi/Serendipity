# 模块 06 · Obsidian 个人知识主库与受控知识出口

> **物理主库**：`D:/个人知识库`（手动维护，Obsidian 1.15.1 阅读）；图表本地服务 `127.0.0.1:8874`（隔离 `8896`）  
> **核对日期**：2026-12-21（`v2.13-workbench-admin-pro` + `f8d6f1e`：旧 `app/knowledge/*` 已物理下线、`live_chart.py` 已切 `qdc_market.sqlite`、完成「开源项目与工具分区」正式首批单次受控导入并关闭许可、前端全业务面含工作台 8 段完整盘后日报与量化投委会诊断卡均走纯剪贴板复制）  
> **权威设计与 SOP**：[../../2026-11-28-obsidian-personal-knowledge-design.md](../../2026-11-28-obsidian-personal-knowledge-design.md) · [../../obsidian-personal-knowledge-current-sop.md](../../obsidian-personal-knowledge-current-sop.md)

---

## 一、模块定位与设计初衷

本模块已经从早期的“Serendipity 附属笔记导出目录”升级为**独立演进的个人知识主库（`D:/个人知识库`）**。其核心设计哲学是：**“交付物是经得住反复阅读的长期文档，不是永远完整的原件垃圾场”**。

架构上已清理旧并存体系，确立**单一主线 + 零写盘前端卡片**（[ADR-10](../04-decisions-and-glossary.md)）：
1. **个人主库维护体系（唯一主线）**：位于仓库根 `scripts/obsidian_market/`，服务 `D:/个人知识库`，采用**统一入口区 + 分区维护 + 维护段差异提案 + 重点页强制人工审批 + 固定版本图表/剪藏**；前端通过 `obsidianCard.ts` 提供纯浏览器剪贴板 Markdown 研究卡片复制（含 Frontmatter、三时间口径与 `live_chart.py` 片段，零自动写盘）。
2. **已退役的旧后端托管导出体系**：原 `v2/backend/app/knowledge/` 及 `api/evidence.py` / `api/text_research.py` 旧知识路由已于 **包 D1 物理下线**，严禁重新引入指向 `D:/个人知识库` 的后端写盘导出器。

---

## 二、基本功能详细介绍与预期效果

### 2.1 个人主库分区结构与四类核心资料
- **目录与分区**：根 `入口区/` 统一收件 → 映射 `分区/Serendipity/`（市场与产业长期资料）与独立 `分区/个人收藏/`（浏览器主动剪藏与 PDF 附件）；另设 `分区/private` 禁读区。
- **首批四份重点核心资料**（全部标 `更新需审核: true`，位于 `分区/Serendipity/长期页/`，受管更新仅限 `<!-- maintained:start/end -->` 段内，段外用户手写与历史判断永久保护）：
  1. **市场整体环境**（市场截面类：沪深 300、宽度、中债 10Y、汇率等，配 `market_charts.py` 9 面板）；
  2. **黄金**（资产类：COMEX/SGE/ETF/基差/IV，配 `qdc_charts.py`）；
  3. **国际原油**（资产类：Brent/WTI/INE SC/EIA 周度库存，配 `qdc_charts.py`）；
  4. **昇腾产业链**（产业链类：环节结构、瓶颈与里程碑时间线，禁用无依据数字代理，配 `ascend_charts.py` 6 面板及研究白板 `research-canvas`）。
- **分级留存原则**：普通 Serendipity 新闻默认留存 **14 天**（到期仅生成待清理清单交用户审批，Agent 禁止擅删）；明确收藏原文、被核心页当前/历史判断引用的证据、更正撤回依赖链永久/长期保留。

### 2.2 动态与固定版本图表服务（`scripts/obsidian_market/`）
- **`start_charts.py` + `live_chart.py`**（仅手动启停，SQLite 全程 `?mode=ro` + `PRAGMA query_only=ON`，QDC Parquet 逐文件校验 `.sku.json` SHA-256）：
  - **正式模式**：桌面和库根快捷方式共用 `start_charts.py`，监听 `127.0.0.1:8874`。以 SQLite 只读连接校验 `D:/数据/SerendipityDATAbase/qdc_market.sqlite`，四份核心资料的面板读 `D:/数据/QDCData`。版本归档位于 `D:/个人知识库/分区/Serendipity/来源/动态图版本`，切换前的序列仍由版本索引追溯。
  - **隔离模式**：`--isolation-root <v2/docs/audits/...>` 切至 `8896`，加 `--replay` 使用隔离回放副本。
  - **四套数据绑定**：`SYNTHETIC_SERIES`（合成）、`SERENDIPITY_SERIES`（主库 5 序列，质量过滤断线保原值）、`PUBLISHED_DAILY_SERIES`（对接统一市场库 `qdc_market.sqlite` 固定版 `stock_daily_volume`/`stock_daily_close`/`amount_yuan`）、直读 QDC Parquet（`qdc_charts.py` 含 `cu-cont`/`cu-month`/`robot-output`/`robot-output-yoy` 等 + `market_charts.py` + `ascend_charts.py`）。
  - **不可变归档去重**：对完整历史（剔除 `fetched_at`）求 SHA-256，切窗（`1y/5y/all`）与跨日不重复生成版本，检测手改冲突即停。

### 2.3 手动剪藏、个人收藏与有限新闻投递
- **个人收藏（`personal_clips.py`）**：默认指向隔离库，传入 `--formal` 切换至 `D:/个人知识库`；自动监测 `入口区/个人收藏/手动收件`（Windows 独占读防半文件），按正文重合 + 附件名自动配对网页 Markdown 与 PDF，原子归档至 `分区/个人收藏/来源/`、写入口卡并经句柄级校验安全清理收件副本。
- **通用手动剪藏（`clipper.py`）**：支持网页 + PDF 附件 + 日级发表时间（`manual-source-date-v1`）+ 显式更正链；**源码硬限定仅限隔离库**（`v2/docs/audits` 或 `_tmp`）。
- **已关闭的受控单批执行器**：`limited_trial.py`（AKShare 央视 2026-11-30 限 20 条）与 `clipper_permit.py`（冻结单批许可），两者的状态文件均已永久置为 `phase: "closed"`。
- **新闻时间契约（`news_time.py` / `delivery.py` / `preparation.py`）**：固化 6 个已审计来源契约，精确源转 UTC、日级源保留 `YYYY-MM-DD` 与上海半开区间，未知源无偏移直接拒绝；`preparation.py` 提供只读 S4 预检并硬标 `formal_delivery_enabled=False`。

### 2.4 前端研究卡片纯剪贴板出口（`obsidianCard.ts` & `quantObsidianCard.ts`）
- 挂载于全站业务面 `<ResearchActionBar />`（今日工作台 / 市场发现 / 领域研究 / 个股研究 / 新闻情报 / 图谱工作台）、**今日工作台顶部「复制今日盘后完整日报（Obsidian）」**（`buildDailyWorkbenchObsidianMarkdown`，8 段结构化盘后态势日报，不含日记文本）与 **量化工作坊（`quantObsidianCard.ts`，支持并入投委会 AI 诊断备忘录）**，纯客户端生成标准 Markdown（带 `trade_date` / `available_date` / `as_of`、QDC 事实要点、引用与 `live_chart.py` 命令），一键复制至剪贴板由用户人工决定粘贴归档，**零磁盘写入、零访问 `D:/个人知识库`**。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 正式库骨架、4 重点页基线、审核规范、skills、首页总览/待审、昇腾研究白板 | `正式启用` | 已部署 `D:/个人知识库` 并在 Obsidian 1.15.1 点击核验阅读与 PDF 原句回查 |
| 共享动态图服务（8874）+ 34 份初始归档 + 4 建档指标路由 | `正式启用（手动启停）` | `start_charts.py` / `live_chart.py` 已接入正式库，无自动调度 |
| 个人收藏独立分区 + 独立待审清单 | `正式启用（空分区）` | `D:/个人知识库` 空分区已在 Obsidian 1.15.1 核验通过；`personal_clips.py` 须显式 `--formal` 手动执行 |
| 有限 S5 AKShare 央视单日试运行 & Web Clipper 正式单批 | `已完成并永久关闭` | `trial-state.json`（`phase:"closed", enabled:false`，入库 1 篇生成 1 原油待审差异，0 采纳）与 `permit.json`（`phase:"closed"`）均已关闭 |
| 开源项目与工具分区受控导入（`scripts/obsidian_market/{open_source_import,open_source_trial}.py`） | `隔离已验` + `正式首批完成并关停许可` | 隔离冷启动/增量导入（`e680227`）与正式首批 4 份样本/1 张批次卡/Qlib 档案单次受控导入（`f8d6f1e`）均已通过，写入许可已关闭；HTML 外部渲染待桌面端确认 |
| QDC 共享日线图表（`live_chart.py` 适配 `qdc_market.sqlite`）与前端纯剪贴板卡片 | `离线单测与回环服务已验` · **桌面内嵌目视待确认** | `live_chart.py` 已实测 225 日 `600519` 收盘/元成交额与三窗口 0 增归档；前端 6 业务面纯剪贴板卡片已验；Obsidian 1.15.1 桌面内嵌目视待用户日常启动确认 |
| 平台工作流自动投递（`queue_news` / `deliver_research`） | `代码已实现` · **正式关闭** | `news_policy/personal_knowledge.py` 硬门控 `SYNTHETIC == '1'` + `isolated_root`，正式库 `selection-focus.json` 亦关闭研究输入 |
| PDF 直接剪藏（Web Clipper 直接剪 PDF） | `能力受阻` | 实测官方 Web Clipper 1.8.6 直接打开 PDF 正文为空，采用“发布页网页剪藏 + 单独 PDF 附件”替代 |

---

## 四、与其他模块的互动边界

- **单向贡献铁律**：Serendipity 主平台（模块 01–04）与 QDC 底座仅作为个人知识库的**上游只读/受控贡献方**；个人库内的笔记、收藏、研究白板与人工判断**绝不反向回写** V2 数据库、图谱关系、量化评分或实验室输入。
- **离线解耦**：个人知识库关闭、未启动图表服务或无新料时，不影响 Serendipity 主平台日常运行与 QDC 日更。
- **← 模块 03（新闻分析）**：普通新闻按条独立投递（不按日合刊）；当前仅开放新闻方向（且常态投递关闭），研究端投递保持关闭。

---

## 五、与数据层的交互

- **只读数据消费**：`live_chart.py` 已适配以 `?mode=ro` 读取 D 盘 `qdc_market.sqlite`（`stock_daily_{close,volume,amount}`）及 `D:/数据/QDCData` Parquet；`preparation.py` 只读应用库新闻表及 `qdc_news_version`。
- **前端纯剪贴板出口**：`v2/frontend/src/utils/obsidianCard.ts`（0 后端请求、0 写盘）。
- **核心接口与命令**：
  - 主 API 仅保留新闻收藏关联端点：`POST /api/v2/news-policy/processing-records/{run_key}/collect`、`POST /api/v2/news-policy/personal-library/retry`（旧 `app/knowledge/*` 与 `/api/v2/text-research/knowledge/*`、`/api/v2/evidence/*knowledge*` 已于包 D1 下线）；
  - 本地 CLI：`python -m scripts.obsidian_market.{start_charts,live_chart,personal_clips,clipper,preparation,vault,review}`。

---

## 六、当前保留的演进边界

1. **【未核实】2026-12-01 正式国际原油待审差异处置 & Obsidian 桌面端内嵌目视**：待用户日常打开 Obsidian 1.15.1 桌面端并手动启停图表服务时顺便确认。
2. **常态生产新闻自动投递保持关闭**：仅保留手动剪藏与前端纯剪贴板 Markdown 卡片导出。
3. **`private` 禁读规则**：继续作为最高安全红线严格执行。
