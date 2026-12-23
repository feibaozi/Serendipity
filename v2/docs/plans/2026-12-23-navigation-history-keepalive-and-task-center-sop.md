# 全站分层导航历史、页面状态保活（Keep-Alive）与后台任务中心分包施工 SOP

> **创建日期**：2026-12-23  
> **状态**：设计定稿，待分包推进  
> **范围边界**：**纯前端架构升级**（零改动后端 `/api/v2` 路由数与数据库 Schema，全站维持 **`346`** 活跃路由、封存多 Agent `0` 加载、`llm_calls=0`、自动调度保持关闭）。  
> **前置实查已排雷项**：已静态审计 `main.tsx`、`navigation.tsx`、`useAdminNavigation.ts`、`DomainResearchView.tsx`、`QuantStudioView.tsx`、`NewsIntelligencePage.tsx`、`WorkspacePage.tsx`，明确识别并规避 5 个关键兼容性陷阱（见 §2）。

---

## 一、总体目标与架构不变量

### 1.1 解决的两大核心痛点
1. **任意粒度前后回退与来回切换**：无论是在模块内高频跳转（如盘面总控 4 切、日K钻入历史分时、连续点击多只个股、切换领域/子Tab、量化 6 Tab）还是跨模块跳转，均支持通过**顶栏左侧 `← / → / 历史下拉`**、**浏览器前进后退键 & 鼠标侧键**、**`Alt + ← / →` 快捷键**瞬时来回切换，并**自动记忆/恢复每一步滚动位置**。
2. **切页零重载、不断进度、后台可感知**：已访问过的一级主视图与高频二级子 Tab 切走后仅隐藏保活（绝不 unmount），表单草稿、表格筛选、图表缩放、轮询进度全量保留；所有长耗时任务统一汇入**顶栏「后台任务胶囊」**，跨页可实时看进度、后台完成/失败自动弹带「查看结果」按钮的 Toast，且 `F5` 刷新后自动从 `sessionStorage` + `/api/v2/scheduler/status` 续接未完成任务与历史栈。

### 1.2 必须严守的架构与兼容红线
1. **100% 兼容既有 URL 与深链**：`?view=workspace|discovery|domain|stock|news|research|backtest|quant|admin`、`?view=workspace&section=market|domain|terminal|sentiment`、`?view=domain&section=themes|monitor|objects|config`、`?view=research&object_id=...`、`?tool=visual-workbench|research-lab`、`?cover=1` 全部行为无损。
2. **首屏性能与打包守线**：`<KeepAlivePane>` 严守「未访问不挂载」，不得提前加载懒包；`npm run build` 保持 **`tsc -b && vite build` 零错**、`index-*.js < 500 KB`、新增文件 `0 ': any'`、`0` 新增 `<canvas>`。
3. **双主题与无障碍**：所有新增 UI（历史按钮组、历史下拉、后台任务胶囊与托盘）必须完整适配 `dark` / `light` 双主题变量与 `prefers-reduced-motion`。
4. **安全与付费红线**：后台任务中心仅做**只读观测与状态托管**，绝不自动重试或代用户触发任何付费 LLM / 写盘操作；刷新续接仅调用只读 `GET /api/v2/scheduler/status` 与 `GET /api/v2/scheduler/runs/{run_id}`。

---

## 二、前置实查发现的 5 个关键兼容陷阱（施工必防）

| # | 发现位置 | 隐患描述 | SOP 防护方案 |
|---|---|---|---|
| **T1** | `hooks/useAdminNavigation.ts:50-61` | `useAdminNavigation` 内置 `useEffect(() => syncAdminNavigationUrl(state))` 与独立 `popstate` 监听；若 `AdminPage` 保活隐藏，用户在其他页触发 `popstate` 时它会强行把 URL 改成 `view=admin`！ | 在 `useAdminNavigation(isActive: boolean)` 增加 `isActive` 守卫：仅当当前路由处于 `admin` 时才响应 `popstate` 与写 `admin_page` 参数，并改用统一历史入口。 |
| **T2** | `main.tsx:380-411` (`pickStock`) | `pickStock` 连续调用了两次 `syncResearchUrl`（先 `'research'` 后 `'stock'`）且未将 `symbol` 写入 URL，直接改 `pushState` 会产生幽灵历史条且无法区分连续切个股。 | 重构 `pickStock` 为**单次原子导航提交**，同时将 `symbol` 纳入 `syncResearchUrl` 查询参数（保留既有 `context` 参数兼容）。 |
| **T3** | `features/shell/navigation.tsx:66-72` (`ZoneSubNav`) | 从 `discovery` 切至 `workspace/terminal` 时顺序调用 `onChangeView('workspace')` + `onChangeSection('terminal')`，会连续压入两条历史记录。 | 给 `ZoneSubNav` 传入原子回调 `onNavigate(nextView, nextSection)`，一次切换仅压栈 1 条记录。 |
| **T4** | ECharts / TradingView / ResizablePanels 在 `display:none` 下切换 | 隐藏容器内图表尺寸会变为 `0×0`，若直接恢复 `display:block` 而不通知重排，部分图表会白屏或宽度错乱。 | `<KeepAlivePane>` 从隐藏切回可见时，在双帧 `requestAnimationFrame` 内派发 `window.dispatchEvent(new Event('resize'))` 并透传 `isActive` Context 供重型图表精准刷新。 |
| **T5** | `RootRouter` 封面入口（`main.tsx:69-99`） | 无 query 首次进入会显示 `CoverLanding`，点进入工作台后若用 `pushState`，点一次后退会退回封面页。 | 维持进入工作台使用 `replaceState`，历史栈第 0 条即为工作台首屏，点后退不会误跳回封面。 |

---

## 三、分包施工计划（5 个原子包：`N0` → `N4`）

### 包 N0 · 基础设施与核心原语（零破坏引入）
- **目标**：搭建与现有页面完全解耦的 3 组基础设施，补齐离线纯逻辑验证，不改变任何既有交互行为。
- **新建文件**：
  1. `v2/frontend/src/components/ui/KeepAlivePane.tsx`：
     - Props：`active: boolean`、`keepMounted?: boolean`、`paneId: string`、`children: React.ReactNode`；
     - 内部以 `mounted` state 实现「首次 `active=true` 才挂载，之后隐藏用 `hidden` / `display: none` 保活」；
     - 提供 `KeepAliveVisibilityContext`（`usePaneActive()` Hook）并在 `active` 从 `false -> true` 时双帧派发 `resize`；
     - 导出至 `components/ui/index.ts`。
  2. `v2/frontend/src/features/shell/navigationHistory.ts`：
     - 定义 `NavHistoryEntry`（`id`, `url`, `view`, `section`, `label`, `domainId?`, `symbol?`, `quantTab?`, `newsTab?`, `adminPage?`, `terminalDetail?`, `scrollY`, `timestamp`）；
     - 实现纯函数状态机 `NavHistoryStore`（最大 80 条、同节点防重合并、前进分支截断、`push` / `replace` / `goDelta` / `jumpToIndex` / `updateScrollY` / `sessionStorage` 读写容错与语义标签生成器 `formatHistoryLabel`）。
  3. `v2/frontend/src/features/shell/backgroundTasks.tsx`：
     - 定义 `BackgroundTaskItem`（`id`, `kind`, `title`, `status: 'running'|'succeeded'|'failed'`, `progressPct?`, `stageText?`, `startedAt`, `finishedAt?`, `targetView`, `targetSection?`, `targetDomainId?`, `targetSymbol?`, `backendRunId?`, `error?`）；
     - 提供 `<BackgroundTasksProvider>` + `useBackgroundTasks()` Hook（`registerTask`、`updateTask`、`completeTask`、`failTask`、`dismissTask`、`clearFinished`）；
     - 持久化至 `sessionStorage`（`serendipity.bg.tasks.v1`）；
     - 跨页完成/失败检测：当任务进入终态且用户当前 `view/section` 不等于任务归属页时，自动弹 `toast.success` / `toast.error` 附带一键「查看结果」跳转按钮。
- **包 N0 验证检查**：
  - `cd v2/frontend; npm run build`（`tsc -b && vite build` 零错、主包体积无显著增长）；
  - Node 脚本跑 `navigationHistory.ts` 状态机边界单元测试（push/back/forward/截断分支/同节点去重/80 条上限/损坏 `sessionStorage` 降级恢复）。

---

### 包 N1 · 全站分层历史栈、浏览器同步与顶栏导航控件
- **目标**：打通全站后退/前进能力（含顶栏控件、浏览器键/鼠标侧键、`Alt+←/→`、历史下拉、滚动恢复与 T1/T2/T3 排雷）。
- **改动文件**：
  1. `v2/frontend/src/features/shell/navigation.tsx`：
     - `syncResearchUrl` 新增可选参数 `options?: { mode?: 'push' | 'replace'; symbol?: string; state?: Record<string, unknown> }`，支持写入 `symbol` 并根据 `mode` 调用 `pushState` 或 `replaceState`；
     - `ZoneSubNav` 改接原子回调 `onNavigate(nextView, nextSection)`（修复 T3）。
  2. `v2/frontend/src/features/shell/useAppNavigationHistory.ts`（新建）：
     - 封装 `App` 级历史栈协调：`commitNavigation(target, mode)`、`goBack()`、`goForward()`、`jumpTo(index)`；
     - 监听 `window.popstate`（基于 `history.state.navIndex` 精确同步应用内 `cursor` 与 React 状态，绝不重复压栈）；
     - 监听全局键盘 `Alt + ArrowLeft` / `Alt + ArrowRight`（输入框/文本域聚焦时自动避让）；
     - 离开节点前保存 `window.scrollY`，切回节点后双帧恢复滚动位置。
  3. `v2/frontend/src/features/shell/HistoryNavButtons.tsx`（新建）：
     - 顶栏最左侧紧凑按钮组：`←`（后退，悬停提示上一页标题）、`→`（前进，悬停提示下一页标题）、`▾`（点击展开最近历史下拉列表，标出当前位置，点击任意条目直跳）；
     - 完整适配 `dark` / `light` 双主题。
  4. `v2/frontend/src/features/shell/TerminalHeader.tsx`：在顶栏标题最左侧挂载 `<HistoryNavButtons />`。
  5. `v2/frontend/src/hooks/useAdminNavigation.ts`：引入 `isActive` 守卫，彻底消除 T1 跨页 `popstate` 覆盖冲突。
  6. `v2/frontend/src/main.tsx`：
     - 修复 `pickStock` 双次写 URL（T2）并全部路由动作经 `useAppNavigationHistory` 统一分发；
     - 透传 `onRecordSubNavigation` 给 `WorkspacePage`（记录 `日K → 钻入历史分时` 与切指数/ETF）、`DomainResearchView`（记录切领域）、`QuantStudioView`（记录切 6 Tab）。
- **包 N1 验证检查**：
  - `npm run build` 零错，检查 `main.tsx` 行数可控（历史逻辑已外置至 `useAppNavigationHistory.ts`）；
  - 实测：连续跳转 `驾驶舱 → 行情深度(日K) → 点击某日钻入分时 → 情绪龙虎榜 → 个股A → 个股B → 产业图谱(领域1 → 领域2) → 系统管理`，逐级按顶栏 `←`、浏览器后退键、`Alt+←`、再按 `→` 与下拉直跳，核验每步 URL、视图、个股、历史分时、滚动位置 100% 精确还原且无幽灵条目。

---

### 包 N2 · 两级「懒挂载 + 全量保活」全面改造
- **目标**：彻底消除切页刷新/丢进度问题，覆盖所有 9 个一级主视图 + 4 处高频二级子 Tab 容器，并验证图表 resize 与无内存泄漏。
- **改动文件**：
  1. `v2/frontend/src/main.tsx`：
     - 将 9 个一级主视图（`workspace`、`discovery`、`domain`、`news`、`stock`、`research`、`backtest`、`quant`、`admin`）由 `{view === 'xxx' && ...}` 全部切换为 `<KeepAlivePane active={...} paneId="...">`；
     - 特殊边界：`isObjectResearch`（`?object_id=...` 单对象视图）按 `object_id` 独立展示，不影响主视图保活；
     - 优化 `useEffect`（如 `admin` 仅在首次访问或手动刷新时拉取 `fetchSchedulerStatus`，切走再切回不重复清屏）。
  2. `v2/frontend/src/features/workspace/WorkspacePage.tsx`：
     - 将 `overview`（驾驶舱）、`terminal`（行情与资金深度）、`sentiment`（情绪、连板与龙虎榜）三块二级视图改为 `<KeepAlivePane>` 保活；
     - `MarketTerminalView` 内图表缩放/当前标的/历史分时钻取状态切走再回来完全保持原样。
  3. `v2/frontend/src/features/domains/DomainResearchView.tsx`：
     - 将 `monitor`（作战图）、`objects`（全局对象百科）、`config`（领域配置向导与建图进度）改为 `<KeepAlivePane>` 保活；
     - 在配置向导里聊到一半或正在跑 `domain_creation` 建图，切去作战图或去盘面看盘，回来聊天记录与进度条 100% 完好。
  4. `v2/frontend/src/features/news/NewsIntelligencePage.tsx`：
     - 将 `inbox`、`clues`、`impacts`、`records` 四个子 Tab 改为 `<KeepAlivePane>` 保活；勾选新闻或正在跑轻导航时切去其他 Tab/模块完全不断线。
  5. `v2/frontend/src/features/quant/QuantStudioView.tsx`：
     - 将 6 个量化 Tab（`factors` / `single_eval` / `strategies` / `backtest` / `attribution` / `paper`）改为 `<KeepAlivePane>` 保活，避免跑回测/因子/ML/Alpha-Evolve 时切 Tab 丢参数与运行态。
  6. `MarketTerminalView.tsx` / `MarketCapitalMatrix.tsx` / `MarketSentimentView.tsx` / `TradingViewKlineChart.tsx`：
     - 复核 `ResizeObserver` 与 `window resize` 监听，确保从 `display:none` 切回可见时所有 SVG / K线图自动重绘对齐零塌陷（T4）。
- **包 N2 验证检查**：
  - `npm run build` 零错，验证 `index-*.js < 500 KB` 且所有懒加载分包（`QuantStudioView`、`MarketTerminalView`、`MarketSentimentView`、`NewsIntelligencePage`、`DomainConfigPanel` 等）仍独立拆包、首屏绝不预加载；
  - 实测：在配置向导输入未保存文本 + 在行情深度切至某只 ETF 历史分时 + 在新闻页勾选 2 篇 + 在量化工作坊切至回测 Tab，来回切换所有模块后全部状态 100% 保留、图表尺寸零塌陷、控制台 `0` 报错。

---

### 包 N3 · 全局后台任务中心与 `F5` 自动续接接入
- **目标**：把全站所有耗时异步操作统一接入 `BackgroundTasksProvider`，在顶栏挂载「后台任务胶囊与托盘」，实现“发起任务 → 放心切去别处看盘 → 顶栏随时看进度 → 完成后一键直达结果”。
- **新建与改动文件**：
  1. `v2/frontend/src/features/shell/BackgroundTaskTray.tsx`（新建）：
     - 顶栏胶囊按钮：无任务时隐藏；有运行中任务时显示呼吸脉冲 + 计数 + 主任务进度摘要；仅有已完成/失败任务时显示简洁徽章；
     - 下拉任务托盘：列出全部运行中/近期已完成/失败任务（标题、模块标签、进度条/阶段文案、已耗时、一键「直达任务页」、单条清除/清空已完成）；
     - 完整支持 `dark` / `light` 双主题与 `prefers-reduced-motion`。
  2. `v2/frontend/src/features/shell/TerminalHeader.tsx`：在右侧操作区（紧邻 `盘后动线`）挂载 `<BackgroundTaskTray />`。
  3. **核心耗时任务逐一接入**（不改动任何业务逻辑与 403 门禁，仅加状态上报钩子）：
     - **`main.tsx` 调度流水线**：`qdc_eod_update`（盘后一键更新）、`qdc_platform_sync`、`pipelineRun` 实时上报进度，并在 `App` 启动（含 `F5` 刷新）时自动查询一次只读 `GET /api/v2/scheduler/status`，若后端仍有活跃 `run_id` 自动恢复轮询并亮起顶栏胶囊；
     - **`DomainConfigPanel.tsx`**：领域初始化建图（`initializationRun`，含阶段进度文案与 `F5` 按 `run_id` 自动续接轮询）+ 领域向导 LLM 对话（`chatLoading`）；
     - **`NewsInboxPanel.tsx`**：新闻手动轻导航（`manual-navigate`）与单篇失败重试（`retry-failed`）；
     - **`QuantStudioView.tsx` & 量化耗时动作**：PIT 面板重建、Lite-Barra 刷新、回测/ML/GP/Alpha-Evolve 运行态上报；
     - **`PersonalBackupCard.tsx` & `BacktestPanel.tsx`**：个人资产 WAL 冷备与题材快检回测运行态上报。
- **包 N3 验证检查**：
  - `npm run build` 零错，`0 ': any'`，`index-*.js < 500 KB`；
  - 实测：在管理页或模拟任务触发后台任务后立刻切回盘面总控，核验顶栏任务胶囊实时显示进度、切回原页进度无重置、任务在后台完成后在盘面总控页收到带「查看结果」按钮的 Toast、点击直达目标页；按 `F5` 刷新后核验历史列表与活跃后端 `run_id` 自动续接。

---

### 包 N4 · 隔离真浏览器全链路双主题总验收 & 文档同步收口
- **目标**：在隔离环境对 `N0–N3` 进行端到端真浏览器验收（`dark` / `light` 双主题、`llm_calls=0`、零污染正式库），并同步 `v2/docs/handbook/05-status-and-gaps.md`。
- **验收清单（逐项打钩留证）**：
  1. **构建与回归门禁**：
     - 前端 `tsc -b && vite build` 零错、`index-*.js < 500 KB`、新增文件 `0 ': any'`；
     - 后端 `pytest -m core` 全绿（验证路由数 `346` 零破坏、封存多 Agent `0` 加载）；
  2. **真浏览器双主题实测（隔离端口，`llm_calls=0`）**：
     - 场景 A（分层前后回退）：跨模块 + 模块内连续跳转 6 步（含 `日K → 历史分时`、`个股A → 个股B`、切领域）→ 顶栏 `←` / `→` / 历史下拉 / `Alt+←` / 浏览器后退前进全部精准还原 + 滚动位置恢复；
     - 场景 B（Keep-Alive 零卸载）：在配置向导、新闻收件箱、行情深度、量化 Tab 分别留下输入/勾选/图表状态后反复横跳 5 大主战区，全部状态 100% 保持且图表 `width > 0` 无白屏塌陷；
     - 场景 C（后台任务与 `F5` 续接）：触发只读/0-LLM 后台任务（如个人冷备或隔离 QDC 同步）后立刻切去盘面看盘，核验顶栏任务胶囊、完成 Toast 跳回、以及 `F5` 刷新后历史栈恢复；
     - 场景 D（兼容回归）：验证 7 类旧 URL（含 `?view=discovery`、`?view=workspace&section=market`、`?view=admin&admin_page=routes`）100% 正常，全程 `0` 控制台报错、`0` 意外 HTTP ≥ 400、`0` 新增 `<canvas>`；
  3. **文档与 Git 收口**：
     - 同步更新 `v2/docs/handbook/05-status-and-gaps.md`（仅动动态台账）；
     - 每个包（`N0` / `N1` / `N2` / `N3` / `N4`）单独原子提交，提交前清净 `_tmp/`。

---

## 四、包间推进规则
- 严格按 **`N0 → N1 → N2 → N3 → N4`** 顺序推进；
- **每完成一个包**立即跑该包对应的编译/测试检查，通过后原子提交一个 Git Commit，再进入下一包；
- 如任一步发现意外兼容问题，立即停止并现场修复，绝不把债带入下一包。
