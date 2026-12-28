/**
 * Unified human-readable factor naming, Chinese dimension badges & direction semantics
 * for Serendipity Quant Studio (0 LLM, pure deterministic mapping).
 *
 * Keeps raw `factor_id` intact for 100% backend/strategy backward compatibility while
 * elevating plain-Chinese strategy-oriented labels across Tab 1/2/3, Tournament & Factor Cart.
 */

import type { FactorUsageRole } from '../../api/quant';

export interface FactorDisplayMeta {
  factorId: string;
  dimension: string;
  shortName: string;
  fullLabel: string;
  direction: 1 | -1;
  directionTag: string;
  directionHint: string;
  badgeStyle: { bg: string; fg: string; border: string };
  isClassicBaseline: boolean;
}

interface PresetEntry {
  dimension: string;
  shortName: string;
  defaultDirection: 1 | -1;
  directionHint: string;
  isClassicBaseline: boolean;
}

const DIM_STYLES: Record<string, { bg: string; fg: string; border: string }> = {
  估值: { bg: 'rgba(59, 130, 246, 0.12)', fg: '#3b82f6', border: 'rgba(59, 130, 246, 0.30)' },
  质量: { bg: 'rgba(16, 185, 129, 0.12)', fg: '#10b981', border: 'rgba(16, 185, 129, 0.30)' },
  稳健: { bg: 'rgba(20, 184, 166, 0.12)', fg: '#14b8a6', border: 'rgba(20, 184, 166, 0.30)' },
  红利: { bg: 'rgba(245, 158, 11, 0.12)', fg: '#d97706', border: 'rgba(245, 158, 11, 0.32)' },
  低波: { bg: 'rgba(6, 182, 212, 0.12)', fg: '#0891b2', border: 'rgba(6, 182, 212, 0.30)' },
  动量: { bg: 'rgba(239, 68, 68, 0.12)', fg: '#ef4444', border: 'rgba(239, 68, 68, 0.28)' },
  反转: { bg: 'rgba(249, 115, 22, 0.12)', fg: '#ea580c', border: 'rgba(249, 115, 22, 0.30)' },
  成长: { bg: 'rgba(139, 92, 246, 0.12)', fg: '#8b5cf6', border: 'rgba(139, 92, 246, 0.30)' },
  景气: { bg: 'rgba(168, 85, 247, 0.12)', fg: '#9333ea', border: 'rgba(168, 85, 247, 0.30)' },
  拥挤: { bg: 'rgba(236, 72, 153, 0.12)', fg: '#db2777', border: 'rgba(236, 72, 153, 0.30)' },
  筹码: { bg: 'rgba(234, 179, 8, 0.12)', fg: '#ca8a04', border: 'rgba(234, 179, 8, 0.30)' },
  独门: { bg: 'rgba(99, 102, 241, 0.14)', fg: '#6366f1', border: 'rgba(99, 102, 241, 0.34)' },
  市值: { bg: 'rgba(100, 116, 139, 0.14)', fg: '#64748b', border: 'rgba(100, 116, 139, 0.30)' },
  贝塔: { bg: 'rgba(100, 116, 139, 0.14)', fg: '#64748b', border: 'rgba(100, 116, 139, 0.30)' },
  流动性: { bg: 'rgba(100, 116, 139, 0.14)', fg: '#64748b', border: 'rgba(100, 116, 139, 0.30)' },
  自定义: { bg: 'rgba(148, 163, 184, 0.14)', fg: 'var(--fg-secondary)', border: 'rgba(148, 163, 184, 0.30)' },
};

const KNOWN_FACTOR_DISPLAY: Record<string, PresetEntry> = {
  // 8 Lite-Barra Base Style Factors (classic baselines, original numerical signs preserved)
  style_size: {
    dimension: '市值',
    shortName: '总市值规模',
    defaultDirection: -1,
    directionHint: '默认 -1（偏向小盘）；切 +1 偏向大盘蓝筹',
    isClassicBaseline: true,
  },
  style_beta: {
    dimension: '贝塔',
    shortName: '大盘弹性(60日)',
    defaultDirection: 1,
    directionHint: '+1 偏向高弹性进攻；-1 偏向低贝塔防守',
    isClassicBaseline: true,
  },
  style_momentum: {
    dimension: '动量',
    shortName: '中期趋势(60日剔5日)',
    defaultDirection: 1,
    directionHint: '越大代表中期趋势越强',
    isClassicBaseline: true,
  },
  style_resvol: {
    dimension: '低波',
    shortName: '残差波动率(20日)',
    defaultDirection: -1,
    directionHint: '原始值为波动率，默认 -1 代表优先买低波稳健股',
    isClassicBaseline: true,
  },
  style_value_bp: {
    dimension: '估值',
    shortName: '低市净率(1/PB)',
    defaultDirection: 1,
    directionHint: '账面市值比 1/PB，越大越便宜',
    isClassicBaseline: true,
  },
  style_liquidity: {
    dimension: '流动性',
    shortName: '自由换手率(20日)',
    defaultDirection: -1,
    directionHint: '原始值为换手率，默认 -1 代表优先买低换手不拥挤股',
    isClassicBaseline: true,
  },
  style_growth: {
    dimension: '成长',
    shortName: '营收净利同比增速',
    defaultDirection: 1,
    directionHint: '越大代表业绩同比增速越高',
    isClassicBaseline: true,
  },
  style_earnings_yield: {
    dimension: '估值',
    shortName: '盈利收益率(1/PE)',
    defaultDirection: 1,
    directionHint: '1/PE_TTM，越大代表盈利估值越便宜',
    isClassicBaseline: true,
  },

  // 12 Classic Prebuilt Positive-Oriented PIT Factors (all direction=+1)
  classic_roic_quality: {
    dimension: '质量',
    shortName: '高投入资本回报(ROIC)',
    defaultDirection: 1,
    directionHint: '越大代表资本赚钱效率越高',
    isClassicBaseline: true,
  },
  classic_gross_margin: {
    dimension: '质量',
    shortName: '高毛利率护城河',
    defaultDirection: 1,
    directionHint: '越大代表产品议价权与毛利壁垒越高',
    isClassicBaseline: true,
  },
  classic_roe_deducted: {
    dimension: '质量',
    shortName: '高扣非ROE',
    defaultDirection: 1,
    directionHint: '越大代表主业盈利能力越强',
    isClassicBaseline: true,
  },
  classic_low_debt: {
    dimension: '稳健',
    shortName: '低资产负债率',
    defaultDirection: 1,
    directionHint: '已正向化（-负债率），越大代表杠杆越低越安全',
    isClassicBaseline: true,
  },
  classic_dividend_yield: {
    dimension: '红利',
    shortName: '高股息率(TTM)',
    defaultDirection: 1,
    directionHint: '越大代表现金分红回报越高',
    isClassicBaseline: true,
  },
  classic_low_ps: {
    dimension: '估值',
    shortName: '低市销率(1/PS)',
    defaultDirection: 1,
    directionHint: '已正向化（1/PS），越大代表营收估值越便宜',
    isClassicBaseline: true,
  },
  classic_low_vol_120d: {
    dimension: '低波',
    shortName: '120日低波动',
    defaultDirection: 1,
    directionHint: '已正向化（-120日波动率），越大代表走势越稳健',
    isClassicBaseline: true,
  },
  classic_turnover_shrink_20d: {
    dimension: '拥挤',
    shortName: '缩量低换手(反过热)',
    defaultDirection: 1,
    directionHint: '已正向化（-DAVOL20），越大代表筹码越不拥挤',
    isClassicBaseline: true,
  },
  classic_rev_20d: {
    dimension: '反转',
    shortName: '20日超跌反转',
    defaultDirection: 1,
    directionHint: '已正向化（-20日涨幅），越大代表短期超跌越充分',
    isClassicBaseline: true,
  },
  classic_analyst_rev_3m: {
    dimension: '景气',
    shortName: '分析师预期上修(3月)',
    defaultDirection: 1,
    directionHint: '越大代表近 3 个月盈利一致预期上调越强',
    isClassicBaseline: true,
  },
  classic_analyst_growth: {
    dimension: '成长',
    shortName: '预期盈利高增速',
    defaultDirection: 1,
    directionHint: '越大代表分析师一致预期明年盈利增速越高',
    isClassicBaseline: true,
  },
  classic_chip_overhang_cgo: {
    dimension: '筹码',
    shortName: '筹码盈利安全垫(CGO)',
    defaultDirection: 1,
    directionHint: '越大代表现价高于市场平均持仓成本越多、抛压越轻',
    isClassicBaseline: true,
  },

  // 6 Serendipity Signature Alternative PIT Factors
  graph_demand_pull_diffusion_5d: {
    dimension: '独门',
    shortName: '产业链需求补涨(5日)',
    defaultDirection: 1,
    directionHint: '下游先涨传导至高纯度上游的补涨动量，越大越强',
    isClassicBaseline: false,
  },
  graph_cost_substitute_pressure_10d: {
    dimension: '独门',
    shortName: '产业链成本承压(10日)',
    defaultDirection: 1,
    directionHint: '越大代表上游原材料涨价/替代挤压压力越轻',
    isClassicBaseline: false,
  },
  chain_purity_mainflow_consensus_5d: {
    dimension: '独门',
    shortName: '产业链纯度主力共振(5日)',
    defaultDirection: 1,
    directionHint: '产业链纯度 × 近5日主力净流占比，越大共振越强',
    isClassicBaseline: false,
  },
  earnings_surprise_credibility_pit: {
    dimension: '独门',
    shortName: '业绩预告可信度(PIT)',
    defaultDirection: 1,
    directionHint: '预告增速 × 历史兑现率，越大代表真超预期越可信',
    isClassicBaseline: false,
  },
  news_novelty_risk_adjusted_5d: {
    dimension: '独门',
    shortName: '风险调整新闻新颖度(5日)',
    defaultDirection: 1,
    directionHint: '近5日正面新颖催化减2倍风险声量，越大越利好',
    isClassicBaseline: false,
  },
  etf_passive_flow_5d_ratio: {
    dimension: '独门',
    shortName: 'ETF被动资金净流(5日)',
    defaultDirection: 1,
    directionHint: '近5日全市场 ETF 申赎穿透净买入占比，越大支撑越强',
    isClassicBaseline: false,
  },
};

const CATEGORY_CN_LABELS: Record<string, string> = {
  style_barra: '风格基准',
  quality: '质量/稳健',
  valuation: '估值',
  dividend: '高股息红利',
  low_vol: '低波动',
  momentum: '动量',
  reversal: '反转',
  volume_price: '量价/拥挤度',
  analyst: '分析师景气',
  chips: '筹码结构',
  technical: '技术量价',
  fundamental: '基本面',
  flow: '资金流',
  auction: '集合竞价',
  margin: '两融',
  serendipity_graph: '独门·产业链',
  serendipity_event: '独门·事件',
  serendipity_news: '独门·新闻',
  serendipity_flow: '独门·ETF流',
  serendipity_alt: '独门·另类',
  custom: '自定义',
};

const SOURCE_CN_LABELS: Record<string, string> = {
  qdc_native: '预置/QDC原生',
  in_house: '自研/独门',
  academic_paper: '学术论文',
  broker_report: '券商研报',
  paid_vendor: '外部因子库',
};

export function getCategoryChineseLabel(category?: string | null): string {
  if (!category) return '自定义';
  return CATEGORY_CN_LABELS[category] ?? category;
}

export function getSourceChineseLabel(sourceKind?: string | null): string {
  if (!sourceKind) return '自研';
  return SOURCE_CN_LABELS[sourceKind] ?? sourceKind;
}

function inferDimensionFromCategory(category?: string | null, factorId?: string): string {
  const fid = (factorId || '').toLowerCase();
  if (fid.startsWith('nlp_') || fid.startsWith('micro_')) return '独门';
  switch ((category || '').toLowerCase()) {
    case 'valuation':
      return '估值';
    case 'quality':
    case 'fundamental':
      return '质量';
    case 'dividend':
      return '红利';
    case 'low_vol':
      return '低波';
    case 'momentum':
      return '动量';
    case 'reversal':
      return '反转';
    case 'volume_price':
    case 'technical':
      return '拥挤';
    case 'analyst':
      return '景气';
    case 'chips':
    case 'flow':
      return '筹码';
    case 'serendipity_graph':
    case 'serendipity_event':
    case 'serendipity_news':
    case 'serendipity_flow':
    case 'serendipity_alt':
      return '独门';
    default:
      return '自定义';
  }
}

export function getFactorDisplay(
  factorId: string,
  rawName?: string | null,
  category?: string | null,
  direction?: number | null,
): FactorDisplayMeta {
  const known = KNOWN_FACTOR_DISPLAY[factorId];
  const dir: 1 | -1 =
    direction === -1 || direction === 1
      ? direction
      : known
        ? known.defaultDirection
        : 1;

  if (known) {
    const badgeStyle = DIM_STYLES[known.dimension] ?? DIM_STYLES.自定义;
    return {
      factorId,
      dimension: known.dimension,
      shortName: known.shortName,
      fullLabel: `${known.dimension} · ${known.shortName}`,
      direction: dir,
      directionTag: dir < 0 ? '↓越小越买' : '↑越大越买',
      directionHint: known.directionHint,
      badgeStyle,
      isClassicBaseline: known.isClassicBaseline,
    };
  }

  // Fallback for custom / user-registered / QDC native factors
  const trimmedName = (rawName || factorId).trim();
  const splitIdx = trimmedName.indexOf(' · ');
  let dimension: string;
  let shortName: string;
  if (splitIdx > 0 && splitIdx <= 6) {
    dimension = trimmedName.slice(0, splitIdx).trim();
    shortName = trimmedName.slice(splitIdx + 3).trim();
  } else {
    dimension = inferDimensionFromCategory(category, factorId);
    shortName = trimmedName;
  }
  const badgeStyle = DIM_STYLES[dimension] ?? DIM_STYLES.自定义;
  return {
    factorId,
    dimension,
    shortName,
    fullLabel: `${dimension} · ${shortName}`,
    direction: dir,
    directionTag: dir < 0 ? '↓越小越买' : '↑越大越买',
    directionHint: dir < 0 ? '数值越小优先买入' : '数值越大优先买入',
    badgeStyle,
    isClassicBaseline: factorId.startsWith('style_') || factorId.startsWith('classic_'),
  };
}

// ---------------------------------------------------------------------------
// Package QF4: Four-Role Taxonomy Badges, Dossier Verdict & Universe Labels
// ---------------------------------------------------------------------------

export interface FactorRoleDisplayMeta {
  role: FactorUsageRole;
  shortLabel: string;
  label: string;
  description: string;
  badgeStyle: { bg: string; fg: string; border: string };
}

export const FACTOR_ROLE_OPTIONS: ReadonlyArray<FactorRoleDisplayMeta> = [
  {
    role: 'ranking_alpha',
    shortLabel: '排座次',
    label: '排座次主攻',
    description: '进入多因子线性/动态打分槽，负责全截面排序挑出头部超额标的。',
    badgeStyle: {
      bg: 'rgba(59, 130, 246, 0.14)',
      fg: '#3b82f6',
      border: 'rgba(59, 130, 246, 0.34)',
    },
  },
  {
    role: 'screening_filter',
    shortLabel: '排雷过滤',
    label: '排雷过滤',
    description: '挂入底部淘汰排雷闸门（factor_gates），先剔除最差尾部再打分。',
    badgeStyle: {
      bg: 'rgba(16, 185, 129, 0.14)',
      fg: '#10b981',
      border: 'rgba(16, 185, 129, 0.34)',
    },
  },
  {
    role: 'risk_style',
    shortLabel: '风格归因',
    label: '风格风险归因',
    description: '传统 Barra 风险风格基准，用于组合暴露控制、中性化与归因。',
    badgeStyle: {
      bg: 'rgba(100, 116, 139, 0.16)',
      fg: '#64748b',
      border: 'rgba(100, 116, 139, 0.34)',
    },
  },
  {
    role: 'thematic_overlay',
    shortLabel: '专题增量',
    label: '专题辅助增量',
    description: '产业链图谱/事件/新闻/资金流或局部覆盖因子，适合作为专题增强。',
    badgeStyle: {
      bg: 'rgba(139, 92, 246, 0.14)',
      fg: '#8b5cf6',
      border: 'rgba(139, 92, 246, 0.34)',
    },
  },
];

const ROLE_META_MAP: Record<FactorUsageRole, FactorRoleDisplayMeta> = {
  ranking_alpha: FACTOR_ROLE_OPTIONS[0],
  screening_filter: FACTOR_ROLE_OPTIONS[1],
  risk_style: FACTOR_ROLE_OPTIONS[2],
  thematic_overlay: FACTOR_ROLE_OPTIONS[3],
};

export function getFactorRoleMeta(role?: FactorUsageRole | string | null): FactorRoleDisplayMeta {
  if (role && role in ROLE_META_MAP) {
    return ROLE_META_MAP[role as FactorUsageRole];
  }
  return ROLE_META_MAP.ranking_alpha;
}

export function getDossierVerdictBadge(level?: string | null): {
  label: string;
  color: string;
  bg: string;
} {
  if (level === 'usable') {
    return { label: '🟢 可用', color: '#10b981', bg: 'rgba(16, 185, 129, 0.14)' };
  }
  if (level === 'caution') {
    return { label: '🟡 观察', color: '#d97706', bg: 'rgba(245, 158, 11, 0.15)' };
  }
  if (level === 'reject') {
    return { label: '🔴 偏弱', color: '#ef4444', bg: 'rgba(239, 68, 68, 0.14)' };
  }
  return { label: '⚪ 待检', color: 'var(--fg-muted)', bg: 'rgba(148, 163, 184, 0.14)' };
}

const DOSSIER_UNIVERSE_SHORT: Record<string, string> = {
  all_a_neutral: '全A双中性',
  all_a_raw: '全A原始',
  hs300_neutral: '沪深300',
  zz500_neutral: '中证500',
  zz1000_neutral: '中证1000',
  all_a_rank: '全A Rank',
};

export function getUniverseShortLabel(key?: string | null): string {
  if (!key) return '—';
  return DOSSIER_UNIVERSE_SHORT[key] ?? key;
}
