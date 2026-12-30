import { useEffect, useMemo, useRef } from 'react';
import * as echarts from 'echarts';
import type { StockContributionItem } from '../../api/backtests';
import { useTheme } from '../../features/theme/ThemeProvider';
import { ProChartFrame, PRO_MONO_FONT, getProChartPalette, prefersReducedMotion } from '../charts/pro';

export interface StockContributionChartProps {
  items: StockContributionItem[];
  onPickStock?: (stockCode: string) => void;
}

export default function StockContributionChart({
  items,
  onPickStock,
}: StockContributionChartProps) {
  const { theme } = useTheme();
  const isDark = theme !== 'light';
  const chartDivRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  const sorted = useMemo(() => {
    const copy = [...items].sort((a, b) => b.contribution_pct - a.contribution_pct);
    return copy.slice(0, 20);
  }, [items]);

  // ECharts horizontal bar puts index 0 at bottom, so reverse to display highest contributor at top
  const displayRows = useMemo(() => [...sorted].reverse(), [sorted]);

  useEffect(() => {
    const el = chartDivRef.current;
    if (!el || displayRows.length === 0) return undefined;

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

    const labels = displayRows.map((item) => {
      const code6 = item.stock_code.split('.')[0];
      return item.canonical_name ? `${item.canonical_name} (${code6})` : code6;
    });

    const dataPoints = displayRows.map((item) => ({
      value: Number(item.contribution_pct.toFixed(2)),
      stockCode: item.stock_code.split('.')[0],
      weightPct: Number((item.weight * 100).toFixed(1)),
      returnPct: Number(item.return_pct.toFixed(2)),
      mddPct: item.stock_max_drawdown_pct != null ? Number(item.stock_max_drawdown_pct.toFixed(2)) : null,
      itemStyle: {
        color: item.contribution_pct >= 0 ? pal.up : pal.down,
        borderRadius: item.contribution_pct >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4],
      },
    }));

    chart.setOption(
      {
        animation: !reduced,
        backgroundColor: 'transparent',
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          backgroundColor: pal.tooltipBg,
          borderColor: pal.tooltipBorder,
          textStyle: { color: pal.textPrimary, fontFamily: PRO_MONO_FONT, fontSize: 11 },
          formatter: (params: unknown) => {
            const arr = Array.isArray(params) ? params : [params];
            const first = arr[0] as { name?: string; data?: typeof dataPoints[number] } | undefined;
            if (!first?.data) return '';
            const d = first.data;
            const sign = d.value > 0 ? '+' : '';
            const rSign = d.returnPct > 0 ? '+' : '';
            const mddStr = d.mddPct != null ? `${d.mddPct.toFixed(2)}%` : '—';
            return [
              `<div style="font-weight:700;margin-bottom:4px">${first.name ?? ''}</div>`,
              `<div>收益贡献：<b>${sign}${d.value.toFixed(2)} pp</b></div>`,
              `<div>个股涨跌：${rSign}${d.returnPct.toFixed(2)}%</div>`,
              `<div>初始权重：${d.weightPct.toFixed(1)}%</div>`,
              `<div>个股回撤：${mddStr}</div>`,
            ].join('');
          },
        },
        grid: {
          top: 12,
          bottom: 26,
          left: 148,
          right: 64,
          containLabel: false,
        },
        xAxis: {
          type: 'value',
          axisLabel: {
            color: pal.textMuted,
            fontFamily: PRO_MONO_FONT,
            fontSize: 11,
            formatter: '{value}pp',
          },
          splitLine: { lineStyle: { color: pal.gridLine } },
        },
        yAxis: {
          type: 'category',
          data: labels,
          axisLine: { lineStyle: { color: pal.zeroLine } },
          axisTick: { show: false },
          axisLabel: {
            color: pal.textPrimary,
            fontSize: 11,
            width: 136,
            overflow: 'truncate',
          },
        },
        series: [
          {
            name: '收益贡献 (pp)',
            type: 'bar',
            barMaxWidth: 18,
            data: dataPoints,
            label: {
              show: true,
              position: 'outside',
              fontFamily: PRO_MONO_FONT,
              fontSize: 10,
              color: pal.textPrimary,
              formatter: (p: { value?: unknown }) => {
                const v = Number(p.value);
                if (!Number.isFinite(v)) return '';
                return `${v > 0 ? '+' : ''}${v.toFixed(2)}pp`;
              },
            },
          },
        ],
      },
      true,
    );

    const handleClick = (params: { data?: { stockCode?: string } }) => {
      const code = params.data?.stockCode;
      if (code && onPickStock) {
        onPickStock(code);
      }
    };
    chart.off('click');
    chart.on('click', handleClick as (params: unknown) => void);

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
  }, [displayRows, isDark, onPickStock]);

  useEffect(
    () => () => {
      if (instanceRef.current && !instanceRef.current.isDisposed()) {
        instanceRef.current.dispose();
      }
      instanceRef.current = null;
    },
    [],
  );

  if (displayRows.length === 0) {
    return null;
  }

  const dynamicHeight = Math.max(220, Math.min(540, displayRows.length * 28 + 46));

  return (
    <ProChartFrame
      title="单票收益贡献拆解（百分点 pp）"
      subtitle="按权重 × 个股区间涨跌排序 · 点击柱条直达 04 个股尽调"
      exportFilename="stock-contribution-breakdown"
      getEChartsInstance={() => instanceRef.current}
      testId="stock-contribution-svg-chart"
    >
      {({ isFullscreen }) => (
        <div
          ref={chartDivRef}
          style={{
            width: '100%',
            height: isFullscreen ? Math.max(460, dynamicHeight) : dynamicHeight,
          }}
        />
      )}
    </ProChartFrame>
  );
}
