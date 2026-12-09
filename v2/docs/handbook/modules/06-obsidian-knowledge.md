# 模块 06 · Obsidian 个人知识主库与受控知识出口

> **物理主库**：`D:/个人知识库`（手动 Codex 维护，Obsidian 1.15.1 阅读）；图表本地服务 `127.0.0.1:8874`（隔离 `8896`）  
> **核对日期**：2026-12-09（源码 `v2/backend/app/knowledge/` + `scripts/obsidian_market/` + 设计稿与当前 SOP 核验；**未访问任何 `private` 目录**）  
> **权威设计与 SOP**：[../../2026-11-28-obsidian-personal-knowledge-design.md](../../2026-11-28-obsidian-personal-knowledge-design.md) · [../../obsidian-personal-knowledge-current-sop.md](../../obsidian-personal-knowledge-current-sop.md)

---

## 一、模块定位与设计初衷

本模块已经从早期的“Serendipity 附属笔记导出目录”升级为**独立演进的个人知识主库（`D:/个人知识库`）**。其核心设计哲学是：**“交付物是经得住反复阅读的长期文档，不是永远完整的原件垃圾场”**。

架构上存在**必须严格区分的两套并存代码体系**（[ADR-10](../04-decisions-and-glossary.md)）：
1. **新版个人主库维护体系（现行主线）**：位于仓库根 `scripts/obsidian_market/`，服务 `D:/个人知识库`，采用**统一入口区 + 分区维护 + 维护段差异提案 + 重点页强制人工审批 + 固定版本图表/剪藏**。
2. **旧版后端托管导出体系（历史受控出口）**：位于 `v2/backend/app/knowledge/` 及 `api/evidence.py` / `api/text_research.py`，面向旧托管目录结构（`01_Sources/`、`02_Knowledge/`、`05_Review/`、`index.md`、`log.md`）。**严禁将旧导出器指向新的 `D:/个人知识库`**。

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
  - **正式模式**：`127.0.0.1:8874`，只读 `data/serendipity_v2.db` + `D:/数据/QDCData`，归档至 `D:/个人知识库/分区/Serendipity/来源/动态图版本`。
  - **隔离模式**：`--isolation-root <v2/docs/audits/...>` 切至 `8896`，加 `--replay` 使用隔离回放副本。
  - **四套数据绑定**：`SYNTHETIC_SERIES`（合成）、`SERENDIPITY_SERIES`（主库 5 序列，质量过滤断线保原值）、`PUBLISHED_DAILY_SERIES`（对接 QDC `platform_data/daily_store.py` 固定版 `stock_daily_volume`/`stock_daily_close`）、直读 QDC Parquet（`qdc_charts.py` 含 `cu-cont`/`cu-month`/`robot-output`/`robot-output-yoy` 等 + `market_charts.py` + `ascend_charts.py`）。
  - **不可变归档去重**：对完整历史（剔除 `fetched_at`）求 SHA-256，切窗（`1y/5y/all`）与跨日不重复生成版本，检测手改冲突即停。

### 2.3 手动剪藏、个人收藏与有限新闻投递
- **个人收藏（`personal_clips.py`）**：默认指向隔离库，传入 `--formal` 切换至 `D:/个人知识库`；自动监测 `入口区/个人收藏/手动收件`（Windows 独占读防半文件），按正文重合 + 附件名自动配对网页 Markdown 与 PDF，原子归档至 `分区/个人收藏/来源/`、写入口卡并经句柄级校验安全清理收件副本。
- **通用手动剪藏（`clipper.py`）**：支持网页 + PDF 附件 + 日级发表时间（`manual-source-date-v1`）+ 显式更正链；**源码硬限定仅限隔离库**（`v2/docs/audits` 或 `_tmp`）。
- **已关闭的受控单批执行器**：`limited_trial.py`（AKShare 央视 2026-11-30 限 20 条）与 `clipper_permit.py`（冻结单批许可），两者的状态文件均已永久置为 `phase: "closed"`。
- **新闻时间契约（`news_time.py` / `delivery.py` / `preparation.py`）**：固化 6 个已审计来源契约，精确源转 UTC、日级源保留 `YYYY-MM-DD` 与上海半开区间，未知源无偏移直接拒绝；`preparation.py` 提供只读 S4 预检并硬标 `formal_delivery_enabled=False`。

### 2.4 后端旧托管变更集体系（`v2/backend/app/knowledge/`）
- 完整实现预览 → 登记变更集（`knowledge_change_set_v2`）→ 人工采纳/拒绝 → 快照回退（`05_Review/Snapshots/`），支持 `stdrel_`（标准文本影响）、`navresearch_`（按需导航研究）、`driver_reading_`（共享市场解释）及传统证据/摘要/研究综合补丁。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 正式库骨架、4 重点页基线、审核规范、skills、首页总览/待审、昇腾研究白板 | `正式启用` | 已部署 `D:/个人知识库` 并在 Obsidian 1.15.1 点击核验阅读与 PDF 原句回查 |
| 共享动态图服务（8874）+ 34 份初始归档 + 4 建档指标路由 | `正式启用（手动启停）` | `start_charts.py` / `live_chart.py` 已接入正式库，无自动调度 |
| 个人收藏独立分区 + 独立待审清单 | `正式启用（空分区）` | `D:/个人知识库` 空分区已在 Obsidian 1.15.1 核验通过；`personal_clips.py` 须显式 `--formal` 手动执行 |
| 有限 S5 AKShare 央视单日试运行 & Web Clipper 正式单批 | `已完成并永久关闭` | `trial-state.json`（`phase:"closed", enabled:false`，入库 1 篇生成 1 原油待审差异，0 采纳）与 `permit.json`（`phase:"closed"`）均已关闭 |
| QDC 共享日线固定图表（`published_daily`）与 QDC 新闻材料预览（包 9） | `隔离已验` · **未入正式库** | 隔离浏览器视觉 21 点成交量曲线与来源预览已验；**Obsidian 应用内嵌与正式个人库交付未验** |
| 平台工作流自动投递（`queue_news` / `deliver_research`） | `代码已实现` · **正式关闭** | `news_policy/personal_knowledge.py` 硬门控 `SYNTHETIC == '1'` + `isolated_root`，正式库 `selection-focus.json` 亦关闭研究输入 |
| PDF 直接剪藏（Web Clipper 直接剪 PDF） | `能力受阻` | 实测官方 Web Clipper 1.8.6 直接打开 PDF 正文为空，采用“发布页网页剪藏 + 单独 PDF 附件”替代 |

---

## 四、与其他模块的互动边界

- **单向贡献铁律**：Serendipity 主平台（模块 01–04）与 QDC 底座仅作为个人知识库的**上游只读/受控贡献方**；个人库内的笔记、收藏、研究白板与人工判断**绝不反向回写** V2 数据库、图谱关系、量化评分或实验室输入。
- **离线解耦**：个人知识库关闭、未启动图表服务或无新料时，不影响 Serendipity 主平台日常运行与 QDC 日更。
- **← 模块 03（新闻分析）**：普通新闻按条独立投递（不按日合刊）；当前仅开放新闻方向（且常态投递关闭），研究端投递保持关闭。

---

## 五、与数据层的交互

- **只读数据消费**：`live_chart.py` 以 `?mode=ro` 读取 `data/serendipity_v2.db`（`quality_status in {'passed','verified'}`）、`platform_data/daily_store.py`（隔离固定发布）及 `D:/数据/QDCData` Parquet；`preparation.py` 与 `obsidian-contract.md` 预览只读主库新闻表及 `qdc_news_version`。
- **主库变更集表（旧托管出口）**：`knowledge_change_{set,scope,operation,snapshot,rollback}_v2`、`knowledge_summary_proposal_v2`、`research_synthesis_proposal_v2`（仅存元数据与哈希，不存正文）。
- **核心接口与命令**：
  - 主 API：`POST /api/v2/news-policy/processing-records/{run_key}/collect`、`POST /api/v2/news-policy/personal-library/retry`、`/api/v2/text-research/knowledge/*`、`/api/v2/evidence/*knowledge*`；
  - 本地 CLI：`python -m scripts.obsidian_market.{start_charts,live_chart,personal_clips,clipper,preparation,vault,review}`。

---

## 六、当前面临的真实缺口与建议动作

1. **【P1 · 未核实】2026-12-01 正式国际原油待审差异处置状态不明**：
   - `obsidian-personal-knowledge-current-sop.md` L64 仍写等待用户审阅原油差异，但 12-02/03 后续更新未同步结果；接手时需先向用户核实该提案是否已审阅或仍待处置。
2. **【P1】常态生产新闻投递 hook 与传输开关未施工**：
   - 当前仅存在一次性关闭的 `limited_trial.py` 与限合成隔离库的 `queue_news()`；若未来要常态投递 AKShare 或 QDC 新闻，需单独获批后施工生产传输开关与白名单执行器。
3. **【P1 · QDC 包 9 缺口】QDC 共享日线图表未验 Obsidian 应用内嵌与正式库交付**：
   - 浏览器直接实显（`live_chart`）与 Obsidian 1.15.1 应用内嵌是两套验收级别，后者及真实正常入库新观测触发曲线刷新尚未在正式环境实测。
4. **【P2】`private` 禁读目前为规则/路径级软隔离**：
   - `D:/个人知识库/分区/private` 在侧栏仍可见，并非操作系统权限级硬隔离（且历史隔离演练曾发生一次初轮代理根递归枚举违规并已补强规则）；若存放高敏私人资料，按原设计应迁移至独立本地 Vault。
5. **【P2】两套导出代码长期并存带来的误用风险**：
   - 后端 `v2/backend/app/knowledge/*` 接受任意绝对 `vault_path`；建议在代码层面增加对 `D:/个人知识库` 路径的显式拒绝护栏，防止误操作污染个人主库目录结构。
