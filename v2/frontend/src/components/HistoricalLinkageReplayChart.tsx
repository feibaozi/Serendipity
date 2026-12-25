import { useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import type { EChartsCoreOption } from './charts/chartRuntimeTypes';
import { useECharts } from './charts/useECharts';
import { ProChartFrame } from './charts/pro';
import type { HistoricalScoringLinkageReplay } from '../api/client';

echarts.use([BarChart, LineChart, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

const axisText = '#687987';
const gridLine = '#e6eef2';

function optionForSeries(series: HistoricalScoringLinkageReplay['theme_series'][number]): EChartsCoreOption {
  const points = series.points;
  return {
    animation: false,
    grid: [{ left: 48, right: 52, top: 32, bottom: 48 }],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
      { type: 'slider', xAxisIndex: [0], height: 14, bottom: 4, start: 0, end: 100 },
    ],
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      formatter: (params: unknown) => {
        const rows = Array.isArray(params) ? params as Array<{ axisValue?: string; seriesName?: string; value?: unknown }> : [];
        const date = rows[0]?.axisValue || '';
        const point = points.find((item) => item.trade_date === date);
        if (!point) return String(date);
        const actions = Object.entries(point.action_counts ?? {}).map(([key, value]) => `${key} ${value}`).join('、') || '无';
        return [
          `<strong>${date}</strong>`,
          `题材评分：${point.theme_score ?? '-'}`,
          `阶段：${point.stage_label || '-'} / ${point.stage_score ?? '-'}`,
          `产业链机会：${point.chain_score ?? '-'}`,
          `动作信号：${point.signal_count ?? 0}（${actions}）`,
          `质量：${point.status || '-'}`,
        ].join('<br/>');
      },
    },
    legend: { top: 0, textStyle: { color: axisText } },
    xAxis: {
      type: 'category',
      data: points.map((point) => point.trade_date),
      axisLabel: { color: axisText, hideOverlap: true },
      axisLine: { lineStyle: { color: gridLine } },
    },
    yAxis: [
      {
        type: 'value',
        min: 0,
        max: 100,
        name: '评分',
        nameTextStyle: { color: axisText },
        axisLabel: { color: axisText },
        splitLine: { lineStyle: { color: gridLine } },
      },
      {
        type: 'value',
        min: 0,
        name: '信号数',
        nameTextStyle: { color: axisText },
        axisLabel: { color: axisText },
        splitLine: { show: false },
      },
    ],
    series: [
      { name: '题材评分', type: 'line', data: points.map((point) => point.theme_score ?? null), showSymbol: points.length <= 12, connectNulls: false, smooth: 0.16, lineStyle: { color: '#2f6f9f', width: 2.2 } },
      { name: '阶段分', type: 'line', data: points.map((point) => point.stage_score ?? null), showSymbol: points.length <= 12, connectNulls: false, smooth: 0.16, lineStyle: { color: '#7c5cc4', width: 1.8 } },
      { name: '产业链机会', type: 'line', data: points.map((point) => point.chain_score ?? null), showSymbol: points.length <= 12, connectNulls: false, smooth: 0.16, lineStyle: { color: '#258b70', width: 1.8 } },
      { name: '动作信号数', type: 'bar', yAxisIndex: 1, data: points.map((point) => point.signal_count ?? 0), barMaxWidth: 18, itemStyle: { color: 'rgba(193,139,22,0.42)' } },
    ],
  };
}

export function HistoricalLinkageReplayChart({ replay }: { replay: HistoricalScoringLinkageReplay }) {
  const availableSeries = replay.theme_series;
  const [themeId, setThemeId] = useState(availableSeries[0]?.theme_id || '');
  const selected = availableSeries.find((item) => item.theme_id === themeId) || availableSeries[0];
  const option = useMemo(() => (selected ? optionForSeries(selected) : null), [selected]);
  const containerRef = useECharts(echarts, option, 'svg');

  if (!selected) return null;
  return (
    <div className='historical-linkage-replay-chart'>
      <div className='historical-linkage-replay-chart-head'>
        <strong>题材评分联动趋势</strong>
        <select aria-label='选择回放题材' value={selected.theme_id} onChange={(event) => setThemeId(event.target.value)}>
          {availableSeries.map((item) => <option key={item.theme_id} value={item.theme_id}>{item.theme_name || item.theme_id}</option>)}
        </select>
      </div>
      <ProChartFrame
        title={`题材评分联动趋势 · ${selected.theme_name || selected.theme_id}`}
        exportFilename={`linkage_replay_${selected.theme_id}`}
        getEChartsInstance={() => {
          const el = containerRef.current;
          return el ? (echarts.getInstanceByDom(el) as unknown as import('echarts').ECharts | null) : null;
        }}
      >
        {({ isFullscreen }) => (
          <div
            ref={containerRef}
            className='historical-linkage-replay-echart'
            style={isFullscreen ? { height: Math.max(480, window.innerHeight - 150) } : undefined}
          />
        )}
      </ProChartFrame>
      <small className='muted'>有效日期才进入曲线；阻断日期保留在上方日级状态中，不用缺失数据连接曲线。</small>
    </div>
  );
}
