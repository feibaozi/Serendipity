import { useEffect, useMemo, useRef } from 'react';
import * as echarts from 'echarts';
import { useTheme } from '../../features/theme/ThemeProvider';
import { ProChartFrame, PRO_MONO_FONT, getProChartPalette, prefersReducedMotion } from '../charts/pro';

export interface ScenarioEquityPoint {
  trade_date: string;
  portfolio_value: number;
  daily_return_pct?: number;
}

export interface ScenarioBenchmarkPoint {
  trade_date: string;
  benchmark_value?: number | null;
  benchmark_nav?: number | null;
  close?: number | null;
}

export interface ScenarioEquitySvgChartProps {
  points: ScenarioEquityPoint[];
  benchmarkPoints?: ScenarioBenchmarkPoint[];
  benchmarkLabel?: string;
  pricingMode?: string;
  weightModeLabel?: string;
}

export default function ScenarioEquitySvgChart({
  points,
  benchmarkPoints = [],
  benchmarkLabel = '000300.XSHG',
  pricingMode = 'hfq',
  weightModeLabel = '等权',
}: ScenarioEquitySvgChartProps) {
  const { theme } = useTheme();
  const isDark = theme !== 'light';
  const chartDivRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  const seriesData = useMemo(() => {
    const benchByDate = new Map<string, number>();
    let baseBench: number | null = null;
    for (const bp of benchmarkPoints) {
      const raw = bp.benchmark_nav ?? bp.benchmark_value ?? bp.close;
      const val = Number(raw);
      if (!Number.isFinite(val) || val <= 0) continue;
      if (baseBench === null) baseBench = val;
      benchByDate.set(bp.trade_date.slice(0, 10), val / baseBench);
    }

    const dates: string[] = [];
    const portfolioRet: number[] = [];
    const benchmarkRet: Array<number | null> = [];
    const drawdown: number[] = [];
    let peak = 1.0;

    for (const pt of points) {
      const d = pt.trade_date.slice(0, 10);
      const nav = Number(pt.portfolio_value);
      if (!Number.isFinite(nav)) continue;
      if (nav > peak) peak = nav;
      const ddPct = peak > 0 ? ((nav - peak) / peak) * 100 : 0;
      const bNav = benchByDate.get(d);
      dates.push(d);
      portfolioRet.push(Number(((nav - 1.0) * 100).toFixed(2)));
      benchmarkRet.push(bNav != null ? Number(((bNav - 1.0) * 100).toFixed(2)) : null);
      drawdown.push(Number(ddPct.toFixed(2)));
    }

    const hasBenchmark = benchmarkRet.some((v) => v !== null);
    return { dates, portfolioRet, benchmarkRet, drawdown, hasBenchmark };
  }, [points, benchmarkPoints]);

  useEffect(() => {
    const el = chartDivRef.current;
    if (!el || seriesData.dates.length === 0) return undefined;

    if (instanceRef.current && (instanceRef.current.isDisposed() || instanceRef.current.getDom() !== el)) {
      instanceRef.current.dispose();
      instanceRef.current = null;
    }
    if (!instanceRef.current) {
      instanceRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = instanceRef.current;
    const pal = getProChartPalette(isDark);
    const reduced = prefersReducedMotion();

    const series: echarts.SeriesOption[] = [
      {
        name: '组合累计收益 (%)',
        type: 'line',
        data: seriesData.portfolioRet,
        showSymbol: seriesData.dates.length <= 15,
        symbolSize: 5,
        smooth: false,
        lineStyle: { color: pal.up, width: 2.2 },
        itemStyle: { color: pal.up },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: pal.upSoft },
            { offset: 1, color: 'rgba(0,0,0,0)' },
          ]),
        },
      },
    ];

    if (seriesData.hasBenchmark) {
      series.push({
        name: `基准 ${benchmarkLabel} (%)`,
        type: 'line',
        data: seriesData.benchmarkRet,
        showSymbol: false,
        smooth: false,
        lineStyle: { color: pal.accent, width: 1.8, type: 'dashed' },
        itemStyle: { color: pal.accent },
      });
    }

    series.push({
      name: '动态回撤 (%)',
      type: 'line',
      yAxisIndex: 1,
      data: seriesData.drawdown,
      showSymbol: false,
      lineStyle: { color: pal.down, width: 1.2 },
      itemStyle: { color: pal.down },
      areaStyle: { color: pal.downSoft },
    });

    chart.setOption(
      {
        animation: !reduced,
        backgroundColor: 'transparent',
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'cross', lineStyle: { color: pal.crosshair } },
          backgroundColor: pal.tooltipBg,
          borderColor: pal.tooltipBorder,
          textStyle: { color: pal.textPrimary, fontFamily: PRO_MONO_FONT, fontSize: 11 },
        },
        legend: {
          top: 4,
          left: 8,
          textStyle: { color: pal.textMuted, fontSize: 11 },
          itemWidth: 14,
          itemHeight: 8,
        },
        grid: {
          top: 38,
          bottom: 28,
          left: 54,
          right: 54,
        },
        xAxis: {
          type: 'category',
          data: seriesData.dates,
          boundaryGap: false,
          axisLine: { lineStyle: { color: pal.border } },
          axisLabel: { color: pal.textMuted, fontFamily: PRO_MONO_FONT, fontSize: 10 },
        },
        yAxis: [
          {
            type: 'value',
            name: '累计收益%',
            nameTextStyle: { color: pal.textMuted, fontSize: 10 },
            axisLabel: {
              color: pal.textMuted,
              fontFamily: PRO_MONO_FONT,
              fontSize: 10,
              formatter: '{value}%',
            },
            splitLine: { lineStyle: { color: pal.gridLine } },
          },
          {
            type: 'value',
            name: '回撤%',
            max: 0,
            nameTextStyle: { color: pal.textMuted, fontSize: 10 },
            axisLabel: {
              color: pal.textMuted,
              fontFamily: PRO_MONO_FONT,
              fontSize: 10,
              formatter: '{value}%',
            },
            splitLine: { show: false },
          },
        ],
        series,
      },
      true,
    );

    const observer =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver(() => {
            if (!chart.isDisposed()) chart.resize();
          });
    observer?.observe(el);

    return () => {
      observer?.disconnect();
    };
  }, [seriesData, benchmarkLabel, isDark]);

  useEffect(
    () => () => {
      if (instanceRef.current && !instanceRef.current.isDisposed()) {
        instanceRef.current.dispose();
      }
      instanceRef.current = null;
    },
    [],
  );

  if (seriesData.dates.length === 0) {
    return null;
  }

  return (
    <ProChartFrame
      title="组合累计收益 vs 基准与动态回撤（SVG）"
      subtitle={`基准 ${benchmarkLabel} · 复权 ${pricingMode === 'raw' ? '原始价' : '后复权'} · 权重 ${weightModeLabel}`}
      exportFilename="investment-validation-equity-curve"
      getEChartsInstance={() => instanceRef.current}
      testId="scenario-equity-svg-chart"
    >
      {({ isFullscreen }) => (
        <div
          ref={chartDivRef}
          style={{
            width: '100%',
            height: isFullscreen ? 480 : 300,
          }}
        />
      )}
    </ProChartFrame>
  );
}
