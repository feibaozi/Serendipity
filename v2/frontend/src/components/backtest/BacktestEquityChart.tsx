import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  createChart,
  type AreaData,
  type IChartApi,
  type LineData,
  type Time,
} from 'lightweight-charts';
import { useTheme } from '../../features/theme/ThemeProvider';
import { MagicCard } from '../ui';

export interface BacktestEquityPoint {
  trade_date: string;
  portfolio_value: number;
  daily_return_pct?: number;
}

export interface BacktestBenchmarkPoint {
  trade_date: string;
  benchmark_value?: number | null;
  benchmark_nav?: number | null;
  close?: number | null;
}

export interface BacktestEquityChartProps {
  points: BacktestEquityPoint[];
  benchmarkPoints?: BacktestBenchmarkPoint[];
  benchmarkLabel?: string;
  pricingMode?: string;
  rebalanceFrequency?: string;
}

interface HoverReadout {
  date: string;
  strategyNav: number;
  benchmarkNav: number | null;
  drawdownPct: number;
}

export default function BacktestEquityChart({
  points,
  benchmarkPoints = [],
  benchmarkLabel = '000300.XSHG',
  pricingMode = 'hfq',
  rebalanceFrequency = 'buy_and_hold',
}: BacktestEquityChartProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hover, setHover] = useState<HoverReadout | null>(null);

  const normalized = useMemo(() => {
    const benchByDate = new Map<string, number>();
    let baseBench: number | null = null;
    for (const bp of benchmarkPoints) {
      const raw = bp.benchmark_nav ?? bp.benchmark_value ?? bp.close;
      const val = Number(raw);
      if (!Number.isFinite(val) || val <= 0) continue;
      if (baseBench === null) baseBench = val;
      benchByDate.set(bp.trade_date.slice(0, 10), val / baseBench);
    }

    let peak = 0;
    const strategyLine: LineData<Time>[] = [];
    const benchmarkLine: LineData<Time>[] = [];
    const drawdownArea: AreaData<Time>[] = [];
    const lookup = new Map<string, HoverReadout>();

    for (const pt of points) {
      const date = pt.trade_date.slice(0, 10);
      const nav = Number(pt.portfolio_value);
      if (!Number.isFinite(nav)) continue;
      if (nav > peak) peak = nav;
      const ddPct = peak > 0 ? ((nav - peak) / peak) * 100 : 0;
      const bNav = benchByDate.get(date) ?? null;

      strategyLine.push({ time: date as Time, value: Number(nav.toFixed(4)) });
      if (bNav !== null) {
        benchmarkLine.push({ time: date as Time, value: Number(bNav.toFixed(4)) });
      }
      drawdownArea.push({ time: date as Time, value: Number(ddPct.toFixed(2)) });
      lookup.set(date, { date, strategyNav: nav, benchmarkNav: bNav, drawdownPct: ddPct });
    }
    return { strategyLine, benchmarkLine, drawdownArea, lookup };
  }, [points, benchmarkPoints]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !normalized.strategyLine.length) return;

    const chart = createChart(el, {
      width: el.clientWidth || 680,
      height: 310,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: isDark ? '#94a3b8' : '#475569',
        fontFamily: 'var(--font-mono, ui-monospace, monospace)',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: isDark ? 'rgba(148, 163, 184, 0.1)' : 'rgba(15, 23, 42, 0.08)' },
        horzLines: { color: isDark ? 'rgba(148, 163, 184, 0.1)' : 'rgba(15, 23, 42, 0.08)' },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: {
        borderColor: isDark ? 'rgba(148, 163, 184, 0.2)' : 'rgba(15, 23, 42, 0.16)',
        scaleMargins: { top: 0.08, bottom: 0.34 },
      },
      leftPriceScale: {
        visible: true,
        borderColor: isDark ? 'rgba(148, 163, 184, 0.18)' : 'rgba(15, 23, 42, 0.14)',
        scaleMargins: { top: 0.72, bottom: 0.04 },
      },
      timeScale: {
        borderColor: isDark ? 'rgba(148, 163, 184, 0.2)' : 'rgba(15, 23, 42, 0.16)',
        timeVisible: false,
      },
    });
    chartRef.current = chart;

    const strategySeries = chart.addSeries(LineSeries, {
      color: isDark ? '#2dd4bf' : '#0f766e',
      lineWidth: 2,
      priceScaleId: 'right',
      title: '策略净值',
    });
    strategySeries.setData(normalized.strategyLine);

    if (normalized.benchmarkLine.length > 0) {
      const benchSeries = chart.addSeries(LineSeries, {
        color: isDark ? '#f59e0b' : '#b45309',
        lineWidth: 2,
        lineStyle: 2,
        priceScaleId: 'right',
        title: benchmarkLabel,
      });
      benchSeries.setData(normalized.benchmarkLine);
    }

    const ddSeries = chart.addSeries(AreaSeries, {
      priceScaleId: 'left',
      lineColor: isDark ? 'rgba(244, 63, 94, 0.8)' : 'rgba(220, 38, 38, 0.8)',
      topColor: isDark ? 'rgba(244, 63, 94, 0.04)' : 'rgba(220, 38, 38, 0.05)',
      bottomColor: isDark ? 'rgba(244, 63, 94, 0.28)' : 'rgba(220, 38, 38, 0.22)',
      lineWidth: 1,
      title: '回撤%',
    });
    ddSeries.setData(normalized.drawdownArea);

    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHover(null);
        return;
      }
      const key = String(param.time);
      setHover(normalized.lookup.get(key) ?? null);
    });

    const ro = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) {
        chart.applyOptions({ width: entry.contentRect.width });
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [normalized, isDark, benchmarkLabel]);

  if (!points.length) {
    return <p className="muted">暂无净值曲线点。</p>;
  }

  const lastPoint = normalized.lookup.get(points[points.length - 1].trade_date.slice(0, 10)) ?? null;
  const active = hover ?? lastPoint;

  const rbLabel =
    rebalanceFrequency === 'weekly'
      ? '每周等权再平衡'
      : rebalanceFrequency === 'monthly'
        ? '每月等权再平衡'
        : '买入持有';

  return (
    <MagicCard className="rounded-2xl p-4 space-y-2.5" data-panel="backtest-equity-chart">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
            策略净值 · 基准 · 动态回撤（三合一交互图）
          </strong>
          <span
            className="px-2 py-0.5 rounded-full text-[11px] font-semibold"
            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
          >
            {pricingMode === 'raw' ? 'raw 不复权' : 'hfq 后复权'} · {rbLabel}
          </span>
        </div>
        {active && (
          <div className="flex flex-wrap items-center gap-3 font-mono tabular text-[11.5px]">
            <span style={{ color: 'var(--fg-muted)' }}>{active.date}</span>
            <span style={{ color: 'var(--accent)' }}>
              策略 {active.strategyNav.toFixed(4)}
            </span>
            {active.benchmarkNav !== null && (
              <span style={{ color: 'var(--gold)' }}>
                基准({benchmarkLabel}) {active.benchmarkNav.toFixed(4)}
              </span>
            )}
            <span style={{ color: 'var(--up)' }}>
              回撤 {active.drawdownPct.toFixed(2)}%
            </span>
          </div>
        )}
      </div>
      <div ref={containerRef} className="w-full" style={{ height: 310 }} aria-label="策略净值与回撤交互图" />
    </MagicCard>
  );
}
