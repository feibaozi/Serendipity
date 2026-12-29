import { useEffect, useState } from 'react';
import { ArrowRight, Layers, Plus, Search, Trash2, X } from 'lucide-react';
import type {
  ProChartRangeKey,
  ProIntradayRangeKey,
} from '../../components/charts/pro/rangePresets';
import type { CompareCarryContext, StockCompareData, StockCompareItem } from '../../api/stocks';
import { fetchCockpitInstruments, fetchGlobalSearch } from '../../api/workspace';

export type TerminalOverlayMode = 'multi_line' | 'kline_right_axis';
export type TerminalMultiLineMetric = 'pct_return' | 'excess' | 'drawdown';

export const TERMINAL_OVERLAY_COLORS: readonly string[] = [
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
];

export const TERMINAL_QUICK_PACKS: readonly {
  id: string;
  label: string;
  symbols: readonly string[];
}[] = [
  {
    id: 'broad_4',
    label: '四大宽基',
    symbols: ['000001.XSHG', '399001.XSHE', '000300.XSHG', '399006.XSHE'],
  },
  {
    id: 'size_style',
    label: '大小盘',
    symbols: ['000016.XSHG', '000300.XSHG', '000905.XSHG', '000852.XSHG', '399006.XSHE', '000688.XSHG'],
  },
  {
    id: 'sector_etfs',
    label: '核心行业ETF',
    symbols: [
      '512480.XSHG',
      '512880.XSHG',
      '512010.XSHG',
      '512660.XSHG',
      '515030.XSHG',
      '518880.XSHG',
      '513180.XSHG',
    ],
  },
];

interface SearchCandidate {
  symbol: string;
  name: string;
  badge: string;
}

function normalizeSymbolInput(raw: string): string {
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
  if (!m) return '';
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

function fmtPct(v: number | null | undefined, signed = true): string {
  if (v == null || !Number.isFinite(v)) return '—';
  return `${signed && v > 0 ? '+' : ''}${v.toFixed(2)}%`;
}

function fmtAmount(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const abs = Math.abs(v);
  if (abs >= 1e12) return `${(v / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(v / 1e4).toFixed(0)}万`;
  return v.toFixed(0);
}

function badgeText(t?: string): string {
  if (t === 'index') return '指';
  if (t === 'etf') return 'ETF';
  return '股';
}

export interface TerminalOverlayToolbarProps {
  mainSymbol: string;
  overlaySymbols: string[];
  overlayNames: Map<string, string>;
  loading: boolean;
  isIntraday?: boolean;
  rangeKey?: ProChartRangeKey;
  onRangeKeyChange?: (next: ProChartRangeKey) => void;
  intradayRangeKey?: ProIntradayRangeKey;
  onIntradayRangeKeyChange?: (next: ProIntradayRangeKey) => void;
  onApplyPack: (packSymbols: readonly string[]) => void;
  onAddOverlaySymbol: (sym: string) => void;
  onRemoveOverlay: (sym: string) => void;
  onClearOverlays: () => void;
}

const OVERLAY_KLINE_RANGES: ReadonlyArray<{ key: ProChartRangeKey; label: string }> = [
  { key: '6M', label: '6月' },
  { key: '1Y', label: '1年' },
  { key: '3Y', label: '3年' },
  { key: '5Y', label: '5年' },
  { key: 'ALL', label: '全部' },
];

const OVERLAY_INTRADAY_RANGES: ReadonlyArray<{ key: ProIntradayRangeKey; label: string }> = [
  { key: '1D', label: '1日' },
  { key: '3D', label: '3日' },
  { key: '5D', label: '五日' },
  { key: '10D', label: '10日' },
  { key: '20D', label: '20日' },
];

export function TerminalOverlayToolbar({
  mainSymbol,
  overlaySymbols,
  overlayNames,
  loading,
  isIntraday = false,
  rangeKey,
  onRangeKeyChange,
  intradayRangeKey,
  onIntradayRangeKeyChange,
  onApplyPack,
  onAddOverlaySymbol,
  onRemoveOverlay,
  onClearOverlays,
}: TerminalOverlayToolbarProps) {
  const hasOverlays = overlaySymbols.length > 0;
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchCandidate[]>([]);

  useEffect(() => {
    if (!searchOpen) return undefined;
    const q = query.trim();
    if (!q) {
      setResults([]);
      setSearching(false);
      return undefined;
    }
    let alive = true;
    setSearching(true);
    const timer = window.setTimeout(() => {
      Promise.all([
        fetchGlobalSearch(q, 10).catch(() => null),
        fetchCockpitInstruments(q).catch(() => null),
      ]).then(([globalRes, instRes]) => {
        if (!alive) return;
        const map = new Map<string, SearchCandidate>();
        const push = (cand: SearchCandidate) => {
          if (!cand.symbol || cand.symbol === mainSymbol || map.has(cand.symbol)) return;
          map.set(cand.symbol, cand);
        };
        if (instRes?.ok && instRes.data) {
          for (const item of instRes.data.indices ?? []) {
            push({ symbol: normalizeSymbolInput(item.symbol), name: item.name, badge: '指数' });
          }
          for (const item of instRes.data.featured_etfs ?? []) {
            push({ symbol: normalizeSymbolInput(item.symbol), name: item.name, badge: 'ETF' });
          }
          for (const item of instRes.data.active_etfs ?? []) {
            push({ symbol: normalizeSymbolInput(item.symbol), name: item.name, badge: 'ETF' });
          }
        }
        if (globalRes?.ok && globalRes.data) {
          for (const s of globalRes.data.groups?.stocks ?? []) {
            const norm = normalizeSymbolInput(s.id);
            if (norm) push({ symbol: norm, name: s.title || norm, badge: 'A股' });
          }
        }
        setResults(Array.from(map.values()).slice(0, 12));
        setSearching(false);
      });
    }, 200);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [searchOpen, query, mainSymbol]);

  return (
    <div
      className="rounded-xl border px-3 py-2 space-y-2 text-xs relative"
      style={{
        background: 'var(--surface-2)',
        borderColor: hasOverlays ? 'rgba(56,189,248,0.35)' : 'var(--border-subtle)',
      }}
      data-testid="terminal-overlay-toolbar"
    >
      {/* Row 1: Quick Index/ETF Packs + Free Full-Market Search + Clear */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 text-[11px] font-bold mr-1" style={{ color: 'var(--fg-primary)' }}>
          <Layers size={12} style={{ color: 'var(--accent)' }} />
          <span>多标的 K 线叠加（不限数量）</span>
        </span>
        {TERMINAL_QUICK_PACKS.map((pack) => (
          <button
            key={pack.id}
            type="button"
            onClick={() => onApplyPack(pack.symbols)}
            className="quiet-button px-2 py-0.5 text-[11px] font-semibold"
            data-testid={`terminal-pack-${pack.id}`}
          >
            + {pack.label}
          </button>
        ))}

        {/* Free search popover for any stock / index / ETF */}
        <div className="relative">
          <button
            type="button"
            onClick={() => setSearchOpen((v) => !v)}
            className="quiet-button px-2 py-0.5 text-[11px] font-semibold inline-flex items-center gap-1"
            style={{
              borderColor: searchOpen ? 'var(--accent)' : undefined,
              color: searchOpen ? 'var(--accent)' : undefined,
            }}
            data-testid="terminal-overlay-search-btn"
          >
            <Plus size={11} />
            <span>搜索股/指/ETF</span>
          </button>
          {searchOpen && (
            <div
              className="absolute left-0 top-full mt-1 p-2.5 rounded-xl border shadow-xl z-50 w-72 space-y-2"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-strong)',
              }}
              data-testid="terminal-overlay-search-popover"
            >
              <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--fg-primary)' }}>
                <span>自由添加任意 A 股 / 指数 / ETF</span>
                <button
                  type="button"
                  onClick={() => setSearchOpen(false)}
                  className="bg-transparent border-0 p-0 cursor-pointer"
                  style={{ color: 'var(--fg-muted)' }}
                >
                  <X size={13} />
                </button>
              </div>
              <div className="relative">
                <Search
                  size={12}
                  className="absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: 'var(--fg-muted)' }}
                />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="代码或名称，如 600519 / 510300 / 宁德"
                  className="w-full pl-6 pr-2 py-1 rounded-md border text-[11px] outline-none"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                  data-testid="terminal-overlay-search-input"
                />
              </div>
              {searching && (
                <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  搜索中…
                </div>
              )}
              {!searching && results.length > 0 && (
                <div className="max-h-44 overflow-y-auto space-y-1">
                  {results.map((cand) => {
                    const added = overlaySymbols.includes(cand.symbol);
                    return (
                      <button
                        key={cand.symbol}
                        type="button"
                        onClick={() => {
                          if (added) onRemoveOverlay(cand.symbol);
                          else onAddOverlaySymbol(cand.symbol);
                        }}
                        className="w-full flex items-center justify-between gap-2 px-2 py-1 rounded border text-left cursor-pointer"
                        style={{
                          borderColor: added ? 'var(--accent)' : 'var(--border-subtle)',
                          background: added ? 'var(--accent-soft)' : 'transparent',
                        }}
                        data-testid={`terminal-overlay-search-item-${cand.symbol.split('.')[0]}`}
                      >
                        <span className="truncate font-medium" style={{ color: 'var(--fg-primary)' }}>
                          {cand.name}{' '}
                          <span className="font-mono text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                            {cand.symbol}
                          </span>
                        </span>
                        <span className="text-[10px] shrink-0" style={{ color: added ? 'var(--accent)' : 'var(--fg-muted)' }}>
                          {added ? '已叠加' : cand.badge}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
              {!searching && query.trim() && results.length === 0 && (
                <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  未找到匹配标的
                </div>
              )}
            </div>
          )}
        </div>

        {hasOverlays && (
          <button
            type="button"
            onClick={onClearOverlays}
            className="quiet-button px-2 py-0.5 text-[11px] inline-flex items-center gap-1 ml-auto"
            data-testid="terminal-overlay-clear-btn"
          >
            <Trash2 size={11} />
            <span>清空叠加 ({overlaySymbols.length})</span>
          </button>
        )}
      </div>

      {/* Row 2: Active Overlay Capsules */}
      {hasOverlays && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
          <span
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border"
            style={{
              background: 'var(--surface-1)',
              borderColor: 'var(--accent)',
              color: 'var(--fg-primary)',
            }}
          >
            <span className="w-2 h-2 rounded-full" style={{ background: TERMINAL_OVERLAY_COLORS[0] }} />
            <span>主：{overlayNames.get(mainSymbol) || mainSymbol.split('.')[0]}</span>
          </span>
          {overlaySymbols.map((sym, idx) => (
            <span
              key={sym}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid={`terminal-overlay-chip-${sym.split('.')[0]}`}
            >
              <span
                className="w-2 h-2 rounded-full"
                style={{ background: TERMINAL_OVERLAY_COLORS[(idx + 1) % TERMINAL_OVERLAY_COLORS.length] }}
              />
              <span>{overlayNames.get(sym) || sym.split('.')[0]}</span>
              <button
                type="button"
                onClick={() => onRemoveOverlay(sym)}
                className="bg-transparent border-0 p-0 cursor-pointer inline-flex items-center"
                style={{ color: 'var(--fg-muted)' }}
                aria-label={`移除叠加 ${sym}`}
              >
                <X size={11} />
              </button>
            </span>
          ))}
          {loading && (
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              加载 K 线对比序列…
            </span>
          )}
          {/* Unified Time Range / Multi-Day Intraday Switcher in Overlay Mode */}
          {!isIntraday && rangeKey && onRangeKeyChange && (
            <div
              className="inline-flex items-center gap-1 ml-auto"
              role="group"
              aria-label="叠加K线时间范围"
              data-testid="terminal-overlay-range-bar"
            >
              <span className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                范围:
              </span>
              {OVERLAY_KLINE_RANGES.map((opt) => {
                const active = rangeKey === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => onRangeKeyChange(opt.key)}
                    className="px-1.5 py-0.5 rounded border text-[10.5px] font-semibold cursor-pointer"
                    style={{
                      background: active ? 'var(--accent)' : 'var(--surface-1)',
                      color: active ? '#fff' : 'var(--fg-secondary)',
                      borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                    data-testid={`terminal-overlay-range-${opt.key}`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}
          {isIntraday && intradayRangeKey && onIntradayRangeKeyChange && (
            <div
              className="inline-flex items-center gap-1 ml-auto"
              role="group"
              aria-label="叠加分时天数"
              data-testid="terminal-overlay-intraday-range-bar"
            >
              <span className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                分时:
              </span>
              {OVERLAY_INTRADAY_RANGES.map((opt) => {
                const active = intradayRangeKey === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => onIntradayRangeKeyChange(opt.key)}
                    className="px-1.5 py-0.5 rounded border text-[10.5px] font-semibold cursor-pointer"
                    style={{
                      background: active ? 'var(--accent)' : 'var(--surface-1)',
                      color: active ? '#fff' : 'var(--fg-secondary)',
                      borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                    data-testid={`terminal-overlay-intraday-${opt.key}`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export interface TerminalOverlayStatsStripProps {
  data: StockCompareData | null;
  mainSymbol: string;
  carryContext: CompareCarryContext;
  onCarryToCompare?: (ctx: CompareCarryContext) => void;
}

export function TerminalOverlayStatsStrip({
  data,
  mainSymbol,
  carryContext,
  onCarryToCompare,
}: TerminalOverlayStatsStripProps) {
  const assets: StockCompareItem[] = data?.assets ?? data?.stocks ?? [];
  if (!data || assets.length < 2) return null;

  return (
    <div
      className="rounded-xl border p-3 space-y-2 text-xs"
      style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
      data-testid="terminal-overlay-stats-strip"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold" style={{ color: 'var(--fg-primary)' }}>
          多标的区间对比统计（{data.dates[0] || '--'} ~ {data.dates[data.dates.length - 1] || '--'} · {data.freq || '1d'}）
        </span>
        {onCarryToCompare && (
          <button
            type="button"
            onClick={() => onCarryToCompare(carryContext)}
            className="px-3 py-1 rounded-lg text-xs font-bold border-0 cursor-pointer inline-flex items-center gap-1"
            style={{ background: 'var(--accent)', color: '#fff' }}
            data-testid="terminal-carry-to-compare-btn"
          >
            <span>带入全功能对比工作台</span>
            <ArrowRight size={13} />
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-xs tabular">
          <thead>
            <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
              <th className="py-1.5 px-2 text-left font-semibold">标的</th>
              <th className="py-1.5 px-2 text-center font-semibold">类型</th>
              <th className="py-1.5 px-2 text-right font-semibold">区间涨跌%</th>
              <th className="py-1.5 px-2 text-right font-semibold">相对主标的超额%</th>
              <th className="py-1.5 px-2 text-right font-semibold">最大回撤%</th>
              <th className="py-1.5 px-2 text-right font-semibold">区间成交额</th>
            </tr>
          </thead>
          <tbody>
            {assets.map((a, idx) => {
              const isMain = a.symbol === mainSymbol;
              const ret = a.risk.period_return_pct;
              const exc = isMain ? 0 : a.risk.excess_return_pct;
              return (
                <tr key={a.symbol} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td className="py-1.5 px-2 font-semibold whitespace-nowrap" style={{ color: 'var(--fg-primary)' }}>
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className="w-2 h-2 rounded-full"
                        style={{ background: TERMINAL_OVERLAY_COLORS[idx % TERMINAL_OVERLAY_COLORS.length] }}
                      />
                      <span>{a.name}</span>
                      <span className="font-mono text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                        {a.code6}
                      </span>
                      {isMain && (
                        <span
                          className="px-1 rounded text-[10px] font-bold"
                          style={{ background: 'rgba(56,189,248,0.16)', color: 'var(--accent)' }}
                        >
                          主
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="py-1.5 px-2 text-center font-mono text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                    {badgeText(a.asset_type)}
                  </td>
                  <td
                    className="py-1.5 px-2 text-right font-mono font-bold"
                    style={{ color: ret == null ? 'var(--fg-muted)' : ret >= 0 ? 'var(--up)' : 'var(--down)' }}
                  >
                    {fmtPct(ret, true)}
                  </td>
                  <td
                    className="py-1.5 px-2 text-right font-mono"
                    style={{ color: exc == null ? 'var(--fg-muted)' : exc >= 0 ? 'var(--up)' : 'var(--down)' }}
                  >
                    {isMain ? '基准' : fmtPct(exc, true)}
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono" style={{ color: 'var(--down)' }}>
                    {fmtPct(a.risk.max_drawdown_pct, false)}
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono" style={{ color: 'var(--fg-primary)' }}>
                    {fmtAmount(a.ohlc_summary?.total_amount_yuan)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
