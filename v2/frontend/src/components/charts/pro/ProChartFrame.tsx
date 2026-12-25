/**
 * ProChartFrame — Unified Site-Wide Professional Chart Container (SOP Wave 2 · Package V3).
 *
 * Provides a minimal top-right action strip:
 * - Reset View
 * - Fullscreen Reader Modal (Esc to close)
 * - Export 2x HD PNG (supports both ECharts SVG/Canvas instances & Lightweight-Charts takeScreenshot)
 * - Export Vector SVG (when backed by an ECharts SVGRenderer instance or custom callback)
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import type { ECharts } from 'echarts';
import { Download, ImageDown, Maximize2, Minimize2, RotateCcw } from 'lucide-react';
import { useTheme } from '../../../features/theme/ThemeProvider';
import { getProChartPalette } from './chartTheme';

export interface ProChartFrameProps {
  title?: string;
  subtitle?: string;
  headerLeft?: ReactNode;
  headerExtra?: ReactNode;
  exportFilename?: string;
  /** Optional getter returning an active ECharts instance for built-in PNG/SVG export & reset */
  getEChartsInstance?: () => ECharts | null;
  /** Optional custom PNG export handler (e.g. Lightweight-Charts takeScreenshot()) */
  onExportPng?: () => void;
  /** Optional custom SVG export handler */
  onExportSvg?: () => void;
  /** Optional reset viewport handler */
  onResetView?: () => void;
  /** Render prop or plain children; receives `isFullscreen` so child can expand height */
  children: ReactNode | ((ctx: { isFullscreen: boolean }) => ReactNode);
  className?: string;
  testId?: string;
}

function triggerDownload(url: string, filename: string): void {
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function exportSvgElementToPng2x(svgEl: SVGSVGElement, filename: string, bg: string): void {
  const rect = svgEl.getBoundingClientRect();
  const w = Math.max(320, Math.round(rect.width || Number(svgEl.getAttribute('width')) || 960));
  const h = Math.max(200, Math.round(rect.height || Number(svgEl.getAttribute('height')) || 480));
  const serializer = new XMLSerializer();
  const svgStr = serializer.serializeToString(svgEl);
  const blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
  const blobUrl = URL.createObjectURL(blob);

  const img = new Image();
  img.onload = () => {
    const scale = 2;
    const canvas = document.createElement('canvas');
    canvas.width = w * scale;
    canvas.height = h * scale;
    const ctx = canvas.getContext('2d');
    if (ctx) {
      ctx.scale(scale, scale);
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      triggerDownload(canvas.toDataURL('image/png'), filename);
    }
    URL.revokeObjectURL(blobUrl);
  };
  img.onerror = () => {
    URL.revokeObjectURL(blobUrl);
  };
  img.src = blobUrl;
}

export default function ProChartFrame({
  title,
  subtitle,
  headerLeft,
  headerExtra,
  exportFilename = 'serendipity-chart',
  getEChartsInstance,
  onExportPng,
  onExportSvg,
  onResetView,
  children,
  className = '',
  testId,
}: ProChartFrameProps) {
  const { theme } = useTheme();
  const isDark = theme !== 'light';
  const pal = getProChartPalette(isDark);
  const [isFullscreen, setIsFullscreen] = useState(false);

  useEffect(() => {
    if (!isFullscreen) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setIsFullscreen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isFullscreen]);

  // Trigger ECharts resize when toggling fullscreen
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const inst = getEChartsInstance?.();
      if (inst && !inst.isDisposed()) {
        inst.resize();
      }
    }, 60);
    return () => window.clearTimeout(timer);
  }, [isFullscreen, getEChartsInstance]);

  const handleReset = useCallback(() => {
    if (onResetView) {
      onResetView();
      return;
    }
    const inst = getEChartsInstance?.();
    if (inst && !inst.isDisposed()) {
      inst.dispatchAction({ type: 'dataZoom', start: 0, end: 100 });
    }
  }, [onResetView, getEChartsInstance]);

  const handleExportPng = useCallback(() => {
    if (onExportPng) {
      onExportPng();
      return;
    }
    const inst = getEChartsInstance?.();
    if (!inst || inst.isDisposed()) return;
    const dom = inst.getDom();
    const svgEl = dom?.querySelector('svg');
    if (svgEl instanceof SVGSVGElement) {
      exportSvgElementToPng2x(svgEl, `${exportFilename}.png`, pal.bg);
      return;
    }
    const url = inst.getDataURL({
      type: 'png',
      pixelRatio: 2,
      backgroundColor: pal.bg,
    });
    triggerDownload(url, `${exportFilename}.png`);
  }, [onExportPng, getEChartsInstance, exportFilename, pal.bg]);

  const handleExportSvg = useCallback(() => {
    if (onExportSvg) {
      onExportSvg();
      return;
    }
    const inst = getEChartsInstance?.();
    if (!inst || inst.isDisposed()) return;
    const dom = inst.getDom();
    const svgEl = dom?.querySelector('svg');
    if (svgEl instanceof SVGSVGElement) {
      const serializer = new XMLSerializer();
      const svgStr = serializer.serializeToString(svgEl);
      const blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      triggerDownload(url, `${exportFilename}.svg`);
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      return;
    }
    const url = inst.getDataURL({ type: 'svg', backgroundColor: pal.bg });
    triggerDownload(url, `${exportFilename}.svg`);
  }, [onExportSvg, getEChartsInstance, exportFilename, pal.bg]);

  const canExportSvg = Boolean(onExportSvg || getEChartsInstance);
  const canExportPng = Boolean(onExportPng || getEChartsInstance);
  const canReset = Boolean(onResetView || getEChartsInstance);

  const btnStyle = {
    color: pal.textMuted,
    borderColor: pal.border,
    background: isDark ? 'rgba(15, 23, 42, 0.72)' : 'rgba(248, 250, 252, 0.92)',
  };

  const renderContent = (fs: boolean) => (
    <div
      className={`rounded-xl border flex flex-col overflow-hidden ${fs ? 'h-full w-full' : ''} ${className}`}
      style={{
        background: pal.bg,
        borderColor: pal.border,
      }}
      data-testid={testId}
    >
      {/* Top minimal chrome bar */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b"
        style={{
          borderColor: pal.border,
          background: pal.surface,
        }}
      >
        <div className="flex items-center gap-2 min-w-0 flex-wrap">
          {headerLeft}
          {title && (
            <span className="text-xs font-semibold truncate" style={{ color: pal.textPrimary }}>
              {title}
            </span>
          )}
          {subtitle && (
            <span className="text-[11px] truncate" style={{ color: pal.textMuted }}>
              {subtitle}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {headerExtra}
          {canReset && (
            <button
              type="button"
              onClick={handleReset}
              title="重置视野"
              aria-label="重置视野"
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded border text-[11px] hover:opacity-90 cursor-pointer"
              style={btnStyle}
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          )}
          {canExportPng && (
            <button
              type="button"
              onClick={handleExportPng}
              title="导出 2x 高清 PNG"
              aria-label="导出 2x 高清 PNG"
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded border text-[11px] hover:opacity-90 cursor-pointer"
              style={btnStyle}
            >
              <ImageDown className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">PNG</span>
            </button>
          )}
          {canExportSvg && (
            <button
              type="button"
              onClick={handleExportSvg}
              title="导出矢量 SVG"
              aria-label="导出矢量 SVG"
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded border text-[11px] hover:opacity-90 cursor-pointer"
              style={btnStyle}
            >
              <Download className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">SVG</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setIsFullscreen((prev) => !prev)}
            title={fs ? '退出全屏 (Esc)' : '全屏精读'}
            aria-label={fs ? '退出全屏' : '全屏精读'}
            className="inline-flex items-center gap-1 px-1.5 py-1 rounded border text-[11px] hover:opacity-90 cursor-pointer"
            style={btnStyle}
          >
            {fs ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Main chart body */}
      <div className="flex-1 min-h-0 min-w-0 relative">
        {typeof children === 'function' ? children({ isFullscreen: fs }) : children}
      </div>
    </div>
  );

  return (
    <div
      className={isFullscreen ? 'fixed inset-0 z-50 p-3 sm:p-5 flex flex-col' : 'w-full'}
      style={
        isFullscreen
          ? {
              background: isDark ? 'rgba(2, 6, 23, 0.88)' : 'rgba(15, 23, 42, 0.55)',
              backdropFilter: 'blur(4px)',
            }
          : undefined
      }
      role={isFullscreen ? 'dialog' : undefined}
      aria-modal={isFullscreen ? 'true' : undefined}
      aria-label={isFullscreen ? title || '专业图表全屏精读' : undefined}
    >
      {renderContent(isFullscreen)}
    </div>
  );
}
