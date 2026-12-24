# Serendipity V2 前端空间排版与宽屏工作台重构分包 SOP（三波 7 包）

> **文档性质**：实施计划（Plan / SOP），非静态手册；不记录过时执行日志，施工进度与验收回执统一沉淀于 `v2/docs/handbook/05-status-and-gaps.md`。
> **创建日期**：2026-12-24
> **基线提交**：`3365186`（`main`，`pytest -m core 251/251`，`index-*.js = 482.53 kB`，`0 ': any'`，手册 37 文件 365 链 `broken=0`）
> **变更范围**：纯前端空间排版 / CSS 布局系统 / JSX 网格重组（**0 后端 API 变更、0 数据库写入、0 付费 LLM 调用**）

---

## 0. 背景与核心目标

当前 Serendipity V2 已建成完整的六大认知主战区（`01 盘面总控`、`02 领域图谱`、`03 新闻情报`、`04 个股验证`、`05 量化工作坊`、`06 外部参考`）及系统管理，但在桌面端（`1440px–1920px+`）存在三项共性空间效率瓶颈：

1. **外壳带宽浪费**：左侧导航固定 `248px`（且 `.side-nav-zones` 仍遗留旧版 `repeat(5, minmax(66px, 1fr))` 导致 6 大战区纵向分布不均），主内容区 `--content-max` 锁死在 `1360px`；在 `1920×1080` 桌面显示器下两侧留白超过 `310px`。
2. **全站等宽纵排堆叠**：除 `06 外部参考` 与 `研究工作台` 外，绝大多数核心页（特别是 `04 个股尽调` 10 张全宽卡纵向 5.5 屏、`05 量化工作坊` 全宽表单压在图表上方、`01 盘面总控` 驾驶舱与行情深度各块上下堆叠）缺乏左右非对称分栏与「左控右画 / 主图+侧栏 / 粘性辅助轨」的桌面金融终端骨架。
3. **跨卡视觉节奏趋同**：主图表、高频对照表、玻璃箱计算拆解区与人工备注/气泡操作区高度同质化堆叠，导致用户无法在看图、看筹码或跑因子的同时，视线零跳转地对照自己的备注、图谱暴露或 8 维风格暴露。

本 SOP 通过 **三波（Wave 1 / Wave 2 / Wave 3）共 7 个原子包（`L0`–`L6`）**，在不改动任何业务数据流与后端契约的前提下，完成：
- **左导航合理瘦身**（`248px → 200px`，并修复 6 战区等高网格与 3D 轨道徽标比例）；
- **宽屏画布响应式解放**（`1360 → 1480 / 1640 / 1760px`，1920 屏净增约 `+320px` 有效作业宽度）；
- **统一 4 套可复用空间骨架原语**，对 6 大战区与系统管理按内容密度精准分栏、按主次分配宽高。

---

## 1. 全局空间设计系统与硬红线

### 1.1 硬红线（所有 7 个包强制遵守）

| 约束维度 | 强制要求 |
|---|---|
| **零后端/零数据副作用** | 严禁修改 `v2/backend/`、`v2/db/`、`.env`、D 盘正式双库或 `quant_lake/`；严禁触碰用户未跟踪文件与 15 个黄金标签。 |
| **CSS 分层与双主题** | 严格保持 Tailwind v4 与 `v2/frontend/src/styles/*.css` 分层干净，所有新增容器必须完整兼容 `dark` / `light` 双主题变量与 `prefers-reduced-motion`。 |
| **KeepAlive + ECharts T4 守卫** | 所有迁入新网格/粘性栏的 ECharts / LightweightCharts 容器必须挂 `min-width: 0` 且由 `ResizeObserver`（或 `useECharts`）在 `clientWidth > 0 && clientHeight > 0` 时重绘，严禁切页后出现 0 宽塌陷或 SVG 白框。 |
| **玻璃箱弱对比层级** | 严格保留 `<GlassBoxExplainCard />` 的 `--glassbox-bg` / `--glassbox-border` / `--glassbox-fg` 弱对比底框区分与默认展开/折叠约定（个股尽调核心拆解、量化 183 维正交照妖镜保持 `defaultExpanded={true}`；宏观 ERP 保持折叠可展）。 |
| **抽屉复用兼容** | `GlobalRefDetailView` 在右侧气泡抽屉调用时带 `compact={true}`，**仅在 `compact === false` 时启用宽屏 `7:5` 分栏**，抽屉内保持单列紧凑排版。 |
| **代码与构建门禁** | `npx tsc -b` 零错、`npm run build` 零错、`index-*.js < 500 KB`、`0 ': any'`、`0` 水平滚动溢出（`scrollWidth <= clientWidth`）。 |
| **低宽度平滑降级** | 所有新分栏在 `< 1280px`（平板/窄窗）平滑降级为单列堆叠，粘性栏自动解除 `position: sticky`，不产生文字截断或按钮重叠。 |

### 1.2 全局宽屏画布与左导航瘦身规格（`L0` 核心基准）

#### A. 左导航栏瘦身（`248px → 200px`）
- 新增 Token：`--sidebar-width: 200px`（`v2/frontend/src/styles/tokens.css`）。
- `.app-shell`（`layout.css`）：`grid-template-columns: var(--sidebar-width) minmax(0, 1fr)`。
- `.side-nav`（`tailwind.css`）：
  - `padding: 12px 10px`（原 `16px 14px`），`gap: 10px`（原 `14px`）；内部可用净宽 `180px`。
  - `.orbital-brand-card`：`padding: 6px 8px 8px`，`.orbital-brand-stage` 高度 `96px`（原 `124px`），`.orbital-brand-fallback` `min-height: 136px`（原 `172px`），主标题 `13px`，副标 `8.5px` / `letter-spacing: 0.08em`（确保 `A-SHARE RESEARCH · QUANT` 完整居中不溢出）。
  - `.side-nav nav.side-nav-zones`：修复旧版 5 行残留，改为 **`grid-template-rows: repeat(6, minmax(54px, 1fr))`**、`gap: 7px`（原 `10px`），6 大主战区垂直均匀排布，无需挤压第 6 项。
  - `.side-nav-card`：`grid-template-columns: 30px minmax(0, 1fr) 12px`、`gap: 8px`、`min-height: 54px`（原 `66px`）、`padding: 7px 8px 7px 10px`、`border-radius: 12px`；图标徽章 `30px × 30px`（原 `36px`），图标 `16px`；`.side-nav-label` `12.5px`，`.side-nav-desc` `10.5px`（单行省略，完整描述保留在 `title={shortDesc}`）。
  - `.api-state`：`padding: 9px 10px`、`gap: 5px`，`.api-state-row strong` `11.5px`，`.api-state-foot` `10px`（将文案精简为 `双库只读 · 0 LLM` + `Ctrl+K`，确保 180px 净宽内永不换行折断）。
- `<= 1180px` 响应式断链规则保持原横向顶栏折叠行为不变。

#### B. 主画布响应式放宽（`tokens.css` + `responsive.css`）

| 视口宽度区间 | `--sidebar-width` | `--shell-gutter` | `--content-max` | 净内容可用宽（示例） | 较现状净增益 |
|---|---|---|---|---|---|
| `< 1180px` | 顶部横排 | `16px` | `100%` | 自适应单列 | 保持平滑降级 |
| `1181px – 1439px` | `200px` | `18px` | `1360px` | 1280 屏：`1044px` | `+60px` |
| `1440px – 1679px` | `200px` | `20px` | `1480px` | 1440 屏：`1200px` | `+56px` |
| `1680px – 1919px` | `200px` | `22px` | `1640px` | 1680 屏：`1436px` | `+76px` |
| `>= 1920px` | `200px` | `24px` | `1760px` | 1920 屏：`1672px` | **`+312px` (+23%)** |

### 1.3 四套标准化页面骨架原语（写入 `v2/frontend/src/styles/layout.css`）

为避免每个页面手写离散网格与断点，在 `L0` 统一沉淀 4 套低耦合布局原语（均带 `min-width: 0` 防图表撑爆与 `< 1280px` 单列回退）：

```css
/* 1. 非对称 12 列 Bento 仪表盘（支持 8+4 / 7+5 / 6+6 / 9+3） */
.sp-bento-12 {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}
.sp-bento-12.sp-bento-stretch { align-items: stretch; }
.sp-bento-12 > * { min-width: 0; }
.sp-col-12 { grid-column: span 12 / span 12; }
.sp-col-9  { grid-column: span 9 / span 9; }
.sp-col-8  { grid-column: span 8 / span 8; }
.sp-col-7  { grid-column: span 7 / span 7; }
.sp-col-6  { grid-column: span 6 / span 6; }
.sp-col-5  { grid-column: span 5 / span 5; }
.sp-col-4  { grid-column: span 4 / span 4; }
.sp-col-3  { grid-column: span 3 / span 3; }

/* 2. 左控右画 IDE 工作台（量化实验室 / 领域配置） */
.sp-workbench-split {
  display: grid;
  grid-template-columns: var(--sp-rail-w, 332px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.sp-workbench-split > * { min-width: 0; }

/* 3. 主图 + 粘性研究侧栏（个股尽调 / 行情深度） */
.sp-hero-rail {
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--sp-aside-w, 380px);
  gap: 16px;
  align-items: start;
}
.sp-hero-rail > * { min-width: 0; }

/* 4. 左列表右详情 Master-Detail（新闻收件箱 / 跨领域脉搏） */
.sp-master-detail {
  display: grid;
  grid-template-columns: minmax(340px, 5fr) minmax(0, 7fr);
  gap: 16px;
  align-items: start;
}
.sp-master-detail > * { min-width: 0; }

/* 粘性轨道（在 >=1280px 生效，自动避开顶部 TerminalHeader） */
.sp-sticky-rail {
  position: sticky;
  top: var(--sp-sticky-top, 14px);
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  max-height: calc(100vh - 28px);
  overflow-y: auto;
  scrollbar-width: thin;
}

/* 统一降级断点（responsive.css） */
@media (max-width: 1279px) {
  .sp-bento-12 > [class*="sp-col-"] { grid-column: span 12 / span 12; }
  .sp-workbench-split,
  .sp-hero-rail,
  .sp-master-detail {
    grid-template-columns: minmax(0, 1fr);
  }
  .sp-sticky-rail {
    position: static;
    max-height: none;
    overflow-y: visible;
  }
}
```

---

## 2. 三波 7 包总览矩阵

| 波次 | 优先级 | 包号 | 覆盖战区 / 模块 | 核心空间改造 | 验收重点 |
|---|---|---|---|---|---|
| **Wave 1** | **P0** | **`L0`** | 全局 Shell + `SideNav` + CSS 原语 | 左栏 `248→200px`、6 行均分、宽屏画布 `1480/1640/1760px`、4 套 `.sp-*` 骨架原语 | 左侧不截断、宽屏无多余死白、双主题无回退 |
| **Wave 1** | **P0** | **`L1`** | `04 个股验证 → 个股尽调` | 拆掉 10 卡全宽 5.5 屏堆叠 → Hero `8:4` + 深度拆解/粘性研究侧栏 `7:5` + 底部 `6:6` | 滚动看筹码/ETF 时备注气泡/图谱/量化始终在右 |
| **Wave 1** | **P0** | **`L2`** | `01 盘面总控`（驾驶舱 + 行情深度 + 情绪 + 资金） | 驾驶舱 `8:4` 宏观 ERP×Lite-Barra + 跨领域 `4:8`；行情 `8.5:3.5`；情绪 `7:5`；资金 `7:5` | 1m 分时/K 线/ERP 副图/四象限散点无 0 宽塌陷 |
| **Wave 2** | **P1** | **`L3`** | `05 量化工作坊`（单因子检验 + 策略回测） | 改为 `332px` 粘性左控台 + 右侧 Bento 画布（IC/净值 `7:5` + 183 维正交镜×极值样本 `7:5`） | 调参不离图；正交镜默认展开弱底框清晰；极值跳 1m 正常 |
| **Wave 2** | **P1** | **`L4`** | `05 量化工作坊`（因子库 / 策略工坊 / 归因体检 / 模拟盘） | 因子库 `8:4`、策略工坊左配右览、归因 `6:6` Bento、模拟盘 `7:5`（持仓净值×EOD 下单轨） | 6 个 Tab 全面 IDE 化，`KeepAlive` 切 Tab 图表不崩 |
| **Wave 3** | **P2** | **`L5`** | `02 领域图谱` + `03 新闻情报` | 领域研究热力图下 `7:5`；领域配置 `5:7`；新闻收件箱宽屏 `7:5` 嵌入式常驻右预览 | 浏览新闻免反复弹抽屉；`<1280px` 保留抽屉回退 |
| **Wave 3** | **P2** | **`L6`** | `06 外部参考详情` + `系统管理` + 全站验收与手册同步 | 外部参考非 compact 模式 `7:5`；运维页 `7:5` 水位×备份；全站 3 视口×双主题真浏览器验收 + 文档同步 | `1920/1440/1280` × `dark/light` 全绿，手册 `broken=0` |

---

## 3. 分包详细设计与施工指令

### Wave 1（P0）：外壳宽屏解放 + 最高频两大主战区（`L0`–`L2`）

---

#### 包 `L0`：全局左栏瘦身、宽屏画布解放与 4 套布局原语

**涉及文件（5 个）**：
1. `v2/frontend/src/styles/tokens.css`
2. `v2/frontend/src/styles/layout.css`
3. `v2/frontend/src/styles/tailwind.css`
4. `v2/frontend/src/styles/responsive.css`
5. `v2/frontend/src/features/shell/SideNav.tsx`（仅微调 `.api-state-foot` 紧凑文案与图标 `size={16}`，不改任何路由或行为）

**具体改造点**：
1. `tokens.css`：
   - 在 `:root` 增加 `--sidebar-width: 200px;`、`--sp-sticky-top: 14px;`。
   - 保持 `--content-max: 1360px;`、`--shell-gutter: 18px;` 为默认基准，在 `responsive.css` 补充递增宽屏断点：
     - `@media (min-width: 1440px)`: `--content-max: 1480px; --shell-gutter: 20px;`
     - `@media (min-width: 1680px)`: `--content-max: 1640px; --shell-gutter: 22px;`
     - `@media (min-width: 1920px)`: `--content-max: 1760px; --shell-gutter: 24px;`
2. `layout.css`：
   - `.app-shell` 改为 `grid-template-columns: var(--sidebar-width) minmax(0, 1fr);`。
   - 确认 `.content-shell` 内顶级容器（如 `.section-nav`、`.page-context-bar`、`main` 子页面包装层）统一遵循 `max-width: var(--content-max); margin-inline: auto;`。
   - 末尾新增 `§ 空间排版原语`：`.sp-bento-12`、`.sp-col-3..12`、`.sp-workbench-split`、`.sp-hero-rail`、`.sp-master-detail`、`.sp-sticky-rail`（见 §1.3）。
3. `tailwind.css` & `SideNav.tsx`：
   - `.side-nav`：`padding: 12px 10px; gap: 10px;`。
   - `.orbital-brand-card`：`padding: 6px 8px 8px; border-radius: 14px;`，`.orbital-brand-stage` 高度 `96px`，`.orbital-brand-fallback` `min-height: 136px`，标题 `13px`，副标 `8.5px` / `letter-spacing: 0.08em`。
   - `.side-nav nav.side-nav-zones`：修复 `repeat(5, ...)` → **`repeat(6, minmax(54px, 1fr))`**、`gap: 7px`。
   - `.side-nav nav button.side-nav-card`：`grid-template-columns: 30px minmax(0, 1fr) 12px; gap: 8px; min-height: 54px; padding: 7px 8px 7px 10px; border-radius: 12px;`；`.side-nav-icon-badge` 同步缩至 `30px × 30px`；`SideNav.tsx` 中 `zoneIcon` 由 `size={18}` 调整为 `size={16}`，`.api-state-foot` 文案精简为 `双库只读 · 0 LLM`。
4. `responsive.css`：
   - 新增 `@media (max-width: 1279px)` 对 `.sp-bento-12`、`.sp-workbench-split`、`.sp-hero-rail`、`.sp-master-detail`、`.sp-sticky-rail` 的单列与取消 sticky 规则。
   - 保持现有 `@media (max-width: 1180px)` 的 `.app-shell` 与 `.side-nav` 顶部横排折叠规则不变。

**包 `L0` 退出标准**：
- `npx tsc -b && npm run build` 通过；
- 左导航在 `1920px` 与 `1280px` 下均为 `200px`，6 大战区标题+副描述+编号+3D 轨道徽标+API 状态条零溢出、零换行错乱。

---

#### 包 `L1`：`04 个股验证 → 个股尽调` 空间重构（消灭 10 卡全宽 5.5 屏堆叠）

**现状痛点**：`StockPanel.tsx`（约 L560–L775）在个股尽调 Tab 内按 100% 宽度从上到下线性堆叠了 10 张核心卡片，导致查看筹码/ETF/龙虎榜时完全看不到顶部的备注气泡、产业链暴露与量化风格定位。

**目标空间线框（`>= 1280px`）**：
```text
┌──────────────────────────────────────────────────────────┬─────────────────────────────┐
│ [Hero 左 8 列] TradingView 日线/分时 K 线图              │ [Hero 右 4 列]              │
│ (含区间切换、成交量、均线/筹码叠加开关)                   │ • 个股摘要/估值/状态头      │
│                                                          │ • StockRadarCard 5维特征雷达│
├──────────────────────────────────────────────────────────┼─────────────────────────────┤
│ [主内容滚动列 ~62%]                                      │ [右侧粘性研究轨 ~38% sticky]│
│ 1. StockChipAndInstPanel (筹码供给与机构暗线，默认展开)   │ 1. ResearchNoteAndSignalsCard│
│ 2. StockEtfPassiveFlowPanel (ETF 被动穿透，默认展开)      │    (人工备注 + 外部信号气泡) │
│                                                          │ 2. StockGraphExposureCard   │
│                                                          │    (M2 产业链定位与暴露)     │
│                                                          │ 3. StockQuantReferenceCard  │
│                                                          │    (量化 8 维风格暴露与因子) │
├──────────────────────────────────────────────┬───────────┴─────────────────────────────┤
│ [底区左 6 列] StockQdcIntelPanel             │ [底区右 6 列] StockHeatAndCbPanel       │
│ (筹码集中 / 龙虎榜 / 大宗 / 解禁 4 维情报)    │ (概念热度词云 + 可转债 1m 双轨/溢价率)   │
└──────────────────────────────────────────────┴─────────────────────────────────────────┘
```

**涉及文件（3 个）**：
1. `v2/frontend/src/features/research/StockPanel.tsx`
2. `v2/frontend/src/styles/research.css`
3. 视内部网格紧密度微调（仅容器类/断点）：`StockChipAndInstPanel.tsx`、`StockEtfPassiveFlowPanel.tsx`、`StockQdcIntelPanel.tsx`、`StockHeatAndCbPanel.tsx`（保持玻璃箱内部计算过程与公式文字 100% 完整，仅优化内部 KPI 条在小列宽下的自动换行 `grid-template-columns: repeat(auto-fit, minmax(140px, 1fr))`）。

**关键实现细节**：
- **顶部 Hero 区**：使用 `.sp-bento-12.sp-bento-stretch`，K 线图占 `.sp-col-8`，个股核心指标卡 + `StockRadarCard` 占 `.sp-col-4`；`TradingViewKlineChart` 容器必须保留 `min-width: 0`，避免宽屏切换时高度或宽度异常。
- **中部核心研究双轨**：使用 `.sp-hero-rail`（设置 `--sp-aside-w: clamp(340px, 34%, 440px)`）：
  - 左主轨（`space-y-4 min-w-0`）：顺序放置 `StockChipAndInstPanel`、`StockEtfPassiveFlowPanel`（两张深度玻璃箱保持 `defaultExpanded={true}` 及 `--glassbox-bg` 弱对比底框）。
  - 右粘性轨（`.sp-sticky-rail`）：顺序放置 `ResearchNoteAndSignalsCard`（人工备注+外部信号气泡）、`StockGraphExposureCard`、`StockQuantReferenceCard`。用户在左侧滚动精读筹码与 ETF 明细时，右侧随时可点「+ 添加外部影响源」或点击气泡拉出右侧抽屉。
- **底部 6:6 对照区**：使用 `.sp-bento-12`，`StockQdcIntelPanel`（`.sp-col-6`）与 `StockHeatAndCbPanel`（`.sp-col-6`）并排展示，内部多子表若超出列宽加 `overflow-x: auto`。
- **个股验证其余子 Tab 检查**：同时检查 `StockResearchView.tsx` / `ResearchTrackingPanels.tsx` 中的对象研究与跟踪记录区，确保宽屏下表格/摘要区无多余留白且与外层 `--content-max` 对齐。

**包 `L1` 退出标准**：
- 个股尽调页垂直高度由约 5.5 屏压缩至约 2.5–3 屏；
- 滚动左侧筹码/ETF 时右侧备注气泡卡粘性跟随；点击外部气泡弹出 `ExternalSignalDetailDrawer` 无 z-index 遮挡；
- `StockRadarCard`、K 线图、可转债图表在 `1920/1440/1280` 下均无 0 宽塌陷与水平溢出。

---

#### 包 `L2`：`01 盘面总控` 全子页空间重构（驾驶舱 + 行情深度 + 情绪 + 资金）

**现状痛点**：`WorkspacePage.tsx` 驾驶舱把「全市场风险锚（宏观 ERP）」与「核心指数 & Lite-Barra 8 维风格」上下全宽叠放；`WorkspaceDeepAccordions.tsx` 跨领域脉搏的领域列表与节点/个股摘要上下堆叠；行情深度（`MarketTerminalView`）、情绪（`MarketSentimentView`）、资金矩阵（`MarketCapitalMatrix`）均存在大量单列堆叠。

**目标空间线框（`>= 1280px`）**：
1. **Tab 1 · 盘面驾驶舱（`WorkspacePage.tsx` + `WorkspaceDeepAccordions.tsx`）**：
   - 第 1 层（保留）：顶部 `CommandStripBar` + `CockpitMacroPulseStrip`（全宽紧凑脉冲条）。
   - 第 2 层（**新增 `8:4` 非对称 Bento**）：左 `.sp-col-8` 放 `MacroErpAnchorCard`（ERP 10 年趋势主图 + 折叠玻璃箱算式）；右 `.sp-col-4` 放 `MarketIndicesAndStylesBar` 紧致化双区卡片（上半区核心指数紧凑 2×2 网格，下半区 Lite-Barra 8 维风格红绿柱条）。
   - 第 3 层（保留/微调）：`DailyResearchBriefPanel`（保持现有 `7:5` 简报与右侧变化摘要，确保宽屏伸展优雅）+ `PersonalWatchlistCard` 与 `QuantPaperPulseCard`（`7:5` 或 `6:6` 并排，避免各自全宽浪费）。
   - 第 4 层（`WorkspaceDeepAccordions.tsx` 展开后）：跨领域脉搏升级为 `.sp-master-detail`（左 4.5 列领域卡片列表，右 7.5 列当前选中领域的焦点节点与映射标的，点击左侧秒切右侧）。
2. **Tab 2 · 行情与资金深度（`MarketTerminalView.tsx`）**：
   - 主图区升级为 `.sp-hero-rail`（`--sp-aside-w: clamp(320px, 28%, 390px)`）：左侧大主图（日线/1m 分时切换 + 底部副图区：MACD / 六路分时资金 / ERP 叠加），右侧粘性控制与读数轨（标的快切器 + 实时行情/五档摘要 + 日期与叠加开关 + 筹码/技术读数卡）。
3. **Tab 3 · 情绪与连板（`MarketSentimentView.tsx`）**：
   - 上半区 `.sp-bento-12`：左 `.sp-col-7` 放 `HeatCrowdingQuadrantCard`（热度×拥挤度四象限散点主图），右 `.sp-col-5` 放「连板天梯 / 涨跌停情绪 KPI 面板」。
   - 下半区 `.sp-bento-12`：`6:6` 并排「东财概念板块热度排行」与「连板/炸板结构明细」。
4. **Tab 4 · 资金矩阵（`MarketCapitalMatrix.tsx`）**：
   - 上半区 `.sp-bento-12`：左 `.sp-col-7` 放「六路大盘资金流向 / 两融余额趋势双图」，右 `.sp-col-5` 放「ETF 被动资金 Top20 与申万行业资金流向表」。
   - 下半区：龙虎榜 / 营业部游资明细保持宽表区（列数多，适合 12 列全宽展示，加固定表头与横向滚动兜底）。

**涉及文件（7 个）**：
1. `v2/frontend/src/features/workspace/WorkspacePage.tsx`
2. `v2/frontend/src/features/workspace/WorkspaceDeepAccordions.tsx`
3. `v2/frontend/src/features/workspace/MarketIndicesAndStylesBar.tsx`（增加 `compactAside?: boolean` 或响应父容器宽度，在 4 列宽内自动采用 2 列指数格 + 紧凑 8 风格条）
4. `v2/frontend/src/features/workspace/MarketTerminalView.tsx`
5. `v2/frontend/src/features/workspace/MarketSentimentView.tsx`
6. `v2/frontend/src/features/workspace/MarketCapitalMatrix.tsx`
7. `v2/frontend/src/styles/workspace.css`

**包 `L2` 退出标准**：
- 驾驶舱首屏同屏可见「脉冲条 + 宏观 ERP 走势 + 核心指数 + Lite-Barra 8 维风格」，零全宽浪费；
- 行情深度页切换到 1m 分时并叠加 ERP 副图、从单因子极值或个股跳入 1m 分时均正常渲染；
- 情绪四象限散点与资金矩阵 ECharts 在切 Tab（`KeepAlivePane`）来回切换后均无 0 宽塌陷。

---

### Wave 2（P1）：`05 量化工作坊` 全面 IDE 工作台化（`L3`–`L4`）

---

#### 包 `L3`：`05 量化工作坊` 核心双页（单因子检验 + 策略回测）左控右画重构

**现状痛点**：`quant.css` 将 `.quant-studio-shell` 设为单列 `flex-direction: column`，在 `SingleFactorLabTab.tsx`（905 行）与 `BacktestLabTab.tsx` 中，参数配置表单全宽压在结果图表上方，调一次股票池/中性化/回测周期就必须反复上下大幅滚动。

**目标空间线框（`>= 1280px`）**：
```text
┌───────────────────────────┬───────────────────────────────────────────────────────────┐
│ [左粘性参数控台 332px]     │ [右结果 Bento 画布 (minmax(0, 1fr))]                      │
│ • 因子/策略选择器          │ Row 1: 4~6 格紧凑核心 KPI 条 (IC/ICIR/胜率/夏普/回撤)     │
│ • 股票池 & 交易区间        │ Row 2 (7:5 Bento):                                        │
│ • 预处理模板 / 极值 / 中性化│   左 7 列: 累计 IC / 策略净值主曲线 (高 320px)            │
│ • [▶ 运行检验 / 回测] 按钮 │   右 5 列: 分层收益柱状图 / 分组净值曲线 (高 320px)       │
│ • 快捷操作 (保存模板/对比) │ Row 3 (7:5 Bento，仅单因子检验):                           │
│                           │   左 7 列: 183 维防换皮正交照妖镜 (默认展开弱底框)         │
│                           │   右 5 列: 极值样本榜 (点击股票+日期一键跳 1m 分时)        │
│                           │ Row 4 (12 列): 相关性矩阵热力图 / 事件研究 / 调仓明细表    │
└───────────────────────────┴───────────────────────────────────────────────────────────┘
```

**涉及文件（4 个）**：
1. `v2/frontend/src/features/quant/SingleFactorLabTab.tsx`
2. `v2/frontend/src/features/quant/FactorOrthogonalityGlassBoxCard.tsx`（适配 7 列宽度，表格开启 `overflow-x: auto`，严禁删减公式与正交前后对照列）
3. `v2/frontend/src/features/quant/BacktestLabTab.tsx`
4. `v2/frontend/src/styles/quant.css`

**关键实现细节**：
- 两个 Tab 的主工作区均使用 `.sp-workbench-split`（`--sp-rail-w: 332px`），左栏挂 `.sp-sticky-rail`，表单控件在 332px 窄栏内改为紧凑 1 列或双小格（如起止日期一行 2 格），底部固定「运行」主按钮。
- 右侧结果画布使用 `.sp-bento-12` 组织图表与分析卡；所有 `SvgChartCard` 维持 `SVGRenderer` (`'svg'`) 并确保外层 `.quant-card` 带 `min-width: 0`。
- `SingleFactorLabTab` 内的子模式切换（单因子检验 / 相关性矩阵 / 事件研究）放在右侧顶部紧凑条，不占左控台空间。
- 保留 `FactorOrthogonalityGlassBoxCard` 的 `defaultExpanded={true}` 与弱对比底框，且在右侧 `5` 列并排放置「多头/空头极值样本（支持点击跳转 1m 分时）」，做到边看正交残差边抽查极值个股分时。

**包 `L3` 退出标准**：
- 参数修改区在左侧随时可调、无需滚动回顶；
- 运行单因子检验后，累计 IC、分层柱图、183 维正交照妖镜（默认展开）、极值样本 1m 跳转全部正常显示且无表格撑爆；
- 运行策略回测后，净值曲线、回撤/超额、持仓/成交明细排布清晰。

---

#### 包 `L4`：`05 量化工作坊` 其余 4 个 Tab 全面工作台化

**涉及文件（5 个）**：
1. `v2/frontend/src/features/quant/FactorRegistryTab.tsx`
2. `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`
3. `v2/frontend/src/features/quant/AttributionAndOverfitTab.tsx`
4. `v2/frontend/src/features/quant/PaperTradingTab.tsx`
5. `v2/frontend/src/styles/quant.css`

**各 Tab 空间布局方案（`>= 1280px`）**：
1. **因子注册库（`FactorRegistryTab.tsx`）**：`.sp-bento-12` → 左 `.sp-col-8` 放「因子检索条 + 分类筛选 + 因子注册目录宽表（含一键去检验/删除）」；右 `.sp-col-4` 挂 `.sp-sticky-rail` 放 `SerendipityBuiltinFactorsCard`（6 个内建微观/特色因子速览）与 AI Copilot / GP 候选 / NLP Alpha 入口抽屉触发区。
2. **策略工坊（`StrategyBuilderTab.tsx`）**：`.sp-workbench-split`（`--sp-rail-w: 360px`）→ 左粘性栏放「多因子权重配比 / 选股过滤 / 调仓与风控规则编辑」，右画布放「策略卡片列表 + 当前编辑策略实时组合摘要 + 一键发往回测/模拟盘」。
3. **归因与防过拟合（`AttributionAndOverfitTab.tsx`）**：`.sp-bento-12` → 顶部策略/回测选择条（12 列），其下 `6:6` Bento 并排「Lite-Barra 8 维风格归因」与「Brinson 行业配置/选股归因」，再下方 `6:6` 并排「CPCV 过拟合概率（PBO）/ Deflated Sharpe」与「Walk-Forward 样本外滚动检验」。
4. **EOD 模拟盘（`PaperTradingTab.tsx`）**：`.sp-hero-rail`（`--sp-aside-w: 360px`）→ 左侧主区放「模拟盘账户概览 KPI + 组合净值/基准曲线 + 当前持仓与调仓历史表」，右侧粘性栏放「EOD 调仓生成 / 手动信号核对 / 历史换手摘要」。

**包 `L4` 退出标准**：
- `05 量化工作坊` 全部 6 个 Tab 视觉语言和空间骨架 100% 统一；
- 来回切换 6 个 Tab（均处于 `KeepAlivePane` 保护下）零图表白框、零 0 宽塌陷、零控制台报错。

---

### Wave 3（P2）：余下战区全站对齐 + 多视口双主题真浏览器验收与手册同步（`L5`–`L6`）

---

#### 包 `L5`：`02 领域图谱` 与 `03 新闻情报` 空间升级

**涉及文件（6 个）**：
1. `v2/frontend/src/features/domains/DomainResearchView.tsx`
2. `v2/frontend/src/features/domains/DomainPanels.tsx`
3. `v2/frontend/src/components/DomainConfigPanel.tsx`
4. `v2/frontend/src/components/news/NewsInboxPanel.tsx`
5. `v2/frontend/src/styles/domain.css`
6. `v2/frontend/src/styles/workspace.css`（或独立轻量新闻样式段）

**各模块空间方案（`>= 1280px`）**：
1. **`02 领域图谱 → 领域研究`（`DomainResearchView.tsx`）**：
   - 上半区保持全宽 `DomainOverviewBar` + `ChainHeatmapPanel`（产业链横纵热力图需要完整横向带宽，不压缩）。
   - 下半区改为 `.sp-bento-12`：左 `.sp-col-7` 放 `ThemeRankPanel`（主题强弱排行与节点明细），右 `.sp-col-5` 放「领域催化/文本证据（`DomainTextEvidence`）+ 该领域人工备注与外部信号气泡卡（`ResearchNoteAndSignalsCard`）」。
   - `ObjectGraphExplorerTab` 保持宽屏图谱画布，充分利用 `L0` 释放的 `+312px` 宽度。
2. **`02 领域图谱 → 领域配置`（`DomainConfigPanel.tsx`）**：
   - 将领域树/YAML 结构编辑与 AI 配置助手/节点审阅对齐为 `.sp-bento-12`（`5:7` 比例：左 5 列 `ChainTreeEditor` 链结构与节点树，右 7 列当前节点/草稿编辑与身份审阅区）。
3. **`03 新闻情报 → 四桶收件箱`（`NewsInboxPanel.tsx`）**：
   - 在 `>= 1280px` 宽屏启用 `.sp-master-detail`（`7:5` 比例）：左侧 7 列为筛选栏 + 四桶文章紧凑流列表；右侧 5 列为 `.sp-sticky-rail` **嵌入式常驻正文与影响预览区**（点选左侧任意文章右侧即时刷新，支持一键发起按需轻导航 `1–5` 条、查看图谱传导与人工备注）。
   - 在 `< 1280px` 窄屏自动隐藏右侧嵌入式预览并回退到现有 `NewsDetailDrawer` 抽屉交互，零功能丢失。

**包 `L5` 退出标准**：
- 领域研究热力图全宽无压缩，下方排行与证据/备注并排可读；
- 新闻收件箱在 1440/1920 屏下点击新闻即刻在右侧预览，无需反复关闭抽屉；在 1280 以下仍可流畅弹出抽屉。

---

#### 包 `L6`：`06 外部参考详情` + `系统管理` 对齐 + 全站双主题多视口真浏览器验收 + 手册同步

**涉及文件（代码 4 个 + 手册 2 个）**：
1. `v2/frontend/src/features/globalRef/GlobalRefDetailView.tsx`
2. `v2/frontend/src/features/admin/DataSourcesPanel.tsx`
3. `v2/frontend/src/styles/admin.css`
4. `v2/frontend/src/components/admin/QdcWatermarkPanel.tsx` / `PersonalBackupCard.tsx`（仅微调外层响应适配）
5. `v2/docs/handbook/03-frontend-architecture.md`（补充 `--sidebar-width: 200px`、宽屏 `--content-max` 阶梯与 4 套 `.sp-*` 布局原语）
6. `v2/docs/handbook/05-status-and-gaps.md`（记录三波 7 包空间重构完成状态与四级验证回执）

**具体改造点**：
1. **`06 外部参考 → 详情区`（`GlobalRefDetailView.tsx`）**：
   - **严格守卫 `compact` 属性**：当 `compact === true`（被右侧气泡抽屉 `ExternalSignalDetailDrawer` 调用时），保持现有单列紧凑结构；
   - 当 `compact === false`（位于 `06 外部参考` 主页右侧大画布中且视口 `>= 1440px`），主体升级为 `.sp-bento-12`：左 `.sp-col-7` 放主走势 ECharts 图 + 玻璃箱计算说明，右 `.sp-col-5` 放「0-LLM 规则解读卡片 + 关联受益/承压板块提示 + 可选按需 AI 简评入口」。
2. **`系统管理 → 运维与数据水位`（`DataSourcesPanel.tsx` + `admin.css`）**：
   - 将 `sourcePage === 'operations'` 内的全宽堆叠升级为 `.sp-bento-12`：左 `.sp-col-8` 放 `QdcWatermarkPanel`（9 大数据域水位网格与 EOD 增量同步控制台），右 `.sp-col-4` 挂 `.sp-sticky-rail` 放 `PersonalBackupCard`（个人知识备份与恢复卡）与运行状态摘要。
   - `ResearchRoutesPanel`（LLM 路由图谱）充分利用 `L0` 释放后的宽屏画布，确保横向节点流减少横向滚动条出现频率。
3. **全站隔离真浏览器 3 视口 × 双主题验收**（详见 §4）。
4. **静态/动态手册同步与内链零断链检查**（`broken=0`）。

---

## 4. 全局验证门禁与多视口真浏览器验收矩阵

每完成一**波**（Wave 1 / Wave 2 / Wave 3）均须执行以下验证门禁；全部通过后方可原子提交到 `main`：

### 4.1 静态与构建门禁（每包必跑）
```powershell
# 1. 前端 TypeScript 严格检查 + 生产构建（从 v2/frontend 执行）
cd v2/frontend; npx tsc -b; if ($LASTEXITCODE -eq 0) { npm run build }

# 2. 产物红线检查：index-*.js < 500 KB 且 0 ': any'
Get-ChildItem v2/frontend/dist/assets -Filter 'index-*.js' | Select-Object Name, @{N='KB';E={[math]::Round($_.Length/1024,2)}}
$tsFiles = Get-ChildItem v2/frontend/src -Recurse -Include *.ts,*.tsx | Where-Object { $_.FullName -notmatch '__tests__' }
($tsFiles | Select-String -Pattern ':\s*any\b' | Measure-Object).Count

# 3. 后端核心回归冒烟（Wave 3 收官必跑一次确认零回归）
cd v2/backend; pytest -m core --basetemp ../../_tmp/pytest-layout-check
Remove-Item -Recurse -Force ../../_tmp/pytest-layout-check
```

### 4.2 真浏览器隔离双库可视化验收（每波收官必跑）

> **隔离红线**：使用 `_tmp/layout-e2e-w{1,2,3}/` 复制隔离库并在隔离端口（如 `8761` / `5211`）启动前后端，绝不连接 D 盘正式写入路径；验收完成后彻底删除 `_tmp/`。

| 验收维度 | 必检视口 | 必检主题 | 量化通过标准 |
|---|---|---|---|
| **宽屏标准桌面** | `1920 × 1080` | `dark` + `light` | 左侧导航宽 `200px`；内容区展开至约 `1672px`；所有 Bento / Sticky Rail / Master-Detail 呈现多列；`document.documentElement.scrollWidth <= window.innerWidth` |
| **主流笔记本屏** | `1440 × 900` | `dark` | 所有分栏无文字重叠、按钮换行错位或表格撑破容器；左栏 6 项完整不截断 |
| **降级安全边界** | `1280 × 800` 及 `1100 × 800` | `dark` | `1280` 屏多列紧凑可读；`1100` 屏平滑回退单列 + 顶栏导航，粘性栏自动解除 sticky |
| **ECharts + KeepAlive** | `1920 × 1080` | `dark` + `light` | 跨战区切换再返回（盘面总控 ↔ 个股尽调 ↔ 量化工作坊 ↔ 外部参考），所有 SVG 图表 `width > 0 && height > 0`，`0` 白框 |
| **控制台与网络** | 全部场景 | 全部 | `0` Console Error、`0` PageError、`0` 意外 HTTP `>= 400`、`llm_calls=0` |

**分波场景清单**：
- **Wave 1 收官必检**：左导航 `200px` 6 战区视觉；`04 个股尽调` Hero `8:4` + 滚动筹码/ETF 时右侧备注气泡卡粘性跟随 + 点外部气泡弹抽屉；`01 盘面总控` 驾驶舱 `8:4` ERP×8 风格 + 行情深度 1m 分时右轨 + 情绪四象限 `7:5` + 资金矩阵 `7:5`。
- **Wave 2 收官必检**：`05 量化工作坊` 6 个 Tab 全切，重点验证单因子检验左侧粘性控台 + 183 维正交照妖镜（默认展开弱底框）与极值样本 `7:5` 并排 + 点击极值跳 1m 分时后按 `←` 返回保活不丢结果。
- **Wave 3 收官必检**：`02 领域图谱` 热力图全宽 + 下方 `7:5`、`03 新闻情报` `7:5` 常驻预览（及 `<1280px` 抽屉回退）、`06 外部参考` 非 compact `7:5` vs 气泡抽屉 compact 单列、`系统管理` `8:4` 水位×备份；同步手册并校验 `v2/docs/handbook/` 内链 `broken=0`。

---

## 5. Git 原子提交与收尾规范

1. 按包或按波在 `main` 产生清晰原子提交：
   - `feat(ui): L0 slim sidebar (200px), responsive wide canvas & spatial layout primitives`
   - `feat(ui): L1 refactor stock due-diligence to Hero 8:4 + sticky research rail`
   - `feat(ui): L2 refactor market cockpit, terminal, sentiment & capital matrix to asymmetric bento`
   - `feat(ui): L3-L4 refactor quant studio tabs to sticky-control IDE workbench`
   - `feat(ui): L5-L6 align domain, news master-detail, global-ref & admin layouts + handbook sync`
2. 严禁 `git add -A`（保护工作区 5 个用户未跟踪文件）；提交前逐个 `git status --short` 核对暂存列表并确保 `_tmp/` 清理干净。
3. Wave 3 结束后按 `serendipity-handbook-sync` 同步 `03-frontend-architecture.md` 与 `05-status-and-gaps.md`，并做全手册 Markdown 内链检测确认 `broken=0`。
