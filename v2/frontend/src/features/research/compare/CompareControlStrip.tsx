import type { CompareFreq, ComparePresetWindow, StockCompareItem } from '../../../api/stocks';
import { BENCHMARK_PRESETS, type CompareMainMode } from './compareUtils';

export interface CompareControlStripProps {
  windowDays: number;
  presetWindow: ComparePresetWindow | null;
  startDate: string;
  endDate: string;
  freq: CompareFreq;
  intradayDate: string;
  mainMode: CompareMainMode;
  logScale: boolean;
  benchmark: string;
  adjust: 'hfq' | 'raw';
  assets: StockCompareItem[];
  onSelectWindow: (win: number) => void;
  onSelectPresetWindow: (pw: ComparePresetWindow) => void;
  onChangeDateRange: (start: string, end: string) => void;
  onChangeFreq: (freq: CompareFreq) => void;
  onChangeIntradayDate: (day: string) => void;
  onChangeMainMode: (mode: CompareMainMode) => void;
  onToggleLogScale: () => void;
  onChangeBenchmark: (bench: string) => void;
  onChangeAdjust: (adj: 'hfq' | 'raw') => void;
}

const WINDOW_BTNS: readonly { label: string; value: number }[] = [
  { label: '5D', value: 5 },
  { label: '20D', value: 20 },
  { label: '60D', value: 60 },
  { label: '120D', value: 120 },
  { label: '250D', value: 250 },
];

const PRESET_WINDOW_BTNS: readonly { label: string; value: ComparePresetWindow }[] = [
  { label: 'YTD', value: 'ytd' },
  { label: '1Y', value: '1y' },
  { label: '3Y', value: '3y' },
];

const FREQ_BTNS: readonly { label: string; value: CompareFreq }[] = [
  { label: '日', value: '1d' },
  { label: '周', value: '1w' },
  { label: '月', value: '1M' },
  { label: '1m分时', value: '1m' },
  { label: '5m分时', value: '5m' },
];

const MODE_BTNS: readonly { label: string; value: CompareMainMode }[] = [
  { label: '累计涨跌幅%', value: 'pct_return' },
  { label: '归一化100', value: 'nav' },
  { label: '相对基准超额%', value: 'excess' },
  { label: '动态回撤%', value: 'drawdown' },
  { label: '原始价', value: 'close' },
];

export function CompareControlStrip({
  windowDays,
  presetWindow,
  startDate,
  endDate,
  freq,
  intradayDate,
  mainMode,
  logScale,
  benchmark,
  adjust,
  assets,
  onSelectWindow,
  onSelectPresetWindow,
  onChangeDateRange,
  onChangeFreq,
  onChangeIntradayDate,
  onChangeMainMode,
  onToggleLogScale,
  onChangeBenchmark,
  onChangeAdjust,
}: CompareControlStripProps) {
  const isIntraday = freq === '1m' || freq === '5m';
  const hasCustomRange = Boolean(startDate || endDate);

  return (
    <div className="space-y-2 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }} data-testid="compare-control-strip">
      {/* Row 1: Time Window + Custom Date Range + Frequency */}
      <div className="flex flex-wrap items-center gap-2">
        {!isIntraday && (
          <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="快捷时间窗口">
            {WINDOW_BTNS.map((b) => {
              const active = !hasCustomRange && !presetWindow && windowDays === b.value;
              return (
                <button
                  key={b.value}
                  type="button"
                  onClick={() => onSelectWindow(b.value)}
                  className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                  style={{
                    background: active ? 'var(--accent)' : 'var(--surface-1)',
                    color: active ? '#fff' : 'var(--fg-primary)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  {b.label}
                </button>
              );
            })}
            {PRESET_WINDOW_BTNS.map((b) => {
              const active = !hasCustomRange && presetWindow === b.value;
              return (
                <button
                  key={b.value}
                  type="button"
                  onClick={() => onSelectPresetWindow(b.value)}
                  className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                  style={{
                    background: active ? 'var(--accent)' : 'var(--surface-1)',
                    color: active ? '#fff' : 'var(--fg-primary)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  {b.label}
                </button>
              );
            })}
          </div>
        )}

        {!isIntraday ? (
          <div key="date-range-inputs" className="inline-flex items-center gap-1 text-xs">
            <input
              type="date"
              aria-label="开始日期"
              value={startDate}
              onChange={(e) => onChangeDateRange(e.target.value, endDate)}
              className="px-2 py-1 rounded-md border text-xs font-mono"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid="compare-start-date"
            />
            <span style={{ color: 'var(--fg-muted)' }}>~</span>
            <input
              type="date"
              aria-label="结束日期"
              value={endDate}
              onChange={(e) => onChangeDateRange(startDate, e.target.value)}
              className="px-2 py-1 rounded-md border text-xs font-mono"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid="compare-end-date"
            />
            {hasCustomRange && (
              <button
                type="button"
                onClick={() => onChangeDateRange('', '')}
                className="quiet-button px-1.5 py-1 text-[11px]"
              >
                清除
              </button>
            )}
          </div>
        ) : (
          <div key="intraday-date-input" className="inline-flex items-center gap-1.5 text-xs">
            <span style={{ color: 'var(--fg-muted)' }}>分时日期：</span>
            <input
              type="date"
              aria-label="分时日期"
              value={intradayDate}
              onChange={(e) => onChangeIntradayDate(e.target.value)}
              className="px-2 py-1 rounded-md border text-xs font-mono"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid="compare-intraday-date"
            />
          </div>
        )}

        {/* Frequency Switcher */}
        <div className="inline-flex items-center gap-1 ml-auto" role="group" aria-label="周期切换">
          {FREQ_BTNS.map((b) => {
            const active = freq === b.value;
            return (
              <button
                key={b.value}
                type="button"
                onClick={() => onChangeFreq(b.value)}
                className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                style={{
                  background: active ? 'var(--accent)' : 'var(--surface-1)',
                  color: active ? '#fff' : 'var(--fg-primary)',
                  borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                }}
                data-testid={`compare-freq-${b.value}`}
              >
                {b.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Row 2: Main Line Mode + Log Scale + Benchmark + Adjust */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="主图线型">
          {MODE_BTNS.map((b) => {
            const active = mainMode === b.value;
            return (
              <button
                key={b.value}
                type="button"
                onClick={() => onChangeMainMode(b.value)}
                className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                style={{
                  background: active ? 'var(--accent)' : 'var(--surface-1)',
                  color: active ? '#fff' : 'var(--fg-primary)',
                  borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                }}
                data-testid={`compare-mode-${b.value}`}
              >
                {b.label}
              </button>
            );
          })}
          {(mainMode === 'close' || mainMode === 'nav') && (
            <label
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md border text-xs cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
            >
              <input type="checkbox" checked={logScale} onChange={onToggleLogScale} />
              <span>对数轴</span>
            </label>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 ml-auto">
          <label className="inline-flex items-center gap-1.5 text-xs" style={{ color: 'var(--fg-muted)' }}>
            <span>基准</span>
            <select
              value={benchmark}
              onChange={(e) => onChangeBenchmark(e.target.value)}
              className="px-2 py-1 rounded-md border text-xs"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid="compare-benchmark-select"
            >
              <optgroup label="宽基指数">
                {BENCHMARK_PRESETS.map((bp) => (
                  <option key={bp.value} value={bp.value}>
                    {bp.label}
                  </option>
                ))}
              </optgroup>
              {assets.length > 0 && (
                <optgroup label="当前列表标的（Pair Alpha）">
                  {assets.map((a) => (
                    <option key={a.symbol} value={a.symbol}>
                      {a.name} ({a.code6})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </label>

          {!isIntraday && (
            <div className="inline-flex items-center gap-1" role="group" aria-label="复权方式">
              {(
                [
                  { id: 'hfq', label: '后复权' },
                  { id: 'raw', label: '不复权' },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => onChangeAdjust(opt.id)}
                  className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                  style={{
                    background: adjust === opt.id ? 'var(--accent)' : 'var(--surface-1)',
                    color: adjust === opt.id ? '#fff' : 'var(--fg-primary)',
                    borderColor: adjust === opt.id ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
