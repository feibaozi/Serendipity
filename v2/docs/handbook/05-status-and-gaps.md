# 05 · 当前真实状态、缺口与优先级总台账（唯一动态页）

> **文档角色**：全站唯一的跨模块动态状态看板。后续每次施工完成后**只更新本页**（及对应活跃 SOP 进度页），不向设计文档堆砌日期快照。  
> **核对基准日**：2026-12-16（**里程碑 `v2.8-workbench-cockpit`：第七阶段今日工作台总控驾驶舱升级 SOP 17 `W0–W4` 全栈收官——后端总控脉搏与自选池 7 路由、通用 `<Accordion />` 与单页收敛、30 秒首屏全站指挥条/9 宽基与 Lite-Barra 8 风格纯 SVG/因果 HMM 双印证/自选池与模拟盘快览、下半区 5 手风琴矩阵与东财 4 切片轮动、右侧快查抽屉、Obsidian 完整日报剪贴板、WG1 正式补表与双主题总验收打标**）  
> **核对边界**：源码静态审计（0 `datetime.utcnow()`、`306` 活跃 `/api/v2` 路由含 `7` `/api/v2/workspace/*` 与 `83` `/api/v2/quant/*`、封存多 Agent 默认 0 导入 0 路由）+ `pytest -m core` **187/187 全绿（`72.72s`）** + 零新增 pip/npm 依赖（`.venv` 零触碰）+ 前端 `tsc -b && vite build`（`1.06s`，主包 `455.29 kB < 500 KB`，`WorkspaceDeepAccordions` 懒加载 `30.13 kB`，`DataSourcesPanel` 及全部 `workspace`/`Accordion` 代码 `0` `: any`、`0 <canvas>`）+ 隔离双库 **W4 工作台 × 双主题（`dark`/`light`）真浏览器总验收**（`llm_calls=0`、9 项端到端闭环全过、全页 `0 <canvas>`、0 控制台错、0 HTTP >= 400、无横向溢出、0 触碰 `D:/个人知识库`）+ WG1 正式 `serendipity_app.sqlite` 幂等补齐 `user_watchlist_item_v1` 及索引（`165` 表含 `sqlite_sequence`，`84` 核心表，`user_watchlist_item_v1=0` 行零污染，`quick_check=ok`）与三库只读核验（`qdc_market.sqlite` `21` 表零变更、`data/serendipity_v2.db` 零改动）+ 全套 29 份手册内链 `broken=0, abs_file=0`；`.env` 实际密钥、2026-12-09 之后 D 盘源新到货与重启后正式 `8703/5173` 运行态仍标为 **`未核实`**。

---

## 一、全模块真实状态矩阵（五级证据区分）

| 模块 | 代码实现度 | 隔离已验范围 | 正式生产启用范围 | 核心真实阻点 / 未完成项 | 实时运行态 |
|---|---|---|---|---|---|
| **0. 文档治理** | 完整 | `handbook/` 29 份文档（四区清晰分层，含 `modules/09-quant-studio.md`、`backlog/quant-studio.md`、`milestones/17-workbench-command-center-upgrade-sop.md`、`milestones/closeout-ledger.md`）全量内链全检 `broken=0, abs_file=0` | 本 `handbook/` 体系已统一同步至 **`v2.8-workbench-cockpit`**；Git 黄金标签 `v2.0` / `v2.1` / `v2.2` / `v2.3` / `v2.4-quant-core` / `v2.5-quant-pro` / `v2.6-quant-frontier` / `v2.7-quant-ai` / `v2.8-workbench-cockpit` 完整 | 既有旧文档历史冲突仅供追溯（见第四节） | N/A |
| **1. QDC 业务数据库** | **统一双库 v2 + `quant_lake/` 列式湖全栈落地**（`market_store` / `sync/` 7 子模块 / `queries/` 7 业务查询子模块含 `market_pulse.py` + `common.py` / `eod_update` / `quant_studio/pit_builder`） | S0–S9 + D0–D4 + P0–P5 + Q1A–Q6F + W0–W4 离线单测（**187/187**）与隔离实数/浏览器验收全过；切源前一致性备份落盘 `D:\数据\SerendipityDATAbase\backups\2026-12-10-pre-g2\` | **已获 G2 / QG2 / QG5 / QG7 / QG9 / WG1 正式启用**：D 盘 `qdc_market.sqlite`（9 域 605 万+行、21 表零量化膨胀、`quick_check=ok`）、`serendipity_app.sqlite`（默认 `schema_app_core.sql` **84** 核心表含 20 张 `quant_*` 与 `user_watchlist_item_v1`，兼容 74 表按需加载，`165` 表含 `sqlite_sequence`，`quick_check=ok`）与 `quant_lake/`（`2026.parquet` + 8 风格缓存）；原 `data/serendipity_v2.db` 零改动 | 后续按需在管理页手动触发 `qdc_platform_sync` 或「今日盘后一键更新」（`qdc_eod_update`，默认 0 LLM）；自动调度保持关闭 | **已上线（新版本待重启 `8703/5173`）** |
| **2. 市场跟踪与机会发现** | **完整（`v2.8-workbench-cockpit` 单页总控驾驶舱收官）**：工作台单页收敛（0 二级导航重影，兼容旧 `?section=market|domain`）+ 5 项只读指挥条 + 情绪温度计×因果 HMM 双印证 + 9 宽基与 Lite-Barra 8 风格纯 SVG + 个人自选池（`user_watchlist_item_v1`）+ 量化模拟盘快览 + 下半区 5 手风琴折叠矩阵（含跨领域切换/东财 4 切片轮动/隔夜海外宏观）+ 右侧快查/新闻抽屉 + Obsidian 完整日报剪贴板；市场发现 QDC 东财 1,094 板块 Treemap + 轮动矩阵 + 直出候选 | S3/S7/U1/U2/P1/P4/P5 + **W0–W4** 隔离双主题浏览器总验收全过（9/9 项全通、自选 CRUD 刷新持久化、`0 <canvas>`、0 控制台错、0 HTTP >= 400、`llm_calls=0`）；真实 D 盘 1,094 板块轮动热启 `390 ms`（冷启 `620.4 ms`） | **已正式由 D 盘双库驱动并经 WG1 幂等补表 `user_watchlist_item_v1`（0 行零污染）**：12-08 真实宽度（`5,302/318`）/环境（`81.23`）/9 宽基与 8 风格/东财 1,094 板块/简报防回弹与越界降级全通，0 外部行情请求 | 板块历史分母未知仍按 ADR-02 限制全体排名（`expected_member_count=None`、`member_ranking_ready=False`） | **已上线（新版本待重启 `8703/5173`）** |
| **3. 领域配置与标准对象图谱** | 完整（统一创建/配置闸门/身份/母画像/简卡/关系/Revision 3；`AnimatedBeam` 光束传导；领域配置移除旧补数按钮改为 QDC 只读覆盖核验 `GET /{id}/qdc-coverage`；直达图谱工作台） | S2/S6/S9/U3/P2/P5 隔离与正式双库复验 `revision 3`（90 对象 / 196 边）`ready` | **已正式由 D 盘双库驱动**：`ai_server` + `data_center_infrastructure` 两域图谱与题材/产业链机会完整可读 | ① 正式库真实反向发现候选建域未实跑（隔离库已验东财直出候选）；② 新第三领域从零全自动建图未大规模验证 | **已上线（新版本待重启 `8703/5173`）** |
| **4. 新闻与事件分析** | 完整（独立一级入口 `?view=news` + `inbox` 收件箱 + 勾选 `1–5` 篇手动盘后轻导航 `confirm_paid_llm=true`；DeepSeek 402 自动切槽并实时回写 `slot_health` 脱敏看板；Relay 404 诊断透传；旧 `app/knowledge/` 已物理下线） | S6/P3/`de396c2` 单测 + **2026-12-10 单篇真实 `imai_news`（`cls_2552569`）隔离库 100% 真模型闭环通过**（槽位 1 全链 `source_low`/138 次筛选/47 对象 5 组正负因果/两域 `32` 去重/盘中 0 泄漏/二次 0 调用，实耗 `¥1.07`） | **已正式由 D 盘双库驱动只读投影**；默认筛选 `deepseek`、按需精读 `qwen` | ① `.env` 中 `DEEPSEEK_API_KEY_2` 余额耗尽（`-¥0.01`）且方舟返回 403（现已有 402 自动切槽 + 槽位健康卡兜底）；② 全量补匹配按决策暂停 | **已上线（新版本待重启 `8703/5173`）** |
| **5. 个股评价、研究跟踪与回测** | 完整（`?view=stock` 独立一级入口 + `stock_fact_rule_v3` QDC 5 域 + TradingView K 线 + 3D 五维雷达；研究 T+5/10/20 `hfq/raw` 结算；回测清除第一代 Tushare/宇宙残留，升级 `BacktestEquityChart` + `ReturnsCalendar` + `resolve-basket` 板块/规则选篮 + `weekly/monthly` 定期调仓 + `a_share_fact_check_v2`） | S4/S5/U3/U4/P2/P5 离线与隔离双主题验收全过；`600519`（`69.13/B`、`43.6 ms`）与 `BK0145.DC` 选篮 + `monthly` + `hfq` 回测实测全通，0 外部行情请求 | **已正式由 D 盘双库驱动**；旧 `compute_stock_score` 与 `/alpha` 已退役 | ① 定期调仓为等权再平衡，未建逐笔撮合排队模型；② 估值/主力/财务标注 `current_revision`；③ 部分表键保留 `v0` 兼容默认值 | **已上线（新版本待重启 `8703/5173`）** |
| **6. 单 Agent 研究实验室** | 完整（主后端方案 A 受控桥接 `.venv` `single_agent_bridge.py` + 10 个 `/api/v2/single-agent/*` 端点；前端 `/?tool=research-lab` 支持 `+ 新建研究`/模板与动作总线预填/多轮 Composer/`submit_plan` 审批卡/无网 Docker 计算/人工结项）；多 Agent 112 路由默认 0 导入 0 挂载 | 合成夹具 + **包 S8 获 G4 批准完成 `qdc-s8-amount-yuan-202612` 无网正式容器唯一执行（6/6 日 VWAP 落入区间、3 份成果、0 重算）**；P0 方案 A 桥接与前端闭环已通过离线单测与隔离浏览器 mock 验收（`llm_calls=0`） | **主前端 `/?tool=research-lab` 已上线**（只读浏览、`qdc.stock_daily` 目录、成果下载、方案 A 交互闭环，0 依赖封存多 Agent 路由） | ① 既有未结项会话保持 `closed=false` 等待用户人工结项；② 方案 A 真实端到端模型提问联调（FP1）待用户按需触发 | **已上线（新版本待重启 `8703/5173`）** |
| **7. Obsidian 个人知识库** | 完整（`scripts/obsidian_market/live_chart.py` 已适配 `qdc_market.sqlite`；全站 6 大业务面挂载纯前端剪贴板 Obsidian Markdown 卡片导出，零自动写盘；旧后端 `app/knowledge/` 已物理下线） | **包 S9 离线单测 + 真实 `qdc_market.sqlite` 回环服务实测**（225 日收盘/元成交额、三窗口切换 0 增归档）+ P5 纯剪贴板卡片浏览器实测 | 正式 `D:/个人知识库` 骨架/四重点页/空「个人收藏」分区/`昇腾`白板保持完好，**零修改四重点页正文、零访问 `private`** | ① 常态新闻自动投递保持关闭；② Obsidian 桌面 GUI 内嵌目视待用户日常打开桌面端时手动启动图表服务确认；③ 2026-12-01 原油待审差异处置`未核实` | 手动按需启停 |
| **8. 可视化工作台与系统管理** | 完整（图谱工作台 `/?tool=visual-workbench` 升级玻璃态顶栏、3D/2D/子图切换、`react-resizable-panels` 可拖拽三栏、`MagicCard` 与深链聚焦；管理页聚焦 QDC 9 域水位、`qdc_eod_update`、`LlmSlotHealthCard` 脱敏槽位健康与数据浏览，旧 Choice/海外折叠诊断；默认 **306** 活跃路由、`main.tsx < 800` 行、`client.ts`/`styles.css` 薄出口、`DataSourcesPanel` 0 `: any`） | S7/S9/D0–D4/U0–U5/P0–P5/Q1A–Q6F/W0–W4 全部验收通过；前端 `tsc -b && vite build` `1.06 s`，主包 **`455.29 kB < 500 KB`**，`pytest -m core` **187/187（`72.72 s`）** | **已正式由 D 盘双库驱动**：`/?tool=visual-workbench`（90 对象 / 196 边 / `revision 3`）与 `/?view=admin`（9/9 域就绪、进入 `non-GET=0`、自动调度关闭）全部正常 | ① 真实高并发活动与槽位排队未自然实测；② 大规模图谱/物理 GPU 图谱渲染未测 | **已上线（新版本待重启 `8703/5173`）** |
| **9. 个人云端与部署** | 仅设计文档（未创建 `v2/deploy/personal-cloud/`） | 本地组件实测与预算测算（2026-11-07；双库精简至 ~3.3 GB 后云端存储需求显著降低） | **未开通云资源、未施工、未迁移** | C0–C8 全部待启；Choice 云端 OS/许可、CPU 向量正式入口对照、本地 Vault 同步策略待核 | 未部署 |
| **10. 独立量化工作坊（`/?view=quant`）** | **SOP 13 (`Q1A–Q2D`) + SOP 14 (`Q3A–Q3E`) + SOP 15 (`Q4A–Q5D`) + SOP 16 (`Q6A–Q6F`) 全栈收官并打标 `v2.7-quant-ai`（并已于 `v2.8` 单向只读联通工作台首屏）**：后端 `quant_studio/` **57 模块**（Q1–Q5 全栈 + Q6 受控副驾四件套 / 本地 RTX 5060 零费用 NLP 因子工厂 / 因果 HMM / DFL 费后可微组合 / Multi-Pod Bandit）+ `api/quant_studio.py`（**83** 条 `/api/v2/quant/*` 路由，全站 **306** 活跃路由）；前端维持 6 顶级 Tab 零冗余 + 5 个 Q6 专有组件 + 个股只读参考卡 + 纯剪贴板 Obsidian 卡片 | Q1A–Q6F + W0–W4 离线单测（`pytest -m core` **187/187 全绿**，0 `utcnow()`）+ **RTX 5060 本地 GPU 子进程实测**（`Qwen3-Embedding-0.6B` 2026-01 `3,160` 文本 `15.068s` / `2178.17 MB`、DFL `5.109s` / `65.72 MB`、`StockSeqGRU` `99.75 MB`、`IndustryChainGAT` `70.52 MB`，退出均归零 `0.0 MB`）+ 2026-01 高频流式聚合 + 前端 `tsc -b && vite build`（主包 `455.29 kB < 500 KB`，`QuantStudioView` 懒加载 `193.54 kB`）+ 隔离双库 **Q6 与 W4 双主题浏览器总验收**（mock LLM `llm_calls=0`、全页 `0 <canvas>`、0 控制台错、0 HTTP >= 400） | **已获 QG1–QG7 & QG9 授权落地与核验**：零新增 Q6 pip 依赖（`.venv` 零触碰）；D 盘正式 `serendipity_app.sqlite` 含全部 20 张 `quant_*` 表（含 `quant_copilot_run_v1`/`quant_alpha_evolve_session_v1`，当前全库 `165` 表含 `sqlite_sequence`，`quick_check=ok`，测试表 0 行零污染），`qdc_market.sqlite` 与 `data/serendipity_v2.db` 零改动；附注标签 **`v2.7-quant-ai`** 已建 | ① 当前日频跨度 225 日（`Sample-Adequacy Guard` 强挂 `short_sample_prototype` 并阻断短样本 ML/DL/DFL 一键部署模拟盘）；② QG8 真模型副驾单次冒烟保持默认安全态未触发（按需勾选 `confirm_paid_llm=true` 触发） | 待重启 `8703/5173`（Q1–Q6 全栈就绪） |

---

## 二、当前最关键的真实缺口与建议优先级

**模块 7 · 开源项目与工具分区（隔离）**。Codex 桌面新会话的只读冷启动通过。实读 README、skill、清单、五份固定原件及两份档案，独立完成归属和更新判断。CLI 子进程的 Windows 读取阻点仍有历史记录。下一批为隔离增量场景。[验收流水](milestones/closeout-ledger.md#开源项目分区冷启动隔离验收)

### P0（2026-12-10 全部收口通过）
1. **QDC 包 7 每日简报前端日期控件 + 后端板块越界降级（`正式收口`：`离线单测` + `隔离实数验收` + `浏览器实显`）**：
   - 已在包 S3 隔离双库浏览器（`http://127.0.0.1:5196/` → `8726`）完整复验：窗口内 `2026-12-08` ↔ `2026-12-07` 不吞键不回弹、越界 `2025-01-02` 局部降级不崩页、恢复 `2026-12-08` 刷新同版（`0` 5xx、`0` 外部行情请求）。
2. **Relay 404 上层诊断透传（`代码已实现` + `单测通过`）**：
   - `v2/backend/app/data_history/news_incremental.py` 与 `datahubco_news_import.py:_error_details` 均已透出 `TushareRelayError` / `DatahubcoNewsError` 的结构化 `kind`（含 `endpoint_not_found`）与 `retry_after`，且不泄露原始异常正文。
3. **旧后端托管知识导出器防误写护栏（`代码已实现` + `单测通过`）**：
   - 新增 `v2/backend/app/knowledge/vault_guard.py` 并接入全部 7 处旧导出/变更集入口（`knowledge_patch`、`affected_pages`、`knowledge_rollback`、`obsidian_impact_summary`、`obsidian_source`、`vault_lint`、`change_set_repository`），显式拒绝 `D:/个人知识库`、`private` 目录及分区式个人主库（`vault.json` + `入口区/分区`）。

### P1（按 [08-qdc-alignment-construction-sop.md](milestones/08-qdc-alignment-construction-sop.md) 包 S0–S9 推进；**包 S0–S9 全部完成并正式切源收口**）
4. **包 S0–S9 全部收口通过（详见第五节及总对账报告 [v2/docs/audits/qdc-alignment-closeout/README.md](../audits/qdc-alignment-closeout/README.md)）**：
   - 统一双库（D 盘 `qdc_market.sqlite` + `serendipity_app.sqlite`）已完成一致性备份并经 **G2** 授权正式切换为 `8703/5173` 默认底座，全站 6 大主模块 + 可视化图谱工作台 + 单 Agent 实验室全量验收通过，原 `data/serendipity_v2.db` 保持零修改；
   - 仅保留常规演进项（DeepSeek 402 / Ark 403 外部账号恢复后补跑单篇真模型轻导航；Obsidian 桌面端日常目视确认；单 Agent 会话人工结项）。

### P2（工程债清理与产品化升级）
6. **按 [09 瘦身还债 SOP](milestones/09-slimming-and-debt-repayment-sop.md) 分包清理工程债（包 D0–D4，`已全部收口打标 v2.1-slim-clean`）**：已完成 V1 根目录遗产清除、旧知识库补丁器/旧多源维护/旧试点库下线、前端三大单体拆分、Schema 分离与后端超长单文件解耦、测试分级提速（详见第六节）。
7. **前端产品化视觉与交互翻新（按 [10-frontend-ui-productization-sop.md](milestones/10-frontend-ui-productization-sop.md) 包 U0–U5，`已全部收口打标 v2.2-ui-productized`）**：已完成双主题/动效原语与应用壳（U0）、今日简报首屏 Bento 与溯源（U1）、东财 1,094 板块 Treemap + 可拖拽分栏 + TanStack 数据表（U2）、个股 TradingView v5 K 线 + 3D 五维雷达与领域 `AnimatedBeam` 光束传导（U3）、静态回测 `ReturnsCalendar` + 单 Agent 审批卡/曲线树 + 管理页盘后一键更新工作台（U4），以及 413 条冗余 CSS 清理、全站 9×2 双主题对比度精修与 `prefers-reduced-motion` 无障碍适配（U5，详见第七节）。
8. **产品闭环对齐与高价值能力拓展（按 [11-product-closure-and-capability-expansion-sop.md](milestones/11-product-closure-and-capability-expansion-sop.md) 包 P0–P5 + `de396c2`，`已全部收口打标 v2.3-product-closure`）**：已完成单 Agent 方案 A `.venv` 受控桥接与新建/多轮/结项闭环（P0）、今日工作台抽屉瘦身与图谱工作台产品化翻新（P1）、个股一级入口提级/领域 QDC 覆盖核验/回测交互净值图与板块规则选篮及周月定期调仓（P2）、新闻情报独立化与脱敏 LLM 槽位健康实时联动（P3 + `de396c2`）、市场发现 QDC 东财 1,094 板块多周期轮动与直出候选（P4）、全站 6 业务面研究动作总线与纯前端 Obsidian 卡片复制及 10×2 总验收（P5，详见第八节）。
9. **第五阶段：独立量化工作坊全栈建设（[13 Q1–Q2 SOP](milestones/13-quant-studio-q1-q2-foundation-and-backtest-sop.md) `v2.4-quant-core`、[14 Q3 SOP](milestones/14-quant-studio-q3-optimization-attribution-and-paper-sop.md) `v2.5-quant-pro` 与 [15 Q4–Q5 SOP](milestones/15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) `v2.6-quant-frontier` 已全量收官，详见第九节与 [modules/09-quant-studio.md](modules/09-quant-studio.md)）**：
   - 顶层蓝图与实证可行性：[12-quant-studio-blueprint-and-feasibility.md](milestones/12-quant-studio-blueprint-and-feasibility.md)（ADR-16 ~ ADR-19 已入录 [04 决议录](04-decisions-and-glossary.md)）；
   - 当前进度：**`Q1A–Q5D` 全部 21 包已原子提交并打标 `v2.6-quant-frontier`**（独立复查 `pytest -m core` `166/166` 全绿、`286` 活跃路由含 `70` 量化路由、主包 `458.03 kB < 500 KB`、全页 `0 <canvas>`）；后续按需补拉 2018–2025（或 2021–2025）日频历史年卷并点「刷新 PIT 面板」即可自动解锁跨周期与正式 ML/DL 模拟盘资格。
10. **第六阶段：量化工作坊 Q6 拓展（[16 Q6 SOP](milestones/16-quant-studio-q6-ai-copilot-and-nlp-sop.md) · 包 `Q6A–Q6F` 已全部收官并打标 `v2.7-quant-ai`）**：受控 LLM 量化副驾四件套（Paper-to-Factor 编译器、投委会诊断医生、Alpha-Evolve 单步演进、冻结情报→BL 草案）、本地 RTX 5060 + `Qwen3-Embedding-0.6B` 零费用金融 NLP 因子工厂、前沿因果数值 AI（因果 HMM / DFL / Multi-Pod Bandit）与前端 6 Tab 无冗余集成均已通过回归、RTX 5060 实测、双主题浏览器总验收与 QG9 正式幂等建表（详账见 [§十 Q6 台账](milestones/closeout-ledger.md#十量化工作坊-q6-拓展施工收口台账sop-16包-q6aq6f-全栈收官-v27-quant-ai)）。
11. **第七阶段：今日工作台单页全站总控驾驶舱升级（[17 工作台 SOP](milestones/17-workbench-command-center-upgrade-sop.md) · 包 `W0–W4` 已全部收官并打标 `v2.8-workbench-cockpit`）**：后端总控聚合 7 路由与 `user_watchlist_item_v1`、通用 `<Accordion />` 与单页导航收敛、30 秒首屏（指挥条 / 情绪×因果 HMM 双印证 / 9 宽基与 8 风格纯 SVG / 个人自选池 / 盘后模拟盘快览）、下半区 5 手风琴矩阵（跨领域 / 东财 4 切片 / 海外宏观 / 五维复盘 / 判断与 AI 短评）、右侧快查抽屉与 Obsidian 完整日报纯剪贴板卡片均已通过核心回归、隔离双主题浏览器总验收与 WG1 正式补表（详账见 [§十一 工作台总控台账](milestones/closeout-ledger.md#十一今日工作台单页全站总控升级收口台账sop-17包-w0w4-全栈收官-v28-workbench-cockpit)）。
12. **其他按需演进**：正式库新第三领域建图实战、Obsidian 桌面端内嵌目视与 2026-12-01 原油待审差异处置；若有跨设备刚需，再按 C0–C8 评估个人云端短租。

---

## 三、待用户明确的关键决策与待核实清单

包 S0–S9 与工程稳固基线完成后，当前仅保留以下 **3 类常驻待定 / 未核实项**：
1. **外部模型账户清理（建议用户自操作 `.env`）**：已核实 `DEEPSEEK_API_KEY`（槽位 1）余额正常（`¥8.64`）并已跑通 100% 真模型单篇轻导航闭环；`DEEPSEEK_API_KEY_2`（槽位 2）余额耗尽（`-¥0.01`）且 Volcengine Ark 返回 403，建议你充值或从 `.env` 暂时移除 `DEEPSEEK_API_KEY_2`，避免正式任务轮询命中槽位 2 触发 402。
2. **业务裁决（待用户决定）**：
   - 既有未结项单 Agent 研究及 `qdc-s8-amount-yuan-202612` 会话是否结项（当前均保持 `closed=false`）？
   - Obsidian 2026-12-01 正式原油待审差异是否已处理？日常打开 Obsidian 1.15.1 桌面端时可顺便目视确认 `live_chart.py` 动态图表。
3. **盘后实操观察与新交易日到货（未核实）**：2026-12-09 之后 D 盘 QDC 源目录新到货状态尚未核实；建议连续 3–5 个交易日在 `/?view=admin` 手动使用「今日盘后一键更新（`qdc_eod_update`，默认 0 LLM）」观察真实盘后日更闭环。

---

## 四、已核实的既有旧文档冲突清单（仅供追溯，本手册已统一修正）

| 旧文档位置 | 发现的冲突 / 滞后问题 | 本手册采用的权威口径 |
|---|---|---|
| `v2/docs/obsidian-personal-knowledge-current-sop.md` L20 vs L226–227 & L64 | §1 仍写“个人收藏分区仅在隔离库”，与文末 12-03 正式空分区部署冲突；L64 保留 12-01 原油“唯一下一步”未在文末更新 | 以源码与 12-03 实录为准：正式空分区已部署（`--formal` 手动执行），原油待审最终处置标为`未核实` |
| `v2/docs/2026-11-28-obsidian-personal-knowledge-design.md` L11 & 根/V2 README | 仍写“真实投递和正式 S5 未启用”“Obsidian 内部迭代当前暂停” | 滞后快照；实际已完成 S5 单批（已关闭）、动态图 8874、剪藏单批（已关闭）、个人收藏空分区与昇腾白板 |
| `v2/docs/plans/2026-12-08-qdc-platform-database-construction-sop.md` L126–128 vs L172 | L126–128 反映第 29 轮状态，L172 仍停留第 27 轮口径，且违反“SOP 不写动态下一步”规则 | 动态进度统一以本页及进度页最新轮次（第 29 轮）为准 |
| `v2/docs/qdc-platform-data-operations.md` L48 & L52 vs L10 & L70 | L48/52 仍写“12 月仅观察到 1 日、参考仍为 1”，与同文件 L10/70“新增 4 条至 5 条、pub2/ref2 已切源”自相矛盾 | 以第 25–26 轮实录为准：600519 12/1–7 已切源且 `pub2/ref2` |
| `v2/backend/research-runtime/README.md` L15 & L24 | 写开发容器“no host mounts”且提 `model_accessible=false` | 以源码为准：开发容器挂 `/context:ro`、`/results:ro`、`/library:rw`；无 `model_accessible` 字段 |
| `v2/docs/documentation-inventory.md` L19 vs `research-lab/README.md` L9 | 清册称多 Agent 资料在 `history/`，实际 5 份封存文件仍在 `research-lab/` 当前目录 | 仅作位置说明，所有多 Agent 文档与代码均属封存历史 |
| `v2/docs/2026-10-17-global-object-graph-and-text-impact-upgrade.md` L6–12 | 锚点 `#round-closeout-20261116` 实际落在 `2026-11-18` 实验室流水上方 | 阅读旧长文时需注意日期头，不从旧锚点推断当前状态 |

---

## 五、已收口黄金里程碑总览（逐包详账已归档至 [milestones/closeout-ledger.md](milestones/closeout-ledger.md)）

| 里程碑标签 | 对应阶段与 SOP | 分包范围 | 核心成果摘要 | 详细收口流水 |
| :--- | :--- | :--- | :--- | :--- |
| **`v2.0-qdc-unified`** | 第一阶段 · [08 SOP](milestones/08-qdc-alignment-construction-sop.md) | `S0–S9` + 工程稳固 | D 盘统一双库（`qdc_market.sqlite` + `serendipity_app.sqlite`）正式切源，9 域同步 + `qdc_eod_update` + 单篇真模型 `imai_news` 闭环 + S8 无网容器实算 | [§五 QDC 对齐台账](milestones/closeout-ledger.md#五qdc-统一双库对齐施工收口台账sop-08包-s0s9) |
| **`v2.1-slim-clean`** | 第二阶段 · [09 SOP](milestones/09-slimming-and-debt-repayment-sop.md) | `D0–D4` | 清除根目录 V1 遗产 470 文件、下线旧知识导出与旧多源、拆分三大前端单体与后端 `schema_app_core.sql`、建立分级测试 | [§六 瘦身还债台账](milestones/closeout-ledger.md#六代码瘦身与工程债清理施工收口台账sop-09包-d0d4) |
| **`v2.2-ui-productized`** | 第三阶段 · [10 SOP](milestones/10-frontend-ui-productization-sop.md) | `U0–U5` | Tailwind v4 + Motion 双主题应用壳、工作台 Bento、东财 Treemap、TradingView K 线 + 3D 雷达、`AnimatedBeam` 光束、无障碍精修 | [§七 UI 产品化台账](milestones/closeout-ledger.md#七前端产品化视觉与交互翻新施工收口台账sop-10包-u0u5) |
| **`v2.3-product-closure`** | 第四阶段 · [11 SOP](milestones/11-product-closure-and-capability-expansion-sop.md) | `P0–P5` + `de396c2` | 单 Agent 方案 A `.venv` 闭环、工作台抽屉瘦身、图谱工作台翻新、个股一级入口、回测交互图与周月调仓、新闻独立化、东财轮动与动作总线 | [§八 产品闭环台账](milestones/closeout-ledger.md#八产品闭环与高价值能力拓展施工收口台账sop-11包-p0p5) |
| **`v2.4-quant-core`** | 第五阶段 · [13 SOP](milestones/13-quant-studio-q1-q2-foundation-and-backtest-sop.md) | `Q1A–Q2D` | `quant_lake/` PIT 底座与 4 契约、5 入口因子库与未来函数安检门、单因子检验、声明式策略、向量化+A股高保真双引擎、DSR/Brinson/容量、导航方案 B | [§九 量化工作坊台账](milestones/closeout-ledger.md#九量化工作坊施工收口台账sop-13--sop-14--sop-15包-q1aq5d-全栈收官-v26-quant-frontier) |
| **`v2.5-quant-pro`** | 第五阶段 · [14 SOP](milestones/14-quant-studio-q3-optimization-attribution-and-paper-sop.md) | `Q3A–Q3E` | Lite-Barra WLS 风险模型、CVXPY/HRP/Black-Litterman、Python 策略 SDK/2D 热力图/WF、8 风格归因/CPCV/PBO、手工盘后模拟盘与 Tab 1–6 全闭环 | [§九 量化工作坊台账](milestones/closeout-ledger.md#九量化工作坊施工收口台账sop-13--sop-14--sop-15包-q1aq5d-全栈收官-v26-quant-frontier) |
| **`v2.6-quant-frontier`** | 第五阶段 · [15 SOP](milestones/15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) | `Q4A–Q5D` | Purged 金融 ML/SHAP、RTX 5060 CUDA DL（含产业链 GAT）、GP 挖因子、Multi-Pod、5m/`cn_tick` 微观结构聚合、Event Study CAR 与 ETF/转债/期货对冲 | [§九 量化工作坊台账](milestones/closeout-ledger.md#九量化工作坊施工收口台账sop-13--sop-14--sop-15包-q1aq5d-全栈收官-v26-quant-frontier) |
| **`v2.7-quant-ai`** | 第六阶段 · [16 SOP](milestones/16-quant-studio-q6-ai-copilot-and-nlp-sop.md) | `Q6A–Q6F` | 受控 LLM 量化副驾四件套（Paper-to-Factor/投委会诊断/Alpha-Evolve/冻结情报→BL 草案）、本地 RTX 5060 + `Qwen3-Embedding-0.6B` 零费用金融 NLP 因子工厂、因果 HMM / DFL / Multi-Pod Bandit 与前端 6 Tab 无冗余总验收 | [§十 Q6 拓展台账](milestones/closeout-ledger.md#十量化工作坊-q6-拓展施工收口台账sop-16包-q6aq6f-全栈收官-v27-quant-ai) |
| **`v2.8-workbench-cockpit`** | 第七阶段 · [17 SOP](milestones/17-workbench-command-center-upgrade-sop.md) | `W0–W4` | 今日工作台单页收敛与通用 `<Accordion />`、后端 7 条 `/api/v2/workspace/*` 总控聚合与 `user_watchlist_item_v1`、首屏指挥条/9 宽基与 8 风格纯 SVG/因果 HMM 双印证/自选池与模拟盘快览、下半区 5 手风琴矩阵与东财 4 切片、快查抽屉及 Obsidian 完整日报剪贴板 | [§十一 工作台总控台账](milestones/closeout-ledger.md#十一今日工作台单页全站总控升级收口台账sop-17包-w0w4-全栈收官-v28-workbench-cockpit) |
