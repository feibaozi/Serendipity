# 量化工作坊（`05`）系统性防返工加固与策略多态统一契约 SOP（`QH1–QH4`）

- **文档日期**：2026-12-29
- **基线提交**：`main`（`7e8c8ca` 基线，已具备全站 `396` 活跃 `/api/v2` 路由、`quant_studio = 102`、`sealed = 0`、`89` 核心表、10 年 `2017–2026` PIT 底座、Multi-Pod 模拟盘与 2D 扫参/Walk-Forward、经验离散度 DSR 修正与 `AE1–AE5` 自适应评价体系）
- **需求来源**：在完成 `68` 个后端量化模块、`32` 个前端量化文件与正式库只读 6 维系统性审计后，经 4 轮 `/grill-me` 决策对齐，确立 **「全量治本（P0 + P1 + 治本护栏）」** 加固方案——从根源消除多态假设断层、静默吞错暗雷、前端异步竞态串数、单年硬编码遗留与假数据单测漂移。
- **核心架构守恒红线**：
  - **0 新增数据库表**（`v2/db/schema_app_core.sql` 核心表严格守恒 **`89`**，严禁修改 `v2/db/` 或对 D 盘正式库执行写操作）；
  - **0 新增 API 路由**（全站活跃 `/api/v2` 路由严格守恒 **`396`**，`quant_studio = 102`，`sealed = 0`），既有接口 100% 向后兼容；
  - **严格 `llm_calls = 0`、零新增 npm 依赖、主包 `index-*.js < 500 KB`、`0 ': any'`、量化页 100% ECharts SVG（`0 <canvas>`）**；
  - 历史废记录清理工具默认 `--dry-run`，强制 `--confirm-formal-write` 护栏且强制白名单保护全部 `validated / production_paper` 精选策略及被 Multi-Pod 引用的底层子运行。

---

## 一、审计检出的 6 大根因与精确问题清单

| 级别 | 风险簇 | 实测数量 | 精确位置 | 治本目标 |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | **核心计算路径静默吞错（含 2 处现役真 Bug）** | 后端 `95` 处静默捕获中 **6 处核心高危** | ① `multi_pod.py:479` 误调不存在方法 `prov.load_market_regime()` 被吞导致全部 Multi-Pod 缺五档温度计；<br>② `multi_pod.py:528` 误传 `sharpe_observed / n_obs` 给 `record_backtest_trial` 被吞导致 Multi-Pod 正式回测从未记入账本；<br>③ `execution_multi_asset.py:508`、`backtest_vectorized.py:774/114/139`、`backtest_event.py:78/152`、`paper_trading.py:91/154/229/411` | 修复 2 处现役真 Bug；全部核心异常改为 `logger.warning` + 返回体 `degraded_warnings: list[str]` 透明暴露，并加 AST 静态门禁防复发 |
| **P0** | **多态假冒身份与零散分派** | **2 条正式 ETF 策略假冒 `declarative` + 6+ 端点零散判断** | `execution_multi_asset.py:478` 将 `sys_multi_asset_etf`、`strat_jq_e_objective_etf_rotation` 标为 `strategy_kind='declarative'`（受 SQLite CHECK 限制）；`POST /strategies/{id}/preview-intents`、`POST /backtests/run` 与前端各处靠手写 `startsWith('mp_')` / `universe_id` 猜测 | 新建单一事实源 `strategy_capabilities.py` 统一分类 5 种形态并透出 `capabilities`；`POST /backtests/run` 与 `preview-intents` 原生直跑 `multi_asset_etf` |
| **P0** | **前端异步竞态串数 & `load*` 依赖重拉环** | **5 处依赖环 + 10 个组件 `raceGuards=0`** | `PaperTradingTab`（`loadBase` 依赖 `[strategyId, selectedId]`）、`SingleFactorLabTab`（`loadMeta` 依赖 `[factorId]`）、`MultiPodPanel`（`loadData` 依赖 `[activePod, selectedRunIds.length]`）、`StrategyBuilderTab`（`loadList` 依赖 `[selectedStrategyId]`）、`AlphaEvolvePanel`（`loadData` 依赖 `[selectedId]`）及 `MarketRegimeArchivePanel` / `FactorRegistryTab` / `FactorOrthogonalityGlassBoxCard` / `HedgeAndAssetPanel` / `QuantStudioView` | 抽取公共 `useLatestAsync.ts` 防过期响应守卫，彻底消除 5 处重拉环并覆盖全部 10 个高频异步组件 |
| **P1** | **单年 `2026*.parquet` 硬编码遗留** | **5 处** | `event_study.py:80, 97`、`execution_multi_asset.py:527, 703`、`options_iv_timing.py:38` | 统一改为按实际请求区间筛选分区，未传日期时按可配默认窗口或全量可用年卷读取（绝不写死 `2026*`） |
| **P1** | **历史旧回测缺 `regime_breakdown` 与废记录** | 正式库 `22/33` 条缺 `regime_breakdown`、`1` 条缺 `equity.parquet` | 历史精选旧回测在场景画像中缺微观温度计；测试期废跑记录占列表 | ① `ensure_adaptive_eval_on_detail` 对缺 `regime_breakdown` 的旧回测只读按 `equity.parquet` 实时补算（0 写库）；② 提供 `--dry-run` 默认清理脚本 `cleanup_quant_test_runs.py` |
| **P2** | **前端关键 `.catch(() => {})` 静默吞错** | **13 处** | `BacktestLabTab.tsx:248/265/291/654`、`FactorRegistryTab.tsx`、`Copilot*`、`MultiPodPanel.tsx` 等 | 关键数据流（曲线/账本/列表）改为可见错误提示或温和降级提示，并渲染后端透出的 `degraded_warnings` |

---

## 二、核心治本架构设计

### 2.1 单一事实源：策略形态与能力声明中心（`strategy_capabilities.py`）

在不改动 `quant_strategy_v1.strategy_kind CHECK('declarative','python_event','multi_pod')` 约束的前提下，后端新建 `v2/backend/app/quant_studio/strategy_capabilities.py`，由单一函数 `resolve_strategy_capabilities(...)` 根据 `(strategy_kind, asset_scope, strategy_id, universe_id, source_metadata, has_declarative_version)` 确定性归一化为 **5 种规范形态（`execution_mode`）**：

| `execution_mode` | 识别规则 | `can_run_backtest` | `can_preview_intents` | `can_param_sweep` (`sweep_axis_profile`) | `can_walk_forward` | `can_stock_attribution` | `can_paper_trade` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`declarative_stock`** | `strategy_kind == "declarative"` 且 `asset_scope == "cn_stock"` 且含有效声明式配置 | ✅ | ✅ | ✅ (`"stock"`) | ✅ | ✅ | ✅ |
| **`multi_pod`** | `strategy_kind == "multi_pod"` 或 `strategy_id.startswith("mp_")` 或 `universe_id == "MULTI_POD"` | ✅ | ✅（联合拆解） | ✅ (`"multi_pod"`) | ✅ | ❌（组合层按子策略考察） | ✅（个股+ETF 混合） |
| **`multi_asset_etf`** | `asset_scope == "cn_etf"` 或 `strategy_id == "sys_multi_asset_etf"` 或 `universe_id.startswith("ETF")` | ✅（自动路由至 ETF 轮动） | ✅（最新 ETF 动量目标） | ❌ (`"none"`) | ❌ | ❌ | ✅（ETF 0% 印花税） |
| **`futures_hedge`** | `asset_scope == "cn_futures"` 或 `pod_track_type == "futures_hedge"` | ❌（经对冲面板） | ❌ | ❌ (`"none"`) | ❌ | ❌ | ❌ |
| **`python_event`** | `strategy_kind == "python_event"` | ❌（经 Python SDK 引擎） | ❌ | ❌ (`"none"`) | ❌ | ✅（若有持仓） | ❌ |

输出契约（自动挂载于 `GET /strategies`、`GET /strategies/{id}`、`GET /backtests`、`GET /backtests/{run_id}` 的 `capabilities` 字段）：
```json
{
  "execution_mode": "multi_asset_etf",
  "mode_label": "ETF 动量轮动",
  "is_portfolio_or_multi_asset": true,
  "can_run_backtest": true,
  "can_preview_intents": true,
  "can_param_sweep": false,
  "sweep_axis_profile": "none",
  "can_walk_forward": false,
  "can_stock_attribution": false,
  "can_paper_trade": true,
  "unsupported_reasons": {
    "param_sweep": "ETF 动量轮动策略暂不支持 2D 参数网格扫描",
    "stock_attribution": "组合/ETF 策略不含个股持仓，不适用单股 Barra/Brinson/容量归因"
  }
}
```

### 2.2 `multi_asset_etf` 统一路由直跑与预览
- **`POST /api/v2/quant/backtests/run`**：当 `capabilities.execution_mode == "multi_asset_etf"` 时，自动从最近一次该策略回测 `kpi_json` 或 `source_metadata_json` 读取 `top_k / lookback_days / rebalance_interval / symbols`（缺省用安全默认值），调用严格零前视的 `run_multi_asset_rotation_backtest(req)`，支持用户传入 `start_date / end_date / initial_capital / benchmark_code`（含 Tab 4「剧本定向回测」一键重跑），并将标准 `kpis`（含 `sharpe_annual`、`annual_excess_return`、`regime_breakdown`、`yearly_breakdown`）与 `equity.parquet` 落库记入 `quant_backtest_run_v1`（`pod_track_type = "multi_asset_etf"`）！
- **`POST /api/v2/quant/strategies/{strategy_id}/preview-intents`**：
  - `declarative_stock`：保持原逻辑；
  - `multi_asset_etf`：调用 `_generate_etf_rotation_intents(trade_day=latest_day, ...)` 返回最新一期目标 ETF 清单；
  - `multi_pod`：调用 `_generate_multipod_paper_intents(...)` 返回最新一期按因果权重拆解的联合个股 + ETF 目标清单；
  - 其他不支持形态：返回清晰中文 `422`（附带 `capabilities.unsupported_reasons`）。

### 2.3 透明降级契约（`logger.warning` + `degraded_warnings`）
- 凡核心计算/读取路径（`multi_pod.py`、`paper_trading.py`、`backtest_vectorized.py`、`backtest_event.py`、`execution_multi_asset.py`、`adaptive_eval.py`）遇到可降级异常时：
  1. 必须记录 `logger.warning("[quant_studio.<module>] ...: %s", exc)`；
  2. 将人类可读的中文降级说明追加至响应的 `degraded_warnings: list[str]`（若全部正常则为空列表 `[]`）；
  3. 严禁再出现裸 `except Exception: pass` 或无日志 `except Exception: return []`。
- 核心测试新增 **AST 静态门禁测试**（扫描核心计算文件列表），凡出现无 `logger` 且无降级记录的宽泛 `except Exception` 直接标红失败。

### 2.4 前端防竞态基础设施（`useLatestAsync.ts`）
- 新建 `v2/frontend/src/features/quant/useLatestAsync.ts`，提供轻量零依赖工具：
  - `useRequestGuard()`：返回 `{ nextToken, isCurrent, invalidate }`，组件卸载时自动 `invalidate()`，每次发起异步拉取取 `const token = guard.nextToken()`，写状态前严格校验 `if (!guard.isCurrent(token)) return;`；
- 消除全部 5 处 `load*` 依赖重拉环（用 `setSelected((prev) => prev || first)` 函数式更新取代把 `selected*` 写进 `useCallback` 依赖数组），一次性为全部 10 个高频异步量化组件加上 `useRequestGuard()`。

---

## 三、分包施工计划（两波 4 包）

### Wave 1（纯后端加固与防复发门禁：`QH1` + `QH3`）

#### 包 `QH1`：后端统一策略能力中心 + 现役真 Bug 与静默吞错清零 + 单年硬编码清理
- **新建**：`v2/backend/app/quant_studio/strategy_capabilities.py`（5 形态分类器 + `capabilities` 构造器 + 只读辅助解析）。
- **升级**：
  - `v2/backend/app/quant_studio/strategy_registry.py`：`list_strategies()` 与 `get_strategy_detail()` 附带 `capabilities`；
  - `v2/backend/app/api/quant_studio.py`：
    * `GET /backtests` 与 `GET /backtests/{run_id}` 附带 `capabilities`；
    * `POST /backtests/run` 接入 `multi_asset_etf` 统一分派直跑（支持 `start_date`/`end_date`/`benchmark_code`）；
    * `POST /strategies/{strategy_id}/preview-intents` 接入 `multi_asset_etf` 与 `multi_pod` 统一预览，并对不支持形态返回清晰中文 `422`；
    * `GET /backtests/{run_id}/{capacity,barra-attribution,brinson}` 在进入 `positions.parquet` 读取前按 `capabilities.can_stock_attribution` 返回清晰中文 `422` 说明（不再抛裸 `FileNotFoundError`）；
  - `v2/backend/app/quant_studio/multi_pod.py`：
    * 修复 L479：`prov.load_market_regime(...)` → **`prov.get_market_regime_series(start_date=days[0], end_date=days[-1])`**；
    * 修复 L528：`record_backtest_trial(..., sharpe_observed=..., n_obs=...)` → **`record_backtest_trial(..., sharpe_annual=..., trading_days=...)`**；
    * 两处异常捕获改为 `logger.warning` + `degraded_warnings`；
  - `v2/backend/app/quant_studio/adaptive_eval.py`：
    * 在 `ensure_adaptive_eval_on_detail` 中，若历史回测 `kpi_json` 缺 `regime_breakdown` 但 `equity.parquet` 存在，只读按 `prov.get_market_regime_series(...)` 与日收益动态计算五档温度计切片并喂给 `build_scenario_portrait`（严格 `writes_performed=False`）；
  - 消除核心静默吞错（改为 `logger.warning` + `degraded_warnings`）：`paper_trading.py`、`execution_multi_asset.py`（持久化加日志并同时保存 `top_k / lookback_days / rebalance_interval / symbols` 进 `kpi_json`）、`backtest_vectorized.py`、`backtest_event.py`；
  - 清理全部 5 处 `2026*.parquet` 单年硬编码遗留：`event_study.py`（2 处）、`execution_multi_asset.py`（2 处）、`options_iv_timing.py`（1 处）——改用 `all_files`（或按日期区间精准过滤，未传日期时默认读取最近全部可用年卷，绝不写死 `2026*`）。

#### 包 `QH3`：全策略形态 × 全链路真实串联门禁测试 + 测试期废记录受控清理脚本
- **新建**：`v2/backend/tests/core/test_quant_polymorphic_contract_matrix.py`（`@pytest.mark.core`）：
  1. **真实串联矩阵测试（严禁手造上游 KPI 字典）**：构造 `declarative_stock`、`multi_pod`、`multi_asset_etf`、`python_event` 四类真实策略，串联验证：
     - `capabilities` 声明字段完整且与实际路由行为 100% 一致；
     - `declarative_stock`：预览信号 → 向量/事件回测 → `compute_backtest_kpis` 真输出喂给 `adaptive_eval`（断言 `regime_breakdown` 与 `scenario_portrait` 非空）→ 2D 扫参 → Walk-Forward → DSR 动态重算 → 模拟盘推进；
     - `multi_pod`：合成 + `run_multipod_backtest`（断言 **`regime_breakdown` 非空** 且 **`quant_trial_ledger_v1` 成功记入 `trial_kind="backtest"`**，彻底回归验证两处现役 Bug 已根治！）→ `ensure_adaptive_eval_on_detail`（含 `flagship_self` 与缺失旧记录只读补算）→ 预览联合信号 → 2D 组合扫参 → Walk-Forward → 混合个股+ETF 模拟盘；
     - `multi_asset_etf`：经统一 `POST /backtests/run` 逻辑直跑 ETF 轮动（含定向区间）→ 预览 ETF 信号 → 2D 扫参/Walk-Forward 返回清晰中文 `ValueError` → 模拟盘推进；
     - `python_event`：注册 → 能力声明准确 → 不支持端点返回清晰中文 `ValueError`。
  2. **AST 静态反静默吞错门禁测试**：扫描核心模块列表（`multi_pod.py`、`paper_trading.py`、`execution_multi_asset.py`、`backtest_vectorized.py`、`backtest_event.py`、`adaptive_eval.py`、`overfit_basic.py`、`param_sweep.py`、`walk_forward.py`），断言零无日志裸 `except Exception: pass` 或无日志 `except Exception: return []`、零硬编码 `2026*.parquet`、且全站活跃 `/api/v2` 路由守恒 `396`（`sealed = 0`）、核心表守恒 `89`。
- **新建**：`v2/backend/scripts/cleanup_quant_test_runs.py`（受控运维脚本）：
  - 默认 `--dry-run` 只打印待清理清单（零写入），必须同时显式传 `--confirm-formal-write` 才执行；
  - 仅清理两类目标：① 磁盘缺少 `equity.parquet` 的损坏回测记录；② 可选 `--prune-non-curated` 清理非精选（非 `validated / production_paper` 且未被任何活跃 Multi-Pod 或 Paper Portfolio 引用的）测试期旧回测记录；
  - 强制白名单锁死：绝不删除 `validated / production_paper` 策略、绝不删除被 `quant_multipod_v1` 或 `quant_paper_portfolio_v1` 引用的 `run_id`、绝不触碰不可删 `quant_trial_ledger_v1`；清理前后校验 `PRAGMA quick_check=ok`。

---

### Wave 2（纯前端防竞态重构 + 全链路真浏览器总验收 + 手册同步：`QH2` + `QH4`）

#### 包 `QH2`：前端防竞态基础设施 + 10 组件全量扫雷 + 能力驱动 UI
- **新建**：`v2/frontend/src/features/quant/useLatestAsync.ts`（`useRequestGuard()` 通用防过期竞态 Hook）。
- **升级 `v2/frontend/src/api/quant.ts`**：
  - 新增 `QuantStrategyCapabilities` 强类型接口（`0 ': any'`）并挂载到 `QuantStrategyItem`、`QuantStrategyDetail`、`QuantBacktestRunItem`；
  - 新增可选 `degraded_warnings?: string[]` 字段到回测/模拟盘/Multi-Pod 响应类型。
- **批量治理 10 个前端组件**：
  1. 彻底消除 5 处 `load*` 依赖循环重拉并接入 `useRequestGuard()`：`PaperTradingTab.tsx`、`SingleFactorLabTab.tsx`、`MultiPodPanel.tsx`、`StrategyBuilderTab.tsx`、`AlphaEvolvePanel.tsx`；
  2. 为其余 5 个高频异步切换组件补齐 `useRequestGuard()`：`MarketRegimeArchivePanel.tsx`、`FactorRegistryTab.tsx`、`FactorOrthogonalityGlassBoxCard.tsx`、`HedgeAndAssetPanel.tsx`、`QuantStudioView.tsx`；
  3. 收敛多态判断至后端 `capabilities`（保留向后兼容 fallback）：`BacktestLabTab.tsx`（选中 `multi_asset_etf` 时显示清晰「ETF 动量轮动引擎」提示并允许直接点「发起回测」或套用剧本定向区间）、`AttributionAndOverfitTab.tsx`（直接读取 `capabilities.can_param_sweep` / `sweep_axis_profile` / `can_stock_attribution`）、`StrategyBuilderTab.tsx`（策略卡片直接显示 `capabilities.mode_label`）、`PaperTradingTab.tsx`；
  4. 清理关键 `.catch(() => {})`（`BacktestLabTab.tsx` 曲线/账本拉取、`MultiPodPanel.tsx` 等改为温和 toast 或状态提示），并在回测/模拟盘页当 `degraded_warnings` 非空时展示简洁的黄色提示条。

#### 包 `QH4`：产线构建 + 隔离真浏览器总验收 + 全量核心回归 + 手册同步
- **静态与构建**：`cd v2/frontend; npx tsc -b; npm run build` 零错，确认 **`index-*.js < 500 KB`**、`0 ': any'`。
- **隔离真浏览器总验收**（`_tmp/quant-hardening-e2e/`，端口 `8778 / 5228`，测 `1920×1080` `dark` + `light`、`1440×900` `dark`）：
  - 在 Tab 4 连续快速切换 `multi_pod`（黄金双轨）↔ `declarative_stock`（D v2）↔ `multi_asset_etf`（ETF 轮动）验证零串数、零 404/422、ETF 轮动可直接定向回测、黄金双轨实时呈现五档温度计画像与 `DSR ≥ 80%`；
  - 在 Tab 5 连续快速切换 `multi_pod` ↔ 慢股票策略，验证防竞态零串数，并实跑一次组合 2D 参数热力图；
  - 在 Tab 6 部署并推进一次 Multi-Pod 模拟盘（隔离库副本），验证个股 + ETF 联合调仓单与 `Multi-Pod 组合模拟盘` 实时权重条；
  - 在 Tab 2 快速切换不同因子与子模式验证零竞态覆盖；
  - 全程门禁：量化页 `0 <canvas>`、全部可见 SVG `width > 0`、`scrollWidth <= innerWidth`、`0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`。
- **后端核心全回归**：`cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-qh-final` 全绿（含新增 `test_quant_polymorphic_contract_matrix.py`），彻底清理 `_tmp/`。
- **手册同步**：按 `serendipity-handbook-sync` 同步 `05-status-and-gaps.md`、`modules/09-quant-studio.md`、`modules/11-metrics-and-glassbox-handbook.md`、`backlog/quant-studio.md`，复核全 37 份手册 `broken = 0`、`stale = 0`、`396` 路由、`89` 核心表。
- **运维交付**：在收官回执中运行一次 `cleanup_quant_test_runs.py --dry-run` 展示正式库待清理废记录清单（零写入），待用户确认后再授权执行。
