import { useEffect, useRef } from 'react';
import type { EChartsType } from 'echarts/core';
import type { ChartRuntime, EChartsCoreOption } from './chartRuntimeTypes';

export function useECharts(
  runtime: ChartRuntime,
  option: EChartsCoreOption | null | undefined,
  renderer: 'canvas' | 'svg' = 'canvas',
) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<EChartsType | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;

    const chart = runtime.init(container, undefined, renderer === 'svg'
      ? { renderer: 'svg' }
      : { renderer: 'canvas', useDirtyRect: false });
    chartRef.current = chart;

    let resizeFrame: number | null = null;
    const resize = () => {
      if (resizeFrame !== null) window.cancelAnimationFrame(resizeFrame);
      resizeFrame = window.requestAnimationFrame(() => {
        resizeFrame = null;
        if (!chart.isDisposed()) chart.resize();
      });
    };
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(resize);
    observer?.observe(container);
    window.addEventListener('resize', resize, { passive: true });
    resize();

    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', resize);
      if (resizeFrame !== null) window.cancelAnimationFrame(resizeFrame);
      chart.dispose();
      chartRef.current = null;
    };
  }, [runtime, renderer]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !option || chart.isDisposed()) return;
    chart.setOption(option, { notMerge: true, lazyUpdate: true });
  }, [option]);

  return containerRef;
}
