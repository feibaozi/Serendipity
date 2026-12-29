import type { QuantDeclarativeStrategyConfig } from '../../api/quant';

export interface QuantStrategyPreset {
  presetId: string;
  title: string;
  subtitle: string;
  tag: string;
  idPrefix: string;
  defaultName: string;
  description: string;
  preferredFactorIds: string[];
  universeId: string;
  combineMethod: QuantDeclarativeStrategyConfig['combine_config']['method'];
  orthogonalize: QuantDeclarativeStrategyConfig['combine_config']['orthogonalize'];
  rebalanceFreq: QuantDeclarativeStrategyConfig['rebalance_freq'];
  topN: number;
  buyRankLimit: number;
  holdRankLimit: number;
  weightingMethod: QuantDeclarativeStrategyConfig['weighting_method'];
  maxSingleWeightPct: number;
  maxIndustryDevPct: number;
  useRegimeScaler: boolean;
}

export const QUANT_STRATEGY_PRESETS: QuantStrategyPreset[] = [
  {
    presetId: 'classic_value_momentum',
    title: '经典价值 × 动量均衡',
    subtitle: 'HS300 · 对称正交 · 周频 · 波动率倒数加权',
    tag: '均衡主线',
    idPrefix: 'strat_val_mom',
    defaultName: '经典价值动量均衡策略',
    description: '在沪深300成分股内将价值与动量做对称正交合成，周频调仓并采用波动率倒数加权控回撤。',
    preferredFactorIds: ['style_value_bp', 'style_momentum'],
    universeId: 'HS300',
    combineMethod: 'equal',
    orthogonalize: 'symmetric',
    rebalanceFreq: 'weekly',
    topN: 25,
    buyRankLimit: 25,
    holdRankLimit: 40,
    weightingMethod: 'inv_volatility',
    maxSingleWeightPct: 8,
    maxIndustryDevPct: 6,
    useRegimeScaler: false,
  },
  {
    presetId: 'serendipity_flow_resonance',
    title: 'Serendipity 独门主力与被动流共振',
    subtitle: 'ALL_A · 滚动 ICIR · 周频 · 温度计仓位缩放',
    tag: '独门资金',
    idPrefix: 'strat_seren_flow',
    defaultName: '独门主力与ETF被动流共振策略',
    description: '结合产业链纯度主力共识与 ETF 被动申赎资金流，滚动 ICIR 动态加权并启用市场温度计仓位缩放。',
    preferredFactorIds: ['chain_purity_mainflow_consensus_5d', 'etf_passive_flow_5d_ratio'],
    universeId: 'ALL_A',
    combineMethod: 'rolling_icir',
    orthogonalize: 'symmetric',
    rebalanceFreq: 'weekly',
    topN: 20,
    buyRankLimit: 20,
    holdRankLimit: 35,
    weightingMethod: 'score_linear',
    maxSingleWeightPct: 8,
    maxIndustryDevPct: 8,
    useRegimeScaler: true,
  },
  {
    presetId: 'low_vol_quality_defense',
    title: '低波质量稳健防守',
    subtitle: 'ZZ500 · 等权合成 · 双周频 · HRP 风险平价',
    tag: '低波防守',
    idPrefix: 'strat_lowvol_qual',
    defaultName: '中证500低波质量防守策略',
    description: '在中证500内筛选低残差波动与高盈利收益率标的，双周频低换手调仓并采用 HRP 层次风险平价配权。',
    preferredFactorIds: ['style_resvol', 'style_earnings_yield'],
    universeId: 'ZZ500',
    combineMethod: 'equal',
    orthogonalize: 'none',
    rebalanceFreq: 'biweekly',
    topN: 30,
    buyRankLimit: 30,
    holdRankLimit: 50,
    weightingMethod: 'hrp',
    maxSingleWeightPct: 6,
    maxIndustryDevPct: 5,
    useRegimeScaler: true,
  },
];

export function buildAutoStrategyId(prefix: string): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  const stamp = `${String(now.getFullYear()).slice(2)}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
  const clean = prefix.replace(/[^a-zA-Z0-9_]/g, '_').replace(/_+/g, '_').replace(/^_|_$/g, '');
  return `${clean || 'strat'}_${stamp}`;
}

export interface QuantSweepAxisOption {
  paramName: string;
  label: string;
  defaultValues: Array<number | string>;
  hint: string;
}

export const QUANT_SWEEP_AXIS_OPTIONS: QuantSweepAxisOption[] = [
  {
    paramName: 'top_n',
    label: '持仓只数 (top_n)',
    defaultValues: [10, 20, 30, 50],
    hint: '每次调仓目标买入的股票数量',
  },
  {
    paramName: 'hold_rank_limit',
    label: '卖出缓冲排名 (hold_rank_limit)',
    defaultValues: [25, 35, 50, 70],
    hint: '已持仓股票跌出该排名才卖出，越大换手越低',
  },
  {
    paramName: 'buy_rank_limit',
    label: '买入排名门槛 (buy_rank_limit)',
    defaultValues: [10, 20, 30, 40],
    hint: '新开仓仅考虑综合排名前 K 名的候选股',
  },
  {
    paramName: 'max_single_weight',
    label: '单票权重上限 (max_single_weight)',
    defaultValues: [0.05, 0.08, 0.1, 0.15],
    hint: '单只个股最高仓位占比（0.08 = 8%）',
  },
  {
    paramName: 'rebalance_freq',
    label: '调仓频率 (rebalance_freq)',
    defaultValues: ['weekly', 'biweekly', 'monthly'],
    hint: '组合再平衡周期，越低频换手成本越低',
  },
];

export const QUANT_MULTIPOD_SWEEP_AXIS_OPTIONS: QuantSweepAxisOption[] = [
  {
    paramName: 'dd_step1_threshold',
    label: '一级减仓阈值 (dd_step1_threshold)',
    defaultValues: [-0.04, -0.06, -0.08, -0.1],
    hint: '组合动态回撤触及该阈值时触发一级降仓保护',
  },
  {
    paramName: 'dd_step2_threshold',
    label: '二级减仓阈值 (dd_step2_threshold)',
    defaultValues: [-0.1, -0.12, -0.15, -0.18],
    hint: '组合动态回撤触及该阈值时触发二级深度降仓',
  },
  {
    paramName: 'cov_lookback_days',
    label: '协方差滚动窗口 (cov_lookback_days)',
    defaultValues: [60, 90, 120, 180],
    hint: '因果月末滚动配权使用的历史协方差回看交易日数',
  },
  {
    paramName: 'dd_step1_scale',
    label: '一级减仓仓位系数 (dd_step1_scale)',
    defaultValues: [0.5, 0.65, 0.75, 0.85],
    hint: '触及一级回撤线后保留的总风险仓位比例',
  },
  {
    paramName: 'dd_step2_scale',
    label: '二级减仓仓位系数 (dd_step2_scale)',
    defaultValues: [0.25, 0.35, 0.45, 0.55],
    hint: '触及二级回撤线后保留的总风险仓位比例',
  },
  {
    paramName: 'allocation_method',
    label: '配权算法 (allocation_method)',
    defaultValues: ['inv_volatility', 'risk_parity', 'max_diversification'],
    hint: '不同组合风险预算配权方法的跨方法稳健性对照',
  },
];

export interface QuantSweepMetricOption {
  value: string;
  label: string;
}

export const QUANT_SWEEP_METRIC_OPTIONS: QuantSweepMetricOption[] = [
  { value: 'sharpe_annual', label: '年化夏普比率 (Sharpe)' },
  { value: 'annual_return', label: '年化收益率' },
  { value: 'annual_excess_return', label: '年化超额收益' },
  { value: 'calmar_ratio', label: '卡尔玛比率 (Calmar)' },
  { value: 'information_ratio', label: '信息比率 (IR)' },
];
