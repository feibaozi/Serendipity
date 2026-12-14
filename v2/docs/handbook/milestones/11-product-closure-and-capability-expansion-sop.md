# 11 · 产品闭环对齐与高价值能力拓展施工 SOP（包 P0–P5）

> **状态**：当前有效施工 SOP（继 [08 QDC 双库对齐 SOP](08-qdc-alignment-construction-sop.md) `v2.0-qdc-unified`、[09 瘦身还债 SOP](09-slimming-and-debt-repayment-sop.md) `v2.1-slim-clean` 与 [10 前端产品化翻新 SOP](10-frontend-ui-productization-sop.md) `v2.2-ui-productized` 收口后启用的第四阶段产品闭环规范）  
> **负责范围**：彻底对齐全站各模块在 QDC 统一双库与产品化终端之间的“代际时间差”，清扫第一代多源/宇宙快照残留包袱，补齐**单 Agent 实验室（方案 A）交互闭环、今日工作台瘦身、图谱工作台产品化翻新**三大缺口，并落地四大高价值业务拓展——**新闻情报中心独立化、市场发现全面 QDC 东财化、回测交互图与规则/周期调仓、全站研究动作总线与 LLM 槽位健康度看板**（包 P0–P5，收口打标 `v2.3-product-closure`）。  
> **本文权威定义**：功能对齐范围、接口契约边界、每包精确改造目标文件、人工授权关口（FP1–FP3）、硬性通过判据与回滚规范；**本 SOP 不记录动态执行流水或“唯一下一步”**，逐包执行指标与收口回执统一写入 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[06 运行与红线](../06-operations-and-guardrails.md)、单 Agent 审批计算 SOP 及 Obsidian 独立 SOP 并行有效。  
> **最近核对**：2026-12-11（对照 `v2.2-ui-productized` / `977c450` 全仓前后端实态与用户确认的方案 A + 全量建议清单）

---

## 一、总体目标、功能对齐全景与硬红线

### 1.1 为什么启动本阶段（三代时间差对齐）

在 `v2.2-ui-productized` 基线上，底层数据已统一至 D 盘 `qdc_market.sqlite` + `serendipity_app.sqlite`，主站视觉壳也已产品化，但各业务模块在功能层仍存在明显代际错位：
- **交互断点**：单 Agent 实验室仅能看历史记录，缺少前端新建研究与多轮提问入口；今日工作台平铺重复新闻与长表格；图谱工作台漏改仍停留在旧三栏骨架；
- **入口错位**：最新的新闻筛选工作流被埋在「系统管理 → 证据与文本」，高频的「个股研究」藏在「研究跟踪」二级页签；
- **第一代残留**：个股页并存 4 套不同时代评分与 `scope_missing`；回测页残留 Tushare 抓事实/补数按钮与已下线的 `BACKTEST_A` 提示；领域配置残留旧行情/财务补齐按钮；市场发现将 QDC 东财与旧 Choice 扫描硬叠一页；
- **模块孤岛**：工作台、市场发现、领域图谱、个股、新闻、回测、单 Agent 各自为战，缺少“发现 → 验证 → 复盘 → 沉淀”的一键流转。

### 1.2 分包总览与交付终态（`v2.3-product-closure`）

| 包号 | 核心主题 | 交付终态摘要 | 依赖前置 |
|---|---|---|---|
| **包 P0** | **单 Agent 实验室方案 A 闭环** | 主后端受控桥接 `.venv` 运行时；前端补齐「+ 新建研究」、多轮提问 Composer、阶段状态流与「人工结项」按钮；严守人工审阅计划后才进无网 Docker 红线 | `v2.2-ui-productized` |
| **包 P1** | **今日工作台瘦身 + 图谱工作台翻新** | 工作台合并重复新闻，浓缩为 Top 5 信号胶囊 + 右侧滑出抽屉 + 下半区 `FluidTabs` 收口；图谱工作台升级玻璃态顶栏、3D/2D/子图切换、`react-resizable-panels` 可拖拽三栏与 `MagicCard` 详情 | 包 P0（预留深链） |
| **包 P2** | **第一代包袱清扫 + 回测进阶升级** | 个股研究提为直达一级入口并收口为 `stock_fact_rule_v3` 主轴；领域配置以 QDC 只读覆盖核验替换旧补数按钮；回测清除 Tushare/宇宙残留，升级 `lightweight-charts` v5 三合一净值图 + 板块/规则选篮子 + 周/月定期调仓 | 包 P1 |
| **包 P3** | **新闻情报中心独立化 + 运维瘦身与槽位体检** | 新闻情报从系统管理独立为 `?view=news` 业务入口，支持收件箱筛选与勾选 1–5 篇手动触发盘后轻导航（显式费用确认）；系统管理聚焦 QDC 运维并新增脱敏 LLM 槽位健康度看板 | 包 P1 |
| **包 P4** | **市场发现全面 QDC 东财化** | 基于 `qdc_market.sqlite` 东财 1,094 板块 + 主力资金实现纯 QDC 原生板块强弱/资金轮动雷达与候选创建；将旧 Choice 扫描与参数对比折叠收进可选源诊断区 | 包 P2 |
| **包 P5** | **全站研究动作总线 + Obsidian 卡片 + 总验收打标** | 6 大业务面统一挂载「送入单 Agent / 导入回测 / 定位图谱 / 复制 Obsidian 卡片」动作条；`Ctrl+K` 全面升级；10 视图 × 2 主题总验收与 `v2.3-product-closure` 打标 | 包 P0–P4 |

### 1.3 全包绝对红线（不可违背）

1. **隔离与零污染红线**：
   - 严禁读取、打印或修改 `.env` 密钥（LLM 槽位健康度看板**只能返回脱敏槽位号与状态**，绝不返回任何密钥前缀或明文）；
   - 严禁向 `D:\数据\QDCData`、`data/serendipity_v2.db` 及 D 盘正式双库（`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）写入测试数据或执行 `DROP TABLE`；所有写操作验收一律在 `_tmp/p<N>/` 副本执行，提交前彻底删净；
   - 严禁后端代码写入 `D:\个人知识库`（特别是 `private`）；Obsidian 卡片功能仅提供剪贴板 Markdown 复制与本地 `live_chart.py` 片段，不触碰个人主库文件。
2. **安全执行与费用控制红线**：
   - 自动后台调度保持关闭（`scheduler_runtime_v2.enabled=False`）；
   - **单 Agent 审批计算铁律**：方案 A 桥接 `.venv` 仅负责发起对话与修订计划，**正式 Docker 计算必须由用户在前端显式审阅 `submit_plan` 并勾选 `approved=True & start=True` 后方可启动**；
   - **付费 LLM 零偷跑**：单 Agent 新建/追问与新闻情报手动轻导航均需用户主动操作并显式提示“将调用外部模型”；全站动作总线预填单 Agent 问题时**严禁自动点击发送**；全部自动化测试与隔离浏览器验收必须保持 `llm_calls=0`（mock 桥接/执行器）。
3. **封存隔离与口径红线**：
   - 封存多 Agent 源码（`research_lab/` 非 `single_agent*`、`api/research_*`、`tests/sealed_multi_agent/`、`pages/Research*.tsx`）保持 **0 删除、默认 0 导入（`SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0`）**；
   - 严格遵守 [ADR-01](../04-decisions-and-glossary.md)（三时间分离）、[ADR-02](../04-decisions-and-glossary.md)（局部缺失不填 0；东财 `expected_member_count=NULL`、`member_ranking_ready=False`）与 [ADR-14](../04-decisions-and-glossary.md)（新闻盘中 `intraday_strict=True` 仍硬阻断，盘后显式标 `intraday_usable=False`）；
   - 严禁使用已弃用的 `datetime.utcnow()`（统一 `datetime.now(timezone.utc)`）。
4. **前端架构与性能红线**：
   - 生产构建主包 `dist/assets/index-*.js` 必须始终 **`< 500 KB`**；`lightweight-charts`、`echarts`、`GraphCanvas` 保持独立懒加载；
   - 保持 `api/client.ts` 与 `styles.css` 为薄出口，`DataSourcesPanel` 强类型无 `: any`，进入系统管理页保持 `non-GET=0`；
   - 100% 保留既有 URL 查询参数向后兼容（如 `?view=research&section=profile`、`?view=admin`、`?tool=visual-workbench`、`?tool=research-lab`）以及每日简报日期不吞键不回弹、越界局部降级契约。

---

## 二、人工授权关口（FP1 – FP3）

| 关口 | 涉及包 | 需用户明确确认事项 | 默认安全行为（未获批时） |
|---|---|---|---|
| **FP1 · 单 Agent 真实 LLM 联调冒烟** | P0 | 是否在隔离会话目录下发起 1 次真实 DeepSeek 问答以端到端验证 `.venv` 子进程桥接（仅问答/生成计划，不自动跑 Docker） | 全程使用 mock 子进程验证前后端闭环（`llm_calls=0`） |
| **FP2 · 新闻情报手动轻导航真模型冒烟** | P3 | 是否在隔离副本库勾选 1 篇 `imai_news` 实跑真模型轻导航（单篇实耗约 ¥1，仅槽位 1 健康时） | 全程使用 mock 执行器验证勾选、确认弹窗、幂等与结果刷新（`llm_calls=0`） |
| **FP3 · 正式双库只读复验与新里程碑打标** | P5 | 收口完成隔离 10 视图 × 2 主题总验收后，按需在正式 `8703/5173` 做只读目视复验（0 写库）并打 `v2.3-product-closure` 标签 | 所有含写操作验收均在 `_tmp/p<N>/` 副本库完成 |

---

## 三、分包施工细则（包 P0 – 包 P5）

> **执行纪律**：严格按 **P0 → P1 → P2 → P3 → P4 → P5** 顺序推进；每包必须完成「后端 `pytest -m core`（`--basetemp ../../_tmp/pytest-p<N>`）+ 前端 `tsc -b && vite build`（主包 `<500 KB`）+ 隔离双库浏览器实显验证 + 清理 `_tmp/` + 单笔原子 Git 提交」后，方可进入下一包。

---

### 包 P0 · 单 Agent 实验室方案 A 全闭环（主后端受控桥接 `.venv` + 新建会话 + 多轮提问 + 人工结项）

**目标**：让用户无需切命令行或第二端口，直接在主前端 `/?tool=research-lab` 完成「新建研究命题 → 多轮对话迭代 → 审阅 `submit_plan` → 勾选批准无网 Docker 计算 → 查看/下载不可变成果 → 人工结项」完整闭环。

**目标改造与新增文件**：
- 后端新增：`v2/backend/app/research_lab/single_agent_bridge.py`、`v2/backend/tests/core/test_single_agent_bridge_p0.py`
- 后端修改：`v2/backend/app/api/single_agent.py`
- 前端修改：`v2/frontend/src/api/singleAgent.ts`、`v2/frontend/src/pages/ResearchLab.tsx`、`v2/frontend/src/styles/research.css`（或对应模块样式）

**具体动作**：
1. **后端受控 `.venv` 桥接器（`single_agent_bridge.py`）**：
   - 探测独立 `.venv` Python 路径：优先读取 `SERENDIPITY_RESEARCH_VENV_PYTHON`，默认探测 `v2/backend/.venv/Scripts/python.exe`（及跨平台 `.venv/bin/python`）；校验文件存在且拒绝相对越界路径；
   - 实现进程级单任务互斥锁与异步后台工作线程（以 `subprocess.Popen` 执行 `[venv_python, "-m", "app.research_lab.single_agent", "--session", session_id, "--question-file" | "--message-file", tmp_prompt_path, "--model", model]`，工作目录 `v2/backend`，`stdin=DEVNULL`），将运行态（`idle` / `running` / `succeeded` / `failed`、开始时间、退出码、脱敏错误摘要，严禁泄露环境变量或密钥）落盘至会话目录 `turn_status.json`（原子写入）；
   - 新建会话 ID 严格校验 `^[A-Za-z0-9][A-Za-z0-9-]{2,63}$`（未提供时自动生成可读 slug，如 `lab-YYYYMMDD-HHMMSS-<short>`），拒绝覆盖已存在会话目录；
   - 实现 `close_session(directory, note)`：显式写入 `closure.json`（含 `closed=True`、`closed_at` UTC ISO 时间、`note`），并与 `_session_summary()` 对齐使前端正确读取 `closed` 状态（绝不篡改既有 `plan.json` / `execution-*.json` / `outputs/` 不可变成果）。
2. **后端 REST 接口扩展（`v2/backend/app/api/single_agent.py`）**：
   - `GET /api/v2/single-agent/runtime-status`：只读返回 `.venv` 路径存在性（不暴露敏感环境）、是否有活跃研究轮次（`active_session_id`）、支持模型选项（`deepseek-flash` / `deepseek-v4-pro`）；
   - `POST /api/v2/single-agent/sessions`：请求体 `{ session_id?, question, model?, context_meta? }`（要求 `confirm_paid_llm: true` 显式确认）；当存在运行中轮次返回 `409`，当 `.venv` 缺失返回 `503`；成功立即返回 `202` 与 `session_id` 及初始 `turn_status`；
   - `POST /api/v2/single-agent/sessions/{session_id}/messages`：请求体 `{ text, model?, confirm_paid_llm: true }`，校验会话存在且 `closed != true`，后台触发追问轮次并返回 `202`；
   - `GET /api/v2/single-agent/sessions/{session_id}/turn-status`：只读轮询当前轮次进度（前端轮询至 `succeeded`/`failed` 后刷新会话详情）；
   - `POST /api/v2/single-agent/sessions/{session_id}/close`：请求体 `{ confirmed: true, note? }`，人工结项后阻止继续发消息，保留全量只读历史与成果下载。
3. **前端交互闭环（`ResearchLab.tsx` + `singleAgent.ts`）**：
   - 左栏顶部新增 **「+ 新建研究」** 高亮按钮（`ShimmerButton`）与 `.venv` 运行态胶囊徽标；
   - 「新建研究」视图提供命题标题/研究问题描述框、模型档位选择器、3 个可点击的量化研究示例模板（如“验证某板块缩量回踩胜率”“核查 600519 除权前后成交额变化”），并解析 URL 预填参数 `prefill_title` / `prefill_prompt` / `prefill_source`（**仅预填输入框，严禁自动提交**）；
   - 已有未结项会话底部新增 **多轮研究对话 Composer**：支持 `Ctrl+Enter` 发送，按钮旁明确标示「将调用外部模型」提示；提交后自动切换 `ThinkingOrbs` 呼吸态并轮询 `turn-status`，结束后通过 `sonner` 提示并自动刷新正文、计划审批卡与成果列表；
   - 会话顶栏新增 **「人工结项」** 按钮（带二次确认弹窗），已结项会话置灰输入框并显示结项时间与备注；
   - 保留原有 `submit_plan` 审批卡与 `approved=True & start=True` 启动正式 Docker 计算流程不变。

**通过判据**：
- `tests/core/test_single_agent_bridge_p0.py` 全绿（覆盖：新建/追问参数校验、路径穿越防护、并发 `409` 互斥、`.venv` 缺失 `503`、mock 子进程成功/失败落盘 `turn_status.json`、人工结项阻断后续发言、未确认 `confirm_paid_llm` 拒收、未导入封存多 Agent 模块、`0` 付费 LLM 调用）；
- `pytest -m core` 全绿 `< 30s`；前端 `tsc -b && vite build` 零错且主包 `< 500 KB`；
- 隔离浏览器实显 `/?tool=research-lab`：新建研究面板、模板填充、URL 参数预填（不自动发送）、多轮 Composer、结项状态与双主题对比度全部正常，0 封存多 Agent 路由调用，0 控制台错误；
- 独立提交：`feat(p0): close Single-Agent Lab interactive loop via controlled .venv bridge`。

---

### 包 P1 · 今日工作台瘦身重构 + 图谱工作台产品化翻新

**目标**：让每日首屏回归“30 秒决策驾驶舱”的高效节奏，同时将漏改的「图谱工作台」拉齐至全站统一的产品级终端水准。

**目标改造文件**：
- 工作台：`v2/frontend/src/features/workspace/{WorkspacePage,DailyBriefView,WorkspacePanels}.tsx`、`v2/frontend/src/components/{DailyResearchBriefPanel,DailyBriefTextEvidence}.tsx`、`v2/frontend/src/components/ui/SlideOverDrawer.tsx`（新增通用侧滑抽屉原语）、`v2/frontend/src/styles/workspace.css`
- 图谱工作台：`v2/frontend/src/pages/VisualWorkbench.tsx`、`v2/frontend/src/components/GraphCanvas.tsx`（仅做主题/HUD/聚焦适配，保持独立懒加载）、`v2/frontend/src/styles/domain.css`（或独立图谱样式模块）

**具体动作**：
1. **新增通用 `SlideOverDrawer` UI 原语（`components/ui/SlideOverDrawer.tsx`）**：
   - 基于 `motion/react` 实现右侧平滑滑出抽屉（支持 `Esc` 键关闭、遮罩点击关闭、`prefers-reduced-motion` 降级、双主题磨砂玻璃背景与内部独立滚动）。
2. **今日工作台瘦身（3 层信息架构）**：
   - **消除重复新闻展示**：从 `DailyBriefTextEvidence.tsx` 移除平铺的 `<SharedImpactList />`，并在 `WorkspacePage.tsx` 的 `publicMarketZone` 移除重复平铺的 `<SharedMarketImpacts />`，将「标准对象影响明细」与「共享宏观/市场影响」统一收拢至**文本溯源抽屉**；
   - **首屏浓缩信号条**：`DailyBriefTextEvidence.tsx` 在工作台主画布只渲染紧凑头部 + **Top 3–5 条去重高信号 Citations 胶囊**（悬停展示原文摘录、`available_date`、`intraday_usable=False` 与「仅日级/盘后研究口径，不用于盘中时序」）+ **「查看全部新闻与宏观影响（N 条）」** 按钮（点击打开 `SlideOverDrawer` 展示完整 `NavigationImpactList` + `SharedImpactList` + 跳转新闻情报中心入口）；
   - **下半区 `FluidTabs` 收口**：将 `DailyResearchBriefPanel.tsx` 中原本垂直拉长的四大块收进统一的 `FluidTabs` 切换区——`核心题材与动作`、`东财板块观察（20/100 行）`、`今日判断依据与评论`、`公共环境与快照`，避免工作台出现数千像素的长滚动；
   - **严守既有契约**：日期快捷切换与草稿输入 100% 保持不吞键不回弹、越界日期局部降级不崩页、刷新同版。
3. **图谱工作台产品化翻新（`/?tool=visual-workbench`）**：
   - **玻璃态顶栏**：与主站 `TerminalHeader` 视觉统一，包含返回主站按钮、领域胶囊选择器、节点实时检索框、`FluidTabs` 视图切换（**3D 力导向 / 2D 分层拓扑 / 聚焦子图**）、暗/亮主题切换、减弱动效开关与「沉浸全屏（折叠左右栏）」切换；
   - **可拖拽三栏工作台**：引入 `react-resizable-panels` 替换静态 `.wb-body`——左栏（对象类型/关系边筛选 + 对象树列表）、中栏（全高 3D/2D 画布 + 半透明悬浮 HUD：节点/边计数、重置视角、2D/3D 图例）、右栏（`MagicCard` 分段详情卡）；
   - **右侧 `MagicCard` 对象详情**：彻底替换原生 `<details>`，分为 4 个清晰模块——① 对象基础画像与所属领域/标的映射；② 上游输入 / 下游传导邻接列表（点击可飞跃聚焦到对应节点）；③ 关联新闻 Citations 胶囊与盘后口径标签；④ 快捷研究动作槽位（供 P5 动作总线挂载）；
   - **支持 URL 深链参数**：解析 `?tool=visual-workbench&domain_id=<id>&object_id=<oid>`，自动切换对应领域并选中聚焦指定标准对象。

**通过判据**：
- `tsc -b && vite build` 零错，主包 `index-*.js < 500 KB`，`GraphCanvas` 保持独立懒加载 chunk；
- 隔离浏览器双主题实显验收：
  - 工作台首屏无重复宏观影响列表、点击 Citations/展开按钮顺利滑出抽屉展示完整原文与盘后徽章、下半区 `FluidTabs` 四切页顺畅、`2026-12-08` ↔ `2026-12-07` ↔ `2025-01-02` 日期契约 0 回归；
  - 图谱工作台 `/?tool=visual-workbench`（含带 `domain_id` & `object_id` 深链）三栏拖拽顺滑、3D/2D/子图切换与双主题背景同步正常、右侧 `MagicCard` 详情清晰、0 控制台错误；
- 独立提交：`feat(p1): streamline Daily Brief workspace with drawer and productize Visual Workbench`。

---

### 包 P2 · 第一代残留清扫（个股研究收口 + 领域配置 QDC 校验 + 回测交互图与规则/周期调仓）

**目标**：清除停留在早年 Tushare/Choice/宇宙快照时代的过时前端控件与概念，将个股研究提为高频直达入口，并把静态回测升级为贴合 QDC 底座的专业快速复盘器。

**目标改造文件**：
- 后端修改：`v2/backend/app/backtests/{static_executor,readiness}.py`、`v2/backend/app/api/backtests.py`、`v2/backend/app/api/domains.py`（追加 QDC 只读覆盖摘要字段或轻接口）
- 后端新增：`v2/backend/tests/core/test_backtest_rebalance_and_basket_p2.py`
- 前端修改：`v2/frontend/src/features/shell/{navigation,TerminalHeader}.tsx`、`v2/frontend/src/main.tsx`、`v2/frontend/src/features/research/{ResearchPage,StockPanel}.tsx`、`v2/frontend/src/features/domain/DomainPage.tsx`、`v2/frontend/src/components/{DomainConfigPanel,BacktestPanel}.tsx`、`v2/frontend/src/api/{backtests,domains}.ts`
- 前端新增：`v2/frontend/src/components/backtest/BacktestEquityChart.tsx`（独立懒加载 `lightweight-charts` v5 三合一交互净值图）

**具体动作**：
1. **个股研究提级与评分收口**：
   - 在主导航将 **「个股研究」** 提升为一级直达视图（`view="stock"`），与「研究跟踪（项目/结算/对比）」解耦，同时保持旧 URL `?view=research&section=profile|signals` 100% 兼容重定向/渲染；
   - 重构 `StockPanel.tsx`：以 **`stock_fact_rule_v3`（TradingView K 线 + 3D 五维雷达 + QDC 5 域原生事实 + 标准对象新闻影响）** 为唯一视觉主轴；移除顶部过时的 `宇宙作用域 scope_missing` 标签与重复的旧因子总表，将遗留的 `评分解释（保存证据链）`、`研究适配分（L4）` 与 `交易可执行性（L5）` 统一收进底部默认闭合的「历史规则兼容参考」折叠卡，消除“一只股票四个打分打架”的认知割裂。
2. **领域配置清扫第一代补数按钮 & 联动图谱**：
   - 在 `DomainConfigPanel.tsx` 中移除第一代 `补齐个股行情`（`createStockDailyJob`）与 `补齐财务数据`（`createFinancialCoverageGapJob`）按钮块，替换为只读的 **「QDC 双库成分覆盖核验卡」**（只读查询当前领域映射 A 股在 `qdc_market.sqlite` 日线与最新财报的覆盖比例与缺失明细，0 写库、0 外部抓取）；
   - 在 `DomainPage.tsx` 领域监控与题材详情页顶栏增加 **「在图谱工作台打开本领域」** 直达按钮（跳转 `/?tool=visual-workbench&domain_id=...`）。
3. **回测复盘清扫残留 + 交互图表 + 板块/规则选篮子 + 周/月定期调仓**：
   - **清扫第一代残留（`BacktestPanel.tsx`）**：移除「抓取 Tushare `limit_list_d` 事实」块、移除「请先在数据源页面选择 `BACKTEST_A` 宇宙快照」过期报错提示、移除「从 Tushare 批量补齐日行情」块，执行约束下拉默认并聚焦 `a_share_fact_check_v2`（QDC 真实涨跌停/ST/停牌）与 `valuation_only`（移除前端 `v1` 遗留选项）；
   - **升级三合一交互净值图（`BacktestEquityChart.tsx`）**：用独立懒加载的 `lightweight-charts` v5 替换手写 `<svg polyline>`，同屏/联动展示 **策略净值曲线 + 基准曲线（`000300.XSHG` 等）+ 动态回撤曲线**，支持缩放、十字光标浮层与双主题自动切换；
   - **后端扩展（向后兼容旧静态回测契约）**：
     - 新增只读接口 `POST /api/v2/backtests/resolve-basket`：支持按 **东财板块代码（`board_code`）/ 领域题材（`domain_id` + `theme_id`）/ 可选 QDC 规则过滤（`pe_ttm_max`、`roe_min`、`main_net_ratio_min`、`exclude_st`）** 从 `qdc_market.sqlite` 实时解析截至 `entry_date` 的标的清单与剔除原因（严格只读、不造假、披露 `current_revision` 边界）；
     - 扩展 `StaticBacktestRequest` 与 `execute_static_backtest` 支持可选 `rebalance_frequency: Literal["buy_and_hold", "weekly", "monthly"] = "buy_and_hold"`：定期调仓日按目标等权计算换手，应用既定成本/滑点模型，并在 `a_share_fact_check_v2` 下真实校验调仓日涨停不可买、跌停/停牌不可卖（如实记录受阻订单，绝不虚构成交，绝不用未来数据）；
   - **前端整合**：在回测「运行」面板增加「快速导入篮子（手填代码 / 按东财板块 / 按领域题材 + 过滤条件）」折叠栏与「调仓频率（买入持有 / 每周再平衡 / 每月再平衡）」选择器，并支持 URL 参数预填标的与日期（供 P5 动作总线联动）。

**通过判据**：
- `tests/core/test_backtest_rebalance_and_basket_p2.py` 全绿（覆盖：`resolve-basket` 板块/题材/过滤与 ST 排除、`weekly`/`monthly` 定期调仓收益与换手计算、调仓日涨跌停/停牌拦截、与默认 `buy_and_hold` 完全向后兼容）；`pytest -m core` 全绿 `< 30s`；
- 前端 `tsc -b && vite build` 零错且主包 `< 500 KB`；
- 隔离副本库浏览器验收：一级导航直达「个股研究（`600519`）」清爽无 `scope_missing`/无多套打架分数；领域配置无旧 Tushare 补数按钮且显示 QDC 覆盖率；回测页无旧 Tushare/宇宙残留、通过东财板块一键导入篮子执行一次 `monthly` + `hfq` + `a_share_fact_check_v2` 回测、`lightweight-charts` 三合一曲线与 `Returns Calendar` 双主题正常；
- 独立提交：`feat(p2): remove legacy v1 remnants, promote Stock view, and upgrade Backtest with rebalance & interactive chart`。

---

### 包 P3 · 新闻情报中心独立化 + 手动精选轻导航 + 系统管理瘦身与 LLM 槽位健康度看板

**目标**：把新闻筛选工作流从系统管理解放为独立业务工作台，支持「免费盘后入库 → 人工扫标题勾选 1–5 篇重磅新闻 → 显式确认后精准跑轻导航」的低成本日常用法；同时让系统管理回归纯净的运维中枢并具备 LLM 槽位健康可视化。

**目标改造文件**：
- 后端修改：`v2/backend/app/api/news_policy.py`、`v2/backend/app/llm/workflow_routes.py`、`v2/backend/app/api/text_research.py`
- 后端新增：`v2/backend/app/news_policy/inbox_service.py`、`v2/backend/app/llm/slot_health.py`、`v2/backend/tests/core/test_news_inbox_and_slot_health_p3.py`
- 前端新增：`v2/frontend/src/features/news/NewsIntelligencePage.tsx`、`v2/frontend/src/components/news/NewsInboxPanel.tsx`、`v2/frontend/src/components/admin/LlmSlotHealthCard.tsx`
- 前端修改：`v2/frontend/src/features/shell/{navigation,TerminalHeader}.tsx`、`v2/frontend/src/main.tsx`、`v2/frontend/src/features/admin/{DataSourcesPanel,ResearchRoutesPanel}.tsx`、`v2/frontend/src/components/admin/AdminWorkspaceNav.tsx`、`v2/frontend/src/api/{news,admin}.ts`

**具体动作**：
1. **后端新闻收件箱与受控手动轻导航（`inbox_service.py` + `api/news_policy.py`）**：
   - `GET /api/v2/news-policy/inbox`：只读分页查询已入库新闻（支持按 `available_date` / `source_id` / `keyword` / `status=all|pending|navigated|blocked` 筛选），返回 `news_id`、标题、来源、时间字段（`published_at` / `available_date` / `intraday_usable` / `time_scope_notice`）、是否已完成轻导航及命中的标准对象数量；
   - `POST /api/v2/news-policy/manual-navigate`：接收 `{ news_ids: list[str] (1..5), mode: Literal["eod_research"] = "eod_research", confirm_paid_llm: bool }`；
     - 严格守卫：`confirm_paid_llm` 不为 `True` 直接返回 `403`；单次超过 `5` 篇返回 `422` 防止误点刷爆额度；强制走 `mode="eod_research"` 且仅允许有有效 `available_date` 的记录（**盘中 `intraday_strict=True` 继续绝对硬阻断，0 泄漏**）；复用现有幂等缓存机制，已处理篇目严格 0 新 LLM 调用；支持进程互斥防并发重复触发。
2. **后端脱敏 LLM 槽位健康度观测（`slot_health.py` + `api/text_research.py`）**：
   - 汇总当前配置的模型提供商与编号槽位（如 `deepseek #1`, `deepseek #2`, `qwen #1`, `volcengine_ark #1`）——**严禁读取后输出任何 API Key 原文或部分字符**，仅输出 `{ provider, slot_index, env_key_name, configured: bool, health_status: "healthy"|"quota_exhausted_402"|"auth_forbidden_403"|"rate_limited_429"|"error"|"unverified", last_checked_at, recent_calls_7d, recent_errors_7d }`；
   - 结合已有本地 LLM 观测/运行记录与内存态 402 禁用标记（联动包 D0 的 `DeepSeekScreeningClient.disabled`），暴露于 `GET /api/v2/text-research/workflow-routes`（向后兼容追加 `slot_health` 字段）及只读 `GET /api/v2/text-research/slot-health`。
3. **前端「新闻情报」独立业务页（`?view=news`）**：
   - 主导航新增一级入口 **「新闻情报」**，内设 3 个 `FluidTabs` 子页签：
     1. **「情报收件箱 & 精选触发」**（`NewsInboxPanel.tsx`）：展示每日免费 `qdc_eod_update` 入库的 `imai_news` 等新闻列表，支持来源/关键词/状态筛选与多选勾选（上限 5 篇）；点击 **「对已选 N 篇执行盘后轻导航」** 弹出明确确认弹窗（展示篇数、盘后口径 `intraday_usable=False`、预估参考费用与幂等说明），确认后触发并实时刷新对象影响统计；
     2. **「对象影响与传导」**：复用并产品化 `StandardEvidencePanel`，按领域/全局浏览已生成的对象影响与宏观共享；
     3. **「处理记录与按需精读」**：复用 `StandardProcessingRecords` 与按需 Qwen 精读问答（`/api/v2/text-research/ask`）。
4. **系统管理瘦身与槽位健康看板（`AdminWorkspaceNav.tsx` + `ResearchRoutesPanel.tsx`）**：
   - 在「任务路由」页顶部渲染 `LlmSlotHealthCard`：一眼看到 DeepSeek 槽位 #1/#2、Qwen、方舟等槽位状态，402/403 槽位红色告警提示用户在 `.env` 清理或充值（不暴露任何密钥）；
   - 重组管理侧栏分组：核心主组仅留 **「运行与闭环（QDC 水位 + 盘后更新）」「任务路由与槽位体检」「数据只读浏览」**；将旧的「全市场板块（Choice）」「口径对照」「海外事实」统一收归底部默认折叠的 **「历史 / 可选源诊断」** 分组，并在原「证据与文本」位置提供一键前往「新闻情报中心」入口，保持 `DataSourcesPanel` 强类型无 `: any` 与进入管理页 `non-GET=0`。

**通过判据**：
- `tests/core/test_news_inbox_and_slot_health_p3.py` 全绿（覆盖：收件箱分页与盘后口径字段、`manual-navigate` 拒绝未确认 `confirm_paid_llm`、超过 5 篇 `422`、盘中 0 泄漏、mock 轻导航幂等 0 重复调用、`slot_health` 零密钥明文泄露断言）；`pytest -m core` 全绿 `< 30s`；
- 前端 `tsc -b && vite build` 零错且主包 `< 500 KB`；
- 隔离副本库浏览器验收：`?view=news` 收件箱筛选、勾选 2 篇弹出确认框（不触发真实付费，或 mock 验证完整态）、对象影响与处理记录三页签正常；`?view=admin` 进入 `non-GET=0`、槽位健康卡正常显示且 0 密钥泄露、旧 Choice/海外诊断已整洁折叠；
- 独立提交：`feat(p3): launch standalone News Intelligence view, manual selective navigation, and LLM slot health board`。

---

### 包 P4 · 市场发现全面 QDC 东财化（1,094 板块原生异动 & 资金轮动雷达）

**目标**：让「市场发现」彻底切换为以 `qdc_market.sqlite` 东财 1,094 板块 + 全市场主力资金为核心的一等发现引擎，解决新旧两代面板并列打架的割裂感。

**目标改造文件**：
- 后端新增：`v2/backend/app/platform_data/queries/sector_rotation.py`、`v2/backend/tests/core/test_qdc_sector_rotation_p4.py`
- 后端修改：`v2/backend/app/platform_data/query_facade.py`、`v2/backend/app/api/market_discovery.py`、`v2/backend/app/market_discovery/candidates.py`（支持直接基于 QDC 东财板块快照创建反向发现候选）
- 前端新增：`v2/frontend/src/components/discovery/SectorRotationHeatmap.tsx`
- 前端修改：`v2/frontend/src/components/{MarketDiscoveryPanel,discovery/EastmoneySectorWorkbench}.tsx`、`v2/frontend/src/api/market.ts`

**具体动作**：
1. **后端纯 QDC 原生板块异动与资金轮动聚合（`sector_rotation.py` + `api/market_discovery.py`）**：
   - 新增只读接口 `GET /api/v2/market-discovery/qdc-sector-rotation?trade_date=YYYY-MM-DD&sector_type=all|industry|concept&limit=100`：
     - 纯读取 D 盘 `qdc_market.sqlite`（`board_daily` + `board_member` + `stock_daily` + `stock_mainflow` + `index_daily` `000300.XSHG`），**0 外部请求，目标响应 `< 500 ms`**；
     - 对每个东财板块输出：当日涨跌幅、近 5D/10D/20D 区间涨幅及相对沪深 300 超额强弱、已观测成员上涨占比（扩散度）、已观测成员当日/近 5 日主力净流入额（元口径）与净流入占比、Top 3 领涨成员股；
     - 严格遵守 **ADR-02**：显式返回 `expected_member_count: None`、`member_ranking_ready: False`、`observation_scope_note: "仅基于已观测成员统计，完整分母未核验"`；
   - 扩展 `POST /api/v2/market-discovery/candidates`（或新增 `POST /api/v2/market-discovery/qdc-candidates`）：允许用户从任意 QDC 东财板块（含多选联合板块）直接生成 `candidate_theme` / `candidate_domain` 候选草稿并无缝进入「候选协同 → 领域配置向导」，摆脱 Choice 源前置依赖。
2. **前端市场发现重构（`MarketDiscoveryPanel.tsx` + `SectorRotationHeatmap.tsx`）**：
   - 异动雷达主区域升级为 3 视图 `FluidTabs`（均 100% 由 QDC 东财 1,094 板块驱动）：
     1. **「Treemap 热力 + 拖拽分栏」**（保留并强化 U2 成果，右侧成员表新增主力净流入列）；
     2. **「资金轮动矩阵」**（`SectorRotationHeatmap.tsx`）：展示多周期强弱（1D/5D/10D/20D）× 主力净流入扩散度的可视化排行/热力矩阵，直观识别持续领涨与资金加速流入板块；
     3. **「一键建候选」**：支持在东财板块行/详情卡上勾选 1–3 个关联板块直接点击 **「生成反向发现候选」** 并跳至「候选协同」审阅建域；
   - 将旧版「Choice 可选源就绪检查 / Choice 异动扫描 / 历史参数对比」整体收拢至页面底部默认闭合的 `<details>` 折叠区（标题：`可选源（Choice）扫描与历史参数对比（低频诊断）`），清爽彻底解决页面双轨打架。

**通过判据**：
- `tests/core/test_qdc_sector_rotation_p4.py` 全绿（覆盖：1D/5D/10D/20D 超额计算、主力资金聚合、局部缺失不填 0、`expected_member_count=None` 与 `member_ranking_ready=False` 契约、QDC 东财板块生成反向发现候选闭环）；实测 D 盘 `qdc_market.sqlite` 单日全板块轮动查询 `< 500 ms`；`pytest -m core` 全绿 `< 30s`；
- 前端 `tsc -b && vite build` 零错且主包 `< 500 KB`；
- 隔离副本库浏览器验收：`?view=discovery` 默认全 QDC 东财一等呈现（0 Choice 噪音）、Treemap 与资金轮动矩阵切换流畅、在隔离库实点 1 次东财板块「生成候选」并出现在「候选协同」列表、双主题正常；
- 独立提交：`feat(p4): make QDC Eastmoney 1,094 sectors first-class rotation & candidate discovery engine`。

---

### 包 P5 · 全站“研究动作总线”、Obsidian 卡片导出与 `v2.3-product-closure` 总验收打标

**目标**：把分散的强模块拧成一条丝滑的投研闭环，打通「发现 → 图谱 → 新闻 → 验证（单 Agent / 回测）→ 沉淀（Obsidian 卡片）」，并完成全站 10 视图 × 2 主题最终验收与打标。

**目标改造文件**：
- 前端新增：`v2/frontend/src/features/shell/researchActionBus.ts`、`v2/frontend/src/components/ui/ResearchActionBar.tsx`、`v2/frontend/src/utils/obsidianCard.ts`
- 前端修改：`v2/frontend/src/components/ui/CommandPalette.tsx`、`v2/frontend/src/components/DailyResearchBriefPanel.tsx`、`v2/frontend/src/components/discovery/EastmoneySectorWorkbench.tsx`、`v2/frontend/src/features/domain/DomainPage.tsx`、`v2/frontend/src/pages/VisualWorkbench.tsx`、`v2/frontend/src/features/research/StockPanel.tsx`、`v2/frontend/src/components/news/NewsInboxPanel.tsx`
- 文档更新：`v2/docs/handbook/02-data-layer-and-apis.md`（仅追加 P0/P2/P3/P4 新增接口契约）、`v2/docs/handbook/05-status-and-gaps.md`（写入 P0–P5 逐包收口台账）

**具体动作**：
1. **全站研究动作总线（`researchActionBus.ts` + `ResearchActionBar.tsx`）**：
   - 定义统一上下文载荷 `ResearchActionPayload`（`kind: "stock" | "sector" | "theme" | "object" | "news"`, `id`, `title`, `domainId?`, `symbols?`, `tradeDate?`, `summary?`, `citations?`）；
   - 提供 4 个标准动作：
     1. **「送入单 Agent 验证」**：生成结构化中文研究提示词草稿（含对象、日期、事实摘要与核查方向），跳转 `/?tool=research-lab&prefill_title=...&prefill_prompt=...`（**仅预填输入框，绝不自动提交付费 LLM**）；
     2. **「导入回测篮子」**：跳转 `/?view=backtest&section=run&symbols=...&board_code=...&entry_date=...`，自动填入对应标的或板块篮子；
     3. **「定位到图谱」**：跳转 `/?tool=visual-workbench&domain_id=...&object_id=...`；
     4. **「复制 Obsidian 研究卡片」**（`obsidianCard.ts`）：在浏览器端纯本地生成标准 Markdown 卡片（含 Frontmatter、三时间口径 `trade_date` / `platform_updated_at` / `time_mode`、核心事实要点、来源引用及可选 `live_chart.py` 动态图嵌入代码），一键复制至剪贴板并弹出 `sonner` 提示（**零自动写盘、零访问 `D:\个人知识库`**）。
   - 将 `<ResearchActionBar />` 以紧凑胶囊/菜单形式挂载至 **6 大业务面**：今日工作台头部题材/催化、市场发现东财板块详情、领域监控与题材详情、图谱工作台右侧 `MagicCard`、个股研究页顶栏、新闻情报条目详情。
2. **升级全局 `Ctrl+K` 命令面板（`CommandPalette.tsx`）**：
   - 同步收录全部一级视图（今日工作台、市场发现、领域研究、个股研究、新闻情报、研究跟踪、回测复盘、系统管理）与 2 大工具页（图谱工作台、单 Agent 实验室 + 「新建研究」快捷指令）。
3. **最终质量审计、文档同步与里程碑打标**：
   - 后端全量核心回归：`pytest -m core --basetemp ../../_tmp/pytest-p5`（覆盖原有 90 例 + P0/P2/P3/P4 新增用例，要求 100% 通过、`< 35s`、0 `utcnow()` 告警），并清理 `_tmp/pytest-p5`；
   - 前端生产构建：`tsc -b && vite build` 零报错，`index-*.js < 500 KB`，`vendor-lightweight-charts` / `vendor-echarts` / `GraphCanvas` 保持独立懒加载；
   - 隔离双库镜像真机浏览器完成 **10 视图 × 2 主题（暗夜 + 浅色）** 总复验 + 动作总线 4 条跨页联动实测（0 控制台错误、0 404/5xx、0 外部行情请求、0 封存多 Agent 路由、0 自动 LLM 调用）；
   - 核验 `D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite` 与 `data/serendipity_v2.db` 字节/完整性零损伤，清理全部 `_tmp/p*`；
   - 同步更新 `v2/docs/handbook/02-data-layer-and-apis.md` 与 `v2/docs/handbook/05-status-and-gaps.md`，全量校验 `v2/docs/handbook/` 内链 0 失效；
   - 提交 `chore(p5): wire cross-module Research Action Bus, Obsidian card copy, and close out P0-P5` 并打附注标签 **`v2.3-product-closure`**。

**通过判据**：
- `pytest -m core` 全绿 `< 35s`；`tsc -b && vite build` 零错且主包 `< 500 KB`；
- 隔离双库 10 视图 × 2 主题 + 4 条跨模块动作联动全部实测通过；
- 三库完整性与 `handbook/` 全内链 0 失效，工作树干净，标签 `v2.3-product-closure` 已建立。

---

## 四、通用验证、留证与回滚规范

1. **四级证据严禁混记**：
   - 严格区分 `静态核验（AST / tsc -b）`、`离线单测（pytest -m core）`、`隔离实数与浏览器验收（_tmp/p<N>/ 副本）` 与 `正式 8703/5173 运行`。
2. **Windows 沙箱与环境纪律（遵 [AGENTS.md](../../../../AGENTS.md)）**：
   - 不在 Windows 沙箱内运行阻塞 `socketpair` 的 FastAPI `TestClient`，HTTP/浏览器验收使用隔离本地进程；
   - `pytest` 始终指定 `--basetemp ../../_tmp/pytest-<tag>` 并在提交前删除。
3. **原子提交与随时回滚**：
   - P0–P5 严格一包一提交（`feat(p0)` … `chore(p5)`），每包均独立可 `git revert`，紧急情况下可秒级退回 **`v2.2-ui-productized`** 黄金基线（且不触碰既有黄金标签 `v2.0-qdc-unified`、`v2.1-slim-clean`、`v2.2-ui-productized`）。
4. **文档防腐化**：
   - 所有逐包测试数、构建体积、实测耗时与 commit hash 一律写入 [05-status-and-gaps.md](../05-status-and-gaps.md)，绝不向本 SOP 追加日期日志。
