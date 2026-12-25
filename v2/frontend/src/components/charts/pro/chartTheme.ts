/**
 * Pro Financial Chart Theme & ECharts Option Preset (SOP Wave 2 · Package V3).
 *
 * - Dual-theme (dark/light) broker-grade A-share palette (Red Up / Green Down).
 * - Monospace tabular-nums typography for jitter-free HUD & tooltips.
 * - `createProEChartsOption()` injects high-contrast grid, crosshair `cross`,
 *   optional `inside + slider` dataZoom, and respects `prefers-reduced-motion`.
 */
import type { EChartsOption } from 'echarts';

export const PRO_MONO_FONT =
  "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace";

export interface ProChartPalette {
  isDark: boolean;
  bg: string;
  surface: string;
  textPrimary: string;
  textMuted: string;
  gridLine: string;
  border: string;
  crosshair: string;
  tooltipBg: string;
  tooltipBorder: string;
  up: string;
  upSoft: string;
  down: string;
  downSoft: string;
  accent: string;
  warning: string;
  purple: string;
  maColors: readonly [string, string, string, string, string, string];
  zeroLine: string;
  dataZoomBg: string;
  dataZoomFiller: string;
  dataZoomBorder: string;
}

export function getProChartPalette(isDark: boolean): ProChartPalette {
  if (isDark) {
    return {
      isDark: true,
      bg: '#0b1220',
      surface: '#0f172a',
      textPrimary: '#e2e8f0',
      textMuted: '#94a3b8',
      gridLine: 'rgba(148, 163, 184, 0.10)',
      border: 'rgba(148, 163, 184, 0.18)',
      crosshair: 'rgba(148, 163, 184, 0.55)',
      tooltipBg: 'rgba(11, 18, 32, 0.94)',
      tooltipBorder: 'rgba(148, 163, 184, 0.24)',
      up: '#f87171',
      upSoft: 'rgba(248, 113, 113, 0.45)',
      down: '#34d399',
      downSoft: 'rgba(52, 211, 153, 0.45)',
      accent: '#38bdf8',
      warning: '#fbbf24',
      purple: '#a78bfa',
      maColors: ['#f59e0b', '#38bdf8', '#c084fc', '#2dd4bf', '#fb7185', '#94a3b8'],
      zeroLine: 'rgba(148, 163, 184, 0.42)',
      dataZoomBg: 'rgba(15, 23, 42, 0.55)',
      dataZoomFiller: 'rgba(56, 189, 248, 0.18)',
      dataZoomBorder: 'rgba(148, 163, 184, 0.22)',
    };
  }
  return {
    isDark: false,
    bg: '#ffffff',
    surface: '#f8fafc',
    textPrimary: '#0f172a',
    textMuted: '#475569',
    gridLine: 'rgba(15, 23, 42, 0.07)',
    border: 'rgba(15, 23, 42, 0.14)',
    crosshair: 'rgba(71, 85, 105, 0.55)',
    tooltipBg: 'rgba(255, 255, 255, 0.96)',
    tooltipBorder: 'rgba(15, 23, 42, 0.14)',
    up: '#dc2626',
    upSoft: 'rgba(220, 38, 38, 0.40)',
    down: '#16a34a',
    downSoft: 'rgba(22, 163, 74, 0.40)',
    accent: '#0284c7',
    warning: '#d97706',
    purple: '#7c3aed',
    maColors: ['#d97706', '#0284c7', '#9333ea', '#0d9488', '#e11d48', '#64748b'],
    zeroLine: 'rgba(100, 116, 139, 0.45)',
    dataZoomBg: 'rgba(241, 245, 249, 0.85)',
    dataZoomFiller: 'rgba(2, 132, 199, 0.15)',
    dataZoomBorder: 'rgba(15, 23, 42, 0.14)',
  };
}

export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export interface ProEChartsPresetConfig {
  isDark: boolean;
  enableZoom?: boolean;
  zoomStart?: number;
  zoomEnd?: number;
  xAxisIndices?: number[];
  showCrosshair?: boolean;
  yFormatter?: (val: number) => string;
}

/**
 * Enhance any ECharts option with consistent pro financial styling:
 * - Crisp dark/light palette, tabular-nums tooltip, crosshair `cross`
 * - Optional `inside + slider` dataZoom without clobbering existing zoom
 * - Respects `prefers-reduced-motion`
 */
export function createProEChartsOption(
  baseOption: EChartsOption,
  cfg: ProEChartsPresetConfig,
): EChartsOption {
  const pal = getProChartPalette(cfg.isDark);
  const reduced = prefersReducedMotion();
  const showCrosshair = cfg.showCrosshair !== false;

  const existingTooltip =
    baseOption.tooltip && !Array.isArray(baseOption.tooltip) ? baseOption.tooltip : undefined;

  const mergedTooltip: EChartsOption['tooltip'] =
    existingTooltip === undefined && baseOption.tooltip !== undefined
      ? baseOption.tooltip
      : {
          trigger: 'axis',
          confine: true,
          backgroundColor: pal.tooltipBg,
          borderColor: pal.tooltipBorder,
          borderWidth: 1,
          padding: [6, 10],
          textStyle: {
            color: pal.textPrimary,
            fontSize: 11,
            fontFamily: PRO_MONO_FONT,
          },
          axisPointer: showCrosshair
            ? {
                type: 'cross',
                lineStyle: { color: pal.crosshair, width: 1, type: 'dashed' },
                crossStyle: { color: pal.crosshair, width: 1, type: 'dashed' },
                label: {
                  backgroundColor: cfg.isDark ? '#1e293b' : '#334155',
                  color: '#f8fafc',
                  fontFamily: PRO_MONO_FONT,
                  fontSize: 10,
                },
              }
            : undefined,
          ...existingTooltip,
        };

  let dataZoom = baseOption.dataZoom;
  if (cfg.enableZoom && !dataZoom) {
    const xIdx = cfg.xAxisIndices ?? [0];
    dataZoom = [
      {
        type: 'inside',
        xAxisIndex: xIdx,
        start: cfg.zoomStart ?? 0,
        end: cfg.zoomEnd ?? 100,
        zoomOnMouseWheel: true,
        moveOnMouseMove: true,
      },
      {
        type: 'slider',
        xAxisIndex: xIdx,
        start: cfg.zoomStart ?? 0,
        end: cfg.zoomEnd ?? 100,
        height: 16,
        bottom: 4,
        borderColor: pal.dataZoomBorder,
        backgroundColor: pal.dataZoomBg,
        fillerColor: pal.dataZoomFiller,
        handleSize: '75%',
        textStyle: { color: pal.textMuted, fontSize: 10, fontFamily: PRO_MONO_FONT },
      },
    ];
  }

  let yAxis = baseOption.yAxis;
  if (cfg.yFormatter && yAxis && !Array.isArray(yAxis) && (yAxis.type === undefined || yAxis.type === 'value')) {
    const valAxis = yAxis as Extract<NonNullable<EChartsOption['yAxis']>, { type?: 'value' }>;
    const existingLabel =
      valAxis.axisLabel && typeof valAxis.axisLabel === 'object' ? valAxis.axisLabel : {};
    yAxis = {
      ...valAxis,
      type: 'value',
      axisLabel: {
        color: pal.textMuted,
        fontSize: 10,
        fontFamily: PRO_MONO_FONT,
        ...existingLabel,
        formatter: cfg.yFormatter,
      },
    };
  }

  return {
    animation: !reduced && (baseOption.animation ?? false),
    textStyle: {
      fontFamily: PRO_MONO_FONT,
      color: pal.textMuted,
      ...baseOption.textStyle,
    },
    ...baseOption,
    tooltip: mergedTooltip,
    yAxis,
    dataZoom,
  };
}
