import type { LightboxItem } from '@/components/ScreenshotLightbox';

export type Lang = 'en' | 'zh';
export type Theme = 'light' | 'dark';
export type PageId = 'overview' | 'zones' | 'lab' | 'architecture';

export const GITHUB_REPO_URL = 'https://github.com/feibaozi/Serendipity';
export const GITHUB_ACTIONS_URL = 'https://github.com/feibaozi/Serendipity/actions';
export const GITHUB_LICENSE_URL = 'https://github.com/feibaozi/Serendipity/blob/main/LICENSE';

export interface NavItem {
  id: PageId;
  label: Record<Lang, string>;
  short: Record<Lang, string>;
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: { en: 'Overview', zh: '旗舰总览' }, short: { en: 'Home', zh: '总览' } },
  { id: 'zones', label: { en: 'Zones & Gallery', zh: '六大战区与画廊' }, short: { en: 'Zones', zh: '战区' } },
  { id: 'lab', label: { en: 'Interactive Lab', zh: '交互实验室' }, short: { en: 'Lab', zh: '实验室' } },
  { id: 'architecture', label: { en: 'Architecture & Start', zh: '架构与部署' }, short: { en: 'Docs', zh: '架构' } },
];

export interface PrincipleItem {
  adr: string;
  accent: string;
  title: Record<Lang, string>;
  summary: Record<Lang, string>;
  proof: Record<Lang, string>;
}

export const CORE_PRINCIPLES: PrincipleItem[] = [
  {
    adr: 'ADR-05',
    accent: '#0d7a72',
    title: { en: 'Facts & Narrative Strictly Separated', zh: '客观事实与文本推演严格分离' },
    summary: {
      en: 'Market pulse, 5-dimension stock evaluation, and PIT factors read only verified local market records. LLM news propagation is frozen separately and never silently adds or subtracts numeric score points.',
      zh: '市场态势、个股五维事实分与 PIT 因子全部只读本地核验事实；大模型新闻传导独立冻结保存，绝不向客观量化总分做暗箱加减。',
    },
    proof: { en: 'formal_score_impact = False', zh: 'formal_score_impact = False' },
  },
  {
    adr: 'ADR-01 / 02 / 14',
    accent: '#0284c7',
    title: { en: 'Three-Time PIT Discipline & Honest Gaps', zh: '三时间 PIT 纪律与缺值不造假' },
    summary: {
      en: 'Every row separates trade_day, publish_time/ann_date, and ingested_at. Missing fields stay NULL with partial labels — zero silent zero-filling. Day-only news is hard-blocked intraday.',
      zh: '严格区分交易日、公告/发布可见日与入库时间；局部缺值保持 NULL 并标 partial，绝不静默补零；日级新闻在盘中模式绝对硬阻断。',
    },
    proof: { en: 'Zero look-ahead · max_diff < 1e-12', zh: '截断零前视 · max_diff < 1e-12' },
  },
  {
    adr: 'ADR-22',
    accent: '#b45309',
    title: { en: 'Glass-Box Research Constitution', zh: '玻璃箱透明研究宪法' },
    summary: {
      en: 'Every derived metric — Macro ERP, ETF PCF passive flow, chip supply, 5Y valuation bands, and cross-border commodities — ships with its exact formula, live raw-value substitution, and known limitations.',
      zh: '宏观股债 ERP、ETF PCF 被动穿透、筹码供给、5 年估值通道与外部商品指标均自带完整数学算式、当日原始值代入与口径局限提示。',
    },
    proof: { en: 'Zero black-box buy/sell scores', zh: '拒绝任何黑箱总分与荐股' },
  },
  {
    adr: 'ADR-08',
    accent: '#4f46e5',
    title: { en: 'One rev=4+ Industry Graph Connects All', zh: '一张 rev=4+ 全局图谱贯通全站' },
    summary: {
      en: 'Canonical standard objects, company revenue-purity weights, and typed directional edges (demand_pull, cost_input, substitute, bottleneck) unite chain heatmaps, news propagation, and graph-diffusion alpha.',
      zh: '以标准对象、公司营收纯度权重与有向业务边（需求拉动/成本挤压/技术替代/供应瓶颈），打通产业链热力、新闻传导与图谱扩散量化因子。',
    },
    proof: { en: '210 objects · 416 typed edges', zh: '210 标准对象 · 416 有向业务边' },
  },
  {
    adr: 'ADR-09 / 21',
    accent: '#059669',
    title: { en: 'Human-in-the-Loop & Zero Surprise Spend', zh: '人类在环与零意外消费护栏' },
    summary: {
      en: 'Auto-scheduling stays off (llm_calls=0). Paid LLM endpoints require confirm_paid_llm=true (HTTP 403 otherwise) backed by Windows DPAPI encryption, 22-node 402/429 failover, and offline Docker compute approval.',
      zh: '自动调度默认关闭（llm_calls=0）；付费端点强制 confirm_paid_llm=true（403 门禁），配本地 DPAPI 加密凭证、22 节点容灾与无网 Docker 人工审批隔离。',
    },
    proof: { en: 'HTTP 403 Gate · 0 plaintext keys', zh: 'HTTP 403 门禁 · 0 明文密钥' },
  },
];

export interface ZoneDetail {
  id: string;
  code: string;
  category: 'zone' | 'tool';
  accent: string;
  name: Record<Lang, string>;
  subtitle: Record<Lang, string>;
  question: Record<Lang, string>;
  description: Record<Lang, string>;
  capabilities: Record<Lang, string[]>;
  routeCount: string;
  screenshots: LightboxItem[];
}

export const ALL_SCREENSHOTS: LightboxItem[] = [
  {
    id: '01-cockpit-hero',
    src: './screenshots/01-cockpit-hero.png',
    zoneCode: '01',
    title: { en: 'Today Cockpit — Full-Market Decision Brief', zh: '01 今日驾驶舱 · 全市场决策简报' },
    caption: {
      en: '30-second daily command center: sentiment thermometer × causal HMM dual confirmation, 5,653-stock real breadth distribution, RMB turnover trend, Macro ERP anchor, watchlist, and 30-day Catalyst Calendar.',
      zh: '30 秒盘后总控：情绪温度计 × 因果 HMM 双印证、全市场 5,653 股真实涨跌分布、两市成交额、宏观股债 ERP 锚、自选池与未来 30 天催化日历。',
    },
  },
  {
    id: '02-pro-kline-terminal',
    src: './screenshots/02-pro-kline-terminal.png',
    zoneCode: '01',
    title: { en: 'Market & Capital Depth — Unlimited Multi-Pane K-Line', zh: '01 行情与资金深度 · 无上限多副图 K 线' },
    caption: {
      en: 'Shared ProMarketChart across 1m–1M & 1–60d continuous intraday; click any of the 6 right-rail Macro Readout cards to overlay market turnover or margin balance directly onto the K-line, plus 6-channel capital matrix & ETF PCF leaders.',
      zh: '共用无上限副图 ProMarketChart（支持 1–60 日连续分时）；点击右侧任意 6 张底盘读数卡一键叠加日 K 宏观副图，下方同步呈现 6 路大盘资金与 ETF PCF 被动穿透 Top 20。',
    },
  },
  {
    id: '04-sector-rrg-rotation',
    src: './screenshots/04-sector-rrg-rotation.png',
    zoneCode: '01',
    title: { en: 'Eastmoney 1,094-Board Dynamic RRG Rotation', zh: '01 东财 1,094 板块动态轮动（RRG）' },
    caption: {
      en: 'JdK-style 4-quadrant Relative Rotation Graph (Improving → Leading → Weakening → Lagging), multi-day calendar heat matrix, and Spearman rotation speed vs crowding curves with strict ADR-02 denominators.',
      zh: 'JdK 风格四象限相对旋转轨迹（改善 → 领涨 → 转弱 → 落后）、多日排位日历热力矩阵与全池轮动速度/拥挤度双曲线，严守 ADR-02 诚实分母。',
    },
  },
  {
    id: '05-domain-mindmap-heatmap',
    src: './screenshots/05-domain-mindmap-heatmap.png',
    zoneCode: '02',
    title: { en: 'Industry Graph — Interactive SVG Mindmap & Purity Heatmap', zh: '02 产业图谱 · SVG 思维导图与纯度热力' },
    caption: {
      en: 'Compact L0–L2 SVG Mindmap overlaid with live QDC 1D/5D/20D equal-weight and revenue-purity-weighted heatmaps, one-click handoff to Quant Studio, Investment Validation, or Clipboard Obsidian cards.',
      zh: 'L0–L2 紧凑 SVG 思维导图叠加 QDC 实时等权/营收纯度加权热力，一键导池至量化工作坊、投资检验、单 Agent 实验室或纯剪贴板 Obsidian 卡片。',
    },
  },
  {
    id: '06-news-inbox-propagation',
    src: './screenshots/06-news-inbox-propagation.png',
    zoneCode: '03',
    title: { en: 'News Intelligence — 4-Bucket EOD Inbox & Propagation Drawer', zh: '03 新闻情报 · 四桶盘后收件箱与传导深读' },
    caption: {
      en: '0-LLM cleaning & 4-bucket triage under strict intraday hard-blocks; frozen post-close light-navigation displays directional rev=4 mechanism groups, conditions, and exact citations (~¥1/article, 0 repeat spend).',
      zh: '0-LLM 自动清洗分桶并硬阻断盘中泄漏；盘后手动触发的冻结轻导航清晰展示 rev=4 传导机制、成立条件与原文引用（单篇约 ¥1，二次查看 0 调用）。',
    },
  },
  {
    id: '03-multi-kline-grid',
    src: './screenshots/03-multi-kline-grid.png',
    zoneCode: '04',
    title: { en: 'Universal Multi-Symbol Compare — 2×2 / 3×3 Synced K-Line Grid', zh: '04 多标的对比 · 2×2 / 3×3 同步多宫格 K 线' },
    caption: {
      en: 'Mix unlimited A-shares, indices, and ETFs across overlay K-lines, synchronized dual-crosshair 2×2 / 3×3 multi-grid K-lines, or normalized lines, backed by 7 on-demand 0-LLM metric pools.',
      zh: 'A 股 / 指数 / ETF 无上限混排，一键切换同屏叠加 K 线、横纵双十字虚线同步多宫格 K 线或经典折线，下方按需展开 7 大 0-LLM 指标池。',
    },
  },
  {
    id: '08-stock-glassbox-intel',
    src: './screenshots/08-stock-glassbox-intel.png',
    zoneCode: '04',
    title: { en: 'Stock Deep Dive — 5Y Valuation Bands & Chip/ETF Glass-Box', zh: '04 个股尽调 · 5 年估值分位带与筹码/机构玻璃箱' },
    caption: {
      en: '3–5Y PE/PB/PS percentile bands with implied prices, 12-quarter financial trends, PIT chip supply & institutional signals, structured thesis & kill-criteria notes, and zero-LLM QDC Parquet intelligence.',
      zh: '3–5 年 PE/PB/PS 估值分位带与隐含价、12 季财务趋势、PIT 筹码供给与机构暗线共振、结构化逻辑证伪红线备注与 QDC 免费 Parquet 富矿。',
    },
  },
  {
    id: '09-investment-validation',
    src: './screenshots/09-investment-validation.png',
    zoneCode: '04',
    title: { en: 'Investment Validation — Scenario Backtest & Stock Contribution', zh: '04 投资检验 · 主观组合情景验算与单票贡献' },
    caption: {
      en: 'Import baskets from Watchlist, Hypothesis Ledger, or Industry Themes; switch equal / market-cap / custom weights; inspect SVG equity/drawdown & single-stock contribution alongside T+5/20/60 hypothesis review.',
      zh: '自选池/假设账本/产业链三源一键导入，自由切换等权、流通市值或自定义权重，全 SVG 净值与单票收益贡献柱图呈现胜败归因，内置 T+5/20/60 假设兑现复盘。',
    },
  },
  {
    id: '10-quant-factor-tournament',
    src: './screenshots/10-quant-factor-tournament.png',
    zoneCode: '05',
    title: { en: 'Quant Studio — 26 PIT Factors & 4-Role Stratification', zh: '05 量化工作坊 · 26 PIT 因子库与四类角色分层' },
    caption: {
      en: '10-year PIT lake (2017–2026, 100 cols) with 26 out-of-the-box factors (8 styles + 6 proprietary Serendipity + 12 classic), 0-LLM frozen dossiers, Ranking vs Risk-Gate roles, GP search, GPU NLP & AI copilots.',
      zh: '10 年全 A 股 PIT 列式湖（2017–2026 · 100 列）配 26 个开箱因子（8 风格 + 6 独门 + 12 经典），0-LLM 固化档案、排座次 vs 排雷闸门分工、GP/GPU NLP 与受控副驾。',
    },
  },
  {
    id: '11-quant-backtest-regimes',
    src: './screenshots/11-quant-backtest-regimes.png',
    zoneCode: '05',
    title: { en: 'Quant Studio — 10Y Backtest Lab, IS | OOS & Regime Archive', zh: '05 量化回测 · 10 年历史剧本与 IS | OOS 切割' },
    caption: {
      en: 'Dual-engine vectorized & realistic A-share T+1/limit-up/down event backtester with IS|OOS split, immutable DSR trial ledger, Adaptive Verdict v2 dual-track evaluation, and 10-year A-share Regime Archive.',
      zh: '向量化与 A 股 T+1/涨跌停高保真双引擎回测，支持 IS|OOS 竖线切割、不可删 DSR 试参账本、Adaptive Verdict v2 双轨客观体检与 A 股 10 年历史剧本档案馆。',
    },
  },
  {
    id: '12-quant-multipod-attribution',
    src: './screenshots/12-quant-multipod-attribution.png',
    zoneCode: '05',
    title: { en: 'Quant Studio — CPCV / PBO & Lite-Barra / Brinson Attribution', zh: '05 防过拟合与归因 · CPCV/PBO 与风格/行业拆解' },
    caption: {
      en: 'Combinatorial Purged Cross-Validation (CPCV), Probability of Backtest Overfitting (PBO), Lite-Barra 8-style + idiosyncratic alpha decomposition, Shenwan Level-1 Brinson attribution, and causal monthly Multi-Pod.',
      zh: '组合净化交叉验证（CPCV）、回测过拟合概率（PBO）、Lite-Barra 8 风格 + 特质 Alpha 分解、申万一级 Brinson 归因与 Multi-Pod 严格因果月末滚动合舱。',
    },
  },
  {
    id: '13a-global-ref-glassbox',
    src: './screenshots/13a-global-ref-glassbox.png',
    zoneCode: '06',
    title: { en: '06 External Reference — Glass-Box Commodity & Macro Lens', zh: '06 外部参考 · 大宗与宏观玻璃箱观测' },
    caption: {
      en: '6 cross-border reference categories (Commodities, Shipping/Energy, US 13F, HK CCASS, Tariffs, Macro Rates) with 0-LLM deterministic rules, transparent formulas, and manual user-attached External Signal Bubbles.',
      zh: '大宗商品/航运能源/美股 13F/港股 CCASS/关税制裁/宏观利率 6 大类只读玻璃箱观测，支持 0-LLM 规则解读与 4 类研究主体人工挂载外部影响源气泡（绝不盲配）。',
    },
  },
  {
    id: '07-graph-workbench-3d',
    src: './screenshots/07-graph-workbench-3d.png',
    zoneCode: 'TOOL',
    title: { en: 'Graph Workbench — 3D Force-Directed Knowledge Graph', zh: '独立工具 · 3D 力导向全局知识图谱工作台' },
    caption: {
      en: 'Read-only 3D force-directed, 2D layered topology, and focused subgraph explorer (210 canonical objects, 416 typed edges) colored by rev=4+ propagation role and polarity.',
      zh: '全只读 3D 力导向 / 2D 分层拓扑 / 聚焦子图工作台（210 标准对象、416 有向业务边），支持按 rev=4+ 传导角色与正负极性实时着色过滤。',
    },
  },
  {
    id: '13b-admin-llm-routing',
    src: './screenshots/13b-admin-llm-routing.png',
    zoneCode: 'OPS',
    title: { en: 'System Admin — DPAPI Vault & 22-Node Visual LLM Routing', zh: '系统管理 · DPAPI 加密凭证与 22 节点图谱式路由' },
    caption: {
      en: '3 clean core ops tabs: 5-step EOD Console + WAL SHA-256 Cold Backup, Windows DPAPI Encrypted LLM Vault with 22-node visual primary/backup 402/429 failover, and Read-Only Dual-DB Data Browser.',
      zh: '3 核心运维 Tab：盘后 5 步总控与 WAL SHA-256 个人冷备、DPAPI 加密凭证池与 22 节点图谱式主/备 402/429 自动容灾路由、以及真·双库只读数据浏览器。',
    },
  },
];

const shotById = (id: string): LightboxItem => {
  const found = ALL_SCREENSHOTS.find((s) => s.id === id);
  if (!found) throw new Error(`Missing screenshot ${id}`);
  return found;
};

export const ZONES_DETAILED: ZoneDetail[] = [
  {
    id: 'market-control',
    code: '01',
    category: 'zone',
    accent: '#0d7a72',
    name: { en: 'Market Control', zh: '盘面总控' },
    subtitle: {
      en: 'Today Cockpit · Market & Capital Depth · Sector RRG Radar',
      zh: '今日驾驶舱 · 行情与资金深度 · 东财动态轮动雷达',
    },
    question: {
      en: 'What is the market regime today, where is capital rotating, and what catalysts lie ahead?',
      zh: '今天市场处于什么环境？资金正在向哪些主线轮动？未来 30 天有哪些确定性催化？',
    },
    description: {
      en: 'A 30-second institutional morning/EOD command center paired with unlimited-pane charting freedom and 1,094-board dynamic rotation.',
      zh: '30 秒完成盘后全局定调的单页驾驶舱，融合无上限多副图专业看盘终端与东财 1,094 板块动态轮动实验室。',
    },
    capabilities: {
      en: [
        'Full-market Decision Brief: sentiment thermometer × causal HMM dual confirmation, 5,653-stock breadth & Macro Equity-Bond ERP anchor',
        'Shared ProMarketChart across 1m–1M & 1–60d continuous intraday; click any of 6 right-rail Macro Readout cards to overlay on daily K-lines',
        '6-channel capital matrix, ETF PCF passive leaders, limit-up ladder & Eastmoney 1,094-board JdK RRG 4-quadrant dynamics',
        '30-day Catalyst Calendar & one-click A4 Tear Sheet / Clipboard Obsidian Daily Brief',
      ],
      zh: [
        '全市场每日决策简报：情绪温度计 × 因果 HMM 双印证、全市场涨跌分布与宏观股债 ERP 玻璃箱定价锚',
        '与 04 共用无上限副图 ProMarketChart（1–60 日连续分时）；点击右侧 6 张底盘读数卡直连叠加日 K 宏观副图',
        '6 路大盘资金矩阵、ETF PCF 被动穿透 Top 20、连板天梯与东财 1,094 板块 JdK RRG 四象限动态轮动',
        '未来 30 天催化日历 + 一键生成 A4 复盘一页纸与纯剪贴板 Obsidian 完整日报',
      ],
    },
    routeCount: '49 APIs',
    screenshots: [shotById('01-cockpit-hero'), shotById('02-pro-kline-terminal'), shotById('04-sector-rrg-rotation')],
  },
  {
    id: 'industry-graph',
    code: '02',
    category: 'zone',
    accent: '#0284c7',
    name: { en: 'Industry Graph', zh: '产业图谱' },
    subtitle: {
      en: 'Interactive SVG Mindmap · Global Object Encyclopedia · Purity Editor',
      zh: '交互式 SVG 思维导图 · 全局对象百科 · 纯度编辑器',
    },
    question: {
      en: 'Which supply-chain nodes are strengthening or bottlenecked, and which companies have genuine exposure?',
      zh: '产业链上中下游哪个环节在走强或出现瓶颈？哪些上市公司业务纯度最高？',
    },
    description: {
      en: 'Models research around canonical products, materials, equipment, and companies rather than flat stock lists — powering both human exploration and quant diffusion alpha.',
      zh: '以“产品 / 材料 / 设备 / 公司”标准对象而非扁平股票列表组织研究，同时驱动人类产业链复盘与图谱扩散量化因子。',
    },
    capabilities: {
      en: [
        'Compact L0–L2 interactive SVG Mindmap ↔ layered QDC equal-weight & revenue-purity-weighted real-time heatmaps',
        'Global standard-object encyclopedia with cross-domain bindings & rev=4+ typed directional neighbors (demand_pull / cost_input / substitute / bottleneck)',
        'Visual tree editor for company stock_weights, config diff preview & 0-LLM 30-day domain snapshot backfill',
      ],
      zh: [
        'L0–L2 紧凑交互式 SVG 思维导图 ↔ QDC 分层等权 / 营收纯度加权实时热力切换',
        '跨领域全局标准对象百科，透传 rev=4+ 有向传导角色（需求拉动 / 成本挤压 / 技术替代 / 供应瓶颈）与时滞',
        '可视化树形纯度权重编辑器、配置 Diff 预览与 0-LLM 近 30 日领域快照回填',
      ],
    },
    routeCount: '50 APIs',
    screenshots: [shotById('05-domain-mindmap-heatmap')],
  },
  {
    id: 'news-intel',
    code: '03',
    category: 'zone',
    accent: '#b45309',
    name: { en: 'News Intelligence', zh: '新闻情报' },
    subtitle: {
      en: '4-Bucket EOD Inbox · Frozen Light-Navigation · Unmapped Entity Clues',
      zh: '四桶盘后收件箱 · 冻结轻导航 · 未入图高频实体线索',
    },
    question: {
      en: 'Which articles genuinely affect my holdings and chains, and how do we prevent runaway LLM spend?',
      zh: '海量资讯中哪些真正影响我的自选与产业链？如何在可控成本下透明追踪传导路径？',
    },
    description: {
      en: 'A two-stage, cost-governed pipeline: zero-LLM cleaning and 4-bucket triage first, followed by explicit post-close graph propagation that freezes once and never contaminates quantitative scores.',
      zh: '两阶段成本受控情报链：先 0-LLM 自动清洗分桶滤掉 80%+ 噪音，再按需手动触发盘后图谱轻导航，首次成功永久冻结、绝不污染量化分。',
    },
    capabilities: {
      en: [
        '0-LLM 4-bucket triage (direct watchlist/domain hits, graph hits, macro/policy, rest) with strict ADR-14 intraday hard-block',
        'Manual 1–50 article post-close navigation (~¥1/article, 0 repeat calls) with DeepSeek two-track context budget & CJK 0.9 token/char calibration',
        'Multi-turn on-demand Q&A (up to 32k chars) & 0-LLM Unmapped Entity Clues feeding new entities back into Industry Graph',
      ],
      zh: [
        '0-LLM 四桶分流（直接点名 / 间接图谱 / 宏观政策 / 其余原文），严格落实 ADR-14 盘中绝对硬阻断',
        '手动勾选 1–50 篇触发盘后轻导航（单篇约 ¥1、二次 0 调用），启用 DeepSeek 双轨上下文预算与中文 0.9 token/字校准',
        '单轮 3.2 万字按需多轮精读 + 0-LLM 高频未入图实体线索一键反哺图谱生长',
      ],
    },
    routeCount: '32 APIs',
    screenshots: [shotById('06-news-inbox-propagation')],
  },
  {
    id: 'stock-verification',
    code: '04',
    category: 'zone',
    accent: '#4f46e5',
    name: { en: 'Stock Verification', zh: '个股验证' },
    subtitle: {
      en: 'Stock Glass-Box · Multi-Grid K-Line Compare · Hypothesis Ledger · Investment Validation',
      zh: '个股玻璃箱尽调 · 多宫格 K 线对比 · 假设账本 · 投资检验',
    },
    question: {
      en: 'Do fundamentals, capital flows, peer comps, and my recorded subjective ideas hold up under objective data?',
      zh: '基本面、资金流、同行对比与我亲手记录的主观组合与假设，是否经得起客观检验？',
    },
    description: {
      en: 'A 4-tab subjective verification loop intentionally decoupled from full-market quant factor mining: deep due diligence, unlimited multi-asset comparison, hypothesis tracking, and custom-weight scenario validation.',
      zh: '与全市场量化工作坊清晰解耦的 4 Tab 主观验证闭环：深度尽调、无上限多标的对比、假设账本与自定义权重投资检验。',
    },
    capabilities: {
      en: [
        'Stock Deep Dive: 3–5Y PE/PB/PS percentile bands, 12Q financials, PIT chip/inst supply, ETF PCF passive flow, convertible-bond 1m T+0 resonance & structured kill-criteria notes',
        'Universal Multi-Symbol Compare: mix unlimited A-shares/indices/ETFs in overlay K-lines or 2×2 / 3×3 synced dual-crosshair K-line grids + 7 on-demand 0-LLM metric pools',
        'Investment Validation: 3-source import (Watchlist / Hypothesis / Domain), equal/market-cap/custom weights, SVG single-stock contribution & T+5/20/60 hypothesis realization review',
      ],
      zh: [
        '个股尽调：3–5 年估值分位带、12 季财务、PIT 筹码与机构暗线、ETF PCF 被动穿透、可转债 1m T+0 共振与结构化证伪红线备注',
        '通用多标的对比：A 股/指数/ETF 无上限混排，一键切换同屏叠加或 2×2/3×3 同步双十字多宫格 K 线 + 7 大按需 0-LLM 指标池',
        '投资检验双模式：自选/假设/主题三源导入、等权/市值/自定义权重、SVG 单票收益贡献拆解与假设账本 T+5/20/60 兑现复盘',
      ],
    },
    routeCount: '73 APIs',
    screenshots: [
      shotById('03-multi-kline-grid'),
      shotById('08-stock-glassbox-intel'),
      shotById('09-investment-validation'),
    ],
  },
  {
    id: 'quant-studio',
    code: '05',
    category: 'zone',
    accent: '#7c3aed',
    name: { en: 'Quant Studio', zh: '量化工作坊' },
    subtitle: {
      en: '10-Year PIT Parquet Lake · 26 Factors · 10Y Regime Archive · Causal Multi-Pod',
      zh: '10 年 PIT 列式湖 · 26 开箱因子 · 10 年历史剧本 · 严格因果 Multi-Pod',
    },
    question: {
      en: 'Does this alpha idea or multi-pod portfolio survive 10 years of strict PIT testing, regime stress, and A-share friction?',
      zh: '这套选股逻辑或 Multi-Pod 组合，在 10 年严格无前视历史、多轮牛熊剧本与真实执行摩擦下是否依然成立？',
    },
    description: {
      en: 'A 6-tab institutional quantitative research stack powered by DuckDB + Polars over a 10-year PIT Parquet lake (2017–2026, 100 columns), built with hard look-ahead gates and honest overfitting defenses.',
      zh: '基于 DuckDB + Polars 与 10 年全 A 股 PIT 列式湖（2017–2026 · 100 列）的 6 Tab 机构级量化工作台，内置硬核未来函数安检门与防过拟合防线。',
    },
    capabilities: {
      en: [
        '26 built-in PIT factors (8 styles + 6 proprietary graph/ETF/earnings factors + 12 classic) with 4-role stratification, AST + truncation look-ahead gate & 183-dim orthogonalization lens',
        '5-in-1 strictly causal timing overlays (incl. vol-weighted RSRS, causal HMM & macro ERP), PIT New Nine Rules hard filters & SW1 industry caps',
        'Dual-engine backtest (vectorized + realistic A-share T+1/limit-up/down), IS|OOS split, immutable DSR ledger, CPCV/PBO, Lite-Barra/Brinson, 10Y Regime Archive & causal monthly Multi-Pod',
        'Manual EOD Paper Trading (mixed equity + ETF, TWAP/VWAP execution split guidance & stop-loss alerts — zero auto-order) + 6 controlled AI copilots & local RTX GPU NLP factory',
      ],
      zh: [
        '26 个开箱 PIT 因子（8 风格 + 6 独门图谱/ETF/业绩兑现 + 12 经典）四类角色分层、AST + 截断微扰未来函数安检门与 183 维正交照妖镜',
        '5 合 1 严格因果择时外挂（含成交量加权 RSRS、因果前向 HMM、宏观 ERP）、PIT 新国九条硬过滤与申万行业硬上限',
        '向量化 + A 股 T+1/涨跌停高保真双引擎、IS|OOS 切割、不可删 DSR 账本、CPCV/PBO、Lite-Barra/Brinson、10 年剧本档案馆与严格因果月末滚动 Multi-Pod',
        '股票+ETF 混合盘后模拟盘（TWAP/VWAP 拆单建议与止损预警，零自动下单）+ 6 项受控 LLM 副驾与本地 GPU 零费用 NLP 因子工厂',
      ],
    },
    routeCount: '102 APIs',
    screenshots: [
      shotById('10-quant-factor-tournament'),
      shotById('11-quant-backtest-regimes'),
      shotById('12-quant-multipod-attribution'),
    ],
  },
  {
    id: 'external-ref',
    code: '06',
    category: 'zone',
    accent: '#0891b2',
    name: { en: 'External Reference', zh: '外部参考' },
    subtitle: {
      en: '6 Glass-Box Cross-Border Categories · Manual External Signal Bubbles',
      zh: '6 大类跨境/实物玻璃箱观测 · 人工外部影响源气泡',
    },
    question: {
      en: 'What physical commodity, cross-border flow, or macro rate signals are shifting outside A-shares?',
      zh: 'A 股之外的大宗商品、跨境资金与宏观利率正在发生什么变化？如何透明关联到我的研究？',
    },
    description: {
      en: 'Strictly observes ADR-22: transparent formulas, deterministic rule readouts, and explicit human-controlled External Signal Bubbles — never blindly auto-attaching overseas assets to A-share stocks.',
      zh: '严守 ADR-22 玻璃箱宪法：公式透明、0-LLM 规则解读、由用户显式挂载外部影响源气泡，绝不黑箱自动盲配。',
    },
    capabilities: {
      en: [
        '6 read-only zero-copy categories: Commodities, Shipping/Energy/Agri, US 13F, HK CCASS, Tariffs/Sanctions & Macro Rates',
        'Long-horizon ECharts SVG trends with dataZoom, deterministic rule commentary, transparent sector mappings & local news corroboration',
        'User-owned External Signal Bubbles attachable to any Domain, Node, Stock, or Hypothesis — persisted in WAL-backed SQLite & exported to Obsidian cards',
      ],
      zh: [
        '6 大类零拷贝只读观测：大宗商品、航运能源农产、美股 13F、港股 CCASS、关税制裁、宏观利率',
        '长周期 ECharts SVG 曲线支持局部缩放、0-LLM 规则解读、透明板块映射与本地新闻佐证',
        '用户自主在领域/节点/个股/假设 4 类主体挂载外部影响源气泡，纳入 WAL 冷备并随 Obsidian 卡片导出',
      ],
    },
    routeCount: '8 APIs',
    screenshots: [shotById('13a-global-ref-glassbox')],
  },
  {
    id: 'independent-tools',
    code: 'OPS',
    category: 'tool',
    accent: '#334155',
    name: { en: '3 Independent Tools & Ops', zh: '三大独立工具与运维中枢' },
    subtitle: {
      en: '3D Graph Workbench · Offline Docker Single-Agent Lab · DPAPI System Admin',
      zh: '3D 图谱工作台 · 无网 Docker 单 Agent 实验室 · DPAPI 系统管理',
    },
    question: {
      en: 'How do we inspect full graph topologies, run isolated hypothesis code, and govern credentials safely?',
      zh: '如何透视全局图谱、安全运行自由量化代码，并以零密钥泄露的方式治理全站凭证与备份？',
    },
    description: {
      en: 'Accessible on demand from the top Tools & Ops menu without cluttering daily research: 3D topology, approval-gated Docker compute, and enterprise-grade local ops.',
      zh: '收纳于顶部「工具与运维」菜单按需拉起：3D 知识图谱透视、强审批隔离的无网 Docker 实验室，以及企业级本地安全运维。',
    },
    capabilities: {
      en: [
        'Graph Workbench: 3D force-directed / 2D layered / focused subgraph explorer with rev=4+ role & polarity filtering',
        'Single-Agent Research Lab: controlled .venv bridge enforcing human submit_plan approval before mounting read-only copies in offline Docker',
        'System Admin: 5-step EOD Console, SQLite WAL SHA-256 Cold Backup, Windows DPAPI LLM Vault + 22-node 402/429 visual failover & Dual-DB Read-Only Data Browser',
      ],
      zh: [
        '图谱工作台：3D 力导向 / 2D 分层拓扑 / 聚焦子图漫游，支持按 rev=4+ 传导角色与极性实时过滤',
        '单 Agent 研究实验室：受控 .venv 桥接，开发容器零挂载真数，必须人工审批 submit_plan 后才放行一次性无网 Docker 计算',
        '系统管理：盘后 5 步总控、SQLite WAL SHA-256 一键冷备、DPAPI 加密凭证 + 22 节点 402/429 可视化容灾路由与真·双库只读浏览器',
      ],
    },
    routeCount: '83 APIs',
    screenshots: [shotById('07-graph-workbench-3d'), shotById('13b-admin-llm-routing')],
  },
];

export interface AdrEntry {
  id: string;
  group: 'data' | 'ai' | 'quant' | 'product';
  title: Record<Lang, string>;
  rule: Record<Lang, string>;
}

export const KEY_ADRS: AdrEntry[] = [
  {
    id: 'ADR-01',
    group: 'data',
    title: { en: 'Three-Time Separation', zh: '三时间语义严格分离' },
    rule: {
      en: 'Never collapse trade_day, publish_time/ann_date, and ingested_at into a single "latest date".',
      zh: '严禁合并数据所属日、市场可见时间与系统入库时间，杜绝回测与复盘未来函数。',
    },
  },
  {
    id: 'ADR-02',
    group: 'data',
    title: { en: 'Honest Partial Degradation', zh: '局部缺失诚实降级不补零' },
    rule: {
      en: 'Missing values remain NULL with partial status; never zero-fill or fake unknown denominators.',
      zh: '单股或单字段缺数保持 NULL 并标 partial，绝不静默补零或冒充未知全体分母。',
    },
  },
  {
    id: 'ADR-05',
    group: 'ai',
    title: { en: 'Zero Score Contamination', zh: '文本与情报绝不加减量化总分' },
    rule: {
      en: 'LLM news navigation, broker reports, and QDC intel carry formal_score_impact=False.',
      zh: '新闻轻导航、研报与外部参考均标 formal_score_impact=False，与客观评分并列消费。',
    },
  },
  {
    id: 'ADR-08',
    group: 'product',
    title: { en: 'Canonical Standard Objects', zh: '全局标准对象唯一身份与显式绑定' },
    rule: {
      en: 'Same real-world product/material/company shares one canonical identity across all chains.',
      zh: '同一本质对象全局唯一身份、跨领域显式绑定并去重，个股严格按代码+交易所锚定。',
    },
  },
  {
    id: 'ADR-09',
    group: 'ai',
    title: { en: 'Approval-Compute Separation', zh: '单 Agent 强审批计算隔离' },
    rule: {
      en: 'Dev containers never mount real data; offline Docker runs only after human submit_plan approval.',
      zh: '开发容器绝不挂载真实数据；仅在人工明确审批后才拉起一次性无网 Docker 执行唯一计算。',
    },
  },
  {
    id: 'ADR-10',
    group: 'product',
    title: { en: 'Clipboard-Only Obsidian Bridge', zh: 'Obsidian 纯剪贴板零写盘协同' },
    rule: {
      en: 'Legacy backend vault patchers retired; frontend exports structured Markdown via clipboard only.',
      zh: '旧后端托管写库器物理下线；前端仅做纯剪贴板 Markdown 卡片导出，绝不碰个人 Vault。',
    },
  },
  {
    id: 'ADR-14',
    group: 'data',
    title: { en: 'Two-Branch News Time Guard', zh: '日级新闻盘中硬阻断 / 盘后放行' },
    rule: {
      en: 'Day-only or unknown-timezone news is hard-blocked intraday and explicitly tagged in EOD research.',
      zh: '日级/未知时区新闻严格盘中 0 调用硬阻断，盘后研究模式显式标注盘后口径。',
    },
  },
  {
    id: 'ADR-18',
    group: 'quant',
    title: { en: 'Subprocess AST & Truncation Gate', zh: '因子子进程隔离与截断零前视安检门' },
    rule: {
      en: 'User Python/DSL factors run in isolated subprocesses and must pass truncation perturbation (<1e-12).',
      zh: '自定义因子运行于独立子进程，入库前强制通过 AST 预检与截断微扰未来函数检测。',
    },
  },
  {
    id: 'ADR-19',
    group: 'quant',
    title: { en: 'Sample-Adequacy Guard', zh: '短样本自感知门禁（<250 日黄牌封顶）' },
    rule: {
      en: 'Backtests with <250 trading days are capped at Watch/Prototype and blocked from claiming cycle significance.',
      zh: '有效交易日 <250 强制挂短样本原型徽章并封顶观察，严禁拿短窗宣称跨牛熊显著。',
    },
  },
  {
    id: 'ADR-21',
    group: 'ai',
    title: { en: 'DPAPI Vault & 22-Node Failover', zh: 'DPAPI 加密凭证池与 22 节点主备容灾' },
    rule: {
      en: 'All 6 LLM channels read local DPAPI profiles with per-node 402/429 failover and HTTP 403 confirm gates.',
      zh: '全站 6 条通道统一由本地 DPAPI 凭证驱动，支持 22 节点 402/429 自动切换与 403 确认门。',
    },
  },
  {
    id: 'ADR-22',
    group: 'product',
    title: { en: 'Glass-Box Research Constitution', zh: '玻璃箱研究宪法与人工气泡解耦' },
    rule: {
      en: 'Every derived metric exposes its formula & raw inputs; external signals are attached manually by humans.',
      zh: '所有衍生指标公开算式与当日原值代入；外部参考信号仅由人工挂载，拒绝黑箱推荐。',
    },
  },
];

export const ROUTE_BREAKDOWN = [
  { module: 'quant_studio.py', prefix: '/quant', count: 102, accent: '#7c3aed' },
  { module: 'scheduler.py', prefix: '/scheduler', count: 33, accent: '#0d7a72' },
  { module: 'workspace_cockpit.py', prefix: '/workspace', count: 30, accent: '#0284c7' },
  { module: 'research.py', prefix: '/research', count: 27, accent: '#4f46e5' },
  { module: 'object_graph.py', prefix: '/object-graph', count: 26, accent: '#0891b2' },
  { module: 'domains.py', prefix: '/domains', count: 24, accent: '#0369a1' },
  { module: 'backtests.py', prefix: '/backtests', count: 24, accent: '#6366f1' },
  { module: 'market_discovery.py', prefix: '/market-discovery', count: 19, accent: '#0f766e' },
  { module: 'news_policy.py', prefix: '/news-policy', count: 19, accent: '#b45309' },
  { module: 'stocks.py', prefix: '/stocks', count: 18, accent: '#4338ca' },
  { module: 'text_research.py', prefix: '/text-research', count: 13, accent: '#d97706' },
  { module: 'single_agent + 13 others', prefix: '/single-agent, /global-ref...', count: 62, accent: '#475569' },
];
