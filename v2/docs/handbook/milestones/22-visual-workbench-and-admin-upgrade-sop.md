# 22 · 第十二阶段施工 SOP：可视化图谱工作台 `rev=4` 升级与系统管理双库运维总控收官（包 `A0–A2` → `v2.13-workbench-admin-pro`）

> **文档角色**：第十二阶段「可视化图谱工作台与系统管理（M7 · `/?tool=visual-workbench` & `/?view=admin`）」精悍升级与收官 SOP（已获用户拍板：5 项能力全量打包 + 量化 `quant_lake/` PIT 面板刷新接入 `qdc_eod_update` 时设为**默认关闭、按需勾选**）。  
> **建立日期**：2026-12-21（基于 `v2.12-stock-research-pro` 源码、正式双库 `rev=4` 与 `qdc_market.sqlite` 实查）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与拍板边界

将 M7 从“停留在 `v2.3/v2.8` 的老透视层与旧目录运维台”全面对齐至 `v2.12` 最新全栈底座（**0 新增数据库表、0 新增 API 路由，纯向后兼容增强既有接口**）：

1. **图谱工作台（`/?tool=visual-workbench`）吃上 `rev=4` 边角色与 M2 业务纯度权重**：
   - `api/workbench.py:project_graph()` 保留并透传 `rev=4` 边上的 **`role_type / polarity / lag`** 及节点关联公司的 M2 **`exposure_weight / exposure_tier / domain_exposures`**（全程 `?mode=ro` + `PRAGMA query_only=ON`，`writes_performed=False`）；
   - 3D/2D 画布（`GraphCanvas.tsx`、`GraphCanvas2D.tsx`）新增着色模式切换：**「按边类型（默认）」↔「按传导角色与正负极性」**（需求拉动绿 `+1` / 成本挤压橙红 `-1` / 技术替代紫 `-1` / 瓶颈蓝 `+1` / 公司暴露金）；左树支持按 `role_type / polarity` 过滤并显示 `rev=4` 版本号；右栏 `MagicCard` 完整展示边角色、时滞与公司业务纯度。
2. **系统管理「盘后一键更新工作台（`QdcWatermarkPanel.tsx`）」对齐全站 5 步总控**：
   - `platform_data/eod_update.py` 的 `QdcEodUpdateSettings` 新增 **`include_quant_pit_refresh: bool = False`（默认关闭、按需勾选，`llm_calls=0`）**，并在 `GET /api/v2/scheduler/qdc-watermarks` 中附带只读 `quant_lake_status`（PIT 列式湖分区水位）；
   - 前端 `QdcWatermarkPanel.tsx` 同步升级展示 **QDC 9 域行情同步 → 领域快照刷新回执 → `imai_news` 四桶清洗统计 → 简报校验 →（可选勾选）量化 PIT 面板刷新** 的完整流光进度与水位总览（严格 `llm_calls=0`）。
3. **只读数据浏览器（`api/data_browser.py` + `DataBrowserPanel`）升级为真·双库浏览器**：
   - 解决现行 `data_browser.py` 默认目录全指向 `0` 行旧表（`stock_daily_v2` 等）的问题：支持 `db_target: 'market' | 'app'` 切换（强制 `?mode=ro` + `PRAGMA query_only=ON`），覆盖 **`qdc_market.sqlite` 9 域真实行情/参考表**（`instrument_identity`、`stock_daily`、`stock_valuation_daily`、`stock_mainflow_daily`、`stock_financial_indicator`、`index_daily`、`board_member`、`stock_limit_status`、`stock_st_status`）与 **`serendipity_app.sqlite` 全部最新活跃核心表**（`matching_network_snapshot_v2`、`standard_object_v2`、`domain_node_binding_v2`、`theme_score_snapshot_v2`、`user_watchlist_item_v1`、`news_policy_raw_v2`、`news_navigation_job_v2`、`research_event_v2`、`backtest_run_v2` 及核心 `quant_*` 表）。
4. **LLM 槽位健康与任务路由总览 + 残余旧宇宙诊断清债**：
   - `app/llm/slot_health.py` 与 `LlmSlotHealthCard.tsx` 补齐脱敏「**全站核心 LLM 任务生效槽位与费用门禁一览**」（建域/建图/边补标 DeepSeek 单槽无 fallback、新闻筛选 DeepSeek、按需精读 Qwen 默认、研究复盘/量化副驾等，严守零密钥泄露）；
   - 清理管理页 `AdminQualityContextBar.tsx`、`HistoricalLinkageReplayResults.tsx` 中的残余旧宇宙兼容提示，消除 `api/scheduler.py` 在旧宇宙表为空时的无意义 `scope_missing` 诊断噪点。
5. **巨型单体拆解与 `main.tsx < 800` 行守线**：
   - 彻底拆解 **`1,067` 行 `VisualWorkbench.tsx`** 为 `WorkbenchToolbar.tsx`、`WorkbenchSidebar.tsx`、`WorkbenchInspector.tsx` 等模块化组件（`VisualWorkbench.tsx` 瘦身至薄编排页）；
   - 将 `main.tsx`（当前 `801` 行）瘦身压回 **`< 760` 行**，严守手册 `< 800` 行约定。

---

## 二、不可触碰的工程红线

1. **0 新增数据库表、0 新增 API 路由**：`v2/db/schema_app_core.sql` 维持 **`84`** 张核心表，永不执行 `DROP TABLE`；全站活跃 `/api/v2` 路由维持精确 **`323`** 条（纯向后兼容增强既有接口）；封存多 Agent 保持 `0` 导入 `0` 挂载。
2. **只读三库与零费用红线**：本程全程 **`llm_calls=0`**，禁止向正式三库（`D:\数据\QDCData`、`data/serendipity_v2.db`、`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）写入任何数据；所有单测与真浏览器验收均在 `_tmp/<tag>/` 隔离副本执行并在提交前删净；进入 `/?view=admin` 严守 **`non-GET=0`**；自动后台调度保持关闭（`scheduler_runtime_v2.enabled=False`）。
3. **安全与隐私红线**：`slot_health.py` 与 `LlmSlotHealthCard.tsx` 绝不输出任何 API Key 值或前缀；`data_browser.py` 严格白名单表名 + `?mode=ro` + `PRAGMA query_only=ON`，绝不暴露 `.env` 或私有路径；严禁读取或打印 `.env`。
4. **代码与前端红线**：严禁 `datetime.utcnow()`；全部新增及修改前端文件 **`0 ': any'`**；主包 `index-*.js < 500 KB`、`main.tsx < 800` 行；除 `GraphCanvas.tsx` 既有 3D WebGL 画布外新增视觉组件 `0 <canvas>`；双主题与 `prefers-reduced-motion` 完整适配；不碰研究 `.venv`、`tmp_pdf2.txt`、`D:\个人知识库` 及既有 13 个黄金标签；不引入新 pip 或 npm 重型依赖。

---

## 三、分包施工蓝图（3 个原子包：`A0–A2`）

### 包 `A0` · 后端只读透视与双库运维升级（`0` 新增路由、`0` 新增表、`0` LLM）
- **关键改动**：
  1. **图谱工作台 `rev=4` 与纯度透传（`v2/backend/app/api/workbench.py`）**：
     - `project_graph()` 边投影补充可选字段 `role_type`、`polarity`、`lag`（旧边缺省返回 `None`，100% 兼容历史冻结 `run_key` 回放）；
     - 节点投影补充只读 M2 映射信息 `exposure_weight`、`exposure_tier`、`domain_exposures`（从 `config/chains/*.json` 只读读取，严格保持 `writes_performed=False`）。
  2. **盘后一键更新扩展量化 PIT 可选步骤与水位（`v2/backend/app/platform_data/eod_update.py` + `api/scheduler.py`）**：
     - `QdcEodUpdateSettings` 新增 `include_quant_pit_refresh: bool = False`（默认关闭，`llm_calls=0`）；开启时安全调用量化 PIT 面板刷新并返回只读摘要；
     - `GET /api/v2/scheduler/qdc-watermarks` 附带只读 `quant_lake_status`（检查 `D:\数据\SerendipityDATAbase\quant_lake\` 或 env 配置目录的分区文件与最新年份，缺目录优雅降级）；
     - `api/scheduler.py` 消除空旧宇宙表导致的无意义 `scope_missing` 诊断噪点（回落 `qdc_native_all_a`）。
  3. **真·双库只读数据浏览器（`v2/backend/app/api/data_browser.py`）**：
     - `GET /api/v2/data-browser/catalog` 与 `GET /api/v2/data-browser/records` 新增 `db_target: Literal['app', 'market'] = 'app'`，强制以 `?mode=ro` + `PRAGMA query_only=ON` 只读查询；
     - 白名单目录补齐 **`qdc_market.sqlite` 9 域核心表**（`instrument_identity`、`stock_daily`、`stock_valuation_daily`、`stock_mainflow_daily`、`stock_financial_indicator`、`index_daily`、`board_member`、`stock_limit_status`、`stock_st_status`）与 **`serendipity_app.sqlite` 最新活跃核心表**（`matching_network_snapshot_v2`、`standard_object_v2`、`domain_node_binding_v2`、`theme_score_snapshot_v2`、`user_watchlist_item_v1`、`news_policy_raw_v2`、`news_navigation_job_v2`、`research_event_v2`、`backtest_run_v2`、`quant_factor_v1`、`quant_strategy_v1`、`quant_backtest_run_v1`、`quant_paper_portfolio_v1`），旧空表保留归入「历史兼容表」分组以免破坏既有测试。
  4. **脱敏任务路由总览（`v2/backend/app/llm/slot_health.py`）**：
     - `get_llm_slot_health()` 新增只读 `task_routing_summary` 数组（列出建域/建图/边补标、新闻筛选、按需精读、研究复盘、量化副驾等核心任务的生效主槽位、是否设 fallback、是否强制 `confirm_paid_llm=true` 门禁；严格零密钥值/前缀）。
  5. **核心单测（`v2/backend/tests/core/test_visual_workbench_and_admin_upgrade.py`）**：覆盖 `/workbench/graph` 透传 `rev=4` 边角色与纯度、`/data-browser/catalog|records` 双库 `?mode=ro` 切换与防注入白名单、`eod_update` 默认 `include_quant_pit_refresh=False` 与水位字段、`slot_health` `task_routing_summary` 零密钥核验。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由精确 `323` 条；`schema_app_core.sql = 84` 表；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `A1` · 前端升级：图谱工作台 `rev=4` 着色/拆解、双库数据浏览、盘后 5 步总控与 `main.tsx < 800L`
- **关键改动**：
  1. **拆解 `1,067` 行 `VisualWorkbench.tsx` + `rev=4` 角色着色与筛选**：
     - 将 `VisualWorkbench.tsx` 拆分为 `WorkbenchToolbar.tsx`、`WorkbenchSidebar.tsx`、`WorkbenchInspector.tsx` 模块化子组件（`VisualWorkbench.tsx` 瘦身至 `< 450` 行）；
     - `api/workbench.ts`、`GraphCanvas.tsx`、`GraphCanvas2D.tsx` 接入 `role_type / polarity / lag` 与 `exposure_weight`：顶栏新增着色模式切换 **「边类型」↔「传导角色/极性」**（`demand_pull/+1` 绿、`cost_input/-1` 橙红、`substitute/-1` 紫、`bottleneck/+1` 蓝、`company_exposure` 金）；左侧支持按 `role_type / polarity` 过滤边并展示图谱版本号（`rev=4`）；右侧 `MagicCard` 展示边角色/时滞徽章与关联公司业务纯度。
  2. **升级管理页盘后 5 步工作台（`QdcWatermarkPanel.tsx`）**：
     - 展示只读 `quant_lake` PIT 分区水位胶囊；
     - 「今日盘后一键更新」新增可选勾选框 **「同时刷新领域快照（默认开）」「同时导入清洗新闻（默认开）」「同时刷新量化 PIT 面板（默认关）」**，运行后分步展示 QDC 9 域同步、领域快照更新数、新闻四桶清洗统计、简报校验与可选 PIT 回执（全程 `llm_calls=0`）。
  3. **升级双库只读数据浏览器与槽位任务一览**：
     - 管理页数据浏览组件新增 **「行情参考库（`qdc_market`）」↔「业务应用库（`serendipity_app`）」** 双库切换胶囊，轻松浏览真实行情表与全部新核心表；
     - `LlmSlotHealthCard.tsx` 下方展示脱敏的「全站核心任务路由与费用门禁一览表」；
     - 清理 `AdminQualityContextBar.tsx`、`HistoricalLinkageReplayResults.tsx` 中的残余旧宇宙兼容提示。
  4. **`main.tsx` 瘦身守线**：将 `main.tsx`（当前 `801` 行）抽离零散辅助逻辑压回 **`< 760` 行**，保持全部 M7 文件 `0 ': any'`。
- **验收标准**：`npm run build` 零错、主包 `index-*.js < 500 KB`、`VisualWorkbench.tsx < 450` 行、`main.tsx < 800` 行、M7 全文件 `0 ': any'`。

---

### 包 `A2` · 全量回归、隔离双主题真浏览器总验收、34 份手册同步与打标 `v2.13-workbench-admin-pro`
- **验收步骤**：
  1. **后端核心回归与静态审计**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-a2`（跑完即删 `_tmp/pytest-a2`），核验全绿、`323` 活跃路由、`84` 核心表、`0` `datetime.utcnow()`、封存多 Agent `0` 加载。
  2. **前端构建与单体守线核验**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`VisualWorkbench.tsx < 450` 行、`main.tsx < 800` 行、M7 全文件 `0 ': any'`。
  3. **隔离双库 × 双主题真浏览器总验收**：复制双库至 `_tmp/m7-a2/` 起隔离端口（后端 `18766`、前端 `15216`，`SERENDIPITY_SKIP_DOTENV=1`，`llm_calls=0`），在 **`dark` 与 `light` 双主题**下逐项验收：
     - ① `/?tool=visual-workbench`：验证 `rev=4` 版本号显示、3D/2D 模式切换、「边类型 ↔ 传导角色/极性」着色切换、左树按 `role_type` 过滤、右栏 `MagicCard` 显示 `rev=4` 边角色/时滞与公司业务纯度，全程 `writes_performed=False`；
     - ② `/?view=admin`：验证进入管理页严格 **`non-GET=0`**、QDC 9 域 + `quant_lake` PIT 水位卡显示正常、「盘后一键更新」默认 `include_quant_pit_refresh` 未勾选、脱敏 `LlmSlotHealthCard` + 任务路由一览表渲染正常且零密钥泄露；
     - ③ 切入管理页「数据浏览」：验证「行情参考库（`qdc_market`）」与「业务应用库（`serendipity_app`）」双库切换并成功分页预览 `stock_daily` 与 `matching_network_snapshot_v2`；
     - ④ 全程 `0` 控制台错、`0` 意外 HTTP >= 400、`0` 写盘 `D:/个人知识库`；验完关停并删净 `_tmp/m7-a2/`。
  4. **三库只读核验、34 份手册同步与打标**：
     - 只读核验正式三库 0 写入（`serendipity_app.sqlite` `165` 表 `rev=4`、`quick_check=ok`、`qdc_market.sqlite` `21` 表 `quick_check=ok`、`data/serendipity_v2.db` `rev=3`）；
     - 按 `serendipity-handbook-sync` 同步 `00/02/04/05/06/modules/07-visual-and-admin.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v2.13-workbench-admin-pro` 至黄金标签清单），校验全套 **34 份**手册相对内链 `broken=0, abs_file=0`；
     - 按 `A0`、`A1`、`A2` 原子提交至 `main` 并打附注里程碑标签 **`v2.13-workbench-admin-pro`**。

---

## 四、建议 `/goal` 单程执行规划

| 程次 | 包含分包 | 核心交付物 | 验收闭环 |
| :--- | :--- | :--- | :--- |
| **单程全量** | **`A0` + `A1` + `A2`** | 图谱工作台 `rev=4` 角色着色/筛选/纯度透传与拆解 `1,067L` `VisualWorkbench.tsx` + 双库只读数据浏览器（`qdc_market` + `serendipity_app` 新核心表）+ 盘后 5 步总控（含默认关闭的量化 PIT 刷新勾选与水位）+ 脱敏槽位/任务门禁总览 + `main.tsx < 800L` + 隔离双主题总验收 + 34 份手册同步并打标 **`v2.13-workbench-admin-pro`** | `pytest -m core` 全绿 + `323` 路由不变 + `npm run build < 500 KB` + 双主题真浏览器验收（管理页 `non-GET=0`）+ 三库 0 写入核验 + 34 份手册 `broken=0` + 打标 |
