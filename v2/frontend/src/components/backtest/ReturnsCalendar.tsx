import { useMemo, useState } from 'react';
import { AlertTriangle, CalendarDays, ShieldAlert } from 'lucide-react';
import type { BacktestAnalytics, BacktestRun } from '../../api/client';
import { FluidTabs, MagicCard, cn } from '../ui';

interface ConstraintAuditEvent {
  trade_date: string;
  stock_code: string;
  side: string;
  constraint_type: string;
  detail: string;
}

interface CalendarDayCell {
  date: string;
  dayOfMonth: number;
  dailyReturnPct: number;
  portfolioValue: number;
  benchmarkReturnPct: number | null;
  excessReturnPct: number | null;
  staleMarkCount: number;
  qualityStatus: string;
  constraintEvents: ConstraintAuditEvent[];
  hasConstraintFlag: boolean;
}

interface MonthBlock {
  monthKey: string;
  monthLabel: string;
  weeks: Array<Array<CalendarDayCell | null>>;
}

export interface ReturnsCalendarProps {
  run: BacktestRun;
  analytics?: BacktestAnalytics | null;
  activePricingMode: 'hfq' | 'raw';
  onPricingModeSelect?: (mode: 'hfq' | 'raw') => void;
  switchingPricingMode?: boolean;
}

const WEEKDAY_LABELS = ['一', '二', '三', '四', '五'];

function parseUtcDate(isoDate: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return null;
  return new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
}

function formatPct(value: number | null | undefined, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '暂无';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

function constraintTypeLabel(rawType: string): string {
  const map: Record<string, string> = {
    limit_up: '涨停受限',
    limit_down: '跌停受限',
    broken_board: '炸板观察',
    suspended: '停牌沿用前收',
    st_risk: 'ST 风险提示',
    t_plus_one: 'T+1 阻断',
    ex_dividend: '除权除息日',
  };
  return map[rawType] || rawType;
}

function cellToneStyle(dailyReturnPct: number, modeMismatch: boolean): React.CSSProperties {
  if (!Number.isFinite(dailyReturnPct) || Math.abs(dailyReturnPct) < 0.005) {
    return {
      background: 'var(--surface-2)',
      borderColor: 'var(--border-subtle)',
      color: 'var(--fg-secondary)',
      opacity: modeMismatch ? 0.72 : 1,
    };
  }
  const intensity = Math.min(Math.abs(dailyReturnPct) / 3.2, 1);
  const alpha = (0.14 + intensity * 0.42).toFixed(2);
  const borderAlpha = (0.28 + intensity * 0.45).toFixed(2);
  if (dailyReturnPct > 0) {
    // A-share convention: red/crimson for positive returns
    return {
      background: `rgba(244, 63, 94, ${alpha})`,
      borderColor: `rgba(244, 63, 94, ${borderAlpha})`,
      color: 'var(--fg-primary)',
      opacity: modeMismatch ? 0.76 : 1,
    };
  }
  // A-share convention: green/emerald for negative returns
  return {
    background: `rgba(16, 185, 129, ${alpha})`,
    borderColor: `rgba(16, 185, 129, ${borderAlpha})`,
    color: 'var(--fg-primary)',
    opacity: modeMismatch ? 0.76 : 1,
  };
}

export function ReturnsCalendar({
  run,
  analytics,
  activePricingMode,
  onPricingModeSelect,
  switchingPricingMode = false,
}: ReturnsCalendarProps) {
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);

  const runPricingMode: 'hfq' | 'raw' = run.pricing_mode === 'raw' ? 'raw' : 'hfq';
  const benchmarkCode = String(
    (run.summary as Record<string, unknown> | undefined)?.benchmark_code
      ?? (run.provenance as Record<string, unknown> | undefined)?.benchmark_code
      ?? '000300.XSHG',
  );

  const { dayMap, months, stats } = useMemo(() => {
    const constraintSummary = (run.summary?.execution_constraint_summary ?? {}) as Record<string, unknown>;
    const rawAuditEvents = Array.isArray(constraintSummary.audit_events)
      ? (constraintSummary.audit_events as Array<Record<string, unknown>>)
      : [];
    const eventsByDate = new Map<string, ConstraintAuditEvent[]>();
    rawAuditEvents.forEach((ev) => {
      const tradeDate = String(ev.trade_date ?? '');
      if (!tradeDate) return;
      const list = eventsByDate.get(tradeDate) ?? [];
      list.push({
        trade_date: tradeDate,
        stock_code: String(ev.stock_code ?? ''),
        side: String(ev.side ?? ''),
        constraint_type: String(ev.constraint_type ?? 'constraint'),
        detail: String(ev.detail ?? ''),
      });
      eventsByDate.set(tradeDate, list);
    });

    // Compute daily benchmark return from analytics.series.benchmark (real QDC index values only)
    const benchmarkRows = analytics?.series?.benchmark ?? [];
    const benchmarkDailyReturnByDate = new Map<string, number | null>();
    for (let i = 0; i < benchmarkRows.length; i += 1) {
      const curr = benchmarkRows[i];
      if (i === 0) {
        benchmarkDailyReturnByDate.set(curr.trade_date, curr.benchmark_value != null ? 0 : null);
      } else {
        const prev = benchmarkRows[i - 1];
        if (
          typeof curr.benchmark_value === 'number'
          && typeof prev.benchmark_value === 'number'
          && prev.benchmark_value > 0
        ) {
          benchmarkDailyReturnByDate.set(
            curr.trade_date,
            ((curr.benchmark_value - prev.benchmark_value) / prev.benchmark_value) * 100,
          );
        } else {
          benchmarkDailyReturnByDate.set(curr.trade_date, null);
        }
      }
    }

    const cells: CalendarDayCell[] = (run.equity_curve ?? []).map((point) => {
      const dt = parseUtcDate(point.trade_date);
      const dayOfMonth = dt ? dt.getUTCDate() : Number(point.trade_date.slice(-2)) || 0;
      const events = eventsByDate.get(point.trade_date) ?? [];
      const benchmarkDaily = benchmarkDailyReturnByDate.has(point.trade_date)
        ? (benchmarkDailyReturnByDate.get(point.trade_date) ?? null)
        : null;
      const dailyReturn = Number(point.daily_return_pct);
      const excess =
        benchmarkDaily !== null && Number.isFinite(dailyReturn)
          ? dailyReturn - benchmarkDaily
          : null;
      const hasConstraintFlag =
        events.length > 0 || point.stale_mark_count > 0 || point.quality_status === 'partial';

      return {
        date: point.trade_date,
        dayOfMonth,
        dailyReturnPct: Number.isFinite(dailyReturn) ? dailyReturn : 0,
        portfolioValue: Number(point.portfolio_value),
        benchmarkReturnPct: benchmarkDaily,
        excessReturnPct: excess,
        staleMarkCount: point.stale_mark_count,
        qualityStatus: point.quality_status,
        constraintEvents: events,
        hasConstraintFlag,
      };
    });

    const cellByDate = new Map(cells.map((cell) => [cell.date, cell]));

    // Group into months with Mon..Fri (0..4) columns
    const monthBuckets = new Map<string, CalendarDayCell[]>();
    cells.forEach((cell) => {
      const monthKey = cell.date.slice(0, 7);
      const bucket = monthBuckets.get(monthKey) ?? [];
      bucket.push(cell);
      monthBuckets.set(monthKey, bucket);
    });

    const monthBlocks: MonthBlock[] = [];
    monthBuckets.forEach((monthCells, monthKey) => {
      const weeks: Array<Array<CalendarDayCell | null>> = [];
      let currentWeek: Array<CalendarDayCell | null> = [null, null, null, null, null];
      let lastCol = -1;

      monthCells.forEach((cell) => {
        const dt = parseUtcDate(cell.date);
        const utcDay = dt ? dt.getUTCDay() : 1; // 1=Mon .. 5=Fri
        const col = Math.max(0, Math.min(4, utcDay === 0 || utcDay === 6 ? 4 : utcDay - 1));
        if (lastCol !== -1 && col <= lastCol) {
          weeks.push(currentWeek);
          currentWeek = [null, null, null, null, null];
        }
        currentWeek[col] = cell;
        lastCol = col;
      });
      if (currentWeek.some(Boolean)) {
        weeks.push(currentWeek);
      }
      monthBlocks.push({
        monthKey,
        monthLabel: `${monthKey.slice(0, 4)}年${Number(monthKey.slice(5, 7))}月`,
        weeks,
      });
    });

    let upDays = 0;
    let downDays = 0;
    let flatDays = 0;
    let constraintDays = 0;
    cells.forEach((cell) => {
      if (cell.dailyReturnPct > 0.005) upDays += 1;
      else if (cell.dailyReturnPct < -0.005) downDays += 1;
      else flatDays += 1;
      if (cell.hasConstraintFlag) constraintDays += 1;
    });

    return {
      dayMap: cellByDate,
      months: monthBlocks,
      stats: { total: cells.length, upDays, downDays, flatDays, constraintDays },
    };
  }, [run, analytics]);

  const activeCell = useMemo(() => {
    if (hoveredDate && dayMap.has(hoveredDate)) {
      return dayMap.get(hoveredDate) ?? null;
    }
    const curve = run.equity_curve ?? [];
    if (!curve.length) return null;
    return dayMap.get(curve[curve.length - 1].trade_date) ?? null;
  }, [hoveredDate, dayMap, run.equity_curve]);

  const modeMismatch = activePricingMode !== runPricingMode;

  return (
    <MagicCard className="p-4 sm:p-5 rounded-2xl mb-4" data-panel="backtest-returns-calendar">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <CalendarDays size={16} style={{ color: 'var(--accent)' }} />
            <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              每日收益热力日历 · Returns Calendar
            </h3>
            <span
              className="text-[11px] px-2 py-0.5 rounded-full font-medium tabular"
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--fg-secondary)',
              }}
            >
              {runPricingMode === 'hfq' ? '后复权 hfq' : '原始价 raw'} · {stats.total} 交易日
            </span>
          </div>
          <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
            消费真实回测逐日收益与 QDC 约束事实（{run.execution_constraint_model || 'valuation_only'}）；
            <span className="inline-flex items-center gap-1 mx-1 font-medium" style={{ color: 'var(--gold)' }}>
              <span
                className="inline-block w-2 h-2 rounded-full"
                style={{ background: 'var(--gold)' }}
              />
              金点角标
            </span>
            代表当日存在真实涨跌停 / ST / 停牌 / 除权或 T+1 约束。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2 text-xs tabular" style={{ color: 'var(--fg-secondary)' }}>
            <span style={{ color: 'var(--up)' }}>正收益 {stats.upDays} 日</span>
            <span>·</span>
            <span style={{ color: 'var(--down)' }}>负收益 {stats.downDays} 日</span>
            <span>·</span>
            <span style={{ color: 'var(--gold)' }}>约束日 {stats.constraintDays}</span>
          </div>
          {onPricingModeSelect && (
            <FluidTabs
              layoutId="returns-calendar-pricing-mode"
              ariaLabel="收益日历复权口径"
              size="sm"
              value={activePricingMode}
              onChange={(next) => onPricingModeSelect(next as 'hfq' | 'raw')}
              options={[
                { id: 'hfq', label: '后复权 hfq' },
                { id: 'raw', label: '原始价 raw' },
              ]}
            />
          )}
        </div>
      </div>

      {modeMismatch && (
        <div
          className="flex items-center gap-2 text-xs px-3 py-2 rounded-xl mb-3"
          style={{
            background: 'rgba(245, 158, 11, 0.10)',
            border: '1px solid rgba(245, 158, 11, 0.30)',
            color: 'var(--gold)',
          }}
        >
          <AlertTriangle size={14} className="shrink-0" />
          <span>
            {switchingPricingMode
              ? `正在以 ${activePricingMode} 口径重新计算回测并刷新日历…`
              : `当前已切换目标口径为 ${activePricingMode}，下方暂保留 ${runPricingMode} 实测结果（不伪造折算）；点击“执行新回测”可生成 ${activePricingMode} 对比。`}
          </span>
        </div>
      )}

      {months.length === 0 ? (
        <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
          当前回测无逐交易日收益序列。
        </p>
      ) : (
        <div className="grid gap-4" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))' }}>
          {months.map((month) => (
            <div
              key={month.monthKey}
              className="rounded-xl p-3"
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between mb-2">
                <strong className="text-xs font-semibold tabular" style={{ color: 'var(--fg-primary)' }}>
                  {month.monthLabel}
                </strong>
                <span className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  周一 → 周五
                </span>
              </div>
              <div className="grid grid-cols-5 gap-1.5 mb-1.5">
                {WEEKDAY_LABELS.map((day) => (
                  <div
                    key={day}
                    className="text-center text-[10px] font-medium"
                    style={{ color: 'var(--fg-muted)' }}
                  >
                    {day}
                  </div>
                ))}
              </div>
              <div className="grid gap-1.5">
                {month.weeks.map((week, weekIdx) => (
                  <div key={`${month.monthKey}-w${weekIdx}`} className="grid grid-cols-5 gap-1.5">
                    {week.map((cell, colIdx) => {
                      if (!cell) {
                        return (
                          <div
                            key={`${month.monthKey}-w${weekIdx}-empty-${colIdx}`}
                            className="h-11 rounded-lg opacity-25"
                            style={{ background: 'var(--surface-1-solid)' }}
                            aria-hidden="true"
                          />
                        );
                      }
                      const isSelected = activeCell?.date === cell.date;
                      const style = cellToneStyle(cell.dailyReturnPct, modeMismatch);
                      return (
                        <button
                          key={cell.date}
                          type="button"
                          onMouseEnter={() => setHoveredDate(cell.date)}
                          onFocus={() => setHoveredDate(cell.date)}
                          onClick={() => setHoveredDate(cell.date)}
                          data-calendar-date={cell.date}
                          className={cn(
                            'relative h-11 rounded-lg border flex flex-col items-center justify-center cursor-pointer transition-all duration-300 tabular',
                            isSelected && 'ring-2 ring-[var(--accent)] scale-[1.03]',
                          )}
                          style={style}
                          title={`${cell.date} | 策略 ${formatPct(cell.dailyReturnPct)} | 基准 ${formatPct(cell.benchmarkReturnPct)} | 超额 ${formatPct(cell.excessReturnPct)}`}
                        >
                          {cell.hasConstraintFlag && (
                            <span
                              className="absolute top-1 right-1 w-2 h-2 rounded-full"
                              style={{
                                background: 'var(--gold)',
                                boxShadow: '0 0 6px rgba(245, 158, 11, 0.75)',
                              }}
                              aria-label="存在交易约束或估值提醒"
                            />
                          )}
                          <span className="text-[10px] leading-none opacity-80">
                            {cell.dayOfMonth}
                          </span>
                          <span className="text-[11px] font-semibold leading-tight mt-0.5">
                            {cell.dailyReturnPct > 0 ? '+' : ''}
                            {cell.dailyReturnPct.toFixed(1)}%
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Live Day Hover Inspection Footer */}
      {activeCell && (
        <div
          className="mt-4 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs tabular"
          data-panel="returns-calendar-hover-detail"
          style={{
            background: 'var(--surface-2)',
            border: '1px solid var(--border-subtle)',
          }}
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <strong style={{ color: 'var(--fg-primary)' }}>{activeCell.date}</strong>
            <span>
              <span style={{ color: 'var(--fg-muted)' }}>组合日收益 </span>
              <strong
                style={{
                  color:
                    activeCell.dailyReturnPct > 0
                      ? 'var(--up)'
                      : activeCell.dailyReturnPct < 0
                        ? 'var(--down)'
                        : 'var(--fg-primary)',
                }}
              >
                {formatPct(activeCell.dailyReturnPct)}
              </strong>
            </span>
            <span>
              <span style={{ color: 'var(--fg-muted)' }}>净值 </span>
              <strong style={{ color: 'var(--fg-primary)' }}>
                {Number.isFinite(activeCell.portfolioValue) ? activeCell.portfolioValue.toFixed(4) : '-'}
              </strong>
            </span>
            <span>
              <span style={{ color: 'var(--fg-muted)' }}>基准({benchmarkCode}) </span>
              <strong style={{ color: 'var(--fg-secondary)' }}>
                {activeCell.benchmarkReturnPct !== null ? formatPct(activeCell.benchmarkReturnPct) : '未覆盖'}
              </strong>
            </span>
            <span>
              <span style={{ color: 'var(--fg-muted)' }}>当日超额 </span>
              <strong
                style={{
                  color:
                    activeCell.excessReturnPct === null
                      ? 'var(--fg-muted)'
                      : activeCell.excessReturnPct > 0
                        ? 'var(--up)'
                        : activeCell.excessReturnPct < 0
                          ? 'var(--down)'
                          : 'var(--fg-primary)',
                }}
              >
                {activeCell.excessReturnPct !== null ? formatPct(activeCell.excessReturnPct) : '基准缺失不计算'}
              </strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeCell.constraintEvents.length > 0 ? (
              activeCell.constraintEvents.slice(0, 3).map((ev, idx) => (
                <span
                  key={`${ev.stock_code}-${ev.constraint_type}-${idx}`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px]"
                  style={{
                    background: 'rgba(245, 158, 11, 0.14)',
                    border: '1px solid rgba(245, 158, 11, 0.35)',
                    color: 'var(--gold)',
                  }}
                >
                  <ShieldAlert size={11} />
                  {ev.stock_code} · {constraintTypeLabel(ev.constraint_type)}
                </span>
              ))
            ) : activeCell.staleMarkCount > 0 || activeCell.qualityStatus === 'partial' ? (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px]"
                style={{
                  background: 'rgba(245, 158, 11, 0.14)',
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                  color: 'var(--gold)',
                }}
              >
                <ShieldAlert size={11} />
                停牌沿用前收 {activeCell.staleMarkCount} 只（partial）
              </span>
            ) : (
              <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                当日无涨跌停/ST/停牌约束事件
              </span>
            )}
          </div>
        </div>
      )}
    </MagicCard>
  );
}
