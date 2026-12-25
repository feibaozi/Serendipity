/**
 * QuantProSvgChart — Unified ECharts SVGRenderer + ProChartFrame Wrapper for 05 Quant Studio (SOP Wave 4 · Package V7).
 *
 * - Strictly 100% ECharts SVGRenderer (`renderer: 'svg'`, 0 `<canvas>`) + ResizeObserver.
 * - Injects `createProEChartsOption` (crosshair `cross`, tabular-nums tooltip, optional `inside+slider` dataZoom).
 * - Wraps inside `<ProChartFrame />` (Reset View, Fullscreen Reader Modal, Export 2x PNG & Vector SVG).
 */
import { useMemo } from 'react';
import * as echarts from 'echarts';
import { useECharts } from '../../components/charts/useECharts';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';
import { useTheme } from '../theme/ThemeProvider';

export interface QuantProSvgChartProps {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
  title?: string;
  marginTop?: number;
  enableZoom?: boolean;
}

function isHeatmapOption(opt: echarts.EChartsOption | null): boolean {
  if (!opt?.series) return false;
  const arr = Array.isArray(opt.series) ? opt.series : [opt.series];
  return arr.some((s) => s && typeof s === 'object' && 'type' in s && s.type === 'heatmap');
}

export function QuantProSvgChart({
  option,
  height,
  testId,
  title,
  marginTop,
  enableZoom = false,
}: QuantProSvgChartProps) {
  const { theme } = useTheme();
  const isDark = theme !== 'light';

  const enhancedOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!option) return null;
    const shouldZoom = enableZoom && !isHeatmapOption(option);
    return createProEChartsOption(option, {
      isDark,
      enableZoom: shouldZoom,
      showCrosshair: !isHeatmapOption(option),
    });
  }, [option, isDark, enableZoom]);

  const ref = useECharts(echarts, enhancedOption, 'svg');

  return (
    <div style={marginTop ? { marginTop } : undefined}>
      <ProChartFrame
        title={title}
        exportFilename={testId}
        getEChartsInstance={() => {
          const el = ref.current;
          return el ? (echarts.getInstanceByDom(el) as echarts.ECharts | null) : null;
        }}
      >
        {({ isFullscreen }) => (
          <div
            ref={ref}
            className="quant-chart-box"
            style={{ height: isFullscreen ? Math.max(520, window.innerHeight - 150) : height }}
            data-testid={testId}
          />
        )}
      </ProChartFrame>
    </div>
  );
}
