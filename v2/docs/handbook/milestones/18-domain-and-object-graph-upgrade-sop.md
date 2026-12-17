# 18 · 第八阶段施工 SOP：领域配置、全局标准对象与产业链图谱全栈升级（包 `G0–G4` → `v2.9-domain-graph-pro`）

> **文档角色**：第八阶段「领域配置、全局标准对象与产业链图谱（M2 · `/?view=domain`）」系统性升级施工与验收 SOP（已获用户拍板：P0–P3 全量打包 + **模式 A 职责零重叠三 Tab** + 建域与建图 LLM 主路由切至 **DeepSeek 官方槽位且暂不设 fallback** + **方案 A 领域模块内旧宇宙快照脱钩**）。  
> **建立日期**：2026-12-17（基于 `v2.8-workbench-cockpit` 源码、`config/llm_routing.yaml`、`qdc_market.sqlite` 及 `serendipity_app.sqlite` 正式双库只读实查）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与拍板边界

解决当前 M2 模块实查暴露的 7 项核心短板，将其从“2 域静态配置 + 403 死锁 + 0 行历史快照 + 纯文本 YAML/JSON 编辑”升级为**可实时看盘作战、可全局检索标准对象、可可视化低门槛扩展 5–10 个新领域的产业图谱工作台**：

1. **解除 P0 硬阻断与快照断层**：
   - 将领域向导（`L0a_domain_wizard`）与对象建图 3 任务（`object_identity_resolve_v1`、`object_profile_extract_v1`、`object_relation_proposal_v1`）从已 403 的 `ark_domain` 统一切换至 **DeepSeek 官方槽位（`deepseek-flash` / `deepseek_flash`，暂不设 fallback）**，接入 `slot_health` 脱敏状态回写与多槽位 402 自动轮转，并为建域对话与初始化接口强制加上 `confirm_paid_llm=true` 费用闸门；
   - 建立纯读 `qdc_market.sqlite`（`0 LLM`、`0` 外部请求）的领域题材/阶段/产业链机会批量快照与历史回填引擎，并接入盘后一键更新（`qdc_eod_update`），同时在**领域/题材模块内部（方案 A）**与已清空的旧 `market_universe_snapshot_v2` / `market_universe_member_v2` 彻底脱钩（改用确定性非空 `qdc_native_all_a` 范围标识，避免 `scope_missing` 阻断与 SQLite `UNIQUE` 重复行），点亮领域页 5D/20D 阶段曲线与工作台「跨领域全景脉搏 / 今日变化」。
2. **激活 P1 图谱作战力**：
   - 新增 **QDC 产业链分层实时热力（Live Chain Heatmap）**，按 Layer 0/1/2 直观展示映射 A 股的 1D/5D/20D 涨跌中位数、上涨家数比、成交额占比、1D/5D 主力资金净流入与领涨龙头；
   - 新增 **全局标准对象百科（Object Explorer）**，让已沉淀的 `90+` 标准对象、`181` 份母画像、`90` 张对象简卡、`57` 条绑定与 `196` 条有向业务边可在领域模块内跨领域检索与一跳传导漫游。
3. **降低 P2 建域与日常维护门槛**：
   - 提供 **可视化产业链树形编辑器**（与高级 YAML/JSON 源码模式双切），支持直接搜索并经 QDC `instrument_identity` 实时核验增删个股、修改节点描述与代理供给参数，并在保存前呈现 **结构化 Diff 预览**（明确展示可零 LLM 安全复用的已有绑定 vs 需增量补建的对象）；
   - 新增 **东财 1,094 板块参考成分池** 辅助建域向导，顺畅打通市场发现反向候选 → 领域向导闭环。
4. **落地 P3 模式 A 架构与代码清债**：
   - 将 `/?view=domain` 收敛为职责零重叠的 **模式 A 三 Tab**：**`领域作战图`（融合原监控 + 题材详情，内嵌右侧深读抽屉 + `<Accordion />`）** / **`全局对象百科`** / **`领域配置与编辑`**（完全兼容旧 URL `?view=domain&section=themes`）；
   - 拆除 `1,006` 行 `DomainPanels.tsx` 单体，清除 `DomainResearchView.tsx` 中 2 处废弃 `choice/sector` 调用、未使用的旧 `universeScopeId` 透传（方案 A）与全部领域前端 `: any`。
   - **跨模块边界说明（方案 A）**：本 SOP 仅在领域与题材模块自身完成对旧 `market_universe_*` 的脱钩；`backtests/`、`research/`、`signals/`、`stock_research/`、`admin/` 与 `main.tsx` 等跨模块残余旧宇宙快照引用保持现状不波及，留待后续独立清理专包统一退役。

---

## 二、不可触碰的工程红线与授权关口

1. **只读源与双库隔离**：`D:\数据\QDCData`、`data/serendipity_v2.db` 与 `qdc_market.sqlite` 全程只读（`?mode=ro` + `PRAGMA query_only=ON`），`qdc_market.sqlite` 保持 0 写入、0 新增表；所有单测与浏览器写验收必须在 `_tmp/<tag>/` 隔离副本执行并在提交前删净。
2. **Schema 与路由纪律**：本阶段 **0 新增数据库表**（`schema_app_core.sql` 维持 `84` 张核心表，充分复用既有 `theme_score_snapshot_v2`、`theme_stage_snapshot_v2`、`chain_opportunity_snapshot_v2` 与 `object_graph` 全表），永不执行 `DROP TABLE`；全站活跃路由净增 **8 条**（`306 -> 314`，其中 `domains.py` `18 -> 24`、`object_graph.py` `22 -> 24`）；封存多 Agent 保持 `0` 导入 `0` 挂载。
3. **LLM 费用与路由红线**：领域向导与对象建图 3 任务仅配置 **DeepSeek 官方槽位（`deepseek-flash` / `deepseek_flash`），不配置其他模型 fallback**；所有付费写端点强制校验 `confirm_paid_llm=true`（未确认返 `403`）；自动化测试与浏览器验收严格 `llm_calls=0`；严禁读取或打印 `.env` 密钥，`slot_health` 仅输出脱敏状态。
4. **口径与前端质量红线**：严守 ADR-01（三时间分离）、ADR-02（局部缺失不填 0；东财板块 `expected_member_count=NULL, member_ranking_ready=False`）、ADR-05（冻结文本绝不加减题材/个股量化分）、ADR-08（全局标准对象显式绑定、结构分组不强造对象）、ADR-10（Obsidian 仅纯剪贴板复制、0 写盘 `D:/个人知识库`）；严禁 `datetime.utcnow()`；新增及修改前端文件 `0` 处 `: any`、`0 <canvas>`（全量纯 SVG/CSS）、主包 `index-*.js < 500 KB`、双主题与 `prefers-reduced-motion` 完整适配。
5. **不碰研究 `.venv`、不改写既有 9 个黄金标签、不引入新 pip 或 npm 重型依赖**。
6. **正式库关口 DG1**：仅在包 `G4` 全部离线单测与隔离双主题浏览器验收通过并删净 `_tmp/domain-g4/` 后，对正式 `D:\数据\SerendipityDATAbase\serendipity_app.sqlite` 执行一次纯只读 QDC 驱动（**`llm_calls=0`**）的两域最近 30 个交易日快照幂等冷启动回填（仅写入既有 `theme_score_snapshot_v2` / `theme_stage_snapshot_v2` / `chain_opportunity_snapshot_v2`，0 测试脏数据、0 修改图谱与配置、`qdc_market.sqlite` 0 改动）。

---

## 三、分包施工蓝图（5 个原子包：`G0–G4`）

### 包 `G0` · P0 解除 LLM 403 死锁、补齐付费确认闸门与 QDC 原生领域快照刷新引擎
- **目标**：打通建域/建图 DeepSeek 官方通道与费用门禁，并建立纯 QDC、0 LLM 的领域题材/阶段/产业链机会批量快照与回填能力。
- **关键改动**：
  1. **LLM 路由重构（`config/llm_routing.yaml` + 运行时槽位上报）**：
     - 在 `r_default` 规则链及 `llm_runtime.task_preferences` 中，将 `L0a_domain_wizard`、`object_identity_resolve_v1`、`object_profile_extract_v1`、`object_relation_proposal_v1` 全部指向 `deepseek-flash` / `deepseek_flash`（**单槽位无 fallback**），并在 `key_slots.deepseek_flash.task_types` 补齐全部 4 个任务 ID；
     - 在领域向导（`domains/wizard.py`）与对象建图调用链（`object_graph/`）中接入 `app.llm.slot_health.record_runtime_slot_status`（402/401/403/429/healthy 实时脱敏回写）与 DeepSeek 多编号 Key 402 自动轮转。
  2. **显式付费确认闸门（`v2/backend/app/api/domains.py`）**：
     - `POST /api/v2/domains/config/chat` 与 `POST /api/v2/domains/{domain_id}/initialization` 增加必填字段 `confirm_paid_llm: bool = False`，未显式传 `true` 时直接返回 `HTTP 403`（清晰提示需用户确认付费 LLM 调用，保证 `llm_calls=0`）。
  3. **QDC 原生领域快照批量刷新与历史回填引擎 + 领域内旧宇宙快照脱钩（方案 A，`v2/backend/app/themes/qdc_snapshot_refresh.py` 及 `themes/{snapshots,stages,opportunities}.py`）**：
     - 纯读 `qdc_market.sqlite`（`?mode=ro` + `PRAGMA query_only=ON`，彻底脱离已清空的旧 `market_universe_snapshot_v2` / `market_universe_member_v2`、`llm_calls=0`、`0` 外部行情请求）；
     - 严格按 `object_graph/service.py:domain_context` 当前 `config_hash` 计算并幂等写入 `theme_score_snapshot_v2`、`theme_stage_snapshot_v2`、`chain_opportunity_snapshot_v2`：统一写入确定性非空范围标识 `universe_snapshot_id="qdc_native_all_a"` 与 `scope_status="qdc_native"`（在保持 `0` DDL 变更前提下保证三张表 `UNIQUE(..., universe_snapshot_id)` 幂等覆盖、不因 `NULL != NULL` 产生重复行）；
     - 同步更新 `themes/{snapshots,stages,opportunities}.py` 的读写默认范围解析逻辑：当调用方未显式传入旧 `universe_snapshot_id`（或 `market_universe_snapshot_v2` 为空）时，自动采用/优先命中 `qdc_native_all_a`（`scope_status="qdc_native"`），不再因旧宇宙表为空而返回 `scope_missing` 或漏读已刷新的 QDC 快照（保留旧参数签名向后兼容，不改跨模块文件）；
     - 支持单日刷新与近 `lookback_days`（`1..90`，默认单日，回填可选 `30`）交易日批量幂等回填，局部缺失按 ADR-02 诚实标 `partial` 不填 0；
     - 在 `v2/backend/app/platform_data/eod_update.py` 接入可选步骤 `include_domain_snapshots: bool = True`（随盘后一键更新自动刷新全部已建领域当日快照，严格维持 `llm_calls=0`）。
  4. **新增 2 条快照刷新路由（`v2/backend/app/api/domains.py`，`18 -> 20`）**：
     - `POST /api/v2/domains/{domain_id}/snapshots/refresh`（可选 `trade_date`、`lookback_days: int = 1`，`llm_calls=0`）；
     - `POST /api/v2/domains/snapshots/refresh-all`（全领域一键刷新，`llm_calls=0`）。
  5. **核心单测（`v2/backend/tests/core/test_domain_graph_upgrade.py`）**：验证 DeepSeek 单槽路由与无 fallback 声明、未传 `confirm_paid_llm=true` 返 403、`qdc_snapshot_refresh` 在 `market_universe_snapshot_v2` 为空的隔离库上成功生成多日题材分/阶段（解除 `warmup`）/产业链机会快照且重复执行幂等无重复行、`themes/{snapshots,stages,opportunities}.py` 无需旧宇宙表即可稳定读回 `qdc_native_all_a` 快照、接入 `eod_update` 后 `llm_calls=0`。
- **验收标准**：`pytest -m core` 全绿；`0` `datetime.utcnow()`；全站活跃路由 `306 -> 308`。

---

### 包 `G1` · P1+P2 后端：QDC 产业链实时热力、全局标准对象百科与可视化编辑/Diff/东财辅助 API
- **目标**：为模式 A 三个前端 Tab 提供全部强契约、全只读（`?mode=ro`、`llm_calls=0`）后端聚合接口。
- **关键改动**：
  1. **QDC 产业链分层实时热力服务（`v2/backend/app/domains/chain_heatmap.py`）**：
     - 路由 `GET /api/v2/domains/{domain_id}/chain-market-heatmap?trade_date=...`；
     - 只读消费 `qdc_market.sqlite`（`stock_daily` + `stock_mainflow_daily`）与 `config/chains/<domain>.json`，按 Layer 0/1/2 聚合每个产业链节点映射 A 股的：**1D / 5D / 20D 涨跌幅中位数、上涨家数/有效家数、成交额占比、1D / 5D 主力资金净流入（元）、Top 3 领涨龙头股**，并附带 `config_hash`、关联标准对象 ID 及 ADR-02 缺失标注（无数据返回 `null` 不填 0）。
  2. **全局标准对象百科与全景服务（`v2/backend/app/object_graph/catalog_service.py`）**：
     - 路由 `GET /api/v2/object-graph/catalog`：只读检索 `standard_object_v2`（结合最新已发布 `matching_network_snapshot_v2`），支持 `kind`、`domain_id`、`q`、`has_recent_news` 过滤与分页，返回对象基本身份、类型、跨领域绑定清单、关系度数、简卡摘要、近 7 日冻结新闻命中数；
     - 路由 `GET /api/v2/object-graph/objects/{object_id}/panorama`：只读聚合单个标准对象的完整全景——最新版本化母画像（`object_profile_snapshot_v2`）、对象专属简卡（`object_navigation_card_v2`）、全部跨领域绑定与研究视角、一跳上下游有向业务关系邻居（含 `kind`/`mechanism`/`condition`）、关联 A 股在 `qdc_market.sqlite` 的最新涨跌与 `stock_fact_rule_v3` 摘要，以及近期冻结新闻时间线（严守 ADR-05，只读投影、0 模型调用）。
  3. **可视化配置读取、结构化 Diff 与东财板块辅助选股接口（`v2/backend/app/domains/editor_service.py`）**：
     - 路由 `GET /api/v2/domains/{domain_id}/config/raw`：只读返回当前领域 `domain_yaml`、`chain_json`、结构化解析节点树与当前 `config_hash`；
     - 路由 `POST /api/v2/domains/config/diff`：只读对比草稿与现行磁盘配置（及现行 `domain_node_binding_v2`），输出结构化变更清单：新增/删除/修改节点、新增/删除映射 A 股、**预计可零 LLM 复用绑定数 vs 需增量补建对象数**；
     - 路由 `GET /api/v2/domains/eastmoney-seed-stocks?board_codes=...`：只读读取 `qdc_market.sqlite` 中 1–3 个东财板块的已观测成分股，并与 `instrument_identity` 交叉核验返回精确 `code6 / symbol / stock_name / latest_close / pct_1d`，显式附带 ADR-02 声明（`expected_member_count=NULL, member_ranking_ready=False`）。
  4. **路由挂载与单测**：新增上述 **6 条**只读路由（`domains.py` `20 -> 24`、`object_graph.py` `22 -> 24`，全站活跃路由精确 `308 -> 314`），扩充 `test_domain_graph_upgrade.py` 全面覆盖热力、百科全景、Diff 与东财种子股。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由 `314` 条；封存多 Agent `0` 加载 `0` 路由；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `G2` · P3+P1 前端：模式 A 三 Tab 导航重构、单体拆解与「Tab 1 领域作战图」
- **目标**：落地模式 A 三 Tab 导航、清零历史代码债，并打造融合“监控 + 题材详情 + 实时热力 + 右侧抽屉 + 手风琴”的新一代领域作战图。
- **关键改动**：
  1. **模式 A 导航重构与向后兼容（`v2/frontend/src/features/shell/navigation.tsx`）**：
     - 将 `sectionOptions.domain` 升级为 3 个零重叠 Tab：`monitor`（**领域作战图**）、`objects`（**全局对象百科**）、`config`（**领域配置与编辑**）；
     - 保留对旧 URL `?view=domain&section=themes` 的 100% 兼容（自动映射至 `monitor` 并自动展开当前选中题材的右侧深读抽屉）。
  2. **强类型 API 与历史债清零**：
     - 在 `v2/frontend/src/api/domains.ts` 补齐 **8 个**新接口的严格 TypeScript 类型（`0 ': any'`）并在 `api/client.ts` 薄导出；
     - 彻底移除 `v2/frontend/src/features/domains/DomainResearchView.tsx` 中 2 处废弃 `fetchMarketSnapshot(undefined, 'choice/sector')` 调用，并清理该组件内未使用的旧 `universeScopeId` 透传（方案 A；`api/domains.ts` 保留可选字段以不破坏非领域模块既有调用）；
     - 清零 `DomainPage.tsx` 及全部领域组件的 `: any`；将 `1,006` 行 `DomainPanels.tsx` 拆分为 `DomainOverviewBar.tsx`、`ChainHeatmapPanel.tsx`、`ThemeRankPanel.tsx`、`DomainNodeDetailDrawer.tsx` 等模块化组件（保持既有导出向后兼容）。
  3. **重构「Tab 1 · 领域作战图」**：
     - 顶部动作条：领域切换、`tradeDate` 水位展示、**「刷新领域快照（0 LLM）」**按钮（带单日/近 30 日回填下拉）、一键导入量化股票池、一键打开图谱工作台、`<ResearchActionBar />`；
     - 首屏核心双区：**QDC 产业链分层实时热力矩阵（`ChainHeatmapPanel.tsx`）**（支持 `1D / 5D / 20D` 涨跌与主力净流入切换，按 Layer 0/1/2 分层色阶卡片展示，每张节点卡标上涨家数比、主力净额与领涨股，纯 SVG/CSS，`0 <canvas>`）+ **主线题材与阶段排行卡**；
     - **右侧深读抽屉（`DomainNodeDetailDrawer.tsx`，复用 `SlideOverDrawer`）**：点击任意产业链节点或题材立即侧滑，展示主线/瓶颈/产业链机会五维拆解、题材分数与阶段历史纯 SVG 折线图、节点映射股 QDC 实时行情与 `v3` 分、一键推送研究事件、一键批量加入个人自选池或导入题材快检；
     - 下半区用通用 **`<Accordion type="multiple" persistKey="serendipity.domain.accordions.v1">`** 收纳：`AnimatedBeam` 领域文本传导、核心题材历史复盘上下文、关联个股事实覆盖与市场源覆盖（彻底告别超长页面堆砌）。
- **验收标准**：`npm run build` 零错、主包 `< 500 KB`、全部领域相关文件 `0 ': any'`、`0 <canvas>`、`choice/sector` 调用 `0`、`DomainResearchView.tsx` 中 `universeScopeId` 残余 `0`。

---

### 包 `G3` · P1+P2 前端：「Tab 2 全局对象百科」与「Tab 3 领域配置与可视化树形编辑工坊」
- **目标**：独立懒加载交付跨领域全局对象检索全景与可视化低门槛建域/微调编辑器。
- **关键改动**：
  1. **「Tab 2 · 全局对象百科（`v2/frontend/src/features/domains/ObjectGraphExplorerTab.tsx`，独立 `lazy()` 拆包）」**：
     - 顶部多维筛选栏：6 大标准对象类型胶囊（`product_technology` / `organization` / `industry_segment` / `commodity` / `financial_asset` / `economic_variable`）、绑定领域下拉、关键字搜索、「仅看近 7 日有新闻命中」开关；
     - 对象卡片网格：展示名称、类型徽标、跨领域绑定数、业务关系边数、近期新闻数与简卡摘要；
     - 点击对象打开 **对象全景抽屉（`SlideOverDrawer`）**：母画像核心声明 + 对象专属简卡 + 跨领域绑定标签（点击切换对应领域）+ 上下游一跳传导邻居列表（可点击链式漫游）+ 关联 A 股实时行情 + 近期冻结新闻时间线 + `<ResearchActionBar />` + 一键在 `/?tool=visual-workbench&object_id=...` 聚焦。
  2. **「Tab 3 · 领域配置与树形编辑工坊（升级 `DomainConfigPanel.tsx` + 新增 `ChainTreeEditor.tsx`，独立 `lazy()` 拆包）」**：
     - 顶部模式切换：**「编辑当前领域（一键加载磁盘现行配置）」** vs **「新建领域（含反向发现候选带入）」**；
     - 编辑区支持 **「可视化树形编辑」↔「YAML/JSON 源码」** 双向同步切换：
       - `ChainTreeEditor.tsx` 按 Layer 0/1/2 展示可折叠节点树，支持新增/删除子节点、编辑节点名称/说明/代理供给数值（强制保留 `evidence_status="proxy"` 提示）、**实时搜索并经 QDC 核验增删 A 股映射**；
     - 建域向导左侧新增 **「参考东财板块成分池」** 选择器（勾选 1–3 个东财板块拉取核验成分股清单并一键注入向导约束上下文）；
     - **费用确认与槽位健康**：在向导发送与初始化触发按钮旁强制提供 **`confirm_paid_llm` 确认勾选框** + 脱敏 `slot_health` DeepSeek 官方槽位状态胶囊（默认未勾选禁用，严禁偷跑付费 LLM）；
     - **结构化 Diff 预览卡**：点击预览时同步调用 `POST /api/v2/domains/config/diff`，清晰展示增删节点/个股与“可零 LLM 复用绑定数 vs 需增量补建对象数”，下方完整保留异步初始化进度条、QDC 只读覆盖核验与 `ObjectIdentityReview` 人工身份澄清面板。
- **验收标准**：`npm run build` 零错、主包 `< 500 KB`、`ObjectGraphExplorerTab` 与 `DomainConfigPanel` 均独立懒加载拆包、`0 ': any'`、`0 <canvas>`。

---

### 包 `G4` · 全量回归、隔离双主题浏览器总验收、DG1 正式快照回填、手册同步与打标 `v2.9-domain-graph-pro`
- **目标**：四级证据全栈验收、点亮正式库两域近期快照、全手册 30 份同步并打标。
- **验收步骤**：
  1. **后端核心回归**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-g4`（跑完即删 `_tmp/pytest-g4`），确认全绿、`314` 活跃路由（`domains.py` `24`、`object_graph.py` `24`）、封存多 Agent `0` 加载、`0` `datetime.utcnow()`、`config/llm_routing.yaml` 领域/建图 4 任务均指向 `deepseek-flash`/`deepseek_flash` 且无 fallback。
  2. **前端构建与静态红线审计**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`client.ts`/`styles.css` 薄出口、`DataSourcesPanel` 与全部领域/对象百科文件 `0 ': any'`、`0 <canvas>`、`choice/sector` 调用 `0`、`DomainResearchView.tsx` 无残余 `universeScopeId`。
  3. **隔离双库 × 双主题真浏览器总验收**：在 `_tmp/domain-g4/` 复制双库起隔离端口（如后端 `18762`、前端 `15212`，`SERENDIPITY_SKIP_DOTENV=1`，严格 `llm_calls=0`），在 **`dark` 与 `light` 双主题**下逐项验收：
     - ① 模式 A 三 Tab（`领域作战图 / 全局对象百科 / 领域配置与编辑`）切换顺滑，旧 URL `?view=domain&section=themes` 自动落地作战图并展开题材抽屉；
     - ② 点击「刷新领域快照（0 LLM）」（近 30 日回填）成功写入隔离库并点亮 5D/20D 阶段与趋势 SVG，切回 `/?view=workspace` 确认「跨领域全景脉搏」同步显示真实分数与升温/降温数；
     - ③ 产业链分层实时热力（1D/5D/20D 切换）与点击节点侧滑右侧抽屉正常；
     - ④ 切入「全局对象百科」成功渲染 `90` 个标准对象，按类型/领域/关键词筛选并打开对象全景抽屉（含母画像、简卡、上下游邻居中链式跳转与近 7 日新闻）；
     - ⑤ 切入「领域配置与编辑」加载现有 `ai_server` 至可视化树形编辑器、试改节点股票并成功拉出结构化 Diff 预览（不污染原磁盘配置文件）、验证东财板块参考成分池加载正常、验证未勾选 `confirm_paid_llm` 时调用向导被严格拦截（`llm_calls=0`）；
     - ⑥ 双主题全程 `0` 控制台错、`0` HTTP >= 400、`0 <canvas>`、`0` 写盘 `D:/个人知识库`；验收完毕关停隔离服务并删净 `_tmp/domain-g4/`。
  4. **关口 DG1（正式库两域近 30 日零 LLM 快照冷启动回填与三库只读核验）**：
     - 仅运行纯读 `qdc_market.sqlite`（**`llm_calls=0`**）的 `refresh_all_domain_snapshots(lookback_days=30)` 为正式 `serendipity_app.sqlite` 的 `ai_server` 与 `data_center_infrastructure` 幂等生成近 30 个交易日 `theme_score_snapshot_v2`、`theme_stage_snapshot_v2`、`chain_opportunity_snapshot_v2`；
     - 只读核验 `serendipity_app.sqlite`（`quick_check=ok`、`165` 表不变、快照表非空且与 `config_hash` 对齐、图谱 `revision 3` 零改动）、`qdc_market.sqlite`（`21` 表零变更、`quick_check=ok`）与 `data/serendipity_v2.db` 零改动。
  5. **全手册同步与打标**：按 `serendipity-handbook-sync` 同步 `00/01/02/03/04/05/06/modules/02-domain-and-graph.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v2.9-domain-graph-pro` 到黄金标签清单），校验全套 **30 份**手册相对内链 `broken=0, abs_file=0`，原子提交并在 `main` 打附注里程碑标签 **`v2.9-domain-graph-pro`**。

---

## 四、建议 `/goal` 两阶段切分

| 阶段 | 包含分包 | 核心交付物 | 预计验收闭环 |
| :--- | :--- | :--- | :--- |
| **第一程** | **`G0` + `G1`** | DeepSeek 单槽解死锁（无 fallback）+ `slot_health` + `confirm_paid_llm=true` 门禁 + QDC 原生领域快照刷新/回填引擎（接入 `eod_update` + 方案 A 领域内旧宇宙快照脱钩）+ 产业链实时热力 + 全局对象百科/全景 + 可视化配置读取/Diff/东财种子股 **8 条**后端路由 + 核心单测 | `pytest -m core` 全绿 + `314` 路由核验 + `0` `utcnow()` + `llm_calls=0` |
| **第二程** | **`G2` + `G3` + `G4`** | 模式 A 三 Tab 导航收敛 + 拆解 `DomainPanels.tsx` 与清零 `choice/sector`/`universeScopeId`/`: any` + Tab 1 领域作战图（热力 + 抽屉 + 手风琴）+ Tab 2 全局对象百科 + Tab 3 可视化树形编辑/Diff/东财参考池/费用确认 + 隔离双主题总验收 + DG1 正式两域 30 日零 LLM 快照回填 + 30 份手册同步并打标 **`v2.9-domain-graph-pro`** | 全量回归 + `npm run build < 500 KB` + 双主题真浏览器验收 + 三库只读核验 + `30` 份手册 `broken=0` + 打标 |
