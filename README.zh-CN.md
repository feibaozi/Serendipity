<div align="center">

# Serendipity OS

**面向 A 股的机构级、玻璃箱透明个人投研与点时（PIT）量化操作系统**

[**在线官网与交互实验室**](https://feibaozi.github.io/Serendipity/) · [English](README.md) · [开发者速查手册](v2/README.md) · [37 份工程设计手册 (Handbook)](v2/docs/handbook/00-README.md) · [全库表字段字典](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) · [全模块指标与玻璃箱公式手册](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md)

[![在线官网](https://img.shields.io/badge/在线官网-交互实验室-0d7a72)](https://feibaozi.github.io/Serendipity/)
[![开源协议: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![前端栈](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite%20%2B%20Tailwind%20v4-0ea5e9)](#系统架构与五层数据拓扑)
[![后端栈](https://img.shields.io/badge/Backend-FastAPI%20(397%20APIs)%20%2B%20DuckDB%2FPolars-10b981)](#系统架构与五层数据拓扑)
[![安全护栏](https://img.shields.io/badge/默认付费%20LLM-0%20调用%20(人类在环)-f59e0b)](#安全边界与治理红线)
[![核心测试](https://img.shields.io/badge/离线核心单测-344%20通过-22c55e)](#测试与验证)

<br />

![Serendipity OS — 今日驾驶舱](v2/docs/assets/screenshots/01-cockpit-hero.png)

</div>

> **定位与免责声明**：Serendipity OS 是面向 A 股的个人投研辅助、证据留痕与严格点时（Point-in-Time）量化验证工作台。本系统**不是**自动下单执行系统，亦**不构成**任何投资建议。

---

## 目录

- [为什么做 Serendipity OS？](#为什么做-serendipity-os)
- [产品全景 · 六大认知战区与三大独立工具](#产品全景--六大认知战区与三大独立工具)
- [实景功能画廊（四幕叙事 · 14 张浅色实拍）](#实景功能画廊四幕叙事--14-张浅色实拍)
- [日常盘后投研闭环（Daily Ritual）](#日常盘后投研闭环daily-ritual)
- [Obsidian 个人知识库单向协同](#obsidian-个人知识库单向协同)
- [系统架构与五层数据拓扑](#系统架构与五层数据拓扑)
- [工程规模与质量实态](#工程规模与质量实态)
- [快速启动与数据对接指南](#快速启动与数据对接指南)
- [测试与验证](#测试与验证)
- [安全边界与治理红线](#安全边界与治理红线)
- [工程手册与文档导航](#工程手册与文档导航)
- [开源协议（License）](#开源协议license)

---

## 为什么做 Serendipity OS？

个人在做 A 股题材、产业链与基本面/量化研究时，通常会反复踩进五个结构性深坑：信息碎片化导致研究依据无法回溯、多数据源口径混杂导致历史回看存在未来函数、各类软件的黑箱评分无法验算、大模型逐条扫新闻导致费用失控并暗箱污染客观指标，以及“盘面跟踪—产业研究—个股验算—量化回测—知识沉淀”彼此割裂。

Serendipity OS 围绕 **五条不可妥协的工程宪法**（沉淀于 `ADR-01` – `ADR-22`），将个人投研打通为一条**证据可回溯、时间零泄漏、公式全透明**的闭环：

1. **客观事实与文本推演严格分离（`ADR-05`）** — 市场温度、宽度、板块轮动、个股五维事实分与量化因子全部只读本地核验事实；大模型新闻传导、QDC 深度情报与外部参考信号独立冻结保存，**绝不**向客观量化总分做暗箱加减分。
2. **三时间 PIT 纪律与局部缺失诚实降级（`ADR-01` / `ADR-02` / `ADR-14` / `ADR-19`）** — 严格区分数据所属日（`trade_day`）、市场可见时间（`published_at` / `ann_date`）与系统入库时间；缺值固定保留 `NULL` 并标注 `partial`，绝不静默补零或伪造完整分母；日级/未知时区新闻在盘中模式硬阻断，盘后研究模式显式标注口径。
3. **玻璃箱透明研究宪法（`ADR-22`）** — 宏观股债 ERP、ETF PCF 被动资金穿透、筹码供给、估值分位带、单因子体检与外部参考指标均附带完整数学公式、当日原始值代入、数据血缘与局限性提示，拒绝黑箱总分和买卖推荐。
4. **一张全局 `rev=4+` 产业链标准对象图谱贯通全站（`ADR-08`）** — 用统一标准对象、公司业务纯度权重（`stock_weights`）和有向业务边（需求拉动 / 成本挤压 / 技术替代 / 供应瓶颈 / 公司暴露），串联产业链实时热力、盘后新闻传导、个股图谱暴露与独门图谱扩散量化因子。
5. **人类在环与零意外费用（`ADR-09` / `ADR-11` / `ADR-21`）** — 自动后台调度默认关闭（`llm_calls = 0`）；所有付费大模型接口强制 `confirm_paid_llm=true`（否则 `HTTP 403`），统一收口至本地 Windows DPAPI 加密凭证池与 22 节点图谱式主/备容灾路由；单 Agent 研究实验室必须经人工审阅 `submit_plan` 后才放行无网 Docker 容器执行计算。

---

## 产品全景 · 六大认知战区与三大独立工具

Serendipity OS 将全栈投研能力收敛为 **6 大认知主战区** 与 **3 个按需专业工具**，配齐顶栏 `←/→/历史下拉` 导航栈、`Ctrl+K` 全局直达、盘后 4 步动线指引、`<KeepAlivePane>` 两级保活、`<BackgroundTaskTray />` 后台任务中心、App 根级 + 9 主视图 `<ErrorBoundary />` 防白屏免疫及暗夜/浅色全站双主题。

| 主战区 | 包含视图与核心能力 | 回答的核心投研问题 |
| --- | --- | --- |
| **01 · 盘面总控**（`?view=workspace`） | **今日驾驶舱**（全市场每日决策简报：情绪温度计 × 因果 HMM 双印证、全市场宽度、两市成交额 + 宏观股债 ERP 玻璃箱锚 + 9 宽基 SVG + 自选/模拟盘双翼 + 未来 30 天催化日历 + A4 复盘一页纸）· **行情与资金深度**（无上限多副图 `<ProMarketChart />` 覆盖 `1m–1M`、`1–60` 日连续分时与五日分时、右侧 6 张底盘读数卡一键点击叠加日 K 底盘副图、移动筹码峰演化、`Shift+拖拽` 区间测距资金穿透、3 件套画线持久化）· **资金矩阵与涨停生态**（6 路资金流、ETF PCF 被动穿透 Top 20、连板天梯、东财人气拥挤度）· **板块发现雷达**（`?view=discovery`，东财 1,094 板块 Treemap、多周期轮动、**JdK RRG 四象限动态轮动**与轮动速度/拥挤度双曲线） | *今天市场处于什么环境？资金正在向哪些主线轮动？未来 30 天有哪些确定性催化？* |
| **02 · 产业图谱**（`?view=domain`） | **领域作战图**（交互式 SVG 思维导图 `ChainGraphView` ↔ QDC 分层等权/纯度加权实时热力、0-LLM 领域快照、节点同行对比）· **全局对象百科**（跨领域对象全景与 `rev=4+` 一跳有向传导邻居）· **可视化领域编辑器与向导**（树形纯度权重编辑、配置 Diff、受控 LLM 建域向导） | *产业链上中下游哪个环节在走强或出现瓶颈？哪些公司业务纯度最高？* |
| **03 · 新闻情报**（`?view=news`） | **四桶盘后收件箱**（0-LLM 清洗分流：直接点名自选与领域 / 间接命中图谱 / 宏观政策海外 / 其余原文）· **一站式深读与传导抽屉**（勾选 1–50 篇手动盘后轻导航、盘中硬阻断、DeepSeek 双轨上下文预算读取凭证 `context_window` + 中文 `0.9 token/字` 估算校准、透传 `rev=4` 边角色/正负极性/时滞与原文引用、单轮 3.2 万字多轮问答）· **未入图高频实体线索**（0-LLM 反哺图谱生长）· 底部默认折叠懒加载处理流水抽屉 | *海量新闻中哪些真正影响我的自选与产业链？它们通过什么机制传导？* |
| **04 · 个股验证**（`?view=stock`） | **4 Tab 闭环**：① **个股尽调**（共享无上限副图 `<ProMarketChart />`、3–5 年 PE/PB/PS 估值分位带、8–12 季财务趋势、0-LLM 异常背离标签、玻璃箱筹码供给 / ETF PCF 被动穿透 / 存续可转债 `1m` T+0 共振、QDC 4 维 Parquet 富矿、M2 产业链纯度暴露、结构化逻辑与证伪红线备注、一页纸研报）；② **通用多标的自由对比工作台**（A股/指数/ETF 无上限混排、**同屏叠加 K 线与 2×2 / 3×3 同步双十字虚线多宫格 K 线**、7 大按需 0-LLM 指标池 2 列排布与方案持久化）；③ **假设账本**（0-LLM 快捷建档与 `T+5/10/20` `hfq` 结算）；④ **投资检验**（`?view=backtest`，双子模式：**主观组合情景验算**支持自选/假设/主题三源导入、等权/市值/自定义权重与 ECharts SVG 净值/单票贡献柱图 + **假设账本 `T+5/20/60` 兑现复盘**） | *基本面、资金流、同行对比与我记录过的主观假设，是否经得起客观数据检验？* |
| **05 · 量化工作坊**（`?view=quant`） | **6 Tab 机构级 PIT 工作台**：① **因子库与注册台**（`2017–2026` 10 年 PIT 列式湖 `100` 列、**26 个开箱 PIT 因子** = 8 风格 + 6 独门 + 12 正向经典，四类角色分层与 0-LLM 固化档案、DSL/Python 子进程 AST + 截断微扰未来函数安检门、GP 符号回归、本地 GPU NLP 工厂、Paper-to-Factor & Alpha-Evolve 受控副驾）；② **单因子检验室**（一键全维度体检与赛马、IC/IR、分层收益、CAR 事件研究、**183 维正交照妖镜**）；③ **策略库与构建器**（排座次/`factor_gates` 排雷双槽、PIT 新国九条硬过滤、申万行业硬上限与两阶段行业→龙头选股、**5 合 1 严格因果择时外挂**、CVXPY / HRP / Black-Litterman / Purged ML & CUDA DL / Python SDK）；④ **回测实验室 & A 股 10 年历史剧本档案馆**（向量化 & A 股 T+1/涨跌停高保真双引擎、`IS \| OOS` 竖线切割、个股止损/跟踪止盈/现金停泊、**Adaptive Verdict v2** 双轨客观评价、9 主周期 + 3 压力窗 + 反向选将）；⑤ **防过拟合与归因**（Lite-Barra 8 风格 + Brinson-Fachler 归因、CPCV / PBO / 实证方差 DSR、**Multi-Pod 严格因果月末滚动**动态权重面积图与股票+ETF+期货对冲异构合舱）；⑥ **盘后模拟盘**（股票+ETF 混合记账、Implementation Shortfall 双曲线、TWAP/VWAP 拆单建议与持仓止损预警线，零自动下单） | *这套选股逻辑或 Multi-Pod 组合，在严格无未来函数的 10 年历史、多轮牛熊剧本与真实执行摩擦下是否依然成立？* |
| **06 · 外部参考**（`?view=global_ref`） | **6 大类只读玻璃箱观测**（大宗商品、航运能源农产、美股 13F、港股 CCASS、关税制裁、宏观利率）— 0-LLM 长周期 SVG 走势、确定性规则解读、透明板块映射、本地新闻佐证，以及**人工挂载外部影响源气泡**到任意领域/节点/个股/假设（绝不盲配） | *A 股之外的实物、宏观与跨境资金信号正在发生什么变化？如何透明地关联到我的研究对象？* |

**三大独立专业工具**（收纳于顶部「工具与运维」菜单，不干扰日常看盘）：
- **图谱工作台**（`?tool=visual-workbench`）：全只读 3D 力导向 / 2D 分层拓扑 / 聚焦子图漫游，支持 `rev=4+` 传导角色与正负极性着色及实时流水线观察。
- **单 Agent 研究实验室**（`?tool=research-lab`）：受控 `.venv` 桥接自由探索，坚持“先人工审批 `submit_plan`，后放行一次性无网 Docker 容器执行真实计算”。
- **系统管理与冷备中枢**（`?view=admin`）：精简 3 核心运维 Tab——运行与盘后 5 步总控（QDC 9 域 + `quant_lake` 水位 + SQLite WAL SHA-256 个人资产一键冷备）、**DPAPI 加密统一 LLM 凭证池 & 22 节点图谱式路由**、以及真·双库只读数据浏览器（`qdc_market` ↔ `serendipity_app`）。

---

## 实景功能画廊（四幕叙事 · 14 张浅色实拍）

以下全部为基于本地真实市场数据、在 **`1440×900` 浅色主题** 下截取的实景画面（全程 **`0` 付费 LLM 调用**）。

### 第一幕 · 专业级自由看盘 & 市场结构

<table>
  <tr>
    <td width="50%">
      <strong>行情与资金深度 · 无上限多副图 K 线 + 底盘读数联动</strong><br />
      <img src="v2/docs/assets/screenshots/02-pro-kline-terminal.png" alt="行情与资金深度多副图K线" />
      <br /><sub>支持自由开启多个技术/资金副图，点击右侧任意「底盘读数」卡片即可直接叠加宏观日 K 副图（如全市场成交额/两融余额），下方同步呈现 6 路大盘资金与 ETF PCF 被动穿透 Top 20。</sub>
    </td>
    <td width="50%">
      <strong>多标的对比 · 2×2 / 3×3 同步双十字虚线多宫格 K 线</strong><br />
      <img src="v2/docs/assets/screenshots/03-multi-kline-grid.png" alt="多宫格同步K线对比" />
      <br /><sub>支持无上限 A 股 / 指数 / ETF 混排，一键切换同屏叠加 K 线、2×2 / 3×3 全联动横纵双十字虚线多宫格 K 线或经典折线，下方按需展开 7 大 0-LLM 指标池。</sub>
    </td>
  </tr>
</table>

> [!NOTE]
> **第一幕深度延伸 · 东财 1,094 板块动态轮动（RRG 四象限旋转轨迹）**
>
> ![东财板块动态 RRG 相对旋转图](v2/docs/assets/screenshots/04-sector-rrg-rotation.png)
>
> <sub>JdK 风格四象限相对旋转图（改善 → 领涨 → 转弱 → 落后），配套多日排位日历热力矩阵与全池轮动速度/拥挤度双曲线（`0` LLM、严守 ADR-02 诚实分母）。</sub>

### 第二幕 · 产业链图谱 × 盘后新闻传导闭环

<table>
  <tr>
    <td width="50%">
      <strong>产业图谱 · 交互式 SVG 思维导图 &amp; 纯度实时热力</strong><br />
      <img src="v2/docs/assets/screenshots/05-domain-mindmap-heatmap.png" alt="产业图谱 SVG 思维导图" />
      <br /><sub>L0–L2 紧凑 SVG 思维导图叠加 QDC 实时等权/纯度加权热力，一键导池至量化工作坊、投资检验、单 Agent 实验室或复制 Obsidian 卡片。</sub>
    </td>
    <td width="50%">
      <strong>新闻情报 · 四桶盘后收件箱 &amp; 传导深读抽屉</strong><br />
      <img src="v2/docs/assets/screenshots/06-news-inbox-propagation.png" alt="新闻情报四桶收件箱与深读抽屉" />
      <br /><sub>0-LLM 自动分桶并硬阻断盘中泄漏；盘后手动触发的冻结轻导航清晰展示 <code>rev=4</code> 传导机制、成立条件、正负极性与原文引用，绝不污染客观量化分。</sub>
    </td>
  </tr>
</table>

> [!TIP]
> **双图谱架构、标准对象母画像与四桶新闻筛选逻辑**
>
> ![双图谱架构与四桶新闻筛选](v2/docs/assets/diagrams/dual-graph-architecture-zh.svg)
>
> ![3D 力导向全局知识图谱工作台](v2/docs/assets/screenshots/07-graph-workbench-3d.png)
>
> <sub>全只读全局标准对象图谱（210 对象、416 条有向业务边），支持按 `rev=4` 传导角色与正负极性着色过滤（需求拉动 / 成本挤压 / 技术替代 / 供应瓶颈 / 公司暴露）。</sub>

### 第三幕 · 个股玻璃箱尽调 × 主观投资检验

> [!IMPORTANT]
> **主观投资检验 vs. 量化工作坊的分工定位**：04 战区聚焦个股基本面玻璃箱尽调、同行对比与*用户自有主观组合/假设账本*的客观验算，与 05 战区全市场系统化因子研究清晰解耦、互不混杂。

<table>
  <tr>
    <td width="50%">
      <strong>投资检验 · 主观组合情景验算 &amp; 单票贡献 SVG 拆解</strong><br />
      <img src="v2/docs/assets/screenshots/09-investment-validation.png" alt="投资检验主观组合情景验算" />
      <br /><sub>支持自选池/假设账本/产业链三源一键导入，自由切换等权、流通市值或自定义权重，以全 SVG 曲线与单票贡献柱图呈现胜败归因，并内置假设账本 <code>T+5/20/60</code> 兑现复盘。</sub>
    </td>
    <td width="50%">
      <strong>个股尽调 · 5 年估值分位带、12 季财务 &amp; 筹码/机构玻璃箱</strong><br />
      <img src="v2/docs/assets/screenshots/08-stock-glassbox-intel.png" alt="个股深度尽调玻璃箱" />
      <br /><sub>PE/PB/PS 历史分位带与隐含价、12 季财务与主营结构、PIT 筹码供给与机构暗线共振、结构化逻辑证伪红线备注与 QDC 免费 Parquet 富矿。</sub>
    </td>
  </tr>
</table>

### 第四幕 · 10 年 PIT 量化工作坊 × 外部参考 × 工程治理

<table>
  <tr>
    <td width="50%">
      <strong>量化工作坊 · 10 年回测实验室、IS | OOS 切割 &amp; 双轨客观体检</strong><br />
      <img src="v2/docs/assets/screenshots/11-quant-backtest-regimes.png" alt="量化回测实验室与 IS/OOS 切割" />
      <br /><sub>基于 10 年全 A 股 PIT 列式湖（<code>2017–2026</code>）的双引擎回测，支持 <code>IS | OOS</code> 竖线切割、不可删 DSR 试参账本、Brinson 行业归因与 A 股 10 年历史剧本档案馆。</sub>
    </td>
    <td width="50%">
      <strong>量化工作坊 · CPCV / PBO &amp; Lite-Barra / Brinson 归因</strong><br />
      <img src="v2/docs/assets/screenshots/12-quant-multipod-attribution.png" alt="防过拟合与归因分析" />
      <br /><sub>组合净化交叉验证（CPCV）、回测过拟合概率（PBO）、Lite-Barra 8 风格 + 特质 Alpha 分解与申万一级行业 Brinson-Fachler 归因。</sub>
    </td>
  </tr>
</table>

> [!IMPORTANT]
> **单 Agent 量化研究实验室 · 审批与计算物理隔离（无网 Docker Harness）**
>
> ![单 Agent 量化研究实验室](v2/docs/assets/screenshots/14-single-agent-lab.png)
>
> ![单 Agent 实验室 Harness 架构](v2/docs/assets/diagrams/single-agent-harness-zh.svg)

> [!IMPORTANT]
> **第四幕深度延伸 · 26 个开箱 PIT 因子库 & `06 外部参考` 玻璃箱观测**
>
> 四类因子角色分层（排座次 vs. 排雷闸门）与大宗商品/宏观跨境信号玻璃箱透明拆解（`ADR-22`，绝不黑箱挂股）。

<table>
  <tr>
    <td width="50%">
      <strong>26 个开箱 PIT 因子库 &amp; 四类角色分层</strong><br />
      <img src="v2/docs/assets/screenshots/10-quant-factor-tournament.png" alt="26 PIT 因子库" />
      <br /><sub>8 风格 + 6 独门 + 12 经典正向因子，附 0-LLM 固化体检档案、排座次 vs 排雷过滤分工、GP 符号回归、本地 GPU NLP 与 Paper-to-Factor 副驾。</sub>
    </td>
    <td width="50%">
      <strong>06 外部参考 · 大宗/宏观玻璃箱观测</strong><br />
      <img src="v2/docs/assets/screenshots/13a-global-ref-glassbox.png" alt="外部参考玻璃箱" />
      <br /><sub>长周期 SVG 走势、0-LLM 规则解读、透明板块映射、本地新闻佐证与计算公式明细展开（<code>ADR-22</code>，零黑箱挂股）。</sub>
    </td>
  </tr>
</table>

> [!WARNING]
> **平台安全与工程治理 · DPAPI 加密统一 LLM 凭证池 & 22 节点图谱式容灾路由**
>
> ![DPAPI 加密 LLM 凭证与 22 节点图谱式路由](v2/docs/assets/screenshots/13b-admin-llm-routing.png)
>
> <sub>系统管理中枢：3 核心运维 Tab 与 4-Tab 22 节点图谱式 LLM 主/备路由配置，命中 `402/429` 自动故障切换，全量付费端点强制 `HTTP 403` 确认门禁，严守零密钥明文暴露。</sub>

---

## 日常盘后投研闭环（Daily Ritual）

Serendipity OS 围绕一条固定、低摩擦、可复用的盘后闭环设计：

![日常盘后投研闭环（Daily Ritual）](v2/docs/assets/diagrams/daily-ritual-zh.svg)

---

## Obsidian 个人知识库单向协同

Serendipity OS 将个人 [Obsidian](https://obsidian.md/) 知识库视为**长期投研思考与认知沉淀的主阵地**，而本系统仅作为**严格解耦、单向上游的证据贡献方（`ADR-10`）**：

- **全站 6 大业务面一键复制结构化 Markdown 卡片（纯剪贴板 · 零后端写盘）**：
  - 由前端工具模块（`v2/frontend/src/utils/obsidianCard.ts` 与 `quantObsidianCard.ts`）纯本地生成带规范 YAML Frontmatter、日期水位与数据出处的 Markdown 卡片，一键复制到剪贴板，绝不经由后端自动改写你的知识库文件：
    1. **盘面总控**：一键导出今日盘后完整日报（市场温度 × 因果 HMM、涨跌宽度、成交额、宏观股债 ERP、自选异动与催化）；
    2. **产业图谱**：产业链分层热力、核心主线与公司业务纯度暴露摘要；
    3. **新闻情报**：冻结的盘后 `rev=4` 传导机制、成立条件与原文出处；
    4. **个股尽调**：五维事实评价、玻璃箱指标，并自动富集你的结构化投资逻辑/证伪红线备注与人工挂载的外部影响源气泡；
    5. **假设账本与投资检验**：主观组合情景验算结论与 `T+5/20/60` 兑现复盘摘要；
    6. **量化工作坊**：单因子固化档案、回测体检与归因报告及盘后模拟盘月报。
- **可选本地动态图表伴侣服务（`scripts/obsidian_market/`）**：
  - 提供独立手动启停的本地只读图表服务（`scripts/obsidian_market/live_chart.py`，只读 `qdc_market.sqlite`），支持在 Obsidian 笔记中按需嵌入可交互的 `1Y / 5Y / 全部` 动态行情曲线，避免大量静态截图撑爆笔记目录。
- **严格的个人知识库隐私护栏**：
  - 旧后端托管写库器已物理下线，Web 后端永不触碰本地 Obsidian 目录；
  - 独立辅助脚本严格执行显式目录配置、私密目录绝对禁读以及长期核心页人工审核更新机制，且个人笔记绝不反向污染系统量化评分。

---

## 系统架构与五层数据拓扑

![系统架构与五层本地数据拓扑](v2/docs/assets/diagrams/architecture-topology-zh.svg)

---

## 工程规模与质量实态

| 维度 | 当前已核验基线 |
| --- | --- |
| **后端 API 规模** | **`397`** 条活跃 `/api/v2` 路由（25 个活跃模块：`quant=102`、`scheduler=33`、`workspace=30`、`research=27`、`object-graph=26`、`domains=24`、`backtests=24`、`market-discovery=19`、`news-policy=19`、`stocks=18`、`text-research=13`、`single-agent=10` 等）；封存多 Agent 路由默认 **`0`** 加载 |
| **数据库与列式湖** | **`89`** 张活跃核心表（`v2/db/schema_app_core.sql`）、`21` 张市场事实表（`qdc_market.sqlite`）、`6` 张盘面派生表（`market_cockpit.sqlite`）、`10 年`（`2017–2026`）PIT 列式 Parquet 湖（`100` 列），零破坏性 DDL |
| **前端产线构建** | 首屏主包 **`406.22 kB < 500 KB`**（`QuantStudioView`、`pro-chart-kit`、`vendor-echarts`、`vendor-lightweight-charts`、`vendor-three` 均独立懒拆）、TypeScript **`0 ': any'`**、量化/图谱/简报/投资检验全量 **`0 <canvas>`**（纯 ECharts SVG + `ResizeObserver`）、双主题与 `prefers-reduced-motion` |
| **稳定性与回归** | **`344/344`** 项全离线核心单测（`pytest -m core`，`0` LLM 调用、`0` 外网依赖）；App 根级 + 9 主视图 `<ErrorBoundary />` 防白屏隔离；全异步组件接入 `useLatestAsync` 防竞态 |
| **工程文档体系** | **`37`** 份静动态严格分离的工程手册（内链全检 `broken = 0`），含完整[全库表字段字典](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md)与[指标玻璃箱公式手册](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md) |

---

## 快速启动与数据对接指南

### 环境要求

- **操作系统**：Windows 10 / 11（主力实测环境；本地凭证加密复用 Windows 原生 DPAPI，核心前后端代码支持跨平台运行）
- **Python**：Python `3.11+`
- **Node.js**：Node.js `20+` 与 `npm`
- **可选组件**：Docker Desktop（仅使用单 Agent 实验室无网计算容器时需要）、NVIDIA CUDA GPU（仅使用量化工作坊 DL / 本地 GPU NLP 因子工厂时需要）

### 模式 A · 无本地历史数据快速体验与跑单测（Clone 后立即可跑）

由于商用/本地 A 股多年历史原卷（`QDCData`、SQLite 市场库与 10 年 PIT Parquet）体量达数十 GB 且无法随 Git 分发，你可以在**无需任何历史市场库**的前提下直接跑通全量 344 项离线测试并拉起前后端应用壳：

```powershell
# 1. 克隆仓库并从脱敏模板生成本地 .env
git clone https://github.com/feibaozi/Serendipity.git
cd Serendipity
Copy-Item .env.example .env

# 2. 安装前后端依赖
pip install -r requirements.txt
cd v2/frontend
npm ci
cd ../..

# 3. 运行 344 项全离线核心回归测试（0 外部库、0 LLM 费用）
cd v2/backend
python -m pytest -m core
cd ../..

# 4. 启动本地前后端服务
.\start_v2.ps1
```

- **前端工作台**：`http://127.0.0.1:5173`
- **后端健康检查**：`http://127.0.0.1:8703/api/v2/health`

### 模式 B · 对接完整本地市场库与 10 年 PIT 量化湖

若需解锁完整行情看盘、东财 1,094 板块轮动、个股深度玻璃箱与 10 年量化回测，在 `.env` 中配置以下本地路径（完整表结构与列契约详见[模块 10 全库表字段字典](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md)）：

| 环境变量 | 用途说明 | 契约文档 |
| --- | --- | --- |
| `SERENDIPITY_MARKET_DB` | `qdc_market.sqlite` 市场事实库路径（业务读路径强制 `?mode=ro`） | [数据字典 §2](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_APP_DB` | `serendipity_app.sqlite` 业务应用库路径（自动按 `v2/db/schema_app_core.sql` 初始化） | [数据字典 §4](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_COCKPIT_DB` | `market_cockpit.sqlite` 盘面派生加速库路径（6 张宏观/资金宽表） | [数据字典 §3](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_QDC_ROOT` | 本地只读 Parquet 原卷根目录（供个股富矿、1m 分时与外部参考零拷贝直读） | [数据字典 §6](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |
| `SERENDIPITY_QUANT_LAKE_ROOT` | 量化工作坊派生 `quant_lake/` 列式湖目录 | [数据字典 §5](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) |

- **大模型凭证配置（可选）**：推荐直接在前端 **「系统管理 → 任务路由与槽位体检」**（`?view=admin&admin_page=routes`）内添加凭证，密钥由本机 Windows DPAPI 加密独立存放在 `.secrets/`（不入 Git、不入业务库、不入冷备）。

---

## 测试与验证

```powershell
# 后端快速离线核心回归（344 项，0 LLM 调用）
cd v2/backend
python -m pytest -m core

# 前端严格 TypeScript 校验与产线构建
cd ../frontend
npx tsc -b
npm run build
```

---

## 安全边界与治理红线

- **零密钥入库与零透出**：`.env` 与 `.secrets/` 全程 Git 忽略；`GET /api/v2/text-research/slot-health` 与凭证管理接口永不返回任何密钥明文、前缀或密文。
- **市场库绝对只读**：原始 Parquet 与 `qdc_market.sqlite` 在全站业务查询链路一律强制 `?mode=ro` + `PRAGMA query_only=ON`。
- **无静默后台任务与意外消费**：自动调度默认 `enabled=False`；全部付费 LLM 接口强制 `confirm_paid_llm=true`（否则 `HTTP 403`）；全站动作总线仅**预填**提示词，绝不自动提交。
- **单 Agent 审批与计算隔离**：开发容器绝不挂载真实数据，仅在人工明确审阅并批准 `submit_plan`（`approved=true & start=true`）后拉起一次性无网 Docker 容器执行。
- **封存多 Agent 零干扰隔离（`ADR-15`）**：旧多 Agent 模块默认不导入也不挂载，仅在显式配置 `SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1` 时启用。
- **Obsidian 纯剪贴板零写盘（`ADR-10`）**：前端所有 Obsidian 卡片导出均为纯前端剪贴板复制，绝不通过后端向个人知识库写入文件。

---

## 工程手册与文档导航

| 文档 | 内容定位 |
| --- | --- |
| [v2/docs/handbook/00-README.md](v2/docs/handbook/00-README.md) | 37 份工程手册总目录与推荐阅读顺序 |
| [v2/docs/handbook/01-project-overview.md](v2/docs/handbook/01-project-overview.md) | 系统定位、六大战区全景与模块地图 |
| [v2/docs/handbook/02-data-layer-and-apis.md](v2/docs/handbook/02-data-layer-and-apis.md) | 双库 + 10 年 PIT 湖契约与全部 `397` 条 `/api/v2` 路由清册 |
| [v2/docs/handbook/03-end-to-end-flows.md](v2/docs/handbook/03-end-to-end-flows.md) | 跨模块核心业务链路与边界约束 |
| [v2/docs/handbook/04-decisions-and-glossary.md](v2/docs/handbook/04-decisions-and-glossary.md) | 架构决议录（`ADR-01` – `ADR-22`）与术语表 |
| [v2/docs/handbook/05-status-and-gaps.md](v2/docs/handbook/05-status-and-gaps.md) | **全站唯一动态总台账**（实现度、指标与已知缺口） |
| [v2/docs/handbook/06-operations-and-guardrails.md](v2/docs/handbook/06-operations-and-guardrails.md) | 运行拓扑、环境变量、运维脚本与审批红线 |
| [v2/docs/handbook/modules/10-data-layer-schema-dictionary.md](v2/docs/handbook/modules/10-data-layer-schema-dictionary.md) | 全库 SQLite 与 Parquet 完整表字段字典 |
| [v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md](v2/docs/handbook/modules/11-metrics-and-glassbox-handbook.md) | 全模块加工指标数学公式、算例与防误读红线 |
| [v2/README.md](v2/README.md) | 开发者与运维速查手册 |

---

## 开源协议（License）

本项目采用 **GNU Affero General Public License v3.0（AGPL-3.0）** 开源协议发布，详见 [LICENSE](LICENSE)。

你可以自由学习、运行和修改本系统用于个人研究；如果你分发修改后的版本，或基于修改后的代码对外提供网络服务（SaaS），则必须依照 AGPL-3.0 协议完整公开对应的修改后源代码。
