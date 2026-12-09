# V2 信息架构重排实施计划

> **For Codex:** Execute this plan task-by-task in the current workspace; keep the existing V2 API and data contracts unchanged.

**Goal:** 将 V2 前端从长页面堆叠调整为左侧一级导航、页面顶部二级导航和单一当前子视图，降低信息密度并保留既有研究链路。

**Architecture:** 保留现有六个一级视图和现有业务组件。新增轻量前端 `section` 状态，并同步到 URL；每个一级视图只渲染当前子视图，数据源模块继续使用已经存在的内部页面导航。第一阶段不拆后端、不变更计算逻辑、不新增业务表。

**Tech Stack:** React, TypeScript, Vite, CSS, lucide-react。

---

## Task 1: Freeze Navigation Contract [已完成]

**Files:**

- Modify: `v2/frontend/src/main.tsx`

Work:

1. 定义工作台、领域题材、研究复盘、个股和回测的二级视图枚举。
2. 为每个一级视图提供默认子视图和非法值归一化。
3. 从 URL 读取 `section`，写回 URL 时不丢失现有研究和个股上下文参数。
4. 一级导航、二级导航和跨页跳转统一通过同一状态变更函数。

Acceptance:

- 没有 `section` 的既有链接仍可打开；
- 刷新后当前子视图保持；
- 研究事件、题材、股票和回测参数不丢失；
- 页面切换不发起写入请求。

## Task 2: Add Shared Section Navigation [已完成]

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

新增通用 `SectionNav`，提供当前状态、高亮、键盘焦点和窄屏横向滚动。导航放在一级页面标题下方，数据源内部导航不做重复嵌套。

Acceptance:

- 各模块导航样式一致；
- 当前项清晰可见；
- 长标签不会撑破页面；
- 760px 以下仍可点击和横向浏览。

## Task 3: Split Daily, Domain and Research Surfaces [已完成]

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

工作台：`今日总览 / 市场状态 / 领域观察`。<br>
领域题材：`领域监控 / 题材详情 / 领域配置`，领域配置以 LLM 多轮对话为主流程，生成稿进入透明编辑和质量校验区。<br>
研究复盘：`研究项目 / 结算处理 / 横向比较`。第一切片通过条件渲染控制已有组件，保留原有数据读取和操作回调。

Acceptance:

- 工作台不再同时堆叠公共市场区和领域研究区；
- 领域监控和题材详情可以单独浏览；
- 结算台和比较区不再占据研究项目主视图；
- 题材推送、研究选择和结算按钮保持可用。

## Task 4: Split Stock and Backtest Surfaces [已完成]

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/styles.css`

个股：`个股研究 / 信号归因`。回测：`回测运行 / 结果分析 / 归因约束`。第一切片不改 `StockPanel` 和 `BacktestPanel` 内部计算，只控制外层显示边界；需要大范围拆分的组件延后到单独切片。

Acceptance:

- 个股普通搜索进入个股研究；从信号或研究事件进入信号归因；
- 回测输入、结果、归因和约束内容不同时纵向展开；
- 已保存回测结果仍可查看；
- 不因切换子页面重复执行回测或写入数据。

## Task 5: Responsive and Regression Verification [已完成]

**Files:**

- Modify: `v2/frontend/src/styles.css`
- Test: `v2/frontend` production build

验证 1440px、1024px、760px 和 80%/100%/125% 缩放。检查无横向溢出、导航遮挡、图表固定宽度、长标题覆盖和空/部分/阻断状态错位。

Regression boundary:

- 不修改 FastAPI API、数据库表、评分、收益和回测口径；
- 保留现有 URL `view` 以及研究/个股查询参数；
- 数据中心现有“数据源健康 / 数据浏览 / 全市场板块”切换继续工作；
- R4.0 市场异动反向发现专项不在本轮实现。

Current verification:

- `npm run build` passed: TypeScript compilation and Vite production build both pass.
- `http://127.0.0.1:5173/` returns HTTP 200 from the existing Vite process.
- Browser-side visual verification completed: second-level navigation, URL restoration, research/stock/backtest context retention and responsive layout were checked at the agreed desktop, narrow-screen and zoom settings.

## Structural Surface Split

1. [已完成] 将 BacktestPanel 的 CSS 显示控制替换为显式渲染边界：运行、结果分析、归因约束只挂载各自需要的内容。
2. [已完成] 将 StockPanel 的资料与信号内容拆成显式视图分支，保留原有 API 请求和评分契约。
3. [已完成] 领域配置接入 V2 配置入口：LLM 对话负责澄清研究边界并生成 YAML/Chain JSON，编辑区只作为生成结果的透明复核层，不能绕过质量闸门。
4. [已完成] 通过 TypeScript/Vite 生产构建完成各显示面的回归检查；本切片没有新增业务表、评分逻辑或请求。

### Current Slice Result

第二切片已完成。二级导航现在切换真实的 React 渲染边界，而不是仅用 CSS 隐藏已经挂载的内容：

- `stocks/profile`：搜索、资料事实、评分解释和证据；
- `stocks/signals`：搜索、研究上下文、信号和动作证据；
- `backtest/run`：快照选择、日期/成本/约束、准入、回填和事实探针；
- `backtest/result`：结果摘要、量化分析、净值曲线、口径说明和头部持仓；
- `backtest/attribution`：行业归因/曲线以及 A 股约束和订单事实。

必要的共享历史回测选择器仍保留，以维持当前研究上下文。切分不新增 fallback API、迁移、数据表或评分路径。

## Domain Configuration Flow

1. [已完成] 新增 `POST /api/v2/domains/config/preview`：只解析和校验领域 YAML 与标准 `layers` 产业链 JSON，不写配置文件。
2. [已完成] 新增 `POST /api/v2/domains/config/save`：只有校验通过才写入 `config/domains/{domain_id}.yaml` 与 `config/chains/{domain_id}.json`；默认拒绝同 ID 覆盖，必须显式传入 `overwrite=true`。
3. [已完成] 前端领域配置页接入真实接口；草稿变化后必须重新校验，未通过校验时保存按钮保持禁用，保存成功后刷新已加载领域列表。
4. [已完成] 增加后端校验测试，覆盖标准配置通过、结构不完整阻断、重复保存阻断和显式覆盖。

### Current Boundary

领域配置第三切片已完成。当前主流程是“用户与 LLM 多轮讨论 → 生成 YAML/Chain JSON → 自动回填复核区 → 预览校验 → 显式保存”；编辑区允许用户检查和修正模型输出，但不能绕过本接口质量闸门。LLM 只生成草稿，不自动补齐 A 股映射、不创建领域运行数据，也不改变已有评分和回测口径。

新增 `POST /api/v2/domains/config/chat`：使用 `L0a_domain_wizard` 路由，保留最多 12 条当前对话上下文，返回助手原文、可提取的 YAML/Chain JSON、识别出的领域 ID 和 LLM 路由信息。对话失败只显示可读错误，不写入领域配置。

### Manual Acceptance

1. 打开新版“领域题材 → 领域配置”，在对话框先描述研究方向；继续回答 LLM 的追问，确认范围、周期、数据偏好和重点角度，确认上下文没有丢失。
2. 点击“生成配置草稿”或在对话中要求生成，助手应返回领域 YAML 和产业链 JSON；识别到代码块后，两个编辑区应自动回填，并显示 LLM 来源信息。
3. 点击“校验草稿”，应显示节点数、子链数、细分环节数、映射覆盖率和供给覆盖率；修改任一文本后，保存按钮应立即禁用，重新校验通过后才恢复可用。
4. 点击“保存配置”后，领域列表应刷新并选中新领域；重复保存同一 ID 时应阻断，勾选覆盖后才允许更新。
5. 让 LLM 生成不完整链路，或手动改成缺少根节点、子产业链过少、A 股代码/名称不成对的 JSON，应显示明确错误且不能写入文件。
6. 当产业链 JSON 为空、ID 不一致或仍为旧版结构时，对话区应出现“补全/重新生成标准产业链 JSON”操作；点击后模型只补链，结果自动回填并可再次校验。
