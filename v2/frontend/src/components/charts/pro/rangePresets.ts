/**
 * Adaptive per-period time range presets & capacity-bounded query resolver for ProMarketChart.
 *
 * Defaults are calibrated from real QDCData DuckDB benchmarks (< 150ms backend, <= 4,000 bars cap)
 * so every frequency loads the widest practical history immediately without lagging the browser.
 */
import type { ProChartPeriod } from './ProChartToolbarAndDrawings';

export type ProChartRangeKey =
  | '5D'
  | '15D'
  | '1M'
  | '2M'
  | '3M'
  | '6M'
  | '1Y'
  | '2Y'
  | '3Y'
  | '4Y'
  | '5Y'
  | 'ALL'
  | 'CUSTOM';

export interface ProRangePresetOption {
  key: Exclude<ProChartRangeKey, 'CUSTOM'>;
  label: string;
  limit: number;
  title: string;
}

export interface ProCustomDateRange {
  startDate: string;
  endDate: string;
}

export type ProKlinePeriod = Exclude<ProChartPeriod, '1m'>;

export const PRO_MAX_BARS_HARD_CAP = 4000;

export const PRO_RANGE_PRESETS_BY_PERIOD: Record<ProKlinePeriod, ProRangePresetOption[]> = {
  '5m': [
    { key: '5D', label: '5日', limit: 240, title: '近 5 个交易日（约 240 根）' },
    { key: '15D', label: '15日', limit: 720, title: '近 15 个交易日（约 720 根）' },
    { key: '1M', label: '1月', limit: 1100, title: '近 1 个月（约 1,100 根）' },
    { key: '2M', label: '2月', limit: 2100, title: '近 2 个月（约 2,100 根）' },
    { key: '3M', label: '3月', limit: 3200, title: '近 3 个月（约 3,200 根 · 默认最大）' },
  ],
  '15m': [
    { key: '15D', label: '15日', limit: 240, title: '近 15 个交易日（约 240 根）' },
    { key: '1M', label: '1月', limit: 360, title: '近 1 个月（约 360 根）' },
    { key: '3M', label: '3月', limit: 1050, title: '近 3 个月（约 1,050 根）' },
    { key: '6M', label: '6月', limit: 2000, title: '近 6 个月（约 2,000 根）' },
    { key: '1Y', label: '1年', limit: 3850, title: '近 1 年（约 3,850 根 · 默认最大）' },
  ],
  '30m': [
    { key: '1M', label: '1月', limit: 180, title: '近 1 个月（约 180 根）' },
    { key: '3M', label: '3月', limit: 520, title: '近 3 个月（约 520 根）' },
    { key: '6M', label: '6月', limit: 1000, title: '近 6 个月（约 1,000 根）' },
    { key: '1Y', label: '1年', limit: 1950, title: '近 1 年（约 1,950 根）' },
    { key: '2Y', label: '2年', limit: 3850, title: '近 2 年（约 3,850 根 · 默认最大）' },
  ],
  '60m': [
    { key: '3M', label: '3月', limit: 260, title: '近 3 个月（约 260 根）' },
    { key: '6M', label: '6月', limit: 500, title: '近 6 个月（约 500 根）' },
    { key: '1Y', label: '1年', limit: 980, title: '近 1 年（约 980 根）' },
    { key: '2Y', label: '2年', limit: 1950, title: '近 2 年（约 1,950 根）' },
    { key: '4Y', label: '4年', limit: 3850, title: '近 4 年（约 3,850 根 · 默认最大）' },
  ],
  '1d': [
    { key: '6M', label: '6月', limit: 130, title: '近半年（约 130 个交易日）' },
    { key: '1Y', label: '1年', limit: 250, title: '近 1 年（约 250 个交易日）' },
    { key: '3Y', label: '3年', limit: 750, title: '近 3 年（约 750 个交易日）' },
    { key: '5Y', label: '5年', limit: 1250, title: '近 5 年（约 1,250 个交易日）' },
    { key: 'ALL', label: '全部', limit: 3500, title: '全部历史（2017 至今约 10 年 · 默认全量）' },
  ],
  '1w': [
    { key: '1Y', label: '1年', limit: 55, title: '近 1 年周K' },
    { key: '3Y', label: '3年', limit: 160, title: '近 3 年周K' },
    { key: '5Y', label: '5年', limit: 265, title: '近 5 年周K' },
    { key: 'ALL', label: '全部', limit: 1000, title: '全部历史周K（2017 至今 · 默认全量）' },
  ],
  '1M': [
    { key: '3Y', label: '3年', limit: 36, title: '近 3 年月K' },
    { key: '5Y', label: '5年', limit: 60, title: '近 5 年月K' },
    { key: 'ALL', label: '全部', limit: 400, title: '全部历史月K（2017 至今 · 默认全量）' },
  ],
};

export const DEFAULT_RANGE_KEY_BY_PERIOD: Record<ProKlinePeriod, Exclude<ProChartRangeKey, 'CUSTOM'>> = {
  '5m': '3M',
  '15m': '1Y',
  '30m': '2Y',
  '60m': '4Y',
  '1d': 'ALL',
  '1w': 'ALL',
  '1M': 'ALL',
};

export const DEFAULT_VISIBLE_BARS_BY_PERIOD: Record<ProKlinePeriod, number> = {
  '5m': 240,
  '15m': 240,
  '30m': 240,
  '60m': 240,
  '1d': 250,
  '1w': 260,
  '1M': 240,
};

export function getRangePresetsForPeriod(period: ProChartPeriod): ProRangePresetOption[] {
  if (period === '1m') return [];
  return PRO_RANGE_PRESETS_BY_PERIOD[period];
}

export function getDefaultRangeKey(period: ProChartPeriod): ProChartRangeKey {
  if (period === '1m') return '5D';
  return DEFAULT_RANGE_KEY_BY_PERIOD[period];
}

export function getDefaultVisibleBars(period: ProChartPeriod): number {
  if (period === '1m') return 240;
  return DEFAULT_VISIBLE_BARS_BY_PERIOD[period];
}

export interface ResolvedRangeQuery {
  startDate?: string;
  endDate?: string;
  limit: number;
}

export function resolveRangeQuery(
  period: ProChartPeriod,
  rangeKey: ProChartRangeKey,
  customRange: ProCustomDateRange | null,
  fallbackEndDate?: string,
): ResolvedRangeQuery {
  if (period === '1m') {
    return { endDate: fallbackEndDate || undefined, limit: 240 };
  }
  if (rangeKey === 'CUSTOM' && customRange && (customRange.startDate || customRange.endDate)) {
    return {
      startDate: customRange.startDate || undefined,
      endDate: customRange.endDate || fallbackEndDate || undefined,
      limit: PRO_MAX_BARS_HARD_CAP,
    };
  }
  const presets = PRO_RANGE_PRESETS_BY_PERIOD[period];
  const matched =
    presets.find((p) => p.key === rangeKey) ??
    presets[presets.length - 1];
  return {
    startDate: undefined,
    endDate: fallbackEndDate || undefined,
    limit: matched.limit,
  };
}

// ---------------------------------------------------------------------------
// Multi-Day Continuous Intraday Range Presets (SOP M3)
// ---------------------------------------------------------------------------

export type ProIntradayRangeKey = '1D' | '3D' | '5D' | '10D' | '20D' | 'CUSTOM';

export interface ProIntradayRangeOption {
  key: Exclude<ProIntradayRangeKey, 'CUSTOM'>;
  label: string;
  days: number;
  title: string;
}

export const PRO_INTRADAY_1M_MAX_DAYS = 20;
export const PRO_INTRADAY_HARD_MAX_DAYS = 60;
export const PRO_INTRADAY_FLOW_MAX_DAYS = 5;

export const PRO_INTRADAY_RANGE_PRESETS: readonly ProIntradayRangeOption[] = [
  { key: '1D', label: '1日', days: 1, title: '单日 241 分钟分时（含逐笔资金流）' },
  { key: '3D', label: '3日', days: 3, title: '近 3 个交易日连续 1m 分时（含逐笔资金流）' },
  { key: '5D', label: '5日', days: 5, title: '近 5 个交易日连续 1m 分时（含逐笔资金流）' },
  { key: '10D', label: '10日', days: 10, title: '近 10 个交易日连续 1m 分时' },
  { key: '20D', label: '20日', days: 20, title: '近 20 个交易日连续 1m 分时（1m 精度上限）' },
];

export interface ResolvedIntradayRangeQuery {
  days: number;
  tradeDate?: string;
  startDate?: string;
  endDate?: string;
}

export function resolveIntradayRangeQuery(
  rangeKey: ProIntradayRangeKey,
  customRange: ProCustomDateRange | null,
  fallbackTradeDate?: string,
): ResolvedIntradayRangeQuery {
  if (rangeKey === 'CUSTOM' && customRange && (customRange.startDate || customRange.endDate)) {
    return {
      days: 1,
      tradeDate: customRange.endDate || fallbackTradeDate || undefined,
      startDate: customRange.startDate || undefined,
      endDate: customRange.endDate || fallbackTradeDate || undefined,
    };
  }
  const matched =
    PRO_INTRADAY_RANGE_PRESETS.find((p) => p.key === rangeKey) ??
    PRO_INTRADAY_RANGE_PRESETS[0];
  return {
    days: matched.days,
    tradeDate: fallbackTradeDate || undefined,
    startDate: undefined,
    endDate: undefined,
  };
}
