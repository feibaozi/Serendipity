import { useMemo } from 'react';
import { ArrowDownLeft, Info } from 'lucide-react';
import type { CompareMetricMeta, StockCompareData } from '../../../api/stocks';
import { MagicCard } from '../../../components/ui';
import { ProMultiKlineCompare } from '../../../components/charts/pro';
import { COMPARE_SYNC_GROUP, type CompareMainMode } from './compareUtils';

export interface CompareMainChartProps {
  data: StockCompareData | null;
  symbols: string[];
  visibleSet: Set<string>;
  mainMode: CompareMainMode;
  onChangeMainMode?: (mode: CompareMainMode) => void;
  logScale: boolean;
  isDark: boolean;
  loading?: boolean;
  hoveredSymbol: string | null;
  pinnedOverlayMetric: CompareMetricMeta | null;
  activeMacroAnchors: CompareMetricMeta[];
  onUnpinOverlay: () => void;
  onSelectTop8: () => void;
  onShowAll: () => void;
}

export function CompareMainChart({
  data,
  symbols,
  visibleSet,
  mainMode,
  onChangeMainMode,
  logScale,
  isDark,
  loading = false,
  hoveredSymbol,
  pinnedOverlayMetric,
  activeMacroAnchors,
  onUnpinOverlay,
  onSelectTop8,
  onShowAll,
}: CompareMainChartProps) {
  const assets = data?.assets ?? data?.stocks ?? [];
  const visibleAssets = useMemo(
    () => assets.filter((a) => visibleSet.has(a.symbol)),
    [assets, visibleSet],
  );

  return (
    <MagicCard className="p-4 flex flex-col gap-2.5 min-w-0" data-testid="compare-main-chart-card">
      {pinnedOverlayMetric && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold"
            style={{ background: 'rgba(56, 189, 248, 0.16)', color: 'var(--accent)' }}
            data-testid="compare-pinned-overlay-badge"
          >
            <span>右轴叠加：{pinnedOverlayMetric.label}（切至「经典折线」查看右轴叠线）</span>
            <button
              type="button"
              onClick={onUnpinOverlay}
              className="bg-transparent border-0 p-0 cursor-pointer inline-flex items-center text-inherit hover:underline"
              title="移回独立副图"
            >
              <ArrowDownLeft size={12} />
              <span>移回副图</span>
            </button>
          </span>
        </div>
      )}

      {/* Top-8 Smart Guidance Banner when > 8 assets */}
      {assets.length > 8 && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-lg text-[11px] border"
          style={{
            background: 'rgba(56, 189, 248, 0.08)',
            borderColor: 'rgba(56, 189, 248, 0.25)',
            color: 'var(--fg-primary)',
          }}
          data-testid="compare-top8-banner"
        >
          <span className="inline-flex items-center gap-1.5">
            <Info size={13} style={{ color: 'var(--accent)' }} />
            <span>
              图表当前显示 <strong>{visibleAssets.length} / {assets.length}</strong> 只标的（超过 8 只默认展示区间收益 Top 8），可在上方胶囊或下方表格随时勾选切换
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <button type="button" onClick={onSelectTop8} className="quiet-button px-2 py-0.5 text-[11px]">
              仅看 Top 8
            </button>
            <button type="button" onClick={onShowAll} className="quiet-button px-2 py-0.5 text-[11px]">
              全部上图
            </button>
          </span>
        </div>
      )}

      <ProMultiKlineCompare
        data={data}
        symbols={symbols}
        visibleSet={visibleSet}
        isDark={isDark}
        defaultViewMode="overlay_kline"
        lineMetric={mainMode}
        onLineMetricChange={onChangeMainMode}
        logScale={logScale}
        hoveredSymbol={hoveredSymbol}
        syncGroup={COMPARE_SYNC_GROUP}
        pinnedOverlayMetric={pinnedOverlayMetric}
        activeMacroAnchors={activeMacroAnchors}
        height={410}
        loading={loading}
        testId="compare-main-pro-frame"
      />
    </MagicCard>
  );
}
