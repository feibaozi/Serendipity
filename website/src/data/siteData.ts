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
  { id: 'overview', label: { en: 'Overview', zh: '产品概览' }, short: { en: 'Home', zh: '概览' } },
  { id: 'zones', label: { en: 'Product Tour', zh: '模块深度漫游' }, short: { en: 'Tour', zh: '模块' } },
  { id: 'lab', label: { en: 'Interactive Lab', zh: '交互实验室' }, short: { en: 'Lab', zh: '沙盒' } },
  { id: 'architecture', label: { en: 'Architecture & Start', zh: '架构与接入' }, short: { en: 'Arch', zh: '架构' } },
];

export interface ScreenshotAsset {
  id: string;
  src: string;
  moduleId: string;
  badge: string;
  title: Record<Lang, string>;
  caption: Record<Lang, string>;
}

export const ALL_SCREENSHOTS: ScreenshotAsset[] = [
  {
    id: '01-cockpit-hero',
    src: './screenshots/01-cockpit-hero.png',
    moduleId: 'cockpit',
    badge: '01',
    title: { en: 'Today Market Cockpit', zh: '01 · 今日盘面驾驶舱' },
    caption: {
      en: '30-second post-close briefing: market temperature, HMM regime gauge, breadth, watchlist alerts, and 30-day catalyst calendar.',
      zh: '30 秒盘后总览：市场温度与状态识别、涨跌广度、自选股异动脉冲与 30 天催化日历一屏收束。',
    },
  },
  {
    id: '02-pro-kline-terminal',
    src: './screenshots/02-pro-kline-terminal.png',
    moduleId: 'cockpit',
    badge: '01',
    title: { en: 'Unlimited Multi-Pane K-Line Terminal', zh: '01 · 无上限多副图专业看盘终端' },
    caption: {
      en: 'TradingView Lightweight-Charts terminal with unlimited synchronized sub-panes (Volume, MACD, Chip Profit Ratio, Capital Flows, and Intraday).',
      zh: '基于 Lightweight-Charts 的专业看盘终端，解除副图数量限制，支持成交量、MACD、筹码获利比例、多路资金与分时同步叠加。',
    },
  },
  {
    id: '04-sector-rrg-rotation',
    src: './screenshots/04-sector-rrg-rotation.png',
    moduleId: 'cockpit',
    badge: '01',
    title: { en: 'Dynamic Sector RRG Rotation', zh: '01 · 全市场板块 RRG 相对轮动' },
    caption: {
      en: '4-quadrant Relative Rotation Graph (Improving → Leading → Weakening → Lagging) with playback trails and crowding heat matrix.',
      zh: '四象限板块相对轮动轨迹（改善 → 领涨 → 转弱 → 落后），配轮动动画回放、日历热力矩阵与拥挤度监测。',
    },
  },
  {
    id: '05-domain-mindmap-panoramic',
    src: './screenshots/05-domain-mindmap-panoramic.png',
    moduleId: 'domain',
    badge: '02',
    title: { en: 'Panoramic Industry Chain Mindmap', zh: '02 · 真实产业链全貌思维导图' },
    caption: {
      en: 'Interactive zoomable SVG mindmap of an entire industry chain — upstream to downstream nodes colored by live market heat and revenue purity weights.',
      zh: '可缩放、可拖拽的真实产业链全貌思维导图：从上游核心器件到下游整机全节点展开，按实时热力着色并叠加业务纯度权重。',
    },
  },
  {
    id: '05b-domain-registration-wizard',
    src: './screenshots/05b-domain-registration-wizard.png',
    moduleId: 'domain',
    badge: '02',
    title: { en: 'Unlimited Domain Registration & Tree Editor', zh: '02 · 无限扩展产业链注册与结构编辑器' },
    caption: {
      en: 'Register any new industry domain via natural-language AI wizard or market anomaly promotion, edit node purity weights, and auto-build the entity graph.',
      zh: '支持通过自然语言向导或市场异动反向发现注册任意数量的新产业链，在线调整节点与标的纯度权重，保存后自动构建实体图谱。',
    },
  },
  {
    id: '07-graph-workbench-3d',
    src: './screenshots/07-graph-workbench-3d.png',
    moduleId: 'domain',
    badge: '02',
    title: { en: 'Global Standard Object Graph (3D / 2D)', zh: '02 · 全局标准对象知识网络工作台' },
    caption: {
      en: 'Cross-domain canonical entity graph connecting shared segments, technologies, and companies with typed directed relations (demand pull, bottleneck, cost squeeze).',
      zh: '跨领域复用的全局标准对象知识网络：以统一实体身份锚定细分环节、技术与公司，显式呈现需求拉动、供应瓶颈与成本挤压关系。',
    },
  },
  {
    id: '06-news-inbox-triage',
    src: './screenshots/06-news-inbox-triage.png',
    moduleId: 'news',
    badge: '03',
    title: { en: '4-Bucket News Triage Inbox', zh: '03 · 四桶降噪新闻情报收件箱' },
    caption: {
      en: 'Automatically separates raw market news into Direct Watchlist, Graph-Linked, Macro Context, and Background Noise so human attention stays focused.',
      zh: '将海量盘后资讯自动分拣为「直接持仓 / 图谱关联 / 宏观背景 / 其余噪声」四桶，过滤冗余信息，让研究员只精读关键催化。',
    },
  },
  {
    id: '06b-news-pipeline-graph',
    src: './screenshots/06b-news-pipeline-graph.png',
    moduleId: 'news',
    badge: '03',
    title: { en: 'News Pipeline & Causal Graph Propagation', zh: '03 · 新闻筛选流水线与产业链因果传导图' },
    caption: {
      en: 'Visualizes how selected news events propagate across mapped industry chains via directional edges, complete with traceable rationale and on-demand deep Q&A.',
      zh: '直观展示重点新闻如何沿产业链有向业务边逐跳传导至核心环节与标的，附带可回溯因果机制说明与按需多轮深度追问。',
    },
  },
  {
    id: '03-multi-kline-grid',
    src: './screenshots/03-multi-kline-grid.png',
    moduleId: 'stock',
    badge: '04',
    title: { en: 'Multi-Stock Overlay & 4-Grid Synchronized K-Line', zh: '04 · 多股叠加与四宫格联动 K 线对比' },
    caption: {
      en: 'Compare multiple stocks side-by-side in 4-grid or 9-grid synchronized crosshair K-lines — or overlay normalized price curves with flexible custom indicators.',
      zh: '支持多只个股自由切换「K 线同屏叠加」或「4 宫格 / 9 宫格十字准星联动对比」，一眼看穿同行强弱分化与节奏差异。',
    },
  },
  {
    id: '08-stock-glassbox-intel',
    src: './screenshots/08-stock-glassbox-intel.png',
    moduleId: 'stock',
    badge: '04',
    title: { en: 'Glass-Box Stock Research & Multi-Factor Profile', zh: '04 · 个股玻璃箱深度尽调视图' },
    caption: {
      en: 'Combines interactive K-line, chip distribution, capital structure, institutional research coverage, and transparent 5-dimension objective scoring.',
      zh: '融合交互 K 线、筹码成本分布、资金结构、机构调研与五维客观事实雷达，每一项得分均可穿透核验原始数据与公式。',
    },
  },
  {
    id: '09-investment-validation',
    src: './screenshots/09-investment-validation.png',
    moduleId: 'stock',
    badge: '04',
    title: { en: 'Subjective Investment Validation & Thesis Ledger', zh: '04 · 主观个股投资检验与假设账本' },
    caption: {
      en: 'Backtest subjective stock picks and conviction baskets over custom windows with equity curve, drawdown, and contribution attribution.',
      zh: '专为基本面研究员打造的主观投资检验：对自选组合或阶段性看好标的做历史收益曲线、回撤与个股贡献度归因复盘。',
    },
  },
  {
    id: '10-quant-factor-tournament',
    src: './screenshots/10-quant-factor-tournament.png',
    moduleId: 'quant',
    badge: '05',
    title: { en: 'Point-in-Time Factor Tournament', zh: '05 · 严格点时（PIT）因子赛马场' },
    caption: {
      en: 'Evaluate built-in and custom Python factors on your connected historical market data with RankIC, ICIR, quantile spread, and turnover decay.',
      zh: '基于用户接入的本地历史数据开展严格无未来函数的因子评测，支持内置与自定义因子同台比拼 RankIC、ICIR 与分组单调性。',
    },
  },
  {
    id: '11-quant-backtest-regimes',
    src: './screenshots/11-quant-backtest-regimes.png',
    moduleId: 'quant',
    badge: '05',
    title: { en: 'Multi-Regime Backtest & Adaptive Evaluation', zh: '05 · 历史市场剧本切片与自适应体检' },
    caption: {
      en: 'Slice backtests across bull, bear, style-rotation, and policy-shock regimes so specialized strategies are judged fairly rather than killed by one rigid threshold.',
      zh: '按历史牛熊、风格切换与政策拐点自动切片评估，区分指数增强与绝对收益标尺，避免单一长区间死标准错杀场景型好策略。',
    },
  },
  {
    id: '12-quant-multipod-attribution',
    src: './screenshots/12-quant-multipod-attribution.png',
    moduleId: 'quant',
    badge: '05',
    title: { en: 'Multi-Pod Allocation, Risk Attribution & CPCV', zh: '05 · 多策略合舱、风险归因与过拟合检验' },
    caption: {
      en: 'Combine orthogonal sub-strategies into a Multi-Pod portfolio with style attribution, Brinson sector decomposition, and out-of-sample overfitting tests.',
      zh: '支持多策略相关性诊断与合舱配置，提供风格暴露归因、行业 Brinson 拆解及样本外过拟合概率（PBO / Walk-Forward）检验。',
    },
  },
  {
    id: '13a-global-ref-glassbox',
    src: './screenshots/13a-global-ref-glassbox.png',
    moduleId: 'global',
    badge: '06',
    title: { en: 'Glass-Box Macro & Cross-Market Reference', zh: '06 · 玻璃箱宏观定价锚与外部参考' },
    caption: {
      en: 'Track Equity Risk Premium (ERP), sovereign yields, commodities, and US/HK benchmarks with transparent formula lineage and linked local news.',
      zh: '集中跟踪股债风险溢价（ERP）、利率曲线、大宗商品与美港股联动锚点，附带完整透明计算公式与关联资讯。',
    },
  },
  {
    id: '14-single-agent-lab',
    src: './screenshots/14-single-agent-lab.png',
    moduleId: 'agent',
    badge: 'LAB',
    title: { en: 'Single-Agent Research Lab & Approval Gate', zh: 'LAB · 单 Agent 量化研究实验室与审批闸' },
    caption: {
      en: 'Turn natural-language research hypotheses into audited Python studies: AI explores metadata and runs synthetic dry trials, then freezes a hashed plan for your approval before air-gapped Docker execution.',
      zh: '用自然语言驱动开放式投研与量化验证：AI 先查目录元数据并在合成样例中试跑代码，随后冻结研究计划交由人工审批，批准后才在无网 Docker 容器中用真实数据执行。',
    },
  },
];

export interface ProductValuePrinciple {
  id: string;
  title: Record<Lang, string>;
  subtitle: Record<Lang, string>;
  summary: Record<Lang, string>;
}

export const PRODUCT_PRINCIPLES: ProductValuePrinciple[] = [
  {
    id: 'research-not-picker',
    title: { en: 'Research OS, Not a Black-Box Stock Picker', zh: '投研操作系统，而非黑箱选股器' },
    subtitle: { en: 'Dual-Graph + Evidence Trail', zh: '双图谱解耦 · 证据可回溯' },
    summary: {
      en: 'AI maps causal supply-chain mechanisms and structures messy news into clear hypotheses — it never secretly alters your objective quantitative scores.',
      zh: 'AI 负责梳理产业链传导路径与非结构化资讯证据，客观量化评分与主观文本推演严格分离，绝不互相污染。',
    },
  },
  {
    id: 'glass-box',
    title: { en: '100% Glass-Box Transparency', zh: '全链路玻璃箱透明' },
    subtitle: { en: 'Inspectable Formulas & Honest Missing Data', zh: '公式可核验 · 缺失留空不补零' },
    summary: {
      en: 'Every macro ratio, equity factor, and composite score exposes its exact formula and data coverage. Missing dimensions are honestly renormalized — never zero-filled.',
      zh: '从宏观股债 ERP 到个股多维得分，全部展示透明公式与真实覆盖率；局部数据缺失时按有效权重重归一，绝不补零伪造结论。',
    },
  },
  {
    id: 'no-lookahead',
    title: { en: 'Strict Point-in-Time Discipline', zh: '严苛的点时（PIT）与防过拟合纪律' },
    subtitle: { en: 'Three-Time Separation & Regime Slicing', zh: '杜绝未来函数 · 多剧本公平评测' },
    summary: {
      en: 'Event time, publication time, and observation time are strictly separated. Strategies are stress-tested across historical market regimes instead of one cherry-picked window.',
      zh: '严格区分发生时间、发布时间与观测时间，从底层消除未来函数；策略在牛熊与风格切换多剧本下接受样本外检验。',
    },
  },
  {
    id: 'local-sovereignty',
    title: { en: 'Local-First & Pluggable Data Sovereignty', zh: '本地数据主权与可插拔接入' },
    subtitle: { en: 'Bring Your Own Data · Air-Gapped Compute', zh: '自主接入本地数据 · 无网沙箱计算' },
    summary: {
      en: 'Connect your own local market data feeds over standardized read-only interfaces. Your research graphs, notes, and API keys stay 100% on your own machine.',
      zh: '预留标准只读数据接口由你自主对接本地行情与基本面库；个人图谱、研究记录、加密凭证与计算全程留在本地。',
    },
  },
];

export interface ModuleWorkflowStep {
  step: string;
  title: Record<Lang, string>;
  detail: Record<Lang, string>;
}

export interface ProductModuleDetail {
  id: string;
  code: string;
  accent: string;
  name: Record<Lang, string>;
  tagline: Record<Lang, string>;
  purpose: Record<Lang, string>;
  highlights: Record<Lang, string[]>;
  workflowTitle: Record<Lang, string>;
  workflowSteps: ModuleWorkflowStep[];
  screenshotIds: string[];
  diagramSrc?: Record<Lang, string>;
  techFootnote: Record<Lang, string>;
}

export const PRODUCT_MODULES: ProductModuleDetail[] = [
  {
    id: 'cockpit',
    code: '01',
    accent: '#0d7a72',
    name: { en: 'Market Cockpit & Pro Terminal', zh: '01 · 盘面总控与专业看盘终端' },
    tagline: {
      en: 'Establish market context in 30 seconds, then drill into unlimited multi-pane technical & capital charts.',
      zh: '30 秒定调全市场环境，无缝下钻无副图上限的专业看盘与板块轮动。',
    },
    purpose: {
      en: 'Replace fragmented terminal windows with one cohesive post-close command center: read macro temperature, track watchlist anomalies, watch 4-quadrant sector rotation, and inspect multi-pane K-lines without artificial indicator limits.',
      zh: '把割裂的行情软件与复盘表格收束为一站式盘后驾驶舱：先看全市场温度、状态与自选异动，再通过 RRG 四象限把握板块轮动，最后在无副图上限的 K 线终端里自由叠加量价、筹码与资金指标。',
    },
    highlights: {
      en: [
        '30-second post-close briefing: temperature gauge, HMM regime, breadth, and 30-day catalyst calendar.',
        'Unlimited synchronized sub-panes across daily, 5-day, and intraday K-line views (Volume, MACD, Chip Profit, Capital Flows).',
        'Dynamic 4-quadrant Sector RRG rotation with animated trails and crowding heat matrix.',
      ],
      zh: [
        '30 秒盘后总览：市场温度、状态识别、涨跌广度、自选异动脉冲与 30 天催化日历。',
        '解除副图数量限制：日线、五日与分时均可自由叠加成交量、MACD、筹码分布与多路资金指标。',
        '全市场板块 RRG 四象限动态轮动轨迹，支持动画回放与拥挤度热力监测。',
      ],
    },
    workflowTitle: { en: 'Post-Close Market Reading Flow', zh: '盘后看盘复盘动线' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Gauge Market Regime', zh: '先定大盘温度与状态' },
        detail: { en: 'Read temperature, breadth, and macro ERP anchor before looking at individual tickers.', zh: '先看市场温度、涨跌广度与股债定价锚，避免在系统性退潮期盲目追高。' },
      },
      {
        step: '02',
        title: { en: 'Spot Rotating Sectors', zh: '捕捉板块轮动方向' },
        detail: { en: 'Use RRG trails to distinguish early improving sectors from crowded late-stage leaders.', zh: '通过 RRG 轨迹区分刚启动的「改善」板块与高拥挤度的「转弱」板块。' },
      },
      {
        step: '03',
        title: { en: 'Inspect Multi-Pane K-Lines', zh: '多副图深挖量价与资金' },
        detail: { en: 'Stack as many technical, chip, and capital sub-panes as needed with synchronized crosshairs.', zh: '按需叠加任意数量副图，同步十字准星逐日复盘资金与筹码变化。' },
      },
    ],
    screenshotIds: ['01-cockpit-hero', '02-pro-kline-terminal', '04-sector-rrg-rotation'],
    techFootnote: {
      en: 'Powered by Lightweight-Charts v5 + ECharts SVG with strict read-only queries against your connected local market facts & cockpit mart.',
      zh: '技术注脚：基于 Lightweight-Charts v5 与 ECharts SVG 渲染，通过统一只读查询门面读取本地市场事实库与盘面宽表。',
    },
  },
  {
    id: 'domain',
    code: '02',
    accent: '#0284c7',
    name: { en: 'Dual-Graph & Industry Chains', zh: '02 · 双图谱与无限扩展产业链' },
    tagline: {
      en: 'Register unlimited custom industry domains backed by a shared Global Standard Object Graph.',
      zh: '按需注册任意数量的产业链赛道，由全局标准对象图谱与版本化母画像统一托底。',
    },
    purpose: {
      en: 'Traditional research notes trap supply-chain knowledge in static folders where the same component is redefined differently across themes. Serendipity separates your subjective Domain Chain Graphs from an objective Global Standard Object Graph — so every company and industry node has one canonical identity, immutable profile, and typed directional relations.',
      zh: '传统投研中，同一核心环节（如光模块、精密减速器）在不同专题里被反复定义、各自割裂。Serendipity 将「主观领域产业链」与「客观全局标准对象图谱」彻底解耦：用户可无限注册新赛道，而跨领域的同名实体自动复用同一母画像与有向业务关系，彻底消除重复解析与定义漂移。',
    },
    highlights: {
      en: [
        'Panoramic zoomable SVG mindmap of entire industry chains colored by live market heat and business purity tiers.',
        'Register unlimited new domains via conversational AI Wizard or by promoting active market anomalies.',
        'Global Standard Object Graph resolves canonical entities, builds versioned immutable profiles, and maps directional edges (demand pull, bottleneck, cost squeeze).',
      ],
      zh: [
        '全景可缩放产业链 SVG 思维导图：完整展示上中下游全貌，叠加实时热力与标的业务纯度权重。',
        '支持无限注册新产业链：既可用自然语言向导从零生成，也可承接市场异动反向发现一键建域。',
        '全局标准对象底座：自动完成实体身份消歧、版本化母画像沉淀、纯事实简卡与有向业务关系建边。',
      ],
    },
    workflowTitle: { en: 'How Users Register a New Industry Domain', zh: '用户如何注册一条全新的产业链领域？' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Draft via Wizard or Discovery', zh: '向导对话或异动反向建草稿' },
        detail: { en: 'Describe any theme in natural language (e.g., Solid-State Batteries, Low-Altitude Economy) or promote an active sector from Discovery.', zh: '用自然语言输入任何想研究的赛道（如固态电池、低空经济），或直接从板块轮动异动候选一键发起建域。' },
      },
      {
        step: '02',
        title: { en: 'Edit Tree & Quality Gate', zh: '在线调整树形与纯度 + 质量闸门' },
        detail: { en: 'Review upstream/downstream nodes, assign core vs. concept purity weights per stock, and pass automated structure & coverage validation.', zh: '在可视化树形编辑器中微调环节归属与公司业务纯度（核心/部分/概念），通过结构完整性与证券锚定校验。' },
      },
      {
        step: '03',
        title: { en: 'Auto-Bind Objects & Publish Graph', zh: '异步消歧、沉淀母画像并发布图谱' },
        detail: { en: 'Background pipeline resolves entities against existing Standard Objects (human review only for ambiguities), builds immutable profiles & directed edges, and refreshes chain heatmaps.', zh: '保存后自动执行身份消歧（仅歧义节点交人工裁定）、沉淀版本化母画像与有向业务边，随即在全景图与新闻传导中上线。' },
      },
    ],
    screenshotIds: ['05-domain-mindmap-panoramic', '05b-domain-registration-wizard', '07-graph-workbench-3d'],
    diagramSrc: {
      en: './diagrams/dual-graph-architecture-en.svg',
      zh: './diagrams/dual-graph-architecture-zh.svg',
    },
    techFootnote: {
      en: 'Supports 6 canonical object types (industry_segment, product_technology, organization, commodity, financial_asset, economic_variable), faceted semantic embeddings, and explicit node bindings with cross-domain deduplication.',
      zh: '技术注脚：支持 6 类标准对象、分面语义向量检索与显式节点绑定；新旧版本快照平滑演进，确保未发布草稿绝不污染线上图谱与新闻消费。',
    },
  },
  {
    id: 'news',
    code: '03',
    accent: '#b45309',
    name: { en: '4-Bucket News Intelligence', zh: '03 · 四桶新闻筛选与图谱传导' },
    tagline: {
      en: 'Filter market noise first, then trace real catalysts along your industry graph on demand.',
      zh: '先用四桶规则把噪音挡在门外，再按需沿产业链图谱推演关键催化的真实传导路径。',
    },
    purpose: {
      en: 'Reading thousands of daily market headlines wastes hours and triggers emotional trading. Serendipity\'s news system is designed with one goal: protect researcher attention. It first classifies incoming news into 4 deterministic buckets, lets you hand-pick truly important catalysts for causal graph propagation, and strictly isolates text narratives from quantitative scores.',
      zh: '每天数千条市场快讯既消耗精力又容易诱发情绪化追涨杀跌。我们的新闻筛选体系核心目的只有一个——保护研究员的注意力：先以确定性规则将新闻分拣进四个桶完成降噪，再由人工挑选真正值得深读的重点催化触发产业链因果传导，同时严格不介入客观量化打分。',
    },
    highlights: {
      en: [
        '4-Bucket Triage: Direct Watchlist (highest priority), Graph-Linked Entities, Shared Macro Context, and Archived Noise.',
        'Pipeline & Propagation Graph: traces multi-hop causal paths (demand pull, bottleneck, cost squeeze) across all mapped domains with automatic deduplication.',
        'Unmapped Entity Clues: recurring hot terms not yet in your graph surface automatically as one-click seeds for new industry domains.',
      ],
      zh: [
        '四桶精准分拣：直接命中自选/持仓、命中已建图谱实体、共享宏观背景（防刷屏）、其余噪声自动沉底。',
        '流水线与传导图谱：直观呈现新闻沿「需求拉动 / 供应瓶颈 / 成本挤压」等有向边逐跳传导的过程，跨领域自动去重。',
        '未入图高频线索反哺：反复出现却尚未覆盖的新兴产业词自动汇总，一键预填进入新产业链注册向导。',
      ],
    },
    workflowTitle: { en: 'Why 4-Bucket Triage Works Better Than Raw Feeds', zh: '新闻筛选四步降噪逻辑' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Deterministic 4-Bucket Sorting', zh: '规则先行 · 四桶自动分拣' },
        detail: { en: 'Incoming articles are immediately triaged by watchlist symbols, mapped graph entities, and macro drivers — separating signal from noise with zero wasted LLM tokens.', zh: '先按自选股、已注册产业链实体与宏观权重节点做本地确定性分桶，把 80%+ 无关快讯直接挡在主视野之外。' },
      },
      {
        step: '02',
        title: { en: 'Human Selects Key Catalysts', zh: '人工勾选 · 聚焦高价值催化' },
        detail: { en: 'You review the compact Direct & Graph-Linked buckets and trigger causal propagation only on articles that genuinely matter.', zh: '盘后只需扫一眼「直接持仓」与「图谱关联」两桶，手动勾选真正可能改变基本面预期的重点新闻。' },
      },
      {
        step: '03',
        title: { en: 'Graph Propagation & Deep Q&A', zh: '沿图传导 · 按需多轮追问' },
        detail: { en: 'The pipeline maps positive/negative causal mechanisms across linked companies using immutable entity cards, and lets you ask follow-up questions with cached audit trails.', zh: '基于不可变对象简卡沿有向边输出正负因果路径与受损/受益环节，并在抽屉内支持多轮深度追问与结果永久留痕。' },
      },
    ],
    screenshotIds: ['06-news-inbox-triage', '06b-news-pipeline-graph'],
    techFootnote: {
      en: 'Enforces strict timestamp & timezone guards to prevent intraday look-ahead leakage; supports manual batching (1–50 articles), dual-track context budgeting, and read-only cross-page impact projection.',
      zh: '技术注脚：内置严格发布时间与时区守卫以防盘中时间泄漏；支持单批 1–50 篇手动导航、双轨上下文预算与全站只读影响投影。',
    },
  },
  {
    id: 'stock',
    code: '04',
    accent: '#4f46e5',
    name: { en: 'Stock Verification & Multi-Grid Compare', zh: '04 · 个股验证与多股灵活对比' },
    tagline: {
      en: 'Flexible multi-stock K-line overlays, 4/9-grid synchronized charts, glass-box fundamentals, and subjective thesis validation.',
      zh: '多股叠加与多宫格十字准星联动看盘、玻璃箱基本面尽调、以及专属基本面研究员的主观投资检验。',
    },
    purpose: {
      en: 'Good equity research demands comparing peers side-by-side and auditing your own investment hypotheses. Unlike rigid single-ticker viewers, Serendipity lets you overlay arbitrary stocks or switch into synchronized 4-grid / 9-grid K-line mode, inspect transparent chip/ETF/financial breakdowns, and backtest your subjective stock picks.',
      zh: '扎实的个股研究离不开同行横向对比与主观逻辑复盘。我们把看盘自由度拉满：既支持多只标的同图归一化叠加，也可一键切换 4 宫格 / 9 宫格十字准星全同步 K 线对比；同时提供玻璃箱个股尽调与主观个股投资检验，让每一次看好都有历史数据校验。',
    },
    highlights: {
      en: [
        'Multi-Stock K-Line Flexibility: switch seamlessly between smart Y-axis price overlays and 4-grid / 9-grid synchronized crosshair K-line panels.',
        'Glass-Box Stock Profile: K-line + chip distribution + ETF passive flow look-through + institutional research + transparent 5-dimension radar.',
        'Subjective Investment Validation: build conviction baskets, simulate custom holding periods, and track T+5 / T+20 / T+60 thesis outcomes.',
      ],
      zh: [
        '极致灵活的多股对比：支持智能压缩 Y 轴同图叠加，以及 4 宫格 / 9 宫格全局十字准星联动 K 线对比。',
        '个股玻璃箱尽调：同屏呈现量价 K 线、筹码获利分布、ETF 被动资金穿透、机构调研与五维透明雷达。',
        '主观投资检验与假设账本：对个人看好的标的组合做历史回溯、回撤归因与 T+5/20/60 逻辑兑现复盘。',
      ],
    },
    workflowTitle: { en: 'From Peer Comparison to Audited Conviction', zh: '从同行对比到逻辑建档' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Compare Peers Synchronously', zh: '多股叠加 / 多宫格同屏对比' },
        detail: { en: 'Pull any group of peers from an industry chain node into 4-grid K-line mode to compare trend strength, volume, and valuation percentiles.', zh: '从产业链节点一键拉入同行标的，在多宫格联动 K 线与双列对比指标卡中快速分辨龙头与跟风股。' },
      },
      {
        step: '02',
        title: { en: 'Audit Glass-Box Evidence', zh: '穿透核验玻璃箱证据' },
        detail: { en: 'Inspect exact formulas behind chip profit ratio, passive ETF ownership, earnings revisions, and capital flow anomalies.', zh: '逐项核验筹码结构、ETF 被动资金持仓、盈利增速与估值分位，所有缺失项均如实标注。' },
      },
      {
        step: '03',
        title: { en: 'Validate & Log Thesis', zh: '主观投资检验并记入账本' },
        detail: { en: 'Run a dedicated subjective basket check, record entry rationale and invalidation triggers, and settle outcomes over time.', zh: '运行主观组合历史验算，记录买入假设与证伪条件，后续按时间窗口自动追踪逻辑兑现。' },
      },
    ],
    screenshotIds: ['03-multi-kline-grid', '08-stock-glassbox-intel', '09-investment-validation'],
    techFootnote: {
      en: 'Supports unlimited sub-panes per stock, two-column compact comparison metrics, and zero-write clipboard export to Obsidian research notes.',
      zh: '技术注脚：多标的对比采用双列紧凑排版与全局十字准星联动，支持一键复制标准化 Markdown 卡片至 Obsidian 个人知识库（零写盘）。',
    },
  },
  {
    id: 'quant',
    code: '05',
    accent: '#7c3aed',
    name: { en: 'Point-in-Time Quant Studio', zh: '05 · 点时（PIT）量化工作坊' },
    tagline: {
      en: 'Institutional factor research, historical regime slicing, Multi-Pod portfolios, and paper desk — scaling with your local data.',
      zh: '严格无未来函数的因子赛马、历史市场剧本切片评测、多策略合舱与盘后模拟盘，随本地数据区间自由扩展。',
    },
    purpose: {
      en: 'Backtesting on a single cherry-picked period creates illusions; judging every strategy against one rigid 10-year absolute threshold kills great regime-specific ideas. Quant Studio builds a strict point-in-time columnar lake from whatever historical range you connect, tests factors and strategies across labeled market regimes, and guards against overfitting.',
      zh: '单一区间回测容易制造过拟合幻觉，而用死板的绝对收益门槛一刀切又会错杀特定行情下的优质策略。量化工作坊基于你自主接入的历史数据构建严格点时列式湖，通过「历史市场剧本切片 + 策略类型适配标尺 + 样本外过拟合体检」给出客观公允的评估。',
    },
    highlights: {
      en: [
        'Zero Look-Ahead PIT Lake: built via DuckDB + Polars from your connected local historical data with strict ASOF alignment.',
        'Adaptive Regime Evaluation: evaluates Index Enhancement vs. Absolute Return rulers across labeled bull, bear, style-rotation, and shock slices.',
        'Multi-Pod & Overfitting Guards: orthogonal sub-strategy blending, Lite-Barra style attribution, Brinson decomposition, CPCV/PBO, and post-close paper trading.',
      ],
      zh: [
        '严格点时列式湖：基于 DuckDB + Polars 对用户接入的历史数据做零前视 ASOF 对齐，数据跨度随数据源自由伸缩。',
        '历史剧本切片与适配标尺：自动按牛熊、风格切换与政策急拉等剧本切片评测，区分指增与绝对收益标尺，短样本自动封顶提醒。',
        '多策略合舱与防过拟合：支持多子策略相关性分析、风险风格与行业归因、CPCV/PBO 样本外检验与盘后模拟盘跟踪。',
      ],
    },
    workflowTitle: { en: 'End-to-End Quantitative Validation Pipeline', zh: '从因子挖掘到合舱模拟盘' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Factor Tournament', zh: '因子赛马与正交筛选' },
        detail: { en: 'Compare built-in and custom Python factors on RankIC, ICIR, monotonicity, and turnover decay.', zh: '内置风格/经典因子与自定义因子同台竞技，筛选高 ICIR、低换手、单调性稳健的有效因子。' },
      },
      {
        step: '02',
        title: { en: 'Regime & Overfitting Audit', zh: '多剧本回测与防过拟合体检' },
        detail: { en: 'Inspect how the strategy behaves in bear markets, style unwinds, and reversals, backed by Walk-Forward and PBO diagnostics.', zh: '在不同历史剧本中观察超额与回撤特征，结合 Walk-Forward 与 PBO 检验排除数据挖掘假象。' },
      },
      {
        step: '03',
        title: { en: 'Multi-Pod & Paper Desk', zh: 'Multi-Pod 合舱与盘后模拟盘' },
        detail: { en: 'Blend complementary strategies into a unified Multi-Pod portfolio and track forward out-of-sample paper NAV.', zh: '将互补型子策略按权重合舱平滑波动，一键接入盘后模拟盘做真实样本外前瞻验证。' },
      },
    ],
    screenshotIds: ['10-quant-factor-tournament', '11-quant-backtest-regimes', '12-quant-multipod-attribution'],
    techFootnote: {
      en: 'Columnar DuckDB + Polars engine with realistic A-share trading constraints (T+1, limit-up/down, suspension, stamp duty & commission) and immutable trial ledger.',
      zh: '技术注脚：内置 A 股真实交易约束（T+1、涨跌停/停牌不可成交、双边佣金与印花税）与不可篡改试验账本。',
    },
  },
  {
    id: 'global',
    code: '06',
    accent: '#0f766e',
    name: { en: 'Glass-Box External Reference', zh: '06 · 玻璃箱外部参考与宏观定价锚' },
    tagline: {
      en: 'Macro rates, Equity Risk Premium (ERP), commodities, and global benchmarks — every chart backed by transparent math.',
      zh: '宏观股债定价锚、利率曲线、大宗商品与海外基准联动，每个指标皆附透明公式与关联资讯。',
    },
    purpose: {
      en: 'A-share cycles never happen in a vacuum. External Reference keeps key macro valuation anchors (like CSI 300 ERP), global bond yields, commodity trends, and US/HK indices one click away — with full formula transparency and linked local news.',
      zh: 'A 股定价离不开宏观流动性与海外映射。外部参考战区将股债风险溢价（ERP）、海内外利率、大宗商品与美港股基准收束在同一玻璃箱体系下，既看趋势，也看清背后的计算口径与新闻驱动。',
    },
    highlights: {
      en: [
        'Glass-Box Macro ERP: displays exact earnings-yield minus sovereign-yield formula and historical percentile bands.',
        'Cross-market radar covering commodities, shipping, FX, and US/HK equity benchmarks.',
        'Seamless linkage to local news narratives without cluttering equity screens.',
      ],
      zh: [
        '玻璃箱宏观 ERP：直观展示盈利收益率减去无风险利率的透明计算链与历史分位区间。',
        '覆盖大宗商品、航运、汇率与美港股核心基准的跨市场参照系。',
        '与本地新闻情报联动展示相关宏观资讯，辅助大类资产节奏判断。',
      ],
    },
    workflowTitle: { en: 'Macro Anchor Check', zh: '宏观锚点核验流' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Read Valuation Anchor', zh: '核验股债性价比分位' },
        detail: { en: 'Check where current equity risk premium sits relative to multi-year history.', zh: '查看当前股债风险溢价所处历史分位，判断权益资产整体赔率。' },
      },
      {
        step: '02',
        title: { en: 'Inspect Global Spillovers', zh: '观察海外与商品映射' },
        detail: { en: 'Track commodities, yields, and overseas tech leaders that drive domestic industry chains.', zh: '跟踪直接影响上游资源与科技映射链的大宗商品、利率及海外龙头走势。' },
      },
    ],
    screenshotIds: ['13a-global-ref-glassbox'],
    techFootnote: {
      en: 'Reads directly from your connected local macro/global reference datasets with zero hidden third-party scraping.',
      zh: '技术注脚：通过只读适配层消费本地接入的宏观与跨市场参考数据集，全链路无隐藏外网抓取。',
    },
  },
  {
    id: 'agent',
    code: 'LAB',
    accent: '#4338ca',
    name: { en: 'Single-Agent Research Lab', zh: 'LAB · 单 Agent 量化研究实验室' },
    tagline: {
      en: 'Lowering the barrier to open-ended research & quant coding — with strict Human Approval + Air-Gapped Docker Isolation.',
      zh: '大幅降低开放式投研与量化验证门槛：自然语言驱动研究，人类审批与三层无网 Docker 物理隔离守住底线。',
    },
    purpose: {
      en: 'Great investment questions rarely fit pre-built screens ("Do extreme turnover spikes predict short-term mean reversion in mid-caps?", "How does capital structure diverge across semiconductor sub-chains?"). Single-Agent Research Lab lets any researcher turn an open-ended idea into audited Python analysis — without writing boilerplate code, without letting the LLM peek at private local data during chat, and without ever running heavy compute unapproved.',
      zh: '真正有价值的投研问题往往无法被固定界面穷举（例如“换手率极值后的反转效应如何？”“跨市场资金结构在特定周期怎样背离？”）。单 Agent 实验室旨在大幅降低开放式研究与量化编程的门槛：你只需用自然语言提出假设，由单个端到端 Agent 完成查目录、写代码、合成试跑与结果解读；同时通过严格的「审批-计算物理隔离」，确保大模型在对话期绝不偷看真实本地数据、未经人类明确批准绝不启动正式计算。',
    },
    highlights: {
      en: [
        'Single-Agent End-to-End Loop: deliberately replaces fragile multi-agent handoffs with one capable agent backed by 10 specialized research tools (catalogue, coverage check, logical dataset prep, synthetic trial, plan freeze, execution review).',
        'Approval-Compute Separation: during chat & dry trial, the agent never sees real market rows — it validates code on synthetic fixtures, freezes an immutable SHA-256 plan, and waits for your explicit approval.',
        '3-Tier Air-Gapped Docker Sandbox: approved execution runs inside a one-shot network_mode=none, read-only, dropped-capability container with exclusive lock against duplicate runs.',
      ],
      zh: [
        '单 Agent 端到端闭环：刻意摒弃多 Agent 角色间传话失真与状态漂移，由单个 Agent 驾驭 10 个专用研究工具（查目录、检覆盖、逻辑选材、合成试跑、提交计划、成果复核）一贯到底。',
        '审批与计算严格隔离：对话与试跑期不挂载真实行情数据，AI 仅在合成样本上验证代码逻辑，随后冻结带 SHA-256 校验的研究计划（改一行代码旧计划即作废），等待人工明确拍板。',
        '三层无网 Docker 物理隔离：区分「开发对话 / 合成试跑 / 批准后一次性私有实算」三类容器，全链路断网（network_mode=none）、只读根文件系统、限时限内存并防重复重算。',
      ],
    },
    workflowTitle: { en: '5-Step Human-in-the-Loop Research Harness', zh: '五步人机协同闭环（底层 Harness 机制）' },
    workflowSteps: [
      {
        step: '01',
        title: { en: 'Pose an Open Hypothesis', zh: '自然语言提出研究想法' },
        detail: { en: 'Start from a blank prompt, a built-in template, or a one-click prefill from any stock/news screen (never auto-submitted).', zh: '从空白对话、示例模板或全站任意页面的一键预填发起研究（系统仅预填，绝不代人自动提交）。' },
      },
      {
        step: '02',
        title: { en: 'Metadata Discovery & Synthetic Trial', zh: '只读查目录 + 合成样例试跑' },
        detail: { en: 'The agent inspects dataset schemas and coverage via read-only tools, writes Python analysis code, and verifies it inside an isolated synthetic trial container.', zh: 'Agent 仅查询本地数据目录的字段与覆盖率，编写 Python 分析脚本并在零挂载的合成试跑容器中提前排净语法与维度错误。' },
      },
      {
        step: '03',
        title: { en: 'Freeze Plan & Human Approval Gate', zh: '冻结计划哈希 · 人类审核放行' },
        detail: { en: 'submit_plan hashes the exact code tree and logical dataset scope. You inspect the methodology and explicitly click Approve & Run.', zh: '提交待审计划后锁定代码树与数据范围哈希；研究员审阅方法合理性，确认无误后手动点击批准执行。' },
      },
      {
        step: '04',
        title: { en: 'Air-Gapped Docker Execution & Delivery', zh: '一次性无网实算 · 复核结项' },
        detail: { en: 'A fresh network-disabled Docker container mounts only the verified read-only snapshot, produces immutable charts/tables, and hands artifacts back for agent summary & human sign-off.', zh: '系统拉起一次性断网容器挂载本次只读派生副本完成实算，产出不可变图表与统计表，由 Agent 汇总解读并交由研究员人工结项。' },
      },
    ],
    screenshotIds: ['14-single-agent-lab'],
    diagramSrc: {
      en: './diagrams/single-agent-harness-en.svg',
      zh: './diagrams/single-agent-harness-zh.svg',
    },
    techFootnote: {
      en: 'Harness stack: deepagents + LangGraph state machine + SQLite Checkpoint persistence + 10 custom research tools + controlled .venv bridge + 3-tier hardened python:3.12-slim Docker containers (uid 1000, read_only, network_mode=none, cap_drop=ALL, 2GiB / 2 vCPU / 120s).',
      zh: '底层 Harness 技术栈：deepagents + LangGraph 状态图 + SQLite Checkpoint 持久化 + 10 个定制研究工具 + 受控 .venv 桥接 + 三层加固 python:3.12-slim 无网 Docker 容器（非 root、只读根、丢弃全部 Linux Capabilities、2GiB/2vCPU/120s 熔断）。',
    },
  },
];

export interface AdrItem {
  code: string;
  category: 'data' | 'graph' | 'quant' | 'safety';
  title: Record<Lang, string>;
  detail: Record<Lang, string>;
}

export const KEY_ADRS: AdrItem[] = [
  {
    code: 'ADR-01',
    category: 'data',
    title: { en: 'Three-Time Separation (Event / Publish / Observe)', zh: '三时间严格分离（发生 / 发布 / 观测）' },
    detail: { en: 'Eliminates look-ahead bias across financial filings, news feeds, and PIT panels.', zh: '覆盖财报、新闻与量化面板，严防任何形式的未来函数泄漏。' },
  },
  {
    code: 'ADR-02',
    category: 'data',
    title: { en: 'Partial-Missing Degradation (Never Zero-Fill)', zh: '局部缺失诚实降级（绝不补零）' },
    detail: { en: 'Missing dimensions are excluded and remaining weights renormalized with explicit coverage transparency.', zh: '缺失维度置空并对有效权重重新归一化，透明披露实际覆盖率。' },
  },
  {
    code: 'ADR-05',
    category: 'graph',
    title: { en: 'Objective Fact Score ≠ LLM Narrative', zh: '客观量化分与 AI 文本推演物理隔离' },
    detail: { en: 'AI causal propagation and Q&A are strictly read-only alongside objective scores and never mutate them.', zh: '新闻传导与深度问答仅供阅读参考，绝不介入客观量化评分加减。' },
  },
  {
    code: 'ADR-09',
    category: 'safety',
    title: { en: 'Single-Agent Approval-Compute Separation', zh: '单 Agent 审批与计算物理隔离' },
    detail: { en: 'Zero raw data mounted in chat/trial; human approval required before launching air-gapped Docker compute.', zh: '对话与试跑期零真实数据挂载，经人工显式批准后才拉起无网容器执行。' },
  },
  {
    code: 'ADR-14',
    category: 'data',
    title: { en: 'News Timestamp Precision & Cutoff Guard', zh: '新闻发布时间精度与截止守卫' },
    detail: { en: 'Articles lacking second-level timezone precision cannot enter intraday workflows.', zh: '缺少秒级时区精度的新闻严格禁止进入盘中策略流，避免时间穿越。' },
  },
  {
    code: 'ADR-19',
    category: 'quant',
    title: { en: 'Adaptive Regime Verdict & Short-Sample Cap', zh: '多剧本自适应体检与短样本封顶' },
    detail: { en: 'Distinguishes Index Enhancement vs. Absolute Return rulers and caps short windows (<250 trading days) to Watch.', zh: '按策略定位匹配评测标尺，短窗口自动封顶观察，避免误判或过拟合宣称。' },
  },
  {
    code: 'ADR-21',
    category: 'safety',
    title: { en: 'Encrypted Local LLM Vault & Auto-Failover', zh: '本地加密模型凭证池与主备自动容灾' },
    detail: { en: 'DPAPI-encrypted local credentials with per-node primary/fallback routing and explicit confirmation gates.', zh: '本地加密存储模型凭证，支持逐节点主备容灾切换与显式调用确认门禁。' },
  },
  {
    code: 'ADR-22',
    category: 'quant',
    title: { en: 'Glass-Box Formula Lineage', zh: '全站玻璃箱公式可追溯契约' },
    detail: { en: 'Every macro ratio, equity factor, and composite indicator exposes its exact formula and provenance.', zh: '所有宏观比率、筹码与量化指标均公开透明公式与数据血缘，拒绝黑箱。' },
  },
];

export const ZERO_DATA_COMMANDS = `# 1. Clone the repository
git clone https://github.com/feibaozi/Serendipity.git
cd Serendipity

# 2. Install backend & frontend dependencies
python -m venv v2/backend/.venv
v2/backend/.venv/Scripts/pip install -r requirements.txt
cd v2/frontend && npm install && cd ../..

# 3. Run offline core verification suite
cd v2/backend && .venv/Scripts/python -m pytest -m core && cd ../..

# 4. Launch Serendipity OS (zero-data demo works out-of-the-box)
.\\start_v2.ps1`;

export const ENV_VARS_TABLE: Array<{ key: string; role: Record<Lang, string> }> = [
  {
    key: 'SERENDIPITY_MARKET_DB',
    role: {
      en: 'Path to your standardized read-only Market Facts SQLite DB (e.g., synced from a local QDC Parquet volume or your own market feed adapter).',
      zh: '指向标准化只读市场事实库（SQLite）路径（例如由本地 QDC Parquet 原卷或你自定义的行情适配器同步生成）。',
    },
  },
  {
    key: 'SERENDIPITY_COCKPIT_DB',
    role: {
      en: 'Path to the Cockpit Derived SQLite DB storing macro ERP, capital flows, and breadth marts.',
      zh: '指向盘面派生宽表库路径，承载宏观股债 ERP、多路资金流与市场情绪广度。',
    },
  },
  {
    key: 'SERENDIPITY_APP_DB',
    role: {
      en: 'Path to your personal App & Research SQLite DB storing custom industry chains, standard objects, thesis ledgers, and paper portfolios.',
      zh: '指向个人应用与投研资产库路径，保存自定义产业链、全局标准对象、假设账本与模拟盘。',
    },
  },
  {
    key: 'SERENDIPITY_QUANT_LAKE_DIR',
    role: {
      en: 'Directory for the DuckDB + Polars columnar PIT Quant Lake built dynamically over your connected historical data horizon.',
      zh: '指向 DuckDB + Polars 列式点时量化湖目录，时间跨度随你接入的历史数据范围自动构建。',
    },
  },
  {
    key: 'SERENDIPITY_RAW_DATA_DIR',
    role: {
      en: 'Optional read-only directory for raw local Parquet volumes (e.g., QDCData) used for millisecond intraday, ETF PCF, and chip look-through.',
      zh: '可选本地只读原始 Parquet 数据目录（例如 QDCData），用于分时、ETF 申赎穿透与筹码明细直读。',
    },
  },
];
