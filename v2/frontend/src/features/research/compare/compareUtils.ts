import type { CompareAssetType, CompareFreq, ComparePresetWindow } from '../../../api/stocks';

export const COMPARE_SYNC_GROUP = 'universal-compare-sync';

export const COMPARE_COLORS: readonly string[] = [
  '#38bdf8',
  '#f43f5e',
  '#f59e0b',
  '#10b981',
  '#a855f7',
  '#ec4899',
  '#14b8a6',
  '#fb923c',
  '#6366f1',
  '#84cc16',
  '#06b6d4',
  '#e879f9',
  '#facc15',
  '#4ade80',
  '#f87171',
  '#94a3b8',
];

export type CompareMainMode = 'pct_return' | 'nav' | 'excess' | 'drawdown' | 'close';

export interface CompareInitialState {
  symbols?: string[];
  freq?: CompareFreq;
  windowDays?: number;
  presetWindow?: ComparePresetWindow | null;
  startDate?: string;
  endDate?: string;
  intradayDate?: string;
  intradayDays?: number;
  benchmark?: string;
  mainMode?: CompareMainMode;
  metrics?: string[];
}

export interface LocalAssetOption {
  symbol: string;
  code6: string;
  name: string;
  asset_type: CompareAssetType;
}

export const LOCAL_CORE_INDICES: readonly LocalAssetOption[] = [
  { symbol: '000001.XSHG', code6: '000001', name: '上证指数', asset_type: 'index' },
  { symbol: '399001.XSHE', code6: '399001', name: '深证成指', asset_type: 'index' },
  { symbol: '000300.XSHG', code6: '000300', name: '沪深300', asset_type: 'index' },
  { symbol: '399006.XSHE', code6: '399006', name: '创业板指', asset_type: 'index' },
  { symbol: '000688.XSHG', code6: '000688', name: '科创50', asset_type: 'index' },
  { symbol: '000905.XSHG', code6: '000905', name: '中证500', asset_type: 'index' },
  { symbol: '000852.XSHG', code6: '000852', name: '中证1000', asset_type: 'index' },
  { symbol: '000016.XSHG', code6: '000016', name: '上证50', asset_type: 'index' },
  { symbol: '399005.XSHE', code6: '399005', name: '中小100', asset_type: 'index' },
];

export const LOCAL_FEATURED_ETFS: readonly LocalAssetOption[] = [
  { symbol: '510300.XSHG', code6: '510300', name: '沪深300ETF', asset_type: 'etf' },
  { symbol: '510050.XSHG', code6: '510050', name: '上证50ETF', asset_type: 'etf' },
  { symbol: '510500.XSHG', code6: '510500', name: '中证500ETF', asset_type: 'etf' },
  { symbol: '512100.XSHG', code6: '512100', name: '中证1000ETF', asset_type: 'etf' },
  { symbol: '588000.XSHG', code6: '588000', name: '科创50ETF', asset_type: 'etf' },
  { symbol: '159915.XSHE', code6: '159915', name: '创业板ETF', asset_type: 'etf' },
  { symbol: '512480.XSHG', code6: '512480', name: '半导体ETF', asset_type: 'etf' },
  { symbol: '512880.XSHG', code6: '512880', name: '证券ETF', asset_type: 'etf' },
  { symbol: '512010.XSHG', code6: '512010', name: '医药ETF', asset_type: 'etf' },
  { symbol: '512660.XSHG', code6: '512660', name: '军工ETF', asset_type: 'etf' },
  { symbol: '515030.XSHG', code6: '515030', name: '新能源车ETF', asset_type: 'etf' },
  { symbol: '518880.XSHG', code6: '518880', name: '黄金ETF', asset_type: 'etf' },
  { symbol: '513180.XSHG', code6: '513180', name: '恒生科技ETF', asset_type: 'etf' },
];

export const BENCHMARK_PRESETS: readonly { value: string; label: string }[] = [
  { value: '000300.XSHG', label: '沪深300' },
  { value: '000001.XSHG', label: '上证指数' },
  { value: '399006.XSHE', label: '创业板指' },
  { value: '000688.XSHG', label: '科创50' },
  { value: '000905.XSHG', label: '中证500' },
  { value: '000852.XSHG', label: '中证1000' },
  { value: 'none', label: '无基准' },
];

export const DEFAULT_CLEAN_METRICS: readonly string[] = [
  'main_net_cum',
  'amount_yuan',
  'period_return_pct',
  'excess_return_pct',
  'max_drawdown_pct',
  'market_cap_yuan',
  'pe_ttm',
  'pe_3y_percentile',
  'roe_pct',
  'main_net_window_yuan',
  'cyq_winner_rate',
];

export function assetTypeLabel(assetType?: CompareAssetType | string): string {
  if (assetType === 'index') return '指';
  if (assetType === 'etf') return 'ETF';
  return '股';
}

export function assetTypeBadgeColor(assetType?: CompareAssetType | string): string {
  if (assetType === 'index') return '#f59e0b';
  if (assetType === 'etf') return '#a855f7';
  return '#38bdf8';
}

export function normalizeCompareSymbol(raw: string): string {
  const s = raw.trim().toUpperCase();
  if (!s) return '';
  if (s.includes('.')) {
    const [base, suf] = s.split('.', 2);
    if (suf === 'SH' || suf === 'XSHG') return `${base}.XSHG`;
    if (suf === 'SZ' || suf === 'XSHE') return `${base}.XSHE`;
    if (suf === 'BJ' || suf === 'XBSE') return `${base}.XBSE`;
    return s;
  }
  const m = s.match(/(\d{6})/);
  if (!m) return s;
  const code = m[1];
  if (['000001', '000300', '000688', '000905', '000852', '000016'].includes(code)) {
    return `${code}.XSHG`;
  }
  if (code.startsWith('5') || code.startsWith('6') || code.startsWith('9')) {
    return `${code}.XSHG`;
  }
  if (code.startsWith('4') || code.startsWith('8')) {
    return `${code}.XBSE`;
  }
  return `${code}.XSHE`;
}

export function fmtNum(v: number | null | undefined, digits = 2, suffix = '', signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  return `${sign}${v.toFixed(digits)}${suffix}`;
}

export function fmtYi(v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${sign}${(v / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(v / 1e4).toFixed(0)}万`;
  return `${sign}${v.toFixed(0)}`;
}

export function fmtMetricValue(v: number | null | undefined, unit: string, key?: string): string {
  if (v == null || !Number.isFinite(v)) return '—';
  if (unit === 'yuan') {
    const signed = Boolean(key && (key.includes('net') || key.includes('passive') || key.includes('flow')));
    return fmtYi(v, signed);
  }
  if (unit === 'shares') {
    const sign = v > 0 ? '+' : '';
    const abs = Math.abs(v);
    if (abs >= 1e8) return `${sign}${(v / 1e8).toFixed(2)}亿份`;
    if (abs >= 1e4) return `${sign}${(v / 1e4).toFixed(1)}万份`;
    return `${sign}${v.toFixed(0)}份`;
  }
  if (unit === '%') {
    const signed = Boolean(
      key &&
        (key.includes('return') ||
          key.includes('excess') ||
          key.includes('chg') ||
          key.includes('yoy') ||
          key.includes('deviation') ||
          key.includes('discount') ||
          key.includes('ratio')),
    );
    return fmtNum(v, 2, '%', signed);
  }
  if (unit === 'x') return fmtNum(v, 1, 'x');
  if (unit === 'rank') return `#${Math.round(v)}`;
  if (unit === 'count') return `${Math.round(v)}`;
  return fmtNum(v, 2);
}

export function fmtAxisCompact(v: number, unit: string): string {
  if (!Number.isFinite(v)) return '';
  if (unit === 'yuan' || unit === 'shares') {
    const abs = Math.abs(v);
    if (abs >= 1e8) return `${(v / 1e8).toFixed(1)}亿`;
    if (abs >= 1e4) return `${(v / 1e4).toFixed(0)}万`;
    return `${v.toFixed(0)}`;
  }
  if (unit === '%') return `${v.toFixed(1)}%`;
  if (unit === 'x') return `${v.toFixed(1)}x`;
  return `${v.toFixed(1)}`;
}
