import { ArrowRight, Layers, Trash2, X } from 'lucide-react';
import type { CompareCarryContext, StockCompareData, StockCompareItem } from '../../api/stocks';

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
  overlayMode: TerminalOverlayMode;
  overlayMetric: TerminalMultiLineMetric;
  loading: boolean;
  onApplyPack: (packSymbols: readonly string[]) => void;
  onRemoveOverlay: (sym: string) => void;
  onClearOverlays: () => void;
  onChangeOverlayMode: (mode: TerminalOverlayMode) => void;
  onChangeOverlayMetric: (metric: TerminalMultiLineMetric) => void;
}

export function TerminalOverlayToolbar({
  mainSymbol,
  overlaySymbols,
  overlayNames,
  overlayMode,
  overlayMetric,
  loading,
  onApplyPack,
  onRemoveOverlay,
  onClearOverlays,
  onChangeOverlayMode,
  onChangeOverlayMetric,
}: TerminalOverlayToolbarProps) {
  const hasOverlays = overlaySymbols.length > 0;

  return (
    <div
      className="rounded-xl border px-3 py-2 space-y-2 text-xs"
      style={{
        background: 'var(--surface-2)',
        borderColor: hasOverlays ? 'rgba(56,189,248,0.35)' : 'var(--border-subtle)',
      }}
      data-testid="terminal-overlay-toolbar"
    >
      {/* Row 1: Quick Index/ETF Packs + Clear */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 text-[11px] font-bold mr-1" style={{ color: 'var(--fg-primary)' }}>
          <Layers size={12} style={{ color: 'var(--accent)' }} />
          <span>指数/ETF叠加</span>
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

      {/* Row 2: Active Overlay Capsules + Dual Mode Switcher */}
      {hasOverlays && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
          <div className="flex flex-wrap items-center gap-1.5">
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
                加载对比序列…
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <div className="inline-flex items-center gap-1" role="group" aria-label="叠加模式切换">
              <button
                type="button"
                onClick={() => onChangeOverlayMode('multi_line')}
                className="px-2 py-0.5 rounded-md text-[11px] font-semibold border cursor-pointer"
                style={{
                  background: overlayMode === 'multi_line' ? 'var(--accent)' : 'var(--surface-1)',
                  color: overlayMode === 'multi_line' ? '#fff' : 'var(--fg-primary)',
                  borderColor: overlayMode === 'multi_line' ? 'var(--accent)' : 'var(--border-subtle)',
                }}
                data-testid="terminal-overlay-mode-multi_line"
              >
                同起点多线对比
              </button>
              <button
                type="button"
                onClick={() => onChangeOverlayMode('kline_right_axis')}
                className="px-2 py-0.5 rounded-md text-[11px] font-semibold border cursor-pointer"
                style={{
                  background: overlayMode === 'kline_right_axis' ? 'var(--accent)' : 'var(--surface-1)',
                  color: overlayMode === 'kline_right_axis' ? '#fff' : 'var(--fg-primary)',
                  borderColor: overlayMode === 'kline_right_axis' ? 'var(--accent)' : 'var(--border-subtle)',
                }}
                data-testid="terminal-overlay-mode-kline_right_axis"
              >
                主K线 + 右轴叠线
              </button>
            </div>

            {overlayMode === 'multi_line' && (
              <div className="inline-flex items-center gap-1" role="group" aria-label="多线对比口径">
                {(
                  [
                    { id: 'pct_return', label: '涨跌幅%' },
                    { id: 'excess', label: '相对主标的超额%' },
                    { id: 'drawdown', label: '动态回撤%' },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => onChangeOverlayMetric(m.id)}
                    className="px-1.5 py-0.5 rounded text-[11px] font-medium border cursor-pointer"
                    style={{
                      background: overlayMetric === m.id ? 'rgba(56,189,248,0.18)' : 'transparent',
                      color: overlayMetric === m.id ? 'var(--accent)' : 'var(--fg-secondary)',
                      borderColor: overlayMetric === m.id ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                    data-testid={`terminal-overlay-metric-${m.id}`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            )}
          </div>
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
          指数/ETF 区间叠加对比统计（{data.dates[0] || '--'} ~ {data.dates[data.dates.length - 1] || '--'} · {data.freq || '1d'}）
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
