import { useState } from 'react';
import type { DailyBriefMarketBreadth } from '../../api/client';
import { useTheme } from '../../features/theme/ThemeProvider';
import { MagicCard, NumberTicker } from '../ui';

interface BreadthDistributionCardProps {
  breadth: DailyBriefMarketBreadth | null | undefined;
  tradeDate: string;
}

interface StructureBar {
  id: string;
  label: string;
  count: number;
  color: string;
  hint: string;
}

export function BreadthDistributionCard({ breadth, tradeDate }: BreadthDistributionCardProps) {
  const { reducedMotion } = useTheme();
  const [hoveredBar, setHoveredBar] = useState<string | null>(null);

  const upCount = breadth?.up_count != null && Number.isFinite(Number(breadth.up_count)) ? Number(breadth.up_count) : null;
  const downCount = breadth?.down_count != null && Number.isFinite(Number(breadth.down_count)) ? Number(breadth.down_count) : null;
  const limitUp = breadth?.limit_up_count != null && Number.isFinite(Number(breadth.limit_up_count)) ? Number(breadth.limit_up_count) : null;
  const limitDown = breadth?.limit_down_count != null && Number.isFinite(Number(breadth.limit_down_count)) ? Number(breadth.limit_down_count) : null;
  const brokenBoard = breadth?.broken_board_count != null && Number.isFinite(Number(breadth.broken_board_count)) ? Number(breadth.broken_board_count) : null;
  const totalCount = breadth?.total_stock_count != null && Number.isFinite(Number(breadth.total_stock_count)) ? Number(breadth.total_stock_count) : null;

  const hasData = breadth != null && upCount != null && downCount != null;
  const flatCount =
    hasData && totalCount != null && totalCount >= upCount + downCount
      ? totalCount - upCount - downCount
      : null;

  const observedSum = hasData ? (totalCount && totalCount > 0 ? totalCount : upCount + downCount) : 0;
  const upPct = observedSum > 0 && upCount != null ? (upCount / observedSum) * 100 : 0;
  const downPct = observedSum > 0 && downCount != null ? (downCount / observedSum) * 100 : 0;
  const flatPct = Math.max(0, 100 - upPct - downPct);

  const bars: StructureBar[] = [];
  if (hasData) {
    if (limitDown != null) {
      bars.push({
        id: 'limit-down',
        label: '跌停',
        count: limitDown,
        color: 'var(--down-strong)',
        hint: '真实跌停家数（stock_limit_status）',
      });
    }
    bars.push({
      id: 'down-other',
      label: '非跌停下跌',
      count: Math.max(0, downCount - (limitDown ?? 0)),
      color: 'var(--down)',
      hint: '下跌家数扣除跌停家数',
    });
    if (flatCount != null) {
      bars.push({
        id: 'flat',
        label: '平盘/其他',
        count: flatCount,
        color: 'var(--fg-muted)',
        hint: '总截面扣除涨跌家数',
      });
    }
    bars.push({
      id: 'up-other',
      label: '非涨停上涨',
      count: Math.max(0, upCount - (limitUp ?? 0)),
      color: 'var(--up)',
      hint: '上涨家数扣除涨停家数',
    });
    if (limitUp != null) {
      bars.push({
        id: 'limit-up',
        label: '涨停',
        count: limitUp,
        color: 'var(--up-strong)',
        hint: '真实涨停家数（stock_limit_status）',
      });
    }
  }

  const maxBarCount = bars.reduce((acc, item) => Math.max(acc, item.count), 1);
  const activeBar = bars.find((b) => b.id === hoveredBar) ?? null;

  return (
    <MagicCard className="p-5 flex flex-col justify-between gap-4 lg:col-span-5">
      <div className="flex items-start justify-between gap-2 flex-wrap">
        <div>
          <div className="text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
            全市场 A 股宽度与真实结构分布
            {totalCount != null ? `（${totalCount.toLocaleString('zh-CN')} 股截面）` : ''}
          </div>
          {hasData ? (
            <div className="flex items-baseline flex-wrap gap-2.5 mt-1 tabular">
              <span className="text-xl font-black" style={{ color: 'var(--up)' }}>
                <NumberTicker value={upCount} suffix=" 涨" />
              </span>
              <span className="text-base font-bold" style={{ color: 'var(--down)' }}>
                <NumberTicker value={downCount} suffix=" 跌" />
              </span>
              <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                涨停 {limitUp != null ? limitUp.toLocaleString('zh-CN') : '-'} · 跌停{' '}
                {limitDown != null ? limitDown.toLocaleString('zh-CN') : '-'} · 炸板{' '}
                {brokenBoard != null ? brokenBoard.toLocaleString('zh-CN') : '-'}
              </span>
            </div>
          ) : (
            <div className="text-sm font-bold mt-1" style={{ color: 'var(--fg-secondary)' }}>
              当前日期无全市场宽度截面
            </div>
          )}
        </div>
        <span
          className="text-xs font-mono px-2 py-0.5 rounded-md border"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--fg-muted)',
          }}
        >
          ADR-02 零假分档
        </span>
      </div>

      {hasData ? (
        <>
          {/* Proportional Breadth Ratio Bar */}
          <div className="space-y-1.5">
            <div
              className="h-2.5 w-full rounded-full overflow-hidden flex"
              style={{ background: 'var(--surface-2-solid)' }}
              aria-label="涨跌家数比例条"
            >
              <div
                style={{
                  width: `${upPct.toFixed(2)}%`,
                  background: 'var(--up-strong)',
                  transition: reducedMotion ? 'none' : 'width 0.6s var(--ease-spring)',
                }}
              />
              {flatPct > 0.1 && (
                <div
                  style={{
                    width: `${flatPct.toFixed(2)}%`,
                    background: 'var(--fg-muted)',
                    opacity: 0.45,
                    transition: reducedMotion ? 'none' : 'width 0.6s var(--ease-spring)',
                  }}
                />
              )}
              <div
                style={{
                  width: `${downPct.toFixed(2)}%`,
                  background: 'var(--down-strong)',
                  transition: reducedMotion ? 'none' : 'width 0.6s var(--ease-spring)',
                }}
              />
            </div>
            <div className="flex justify-between text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
              <span style={{ color: 'var(--up)' }}>上涨占比 {upPct.toFixed(1)}%</span>
              {flatCount != null && <span>平盘/其他 {flatCount.toLocaleString('zh-CN')}</span>}
              <span style={{ color: 'var(--down)' }}>下跌占比 {downPct.toFixed(1)}%</span>
            </div>
          </div>

          {/* Honest 5-bucket real structural bar chart */}
          <div className="space-y-2">
            <div className="h-24 flex items-end justify-between gap-2 pt-3">
              {bars.map((bar) => {
                const heightPct = bar.count === 0 ? 4 : Math.max(10, (bar.count / maxBarCount) * 100);
                const isActive = hoveredBar === bar.id;
                return (
                  <button
                    key={bar.id}
                    type="button"
                    onMouseEnter={() => setHoveredBar(bar.id)}
                    onMouseLeave={() => setHoveredBar(null)}
                    onFocus={() => setHoveredBar(bar.id)}
                    onBlur={() => setHoveredBar(null)}
                    className="flex-1 h-full flex flex-col items-center justify-end gap-1 border-0 bg-transparent p-0"
                    style={{ background: 'transparent', border: 'none' }}
                    title={`${bar.label}：${bar.count.toLocaleString('zh-CN')} 家（${bar.hint}）`}
                  >
                    <span
                      className="text-xs font-mono font-bold tabular"
                      style={{ color: isActive ? 'var(--fg-primary)' : 'var(--fg-muted)' }}
                    >
                      {bar.count.toLocaleString('zh-CN')}
                    </span>
                    <div
                      className="w-full rounded-t-md"
                      style={{
                        height: `${heightPct.toFixed(1)}%`,
                        background: bar.color,
                        opacity: isActive ? 1 : 0.82,
                        transition: reducedMotion
                          ? 'none'
                          : 'height 0.55s var(--ease-spring), opacity 0.2s ease',
                      }}
                    />
                  </button>
                );
              })}
            </div>
            <div className="grid gap-2 text-center text-xs" style={{ gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))`, color: 'var(--fg-muted)' }}>
              {bars.map((bar) => (
                <span key={bar.id} className="truncate font-medium">
                  {bar.label}
                </span>
              ))}
            </div>
          </div>

          <div
            className="surface-2-card rounded-xl px-3 py-1.5 flex items-center justify-between gap-2 text-xs tabular"
            style={{ color: 'var(--fg-muted)' }}
          >
            <span>
              {activeBar
                ? `${activeBar.label}：${activeBar.count.toLocaleString('zh-CN')} 家（${observedSum > 0 ? ((activeBar.count / observedSum) * 100).toFixed(1) : '0.0'}%）· ${activeBar.hint}`
                : `来源 ${breadth?.source_id || 'qdc_market.sqlite'} · 炸板 ${brokenBoard != null ? brokenBoard.toLocaleString('zh-CN') : '-'} 家`}
            </span>
          </div>
        </>
      ) : (
        <div
          className="surface-2-card rounded-xl p-4 text-xs leading-relaxed"
          style={{ color: 'var(--fg-muted)' }}
          role="status"
        >
          日期 <strong className="tabular">{tradeDate || '-'}</strong> 未观测到全市场宽度截面（可能超出 QDC 已发布日期窗口或为非交易日）。依据 ADR-02 诚实降级，不以 0 或其他日期数据填充。
        </div>
      )}
    </MagicCard>
  );
}
