# 23 · 第十三阶段施工 SOP：Serendipity OS 一体化终端重塑、独门开箱因子与个人资产冷备（包 `O0–O3` → `v3.0-serendipity-os`）

> **文档角色**：第十三阶段「从多模块工作台跃迁为一体化投研操作系统（包 `O0–O3`）」全栈重构与验收 SOP（已获用户拍板：5 大认知主战区重组 + 0 功能删除 + 100% 旧 URL/代码兼容 + 3 项低摩擦全局辅助功能 + 5 个 Serendipity 独门开箱因子 + 个人数字资产一键冷备）。  
> **建立日期**：2026-12-21（基于 `v2.13-workbench-admin-pro` 源码、正式双库 `rev=4` 与 `quant_lake/pit_panels/` 多年历史扩展基准）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与架构蓝图

解决全部单模块升级完成后暴露出的“顶栏 11 个平级入口过载、工作台首屏信息过密、跨模块串联缺快捷直达、主客观独门图谱因子尚未开箱落地、个人长期资产缺少一键安全冷备”5 大系统级痛点：

1. **信息架构重塑：11 平级入口 → 「5 大认知主战区 + 顶部轻量工具区」（0 功能删除、100% 旧 URL 兼容）**：
   - **`1. 盘面总控`（`workspace`）**：合并原「今日工作台」+「市场发现」（顶部双切 `今日驾驶舱` / `板块发现雷达`，旧 `?view=discovery` 100% 兼容直达）；首屏减负为 **3 块核心卡片**（精简指挥条 + 左市场气候紧凑卡[温度计/HMM/9 宽基] + 右我的关注双卡[自选池 + 模拟盘/待结算]），将 8 风格、跨领域、东财 4 切片、海外宏观与 AI 短评整齐收敛至默认折叠手风琴；
   - **`2. 产业图谱`（`domain`）**：保留模式 A 三 Tab（`领域作战图 / 全局对象百科 / 领域配置与编辑`）+ 顶栏一键呼出全屏 `3D/2D 图谱工作台`（`?tool=visual-workbench` 兼容不变）；
   - **`3. 新闻情报`（`news`）**：保留 QDC 四桶收件箱 + 一站式右侧深读追问抽屉 + 懒加载未入图实体线索；
   - **`4. 个股验证`（`stock`）**：将原 M4 三个顶级入口整合为统一认知区（顶部 3 Tab：`个股尽调 / 假设账本 / 题材快检`，旧 `?view=research`、`?view=backtest`、`?view=research&section=profile|signals` 100% 兼容自动映射）；
   - **`5. 量化工作坊`（`quant`）**：保持 6 Tab 独立专业区，并内置 **5 个 Serendipity 独门开箱因子** 一键注册入口；
   - **顶部右上角轻量收口**：🔍 **`Ctrl+K` 全局命令面板** + 📋 **「盘后 4 步动线」打卡胶囊** + 🧰 **「工具与运维」下拉菜单**（收口 `单 Agent 实验室`、`图谱工作台`、`系统管理` 与 `一键冷备个人资产`）。
2. **3 项低摩擦全局辅助功能（全部 `0` LLM）**：
   - **`Ctrl+K` 全局命令与实体直达面板**：任意页面呼出，毫秒级模糊检索 A 股、标准对象、已建领域、东财板块与快捷动作（运行盘后更新 / 新建研究假设 / 一键冷备资产 / 切换深浅主题 / 打开单 Agent 实验室）；
   - **「盘后 4 步固定动线」引导与打卡条**：Step 1 盘后一键更新 → Step 2 工作台看天色与自选 → Step 3 新闻四桶与领域热力 → Step 4 个股尽调/假设账本/归档，支持实时水位自动点亮 + 按自然日持久化勾选；
   - **跨页「最近 5 条浏览足迹」面包屑条**：在个股、领域、对象与图谱间深挖时一键穿梭返回。
3. **5 个 Serendipity 独门开箱因子（严格 PIT 无未来函数、`0` LLM、`0` 写 `qdc_market.sqlite`）**：
   - ① **`graph_demand_pull_diffusion_5d`**（`rev=4` `demand_pull/+1` 1 跳纯度加权补涨扩散动量）；
   - ② **`graph_cost_substitute_pressure_10d`**（`rev=4` `cost_input|substitute/-1` 上游涨价/技术替代反向承压暴露）；
   - ③ **`chain_purity_mainflow_consensus_5d`**（M2 纯度加权主力净流入占比共识因子）；
   - ④ **`earnings_surprise_credibility_pit`**（QDC `imai_events` 业绩预告增速 × 过去 4 期 `fulfillment` 历史兑现率，严格 `available_date <= t`）；
   - ⑤ **`news_novelty_risk_adjusted_5d`**（QDC `panel_news_symbol_daily` 近 5 日 `(novel_cnt - 2*risk_cnt)` 相对 60 日滚动 Z-Score，覆盖全 A 股）。
4. **个人数字资产一键安全冷备（`0` LLM、零密钥泄露）**：
   - 使用 SQLite 在线安全备份 API（`sqlite3.Connection.backup()`）将 `serendipity_app.sqlite` 连同 `config/domains/*.yaml`、`config/chains/*.json`、`config/llm_routing.yaml` 打包为带 `manifest.json`（含表行数摘要与全文件 SHA-256）的本地归档至 `D:\数据\SerendipityDATAbase\backups\personal-assets-YYYYMMDD-HHMMSS.zip`；
   - 严格排除 `.env` 密钥与庞大的只读行情库 `qdc_market.sqlite`；自动保留最近 **10 份**历史快照并支持管理页与顶栏工具菜单一键触发与列表查验。

---

## 二、不可触碰的工程红线

1. **0 新增数据库表、零破坏性重构**：`v2/db/schema_app_core.sql` 维持 **`84`** 张核心表，永不执行 `DROP TABLE`；全站活跃 `/api/v2` 路由净增 **6 条**（`323 -> 329`，其中 `scheduler.py` `31 -> 33`、`workspace_cockpit.py` `7 -> 9`、`quant_studio.py` `83 -> 85`）；封存多 Agent API 保持 `0` 加载；**0 删除既有业务功能、100% 兼容所有历史 URL 查询参数**。
2. **只读三库与零费用红线**：本程全程 **`llm_calls=0`**，严禁向正式三库（`D:\数据\QDCData`、`data/serendipity_v2.db`、`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）写入任何测试数据；所有单测、冷备验证与真浏览器验收均在 `_tmp/<tag>/` 隔离副本执行并在提交前删净。
3. **隐私、PIT 与前端红线**：冷备归档严格禁止打包 `.env` 或输出任何密钥；5 个开箱因子严格遵守 ADR-18（仅用 `available_date / trade_date <= t`，通过未来函数截断微扰安检门）与 ADR-05（不污染主站个股/题材分）；严禁 `datetime.utcnow()`；全部新增及修改前端文件 **`0 ': any'`**、`0` 新增 `<canvas>`、主包 `index-*.js < 500 KB`、`main.tsx < 800` 行、`CommandPalette` 独立 `lazy()` 拆包、双主题与 `prefers-reduced-motion` 完整适配；不碰研究 `.venv`、`tmp_pdf2.txt`、`D:\个人知识库` 及既有 14 个黄金标签；不引入新 pip 或 npm 重型依赖。

---

## 三、分包施工蓝图（4 个原子包：`O0–O3`）

### 包 `O0` · 个人资产一键安全冷备 + 全局直达搜索与盘后 4 步动线状态 API（`+4` 路由 `323 -> 327`）
- **关键改动**：
  1. **个人资产在线冷备引擎（新增 `v2/backend/app/platform_data/personal_backup.py` + `api/scheduler.py` `31 -> 33`）**：
     - 使用 `sqlite3.Connection.backup()` 在线安全备份当前 `serendipity_app.sqlite`（支持 WAL 模式零锁死、零损坏），连同 `config/domains/*.yaml`、`config/chains/*.json`、`config/llm_routing.yaml` 打包为 `personal-assets-YYYYMMDD-HHMMSS.zip`，内含 `manifest.json`（各文件 SHA-256、字节数、核心表行数快照：自选池/研究事件/模拟盘/图谱版本/新闻导航）；
     - 严格排除 `.env`、`qdc_market.sqlite` 与任何私有路径；自动轮转仅保留最近 `MAX_PERSONAL_BACKUPS = 10` 份；支持环境变量/参数指定备份目录（隔离测试写入 `_tmp/`）；
     - 新增 2 条路由：`GET /api/v2/scheduler/personal-backups`（只读列表与摘要，`writes_performed=False`）、`POST /api/v2/scheduler/personal-backups/create`（显式手动触发冷备，`llm_calls=0`）。
  2. **全局实体检索与盘后动线状态（新增 `v2/backend/app/workspace/global_search.py` + `api/workspace_cockpit.py` `7 -> 9`）**：
     - 新增 `GET /api/v2/workspace/global-search?q=...&limit=20`（全只读 `?mode=ro`，`0` LLM）：跨 `qdc_market.sqlite:instrument_identity`（A 股代码/名称）、`standard_object_v2`（标准对象与别名）、已建领域配置、东财板块与个人自选池做毫秒级分组模糊检索，直接返回带跳转路由参数的统一候选列表；
     - 新增 `GET /api/v2/workspace/daily-ritual-status`（全只读 `?mode=ro`，`0` LLM）：实时聚合当日 4 步盘后动线状态（① QDC 9 域水位与最近 `eod_update` 日期；② 自选池标的数与活跃模拟盘数；③ 今日已导入/待导航新闻数与领域快照最新日期；④ 待结算研究假设数与今日新建假设数），供前端自动点亮进度胶囊。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由 `323 -> 327`；`0` `datetime.utcnow()`；冷备归档明确断言不含 `.env` 且 SQLite `quick_check=ok`；`llm_calls=0`。

---

### 包 `O1` · 5 个 Serendipity 独门开箱因子引擎与量化工作坊注册路由（`+2` 路由 `327 -> 329`）
- **关键改动**：
  1. **5 个独门开箱因子计算引擎（新增 `v2/backend/app/quant_studio/serendipity_factors.py`，`0` LLM）**：
     - 严格遵循 ADR-18 PIT 因果边界（绝不使用未来日价格、公告或声量），实现 5 个确定性截面因子：
       - `graph_demand_pull_diffusion_5d`（消费最新 `matching_network_snapshot_v2` `rev=4` `demand_pull/+1` 入边 + M2 `stock_weights` + PIT 日频超额收益）；
       - `graph_cost_substitute_pressure_10d`（消费 `cost_input|substitute/-1` 入边 + M2 `stock_weights` + PIT 10 日收益）；
       - `chain_purity_mainflow_consensus_5d`（消费 M2 `stock_weights` + PIT 5 日主力净流入占比）；
       - `earnings_surprise_credibility_pit`（只读 `QDCData/imai_events/{forecast_value,fulfillment}`，严格 `available_date <= trade_day`，缺文件优雅降级）；
       - `news_novelty_risk_adjusted_5d`（只读 `QDCData/imai_infolayer/panel_news_symbol_daily`，严格 `trade_date <= trade_day`，60 日滚动 Z-Score）；
     - 统一输出标准 `(trade_day, instrument_id, factor_value)` Polars DataFrame，局部缺失按 ADR-02 保留 `null` 不填 0，无缝兼容现有 `factor_registry.py`、`quant_factor_v1` 表与 `quant_lake/factors/<id>/v1.parquet`。
  2. **新增 2 条量化工作坊路由（`v2/backend/app/api/quant_studio.py` `83 -> 85`，全站 `327 -> 329`）**：
     - `GET /api/v2/quant/factors/serendipity-builtin`（只读目录：5 个因子定义、经济学逻辑、数据就绪状态与是否已注册）；
     - `POST /api/v2/quant/factors/serendipity-builtin/register`（`0` LLM，可选 `factor_ids` 列表，按需计算并经现行因子注册与未来函数截断校验落盘 `quant_factor_v1` + `quant_lake/factors/`，0 写 `qdc_market.sqlite`）。
  3. **核心单测（`v2/backend/tests/core/test_serendipity_os_upgrade.py`）**：覆盖个人冷备生成/SHA-256 校验/10 份轮转/零 `.env` 泄露、`/workspace/global-search` 跨库只读检索、`/workspace/daily-ritual-status` 4 步状态、以及全部 5 个独门开箱因子的 PIT 因果性（截断微扰零未来函数）与优雅降级。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由精确 **`329`** 条（`scheduler.py=33`、`workspace_cockpit.py=9`、`quant_studio.py=85`）；`schema_app_core.sql = 84` 表；封存多 Agent `0` 加载；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `O2` · 前端一体化终端重塑：5 大主战区重组、首屏减负、3 项全局辅助功能、冷备与独门因子 UI
- **关键改动**：
  1. **强类型 API（`api/{workspace,admin,quant,client}.ts`）**：补齐 `global-search`、`daily-ritual-status`、`personal-backups` 与 `serendipity-builtin` 6 个接口的严格 TypeScript 类型（`0 ': any'`）。
  2. **5 大认知主战区导航重组与 100% 旧 URL 兼容（`features/shell/{navigation,TerminalHeader,SideNav}.tsx` + `main.tsx`）**：
     - 顶栏主导航收敛为 **5 个清晰一级入口**：**`盘面总控`（`workspace`）**、**`产业图谱`（`domain`）**、**`新闻情报`（`news`）**、**`个股验证`（`stock`）**、**`量化工作坊`（`quant`）**；
     - **100% 无缝兼容合并**：
       - 在 `盘面总控` 顶部提供轻量双切：`今日驾驶舱` ↔ `板块发现雷达`（访问旧 `?view=discovery` 时主导航自动高亮「盘面总控」并自动激活 `板块发现雷达`）；
       - 在 `个股验证` 顶部提供清晰 3 Tab：`个股尽调` ↔ `假设账本` ↔ `题材快检`（访问旧 `?view=research` 或 `?view=backtest` 时主导航自动高亮「个股验证」并自动落地对应 Tab；`?view=research&section=profile|signals` 照常兼容）；
       - 顶栏右侧新增 **「工具与运维」下拉菜单（`ToolsAndOpsMenu.tsx`）**：收口「单 Agent 研究实验室」「3D/2D 图谱全屏工作台」「系统管理（`?view=admin`）」与 **「一键冷备个人资产」**（保留全部 `?view=admin`、`?tool=visual-workbench`、`?tool=research-lab` URL 直达）；
       - 严格保持 `main.tsx < 800` 行。
  3. **「今日驾驶舱」首屏视觉减负（`WorkspacePage.tsx` + `WorkspaceDeepAccordions.tsx`）**：
     - 首屏只保留 3 块高信噪比区域（顶部精简指挥条 + 左市场气候紧凑卡[温度计/HMM/9 宽基紧凑一行条] + 右我的关注双卡[个人自选池 + 模拟盘/待结算]）；
     - 将 Lite-Barra 8 风格明细从首屏移入下方默认折叠手风琴（与其他 5 组深度面板整齐统一，打开工作台 30 秒绝不眼花）。
  4. **3 项全局辅助功能（全部 `0` LLM）**：
     - **独立 `lazy()` 拆包的 `CommandPalette.tsx`**：支持 `Ctrl+K` / `Cmd+K` 与顶栏按钮呼出，实时调用 `/workspace/global-search` 搜个股/标准对象/领域/板块 + 内置快捷命令（运行盘后更新 / 新建研究假设 / 一键冷备资产 / 切换深浅主题 / 跳单 Agent 实验室），支持键盘 `↑/↓/Enter/Esc` 操控；
     - **`DailyRitualGuide.tsx`**：顶栏可展开的「盘后 4 步动线」打卡胶囊，联动 `/workspace/daily-ritual-status` 自动点亮已完成步骤，每步一键跳转对应主战区，支持按自然日手工勾选记录；
     - **`RecentFootprintsBar.tsx`**：基于 `localStorage` 的轻量“最近 5 条浏览足迹”条（自动记录最近打开的个股/领域/标准对象），跨页一键回跳。
  5. **个人资产冷备面板 & 量化工作坊独门因子条**：
     - 在系统管理（`QdcWatermarkPanel.tsx` 或独立 `PersonalBackupCard.tsx`）与「工具与运维」菜单接入一键冷备触发按钮、历史冷备列表与 SHA-256 校验状态显示；
     - 在量化工作坊 Tab 1 因子中心顶部新增 **「Serendipity 独门因子库（5 因子 · 0 LLM）」** 折叠卡片，展示 5 个因子定义与就绪状态，支持勾选一键注册入库。
- **验收标准**：`npm run build` 零错、主包 `index-*.js < 500 KB`、`CommandPalette` 独立懒加载、`main.tsx < 800` 行、全部新增及修改文件 `0 ': any'`、`0` 新增 `<canvas>`。

---

### 包 `O3` · 全量回归、隔离双主题真浏览器总验收、35 份手册同步与打标 `v3.0-serendipity-os`
- **验收步骤**：
  1. **后端核心回归与静态审计**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-o3`（跑完即删 `_tmp/pytest-o3`），确认全绿、`329` 活跃路由（`scheduler.py=33`、`workspace_cockpit.py=9`、`quant_studio.py=85`）、`84` 核心表、`0` `datetime.utcnow()`、封存多 Agent `0` 加载。
  2. **前端构建与守线核验**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`CommandPalette` 独立懒加载、`main.tsx < 800` 行、全部新增修改文件 `0 ': any'`、`0` 新增 `<canvas>`。
  3. **隔离双库 × 双主题真浏览器总验收**：复制双库至 `_tmp/os-o3/` 起隔离端口（后端 `18767`、前端 `15217`，`SERENDIPITY_SKIP_DOTENV=1`，`llm_calls=0`），在 **`dark` 与 `light` 双主题**下逐项验收：
     - ① 顶栏精确显示 **5 个主战区** + 右侧 `Ctrl+K` / 盘后 4 步动线胶囊 / 「工具与运维」菜单；「今日驾驶舱」首屏清爽呈现 3 核心区且 8 风格收在折叠区；
     - ② **全量旧 URL 兼容性验收**：逐一访问 `?view=discovery`、`?view=research`、`?view=backtest`、`?view=admin`、`?view=domain&section=themes`、`?tool=visual-workbench`、`?tool=research-lab`，确认全部无损落地正确子视图；
     - ③ 按 `Ctrl+K` 呼出 `CommandPalette`，搜索 `688256` / `液冷` / `冷备` 均可毫秒级出结果并点击直达；验证「盘后 4 步动线」弹出与一键跳转及「最近足迹」记录回跳；
     - ④ 在隔离目录点击「一键冷备个人资产」，验证生成 `.zip` 归档、列表刷新且归档内含 `manifest.json`、不含 `.env`；
     - ⑤ 进入「量化工作坊 → 因子中心」验证「Serendipity 独门因子库」5 因子卡片正常展示就绪状态，隔离库点击注册至少 1 个因子成功落盘且 `llm_calls=0`；
     - ⑥ 全程 `0` 控制台错、`0` 意外 HTTP >= 400、`0` 写盘 `D:/个人知识库`；验完关停并删净 `_tmp/os-o3/`。
  4. **三库只读核验、35 份手册同步与打标**：
     - 只读核验正式三库 0 写入；按 `serendipity-handbook-sync` 同步 `00/01/02/03/04/05/06/modules/01/04/07/09/backlog/quant-studio.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v3.0-serendipity-os` 至黄金标签清单，更新归档 SOP 区间至 `07–23` 与 `SKILL.md` 手册数至 `35`），校验全套 **35 份**手册相对内链 `broken=0, abs_file=0`；
     - 按包原子提交至 `main` 并打附注里程碑标签 **`v3.0-serendipity-os`**。

---

## 四、建议 `/goal` 两阶段切分

| 阶段 | 包含分包 | 核心交付物 | 预计验收闭环 |
| :--- | :--- | :--- | :--- |
| **第一程** | **`O0` + `O1`** | 个人资产在线冷备（`sqlite3.backup()` + SHA-256 + 10 份轮转 + 0 `.env`）+ 全局跨库检索 `/global-search` + 盘后 4 步状态 `/daily-ritual-status` + 5 个 Serendipity 独门开箱 PIT 因子引擎与量化注册路由（`+6` 路由 `323 -> 329`）+ 核心单测 | `pytest -m core` 全绿 + `329` 路由核验 + 零未来函数与零 `.env` 断言 + `0` `utcnow()` + `llm_calls=0` |
| **第二程** | **`O2` + `O3`** | 5 大主战区一体化重组（100% 旧 URL 兼容）+ 驾驶舱首屏减负 + 懒加载 `Ctrl+K` 命令面板 + 盘后 4 步动线胶囊 + 最近足迹条 + 工具运维菜单与冷备/独门因子 UI + 隔离双主题总验收 + 35 份手册同步并打标 **`v3.0-serendipity-os`** | 全量回归 + `npm run build < 500 KB` + `main.tsx < 800L` + 双主题与全旧 URL 真浏览器验收 + 三库 0 写入核验 + 35 份手册 `broken=0` + 打标 |
