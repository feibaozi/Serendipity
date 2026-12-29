import type {
  CompareAdjust,
  CompareFreq,
  ComparePresetWindow,
  StockCompareItem,
} from '../../../api/stocks';
import { BENCHMARK_PRESETS, type CompareMainMode } from './compareUtils';

export interface CompareControlStripProps {
  windowDays: number;
  presetWindow: ComparePresetWindow | null;
  startDate: string;
  endDate: string;
  freq: CompareFreq;
  intradayDate: string;
  intradayDays: number;
  mainMode: CompareMainMode;
  logScale: boolean;
  benchmark: string;
  adjust: CompareAdjust;
  assets: StockCompareItem[];
  onSelectWindow: (win: number) => void;
  onSelectPresetWindow: (pw: ComparePresetWindow) => void;
  onChangeDateRange: (start: string, end: string) => void;
  onChangeFreq: (freq: CompareFreq) => void;
  onSelectIntradayQuick: (days: number) => void;
  onChangeIntradayDate: (day: string) => void;
  onChangeMainMode: (mode: CompareMainMode) => void;
  onToggleLogScale: () => void;
  onChangeBenchmark: (bench: string) => void;
  onChangeAdjust: (adj: CompareAdjust) => void;
}

const PRESET_WINDOW_BTNS: readonly { label: string; value: ComparePresetWindow }[] = [
  { label: '6月', value: '6m' },
  { label: '1年', value: '1y' },
  { label: '3年', value: '3y' },
  { label: '5年', value: '5y' },
  { label: '全部', value: 'all' },
  { label: 'YTD', value: 'ytd' },
];

const INTRADAY_DAY_BTNS: readonly { label: string; days: number }[] = [
  { label: '1日', days: 1 },
  { label: '3日', days: 3 },
  { label: '5日', days: 5 },
  { label: '10日', days: 10 },
  { label: '20日', days: 20 },
];

const KLINE_FREQ_BTNS: readonly { label: string; value: CompareFreq }[] = [
  { label: '5分', value: '5m' },
  { label: '15分', value: '15m' },
  { label: '30分', value: '30m' },
  { label: '60分', value: '60m' },
  { label: '日K', value: '1d' },
  { label: '周K', value: '1w' },
  { label: '月K', value: '1M' },
];

export function CompareControlStrip({
  presetWindow,
  startDate,
  endDate,
  freq,
  intradayDate,
  intradayDays,
  mainMode,
  logScale,
  benchmark,
  adjust,
  assets,
  onSelectPresetWindow,
  onChangeDateRange,
  onChangeFreq,
  onSelectIntradayQuick,
  onChangeIntradayDate,
  onToggleLogScale,
  onChangeBenchmark,
  onChangeAdjust,
}: CompareControlStripProps) {
  const isIntraday1m = freq === '1m';
  const hasCustomRange = Boolean(startDate || endDate);

  return (
    <div
      className="space-y-2 pt-1 border-t"
      style={{ borderColor: 'var(--border-subtle)' }}
      data-testid="compare-control-strip"
    >
      {/* Row 1: Unified ProMarketChart Period Bar + Time Range Presets + Custom Date Picker */}
      <div className="flex flex-wrap items-center gap-2">
        {/* Period Switcher (100% aligned with ProMarketChart) */}
        <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="周期切换">
          <button
            type="button"
            onClick={() => onSelectIntradayQuick(1)}
            className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
            style={{
              background: isIntraday1m && intradayDays !== 5 ? 'var(--accent)' : 'var(--surface-1)',
              color: isIntraday1m && intradayDays !== 5 ? '#fff' : 'var(--fg-primary)',
              borderColor: isIntraday1m && intradayDays !== 5 ? 'var(--accent)' : 'var(--border-subtle)',
            }}
            data-testid="compare-freq-1m"
          >
            分时
          </button>
          <button
            type="button"
            onClick={() => onSelectIntradayQuick(5)}
            className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
            style={{
              background: isIntraday1m && intradayDays === 5 ? 'var(--accent)' : 'var(--surface-1)',
              color: isIntraday1m && intradayDays === 5 ? '#fff' : 'var(--fg-primary)',
              borderColor: isIntraday1m && intradayDays === 5 ? 'var(--accent)' : 'var(--border-subtle)',
            }}
            data-testid="compare-freq-5d"
          >
            五日
          </button>
          {KLINE_FREQ_BTNS.map((b) => {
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

        {/* Time Range Presets */}
        {!isIntraday1m ? (
          <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="快捷时间窗口">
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
                  data-testid={`compare-preset-win-${b.value}`}
                >
                  {b.label}
                </button>
              );
            })}
          </div>
        ) : (
          <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="分时天数">
            {INTRADAY_DAY_BTNS.map((b) => {
              const active = intradayDays === b.days;
              return (
                <button
                  key={b.days}
                  type="button"
                  onClick={() => onSelectIntradayQuick(b.days)}
                  className="px-2 py-1 rounded-md text-xs font-semibold border cursor-pointer"
                  style={{
                    background: active ? 'var(--accent)' : 'var(--surface-1)',
                    color: active ? '#fff' : 'var(--fg-primary)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                  data-testid={`compare-intraday-days-${b.days}`}
                >
                  {b.label}
                </button>
              );
            })}
          </div>
        )}

        {/* Custom Date Picker */}
        {!isIntraday1m ? (
          <div key="date-range-inputs" className="inline-flex items-center gap-1 text-xs ml-auto">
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
          <div key="intraday-date-input" className="inline-flex items-center gap-1.5 text-xs ml-auto">
            <span style={{ color: 'var(--fg-muted)' }}>截止日：</span>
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
      </div>

      {/* Row 2: Adjust (qfq / hfq / raw) + Benchmark + Log Scale */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {!isIntraday1m && (
            <div className="inline-flex items-center gap-1" role="group" aria-label="复权方式">
              {(
                [
                  { id: 'qfq', label: '前复权' },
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
                  data-testid={`compare-adjust-${opt.id}`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}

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
      </div>
    </div>
  );
}
