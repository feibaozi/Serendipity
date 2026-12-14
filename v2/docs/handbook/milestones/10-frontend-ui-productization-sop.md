# 10 · 前端产品化视觉与交互动效翻新施工 SOP（包 U0–U5）

> **状态**：当前有效施工 SOP（继 [08 QDC 双库对齐 SOP](08-qdc-alignment-construction-sop.md) `v2.0-qdc-unified` 与 [09 瘦身还债 SOP](09-slimming-and-debt-repayment-sop.md) `v2.1-slim-clean` 收口后启用的第三阶段产品化翻新规范）  
> **负责范围**：在保持全部后端业务契约、QDC 统一双库零污染、URL 路由协议兼容与主包 `<500 KB` 预算的前提下，渐进接入 **Tailwind CSS v4 + Motion (`motion/react`) + TradingView `lightweight-charts` v5 + `@tanstack/react-table` + `react-resizable-panels` + `cmdk` + `sonner`**，融合 **BoardUI / beUI / Magic UI / Aceternity UI / Watermelon UI / Libraries.dev / bencho** 的视觉与动效资产，将 Serendipity V2 从开发期预览全面升级为**产品级金融投研终端**（包 U0–U5）。  
> **本文权威定义**：技术栈增量边界、视觉与动效规范、每包精确改造目标文件、硬性通过判据、性能与无障碍红线及回滚策略；**本 SOP 不记录动态进度或“唯一下一步”**，实际执行状态统一增量更新至 [05-status-and-gaps.md](../05-status-and-gaps.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[06 运行与红线](../06-operations-and-guardrails.md)、单 Agent 审批 SOP 及 Obsidian 独立 SOP 并行有效；翻新仅聚焦前端表现与交互层，**严禁突破数据口径、隔离边界与权限闸门**。  
> **最近核对**：2026-12-10（对照 `v2.1-slim-clean` / `efa68d5` 前端目录结构、Vite 8 构建产物与用户确认的 V2 旗舰交互预览方向）

---

## 一、产品化视觉目标、技术栈增量与硬红线

### 1.1 目标视觉定位与核心升级对照

| 维度 | 翻新前基线（`v2.1-slim-clean`） | 翻新后产品级终态（`v2.2-ui-productized`） | 核心参考与来源 |
|---|---|---|---|
| **视觉语言与双主题** | 浅色固定硬编码色值（`#17212b`/`#276f78`/`#eef2f5`）、28px 背景网格噪点、无暗色模式 | **双主题一键切换**（暗夜金融终端 Dark / 浅色专业研报 Light），统一语义 Design Token、微弱极光氛围、1px 镜面顶边高光、全站等宽数字 `tabular-nums` | BoardUI 语义 Token + Aceternity `Spotlight` |
| **动效与交互质感** | 基础 CSS hover/transition，缺物理弹簧节奏与聚焦反馈 | `motion/react` 弹簧物理曲线、`MagicCard` 鼠标追踪聚光灯、`FluidTabs` 滑动指示条、`NumberTicker` 数字滚动、`ShimmerButton`、`BorderBeam`、`ThinkingOrbs`、3D 视差卡、可选 `FloatingDock` 与可选极轻 Web Audio 合成音（默认静默） | Magic UI + Aceternity UI + Watermelon UI + Libraries.dev + bencho |
| **金融级专业可视化** | 静态表格 + 基础折线图，缺 K 线交互、缺板块面积热力图、缺收益热力日历与产业链光束传导 | **TradingView `lightweight-charts` v5** 交互 K 线（OHLC + 成交量 + MA5/MA20 + VWAP + 除权标记 + 十字光标）、**东财板块 Treemap 热力图 + 可拖拽分栏**、**市场情绪温度计 + 宽度分布图**、**个股五维雷达图**、**新闻产业链 `AnimatedBeam` 传导光束**、**回测 `Returns Calendar` 热力日历** | TradingView OSS + ECharts 6.1 + beUI Charts + Magic UI `AnimatedBeam` + `react-resizable-panels` |
| **AI 工作台与效率工具** | 普通表单态展示单 Agent 计划与新闻引用，缺全局快捷键 | 全局 **`Ctrl+K` 命令面板**（`cmdk`）、**景深堆叠 Toast 通知栈**（`sonner`）、**beUI `Approval Card` + `Context Meter` + BoardUI 曲线树 `Agent Log`**、**beUI `Citations` 溯源悬停浮窗** | BoardUI + beUI Agents + `cmdk` + `sonner` |

### 1.2 允许新增的前端开源依赖清单（全部 MIT / Apache-2.0，兼容 React 19 + Vite 8）

| 依赖包 | 职责 | 打包与加载策略 |
|---|---|---|
| `tailwindcss` + `@tailwindcss/vite` | Tailwind CSS v4 引擎（与既有 `styles/*.css` 渐进共存） | 编译期按需生成原子样式，零 JS 运行时开销 |
| `motion`（导入 `motion/react`） | React 19 官方兼容弹簧与布局动效引擎 | 拆入独立 `vendor-motion` chunk |
| `clsx` + `tailwind-merge` | `cn()` 样式类名合并工具 | 极轻工具（<4 KB） |
| `lightweight-charts`（v5） | TradingView 开源专业金融 K 线/净值 Canvas 图表 | **独立懒加载** `vendor-lightweight-charts` chunk，严禁打入主包 |
| `@tanstack/react-table` | 高密度可排序/筛选/展开数据表引擎 | 拆入 `vendor-table` chunk |
| `react-resizable-panels` | 专业终端可鼠标拖拽调整宽度的多栏布局 | 按需引入 |
| `cmdk` | 无障碍 `Ctrl+K` 全局命令面板 | 轻量原语，挂载于应用壳 |
| `sonner` | 景深堆叠弹簧通知栈 | 挂载于应用壳 |

> **源码自拥原则**：BoardUI / beUI / Magic UI / Aceternity UI / Watermelon UI / Libraries.dev / bencho 的视觉组件**一律以清晰、强类型、可自由维护的本地源码形式**沉淀在 `v2/frontend/src/components/ui/`，不依赖任何付费 Pro 私有源或外部 CDN 运行时。

### 1.3 全包绝对红线（不可违背）
1. **业务数据口径零伪造、零降级破坏**：
   - 严禁为“画面好看”伪造假行情、假涨跌分档或假成员分母；所有可视化必须真实绑定既有后端 API 数据，局部缺失严格遵守 [ADR-02](../04-decisions-and-glossary.md)（如东财 `expected_member_count=NULL`、`member_ranking_ready=False`，财务 `current_revision`，新闻 `intraday_usable=False` 与「仅日级/盘后研究口径，不用于盘中时序」）。
   - 严禁破坏已验收的交互防回弹契约（每日简报草稿日期输入不吞键不回弹、越界日期局部降级不崩页、刷新同版）。
2. **主包体积与懒加载红线**：
   - 生产构建主包 `dist/assets/index-*.js` 必须始终 **`< 500 KB`**；
   - 重型可视化依赖（`lightweight-charts`、`echarts`、`react-force-graph-3d` / `GraphCanvas`）必须保持独立 chunk 且按需懒加载。
3. **特效应服务专业投研，支持无障碍降级**：
   - `BorderBeam`、`ThinkingOrbs`、`ShimmerButton` 仅用于高价值行动点、运行态与 AI 推理态，**禁止在全页数据表单元格上堆砌干扰阅读的闪烁流光**；
   - 全站必须支持 `@media (prefers-reduced-motion: reduce)` 与内置“减弱动效”偏好开关，自动关闭流光、极光漂移与 3D 视差；
   - Web Audio 合成音效默认**关闭**，仅由用户主动开启。
4. **URL 协议、封存隔离与后端红线**：
   - 完整保留既有 URL 查询参数协议（`?view=admin`、`?tool=visual-workbench`、`?tool=research-lab` 等）；
   - 严禁删除或破坏 `pages/Research*.tsx` 等封存多 Agent 前端源码；
   - 保持 `api/client.ts` 与 `styles.css` 为薄出口文件，`DataSourcesPanel` 保持强类型无 `: any` 透传；
   - 不得修改 `.env`、不得写入 D 盘正式双库或 `D:\数据\QDCData`、不得触发付费 LLM 调用或开启自动后台调度。

---

## 二、前置基线与人工授权关口

### 2.1 前置已就绪基线
- 仓库已立稳于 **`v2.1-slim-clean`** + 规则持久化提交 `efa68d5`：前端三大单体已拆清（`main.tsx` 750 行、`client.ts` 9 行、`styles.css` 8 行、主包 `360.45 kB`），后端 `pytest -m core` 25 秒全绿。
- 用户已体验并确认 V2 旗舰预览方向（支持渐进接入 Tailwind v4、可接受较大工程量、偏向产品级专业金融终端 + 丰富动效）。

### 2.2 人工授权关口

| 关口 | 涉及包 | 需确认事项 | 禁止的越权行为 |
|---|---|---|---|
| **FU1 · 新增前端依赖安装** | U0 | 确认安装 §1.2 所列 10 个 MIT/Apache-2.0 前端包（本 SOP 已获用户原则同意，安装后锁入 `package-lock.json` 并核验零高危冲突） | 擅自引入闭源/Pro 付费包或 CSS-in-JS 运行时重库 |
| **FU2 · 可选后端只读补充字段** | U1、U3（仅当需要时） | 若某图表（如 11 档涨跌分布直方图或个股近 60 日 K 线序列）现有 API 尚未返回对应字段，优先复用既有只读接口；确需补字段时仅允许追加向后兼容的只读聚合字段并补齐 `core` 单测 | 擅自修改现有字段语义、破坏既有接口响应结构或修改数据库 Schema |

---

## 三、分包施工细则（包 U0 – 包 U5）

> **执行顺序铁律**：严格按 **U0 → U1 → U2 → U3 → U4 → U5** 推进；每包完成必须通过 `tsc -b && vite build`（主包 `<500 KB`）+ 隔离浏览器真机实显验收，并形成单笔语义化 Git 提交后，方可进入下一包。

---

### 包 U0 · Tailwind v4 渐进接入、双主题设计系统、动效原语库与应用壳重塑

**目标**：搭好全站产品级 UI 基座与动效原语库，在不破坏任何旧页面显示的前提下，立刻让全站获得**暗夜终端 / 浅色研报双主题、`Ctrl+K` 全局命令面板、实时跑马灯、磁吸 Dock 与 `sonner` 堆叠通知栈**。

**具体动作**：
1. **渐进接入 Tailwind CSS v4 与拆包配置**：
   - 在 `v2/frontend` 安装 §1.2 所列开源依赖；
   - 更新 [v2/frontend/vite.config.ts](../../../frontend/vite.config.ts)：加入 `tailwindcss()` 插件，并在 `codeSplitting.groups` 新增 `vendor-motion`、`vendor-lightweight-charts`、`vendor-table`，保证主包 `index-*.js` 保持 `<500 KB`；
   - 新增 `v2/frontend/src/styles/tailwind.css`（使用 `@import "tailwindcss";` 与 `@theme` 绑定语义 Token，**注意通过 `@layer` 与既有 `styles/*.css` 和平共处，避免 Tailwind preflight 破坏旧表/旧按钮排版**）。
2. **语义化 Design Token 与明/暗双主题系统**：
   - 重塑 [v2/frontend/src/styles/tokens.css](../../../frontend/src/styles/tokens.css)：建立完整语义变量（3 级表面 `--surface-0/1/2`、细边框 `--border-subtle/strong`、3 级文字 `--fg-primary/secondary/muted`、A 股红涨绿跌语义色 `--up`/`--down`、金/青强调色、镜面高光 `--rim-highlight`、弹簧缓动变量 `--ease-spring`/`--ease-snap`），移除 28px 背景网格噪点；
   - 新增 `v2/frontend/src/features/theme/ThemeProvider.tsx`：支持 `dark`（暗夜终端）/ `light`（浅色研报）一键切换并持久化 `localStorage`，同步设置 `document.documentElement.dataset.theme` 并派发 `serendipity-theme-change` 事件供 Canvas/ECharts 实时重绘；同步支持「减弱动效」开关与 `prefers-reduced-motion` 自动检测。
3. **沉淀可复用动效原语库（`v2/frontend/src/components/ui/`）**：
   - `cn.ts`（`clsx` + `tailwind-merge`）；
   - `MagicCard.tsx`（鼠标追踪径向聚光灯卡片，Magic UI 风格）；
   - `SpotlightBackdrop.tsx`（柔和极光氛围背景，Aceternity UI 风格）；
   - `FluidTabs.tsx`（基于 `motion/react` `layoutId` 的丝滑弹簧分段标签，Watermelon UI 风格）；
   - `NumberTicker.tsx`（等宽数字弹簧滚动器，beUI/Magic UI 风格）；
   - `ShimmerButton.tsx`（扫光高优先级按钮）；
   - `BorderBeam.tsx`（CSS `@property` 旋转流光边框，Libraries.dev 风格）；
   - `ThinkingOrbs.tsx`（Canvas 多态呼吸光球：`orbit`/`pulse`/`wave`，Libraries.dev 风格）；
   - `TiltCard3D.tsx`（鼠标 3D 倾斜视差 + 镜面光泽卡，Aceternity UI 风格）；
   - `SpringSwitch.tsx`（弹性阻尼开关，bencho 手感）；
   - `SoundEngine.ts`（零素材 Web Audio 合成提示音 `tick`/`pop`/`chime`，默认关闭）；
   - `MarketMarquee.tsx`（双轨无缝悬停暂停行情跑马灯，Magic UI 风格）；
   - `CommandPalette.tsx`（基于 `cmdk` 的 `Ctrl+K` 全局命令搜索：支持快速跳转 6 主视图、管理页、单 Agent 实验室、可视化工作台、直接输入 6 位代码跳转个股研究、或切换领域/主题）；
   - `FloatingDock.tsx`（macOS 磁吸放大底部快捷栏，Aceternity UI 风格，支持折叠/展开）；
   - `ToastProvider.tsx`（接入 `sonner` 景深堆叠通知，同步联动主站操作反馈）。
4. **应用壳升级**：
   - 更新 [v2/frontend/src/main.tsx](../../../frontend/src/main.tsx) 与 [v2/frontend/src/features/shell/navigation.tsx](../../../frontend/src/features/shell/navigation.tsx)：集成毛玻璃侧边栏/顶栏、双主题切换、`Ctrl+K` 快捷入口、可选交互音效开关、顶部只读行情跑马灯与 `sonner` 通知，保持 `main.tsx` 简洁（`<800` 行）。

**禁止事项**：不得破坏既有 6 主视图与 2 工具页的功能逻辑；不得让 Tailwind preflight 导致旧组件排版塌陷；不得在未操作时发出声音。

**通过判据**：
- `v2/frontend` 执行 `tsc -b && vite build` 零错误通过，主包 `index-*.js < 500 KB`；
- 隔离浏览器验证：暗夜终端 ↔ 浅色研报一键切换正常、`Ctrl+K` 键盘呼出并成功跳转 `600519` 与任意视图、`FloatingDock` 磁吸缩放流畅、原有 9 视图 0 崩页/0 5xx/0 控制台错误；
- 独立提交：`feat(ui-u0): integrate Tailwind v4, dual-theme tokens, motion UI kit, and terminal shell`。

**停止条件**：Tailwind 样式重置导致现有页面大面积布局错位，或主包超过 `500 KB` 时，立即修正 `@layer` 隔离与拆包规则后再继续。

---

### 包 U1 · 今日研究简报首屏重塑（情绪温度计 + Bento 聚光灯 + 宽度分布 + 溯源浮窗）

**目标**：将用户每天打开的第一个页面「今日研究简报」打造成高信息密度、层次通透、切换日期丝滑联动的投研驾驶舱首屏。

**目标改造文件**：
- `v2/frontend/src/features/workspace/{DailyBriefView,WorkspacePage,WorkspacePanels}.tsx`
- `v2/frontend/src/components/{DailyResearchBriefPanel,DailyBriefTextEvidence}.tsx`
- `v2/frontend/src/styles/workspace.css`

**具体动作**：
1. **首屏 MagicCard Bento 全景重构**：
   - **市场情绪温度计卡**：用动态半圆弧渐变仪表盘 + 弹簧指针可视化 `market.environment.total_score`、`regime_label` 与 `confidence`；
   - **全市场宽度与分布卡**：以真实 `market.breadth`（`up_count` / `down_count` / `limit_up_count` / `limit_down_count` / `broken_board_count` / 元口径成交额）驱动高对比进度条、结构柱状图与 `NumberTicker` 数字滚动（若现有 API 仅含汇总宽度而不含 11 档分箱，**严禁造假分箱**，以真实涨/跌/涨停/跌停/炸板构成直观分布，或按 FU2 在后端只读补充真实分箱）；
   - **关键状态卡**：融合平台更新日/事实所属日三时间标签、QDC 9 域水位健康胶囊与快捷跳转。
2. **日期控件与越界降级体验精修**：
   - 将日期快捷切换升级为 `FluidTabs` + 现代草稿日期输入控件，**100% 保留不吞键、不回弹、越界日期局部降级不崩页、刷新同版契约**；
   - 切换日期时所有数值与进度条执行平滑过渡动画，无闪烁白屏。
3. **每日简报文本影响溯源卡片**：
   - 用 beUI `Citations` 风格的悬停溯源浮窗重构 `DailyBriefTextEvidence.tsx`，清晰展示引用新闻原文摘要、`available_date` 与精致的 `仅日级/盘后研究口径，不用于盘中时序` 徽章。

**通过判据**：
- `tsc -b && vite build` 通过，主包 `< 500 KB`；
- 隔离浏览器验证：`2026-12-08` ↔ `2026-12-07` ↔ 越界 `2025-01-02` 切换流畅、不吞键不回弹、越界局部降级、刷新同版、暗夜/浅色双主题文字清晰、0 外部行情请求；
- 独立提交：`feat(ui-u1): redesign Daily Brief with spotlight bento, sentiment gauge, and citations`。

---

### 包 U2 · 市场发现与东财 1,094 板块重塑（Treemap 热力图 + 可拖拽分栏 + TanStack 高密度表）

**目标**：让 1,094 个东财板块从平铺列表升级为“一眼看清全市场资金流向热点 + 自由拖拽分栏查成分股”的专业盘面发现终端。

**目标改造文件**：
- `v2/frontend/src/features/discovery/{DiscoveryPage,MarketDiscoveryView}.tsx`
- `v2/frontend/src/components/{MarketDiscoveryPanel,FullMarketSectorPanel}.tsx`

**具体动作**：
1. **东财板块面积热力图（Treemap）**：
   - 新增懒加载组件 `components/discovery/SectorTreemapPanel.tsx`（基于已有 ECharts 6.1 `treemap` 或高帧率交互布局），按成交额/观测热度映射面积、按涨跌幅映射 A 股红绿深度色阶；
   - 悬停高亮展示板块名称/代码/涨跌幅/主力净流入/已观测成员数；点击任意热力块即时选中并联动右侧成分股明细。
2. **可拖拽双栏工作台（`react-resizable-panels`）**：
   - 桌面端用 `PanelGroup` + 可视化拖拽手柄分隔「左侧热力图/板块列表」与「右侧板块成员资金与异动明细」，移动端自动优雅退化为上下堆叠。
3. **TanStack Data Table + Watermelon `Filter Disclosure`**：
   - 用 `@tanstack/react-table` 重构板块排行表：粘性表头、多列排序（涨跌幅/主力净流入/已观测成员数）、内联资金占比进度条、行点击丝滑展开代表观测成员；
   - 将行业/概念/涨幅阈值/搜索筛选收入可平滑展开收起的 `Filter Disclosure` 抽屉；
   - 完整保留 ADR-02 诚实口径提示（`expected_member_count=NULL`、`member_ranking_ready=False`、「仅已观测成员统计」）。

**通过判据**：
- `tsc -b && vite build` 通过，主包 `< 500 KB`；
- 隔离浏览器验证：1,094 东财板块加载流畅无卡顿、Treemap 点击联动右侧成员明细、中间分栏手柄可顺滑左右拖拽、筛选抽屉与排序正常、暗夜/浅色双主题正常；
- 独立提交：`feat(ui-u2): add sector treemap, resizable workbench split, and TanStack data table`。

---

### 包 U3 · 个股研究与领域产业链传导重塑（TradingView K 线 + 3D 雷达卡 + AnimatedBeam 光束）

**目标**：打造全站最具辨识度的两大核心投研界面——专业交互 K 线 + 3D 五维雷达评分卡，以及直观呈现“新闻 → 标准对象 → 跨领域个股”的动态产业链光束图。

**目标改造文件**：
- `v2/frontend/src/features/research/{ResearchPage,StockResearchView,StockPanel}.tsx`
- `v2/frontend/src/features/domains/{DomainResearchView,DomainPanels}.tsx`
- `v2/frontend/src/components/{DomainTextEvidence,StandardTargetImpacts,NavigationImpactList}.tsx`
- `v2/frontend/src/styles/{research,domain}.css`

**具体动作**：
1. **个股研究 · TradingView `lightweight-charts` v5 专业 K 线（独立懒加载）**：
   - 新增 `components/charts/TradingViewKlineChart.tsx`（使用 `lightweight-charts` v5 `chart.addSeries(CandlestickSeries, ...)` + `HistogramSeries` 成交量 + `LineSeries` MA5/MA20/VWAP + 除权/ST/停牌标记 + 实时十字光标 OHLCV 浮层）；
   - 自动响应暗夜/浅色主题切换与容器 `ResizeObserver` 自适应，零内存泄漏（卸载时调用 `chart.remove()`）；
   - 对接真实 QDC `stock_daily` 与 `stock_adj_factor` 接口数据，支持 `hfq / raw` 复权切换与交易日切换。
2. **个股评价 v3 · Aceternity `TiltCard3D` + 五维雷达图**：
   - 用 `TiltCard3D` 包装个股 `stock_fact_rule_v3` 核心评分卡，内嵌动态 SVG/ECharts 五维雷达图（量价流动性 / 估值水位 / 主力资金 / 财务质量 / 交易风险态），缺失维度按 ADR-02 明确标注 `partial/missing` 并保持权重重归一化透明披露，同时清晰展示 `current_revision` 提示。
3. **领域研究与新闻轻导航 · Magic UI `AnimatedBeam` 产业链信号传导图**：
   - 新增 `components/domain/SignalBeamFlow.tsx`：消费真实 `target_impacts` / `brief_impacts` 与领域对象绑定数据，三列展示「催化/风险事件源 → 标准对象（高亮跨领域共享枢纽如 `AI服务器整机`）→ 绑定 A 股标的」，用持续流动的 SVG 发光能量光束区分正向（红金）与负向（青绿）；
   - 点击中间对象实时高亮关联传导路径；悬停角标弹出 beUI `Citations` 原文溯源浮窗，清晰呈现 `intraday_usable=False` 与盘后研究标识；
   - 保留原有列表视图一键切换（`FluidTabs`：光束视图 / 列表明细视图），确保高信息密度阅览与视觉洞察兼得。

**通过判据**：
- `tsc -b && vite build` 通过，`vendor-lightweight-charts` 独立拆包且主包 `< 500 KB`；
- 隔离浏览器验证：`600519` 真实 K 线缩放/十字光标/除权点/五维雷达（`69.13 / B`）与 3D 视差卡片正常、切 `2026-12-07` 与 `hfq/raw` 联动正确、领域页 `ai_server` & `data_center_infrastructure` `AnimatedBeam` 光束与溯源浮窗正常、双主题无错色；
- 独立提交：`feat(ui-u3): add TradingView K-line, 3D 5-dim stock radar, and AnimatedBeam signal flow`。

---

### 包 U4 · 回测复盘、单 Agent 实验室与管理页盘后工作台重塑

**目标**：补齐回测、单 Agent 实验室与系统管理 3 个高频专业工具页的视觉最后一公里，让全站所有入口拥有完全一致的产品级语言。

**目标改造文件**：
- `v2/frontend/src/features/backtest/BacktestPage.tsx`、`features/backtests/BacktestView.tsx`、`components/{BacktestPanel,BacktestAnalyticsPanel,BacktestIndustryAttributionPanel,BacktestIndustryCurvePanel}.tsx`
- `v2/frontend/src/pages/ResearchLab.tsx`
- `v2/frontend/src/pages/AdminPage.tsx`、`features/admin/DataSourcesPanel.tsx`、`components/admin/QdcWatermarkPanel.tsx`

**具体动作**：
1. **静态回测复盘 · `Returns Calendar` 收益热力日历**：
   - 新增 `components/backtest/ReturnsCalendar.tsx`（beUI Charts 风格），消费真实静态回测日度收益与 `a_share_fact_check_v2` 执行约束结果，用色彩深浅直观展示每日盈亏、黄点角标标出真实涨跌停/ST/停牌/除权日，悬停展示当日策略收益 vs `000300.XSHG` 基准超额；
   - 将既有收益曲线与行业归因面板同步升级为暗夜/浅色双主题语义卡片与 `FluidTabs` 复权切换（`hfq` / `raw`）。
2. **单 Agent 量化实验室（`/?tool=research-lab`）· AI 原生审批工作台**：
   - 引入 **beUI `Approval Card` + `Context Meter` 进度环 + BoardUI 曲线树 `Agent Log` + Libraries.dev `ThinkingOrbs` & `BorderBeam`** 重构会话详情、数据集目录（`qdc.stock_daily`）、待审 `submit_plan` 审批区与不可变成果下载卡；
   - **严格保留隔离契约**：零调用封存多 Agent 路由、绝不绕过人工审批。
3. **系统管理页（`/?view=admin`）· 流光盘后一键更新与 9 域水位中心**：
   - 升级 `QdcWatermarkPanel.tsx`：将「今日盘后一键更新（`qdc_eod_update`，0 LLM）」包装为 **`BorderBeam` 流光行动卡 + `ThinkingOrbs` 运行呼吸态 + 4 步状态卡片**（9 域同步 → 水位 → 精选 `imai_news` → 简报只读校验），执行完成后触发 `sonner` 堆叠通知；
   - 9 域水位表与 7 个管理页签统一升级为双主题现代卡片与高密度表格；**保持 `DataSourcesPanel` 强类型 props（0 `: any`），进入管理页 0 写请求、0 旧扫描、自动调度保持关闭**。

**通过判据**：
- `tsc -b && vite build` 通过，主包 `< 500 KB`；
- 隔离浏览器验证：回测页真实执行一次回测并验证 `Returns Calendar` 与 `hfq/raw` 切换、`/?tool=research-lab` 正常展示 28 会话与审批卡（0 封存多 Agent 路由调用）、`/?view=admin` 进入 0 写请求并实点 1 次 `qdc_eod_update`（0 LLM）验证流光执行态与通知栈；
- 独立提交：`feat(ui-u4): upgrade Backtest Returns Calendar, ResearchLab Approval UI, and QDC EOD studio`。

---

### 包 U5 · 双主题全站精修、无障碍与性能审计、全站总验收与 `v2.2-ui-productized` 打标

**目标**：清除过渡期冗余旧 CSS，完成暗夜/浅色全站视觉抛光、性能与无障碍收口，通过真实双库 9 视图 × 双主题总复验并打新里程碑标签。

**具体动作**：
1. **CSS 精简与对比度审查**：
   - 清理 `styles/*.css` 中已被 Tailwind v4 与新 `components/ui/` 替代的冗余旧规则，降低总 CSS 体积；
   - 逐页排查暗夜终端与浅色研报两套主题的文字/边框/表格/表单/滚动条/ECharts/Canvas 对比度（确保无“白底白字”“黑底黑字”或图标不可见问题）。
2. **动效无障碍与包体积最终审计**：
   - 实测开启浏览器 `prefers-reduced-motion: reduce` 或顶部“减弱动效”开关后，所有循环流光、极光漂移、跑马灯与 3D 倾斜均平滑停止；
   - 核验最终构建产物：`index-*.js < 500 KB`，`vendor-lightweight-charts` / `vendor-echarts` / `GraphCanvas` 全部独立分包懒加载。
3. **全站总复验与收口打标**：
   - 跑通后端 `pytest -m core --basetemp ../../_tmp/pytest-ui-u5`（`<30s` 全绿，清理临时目录）确认零后端回归；
   - 在隔离双库镜像（或重启后的正式 `8703/5173` 只读）完成 **9 视图 × 2 主题（暗夜 + 浅色）** 真实浏览器总复验：今日简报、市场发现（Treemap + 拖拽分栏）、领域研究（`AnimatedBeam` + 溯源）、个股研究（K 线 + 3D 雷达）、研究跟踪、静态回测（`Returns Calendar`）、可视化工作台（`/?tool=visual-workbench`）、单 Agent 实验室（`/?tool=research-lab`）、系统管理（`/?view=admin` + `qdc_eod_update`）以及全局 `Ctrl+K` / `FloatingDock` / `sonner` 通知，要求 **0 控制台错误、0 404/5xx、0 外部行情请求**；
   - 清理全部 `_tmp/ui-*`，核验 `v2/docs/handbook/` 全套内链 0 失效，更新 [05-status-and-gaps.md](../05-status-and-gaps.md) 收口台账；
   - 提交 `chore(ui-u5): polish dual themes, reduced-motion accessibility, and close out U0-U5` 并创建附注里程碑标签 **`v2.2-ui-productized`**。

**通过判据**：
- `tsc -b && vite build` 零错误且 `index-*.js < 500 KB`；
- 后端 `pytest -m core` 全绿 `<30s`；
- 9 视图 × 2 主题真实浏览器验收全部通过并留证；
- `v2/docs/handbook/` 全内链 0 失效，工作区干净，标签 `v2.2-ui-productized` 已落库。

**停止条件**：任一主题出现严重对比度失效、主包超出 `500 KB`、或任一核心业务交互（日期控件、复权切换、审批边界、管理页 0 写库）出现回归时，修复前禁止打标。

---

## 四、通用验证、留证与回滚规范

1. **四级证据严格分记（严禁混算）**：
   - `静态与类型检查（tsc -b）` ≠ `生产构建与体积检查（vite build）` ≠ `隔离双库浏览器实显（含双主题交互）` ≠ `正式 8703/5173 运行`。
2. **隔离环境与零污染纪律**：
   - 浏览器验收如涉及写操作（如点击 `qdc_eod_update` 或运行回测），必须使用 `_tmp/ui-<包号>/` 下的 `serendipity_app.sqlite` 在线只读备份副本，绝不污染 D 盘正式库，验完即删；
   - `v2/backend` 回归严格按 [AGENTS.md](../../../../AGENTS.md) 使用 `--basetemp ../../_tmp/pytest-<tag>` 并在提交前清理。
3. **单包提交与秒级回滚**：
   - U0–U5 严格一包一提交（`feat(ui-u0)` … `chore(ui-u5)`），任意一包出现视觉或交互不满意可直接 `git revert <commit>`，或紧急退回 **`v2.1-slim-clean`** 稳定基线。
4. **文档防腐化**：
   - 逐包施工指标（构建时间、主包/分包体积、浏览器实测项、Git commit hash）一律写入 [05-status-and-gaps.md](../05-status-and-gaps.md)；绝不向本 SOP 追加日期流水。
