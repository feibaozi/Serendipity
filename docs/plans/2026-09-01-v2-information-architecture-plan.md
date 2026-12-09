# V2 Information Architecture Implementation Plan

> **For Codex:** Execute this plan task-by-task in the current workspace, keeping the existing V2 APIs and data contracts unchanged.

**Goal:** 将新版前端从“一个一级页面堆叠多个功能区”调整为“左侧一级导航 + 页面顶部二级导航 + 一次只显示一个子视图”，降低页面拥挤并保持现有跨页工作流可用。

**Architecture:** 保留现有六个一级视图和后端接口，在 `main.tsx` 增加按一级视图划分的二级视图状态。二级视图写入 URL 的 `section` 参数，跨页跳转仍沿用现有 `view`、研究筛选和股票上下文参数。数据组件不重写，只按当前子视图选择性渲染；数据源模块继续保留其已经验证过的内部导航作为局部模式。

**Tech Stack:** React, TypeScript, Vite, CSS, lucide-react。

---

## Information Architecture

一级导航保持不变：

```text
工作台 | 领域题材 | 研究复盘 | 个股评分 | 数据源 | 回测复盘
```

二级视图目标：

| 一级视图 | 二级视图 | 当前承载内容 |
|---|---|---|
| 工作台 | 今日总览 | 市场环境、市场快照、每日简报摘要 |
| 工作台 | 市场状态 | 公共市场区、事实依据 |
| 工作台 | 领域观察 | 领域选择、简报、新闻、产业链、题材摘要 |
| 领域题材 | 领域监控 | 领域概览、产业链机会和领域题材列表 |
| 领域题材 | 题材详情 | 题材列表、评分、阶段、催化、个股和研究入口 |
| 领域题材 | 领域配置 | 第一阶段只保留入口占位，正式领域管理入口在后续切片接入 |
| 研究复盘 | 研究项目 | 研究事件列表和当前事件详情 |
| 研究复盘 | 结算处理 | 样本成熟度、结算待办、批量重新结算和动作信号统计 |
| 研究复盘 | 横向比较 | 同题材、跨领域、识别模式和稳定性比较 |
| 个股评分 | 个股研究 | 搜索、个股画像、评分和证据 |
| 个股评分 | 信号归因 | 信号、组合、贡献和复盘上下文 |
| 数据源 | 数据源健康/数据浏览/全市场板块 | 继续复用现有 `DataSourcesPanel` 内部导航 |
| 回测复盘 | 回测运行/结果分析/归因约束 | 第一切片保留组件内部结构，先通过外层导航减轻其他页面压力 |

“领域配置”在本切片只作为信息架构预留，不创建空的误导性功能页；如果现有 V2 没有实际领域管理组件，则显示明确的后续接入状态，并提供回到领域监控的入口。

## Task 1: Add Section State Contract

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Test: `v2/frontend` TypeScript build

步骤：

1. 增加 `WorkspaceSection`、`DomainSection`、`ResearchSection`、`StockSection` 和 `BacktestSection` 类型。
2. 增加默认值函数，未知 `section` 参数回到每个一级视图的默认子视图。
3. 增加 `readSectionFromUrl(view)` 和 `syncViewUrl(view, section, filters, context)`，保留现有筛选参数。
4. `changeView` 切换一级视图时，使用该视图默认二级视图；从现有链接进入时不破坏已有 `view` 和业务参数。
5. 点击二级导航时只改变当前视图和 URL，不触发外部数据写入。

验收：

- 直接访问没有 `section` 的旧链接仍能打开对应一级视图；
- 访问未知 `section` 不白屏；
- 刷新页面后当前二级视图保持；
- `domain_id`、`theme_id`、`snapshot_date`、`cohort_key` 等原参数不丢失。

## Task 2: Build Shared Section Navigation

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

新增轻量 `SectionNav` 组件，统一支持：

- 当前项高亮；
- 图标、标签和必要的数量/状态提示；
- 键盘焦点和 `aria-current`；
- 桌面端横向排列，窄屏横向滚动；
- 不使用过长的说明文案占据导航空间。

导航放置顺序：

```text
一级页面标题
↓
全局上下文栏
↓
二级导航
↓
当前子视图
```

验收：

- 六个一级页面的二级导航风格一致；
- 当前子视图一眼可识别；
- 760px 以下不换成不可用的挤压布局；
- 当前模块不会同时显示相邻子视图的主体内容。

## Task 3: Split Workspace and Domain Views

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

工作台拆分为：

- `overview`：市场环境、市场快照和每日简报的核心摘要；
- `market`：公共市场区和事实依据；
- `domain`：领域选择、每日简报、新闻、产业链机会和题材摘要。

领域题材拆分为：

- `monitor`：领域选择、事实依据、领域概览和产业链机会；
- `themes`：领域选择、题材列表和题材详情；
- `config`：没有实际组件时展示后续接入状态，不渲染空白表单。

所有已有按钮继续调用原处理函数。题材跳转到研究时继续通过 `openResearch`，跳转个股时继续通过 `pickStock`，不新增平行状态。

验收：

- 工作台默认只显示今日核心内容；
- 切换到市场状态后不重复显示领域区；
- 切换到领域观察后不重复显示公共市场区；
- 领域监控和题材详情可以互相切换，已选领域和题材不丢失。

## Task 4: Split Research and Stock Views

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

研究复盘先按页面职责拆分：

- `projects`：研究事件列表、选中事件的核心摘要和研究入口；
- `settlement`：`ResearchSampleReadinessPanel` 和 `TradeSignalSummaryPanel`；
- `comparison`：研究事件比较、稳定性、领域比较和识别模式比较。

对于研究事件详情，第一切片保留详情组件内的完整证据链，但通过默认子视图避免与结算台、比较区同时出现。事件详情跳转仍需保留：

```text
domain_id + theme_id + event_date + research_event_id + horizon_days
```

个股评分拆分为：

- `profile`：搜索和个股画像、评分、财务、行情和证据；
- `signals`：信号日组合、贡献、拖累和来源上下文。

如果信号上下文进入个股页，默认切换到 `signals`；普通股票搜索默认进入 `profile`。

验收：

- 研究项目、结算处理和横向比较不再同时纵向堆叠；
- 选中研究事件后可切换子视图且事件不丢失；
- T+5/T+10/T+20 状态和结算按钮仍可用；
- 从研究事件进入个股后，返回仍保留事件筛选；
- 普通个股搜索不带入旧信号上下文。

## Task 5: Add Backtest Presentation Boundaries

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

第一切片不拆写 `BacktestPanel` 内部计算逻辑，只增加外层子视图边界：

- `run`：输入快照、日期、准入、策略和执行按钮；
- `result`：净值、收益、风险指标和历史结果；
- `attribution`：行业归因、行业曲线、订单观察和执行约束。

如果无法在不重写大量组件的情况下完整分离，则保留回测组件内部结构，并只对“输入区”和“结果区”做折叠/分组，不为了导航改动回测计算。

验收：

- 现有回测快照选择、准入提示和执行按钮不受影响；
- 已保存结果仍可查看，即使当前快照不可执行；
- 行业曲线、订单观察和约束说明没有改变口径；
- 重复点击导航不会重新执行回测。

## Task 6: Responsive and Regression Verification

**Files:**

- Modify: `v2/frontend/src/styles.css`
- Test: `v2/frontend` production build

检查范围：

- 1440px 桌面窗口；
- 1024px 窄桌面窗口；
- 760px 移动宽度；
- 浏览器缩放 80%、100%、125%。

重点检查：

- 页面宽度由内容区自适应，不出现固定图片式宽度；
- 二级导航不遮挡页面标题和筛选栏；
- 表格使用局部滚动，不撑破页面；
- 图表保持最小高度和流式宽度；
- loading、empty、partial、blocked、error 状态布局稳定；
- 长领域名、长题材名和长任务 ID 不覆盖相邻内容。

## Data and Compatibility Boundary

- 不修改 FastAPI 路由和数据库表；
- 不改变题材评分、阶段、动作信号、收益结算和回测口径；
- 不新增市场异动反向发现功能；
- 不删除已有组件，先通过视图切换减少同时渲染内容；
- 旧的 `view` URL 参数继续有效；
- 新的 `section` 只控制前端显示，不参与业务计算；
- 页面切换不应触发外部数据写入或重新生成事实。

## Completion Criteria

1. 六个一级视图均有统一的页面标题和二级导航；
2. 工作台、领域题材、研究复盘和个股评分可以一次只展示一个主子视图；
3. 数据源顶部导航保持现有功能并作为统一交互参考；
4. 研究、个股、回测跨页参数和返回路径不丢失；
5. TypeScript/Vite 构建通过；
6. 在四种窗口/缩放组合下无横向溢出、重叠和不可点击控件；
7. 现有 API 和数据事实行数不因页面切换发生变化。
