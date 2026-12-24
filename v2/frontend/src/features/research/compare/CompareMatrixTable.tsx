import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Repeat2 } from 'lucide-react';
import type {
  CompareMetricGroup,
  CompareMetricMeta,
  StockCompareData,
  StockCompareItem,
} from '../../../api/stocks';
import { MagicCard } from '../../../components/ui';
import {
  assetTypeBadgeColor,
  assetTypeLabel,
  COMPARE_COLORS,
  fmtMetricValue,
} from './compareUtils';

export interface CompareMatrixTableProps {
  data: StockCompareData | null;
  symbols: string[];
  visibleSet: Set<string>;
  groups: CompareMetricGroup[];
  selectedMetrics: string[];
  catalogMetrics: CompareMetricMeta[];
  onToggleVisible: (sym: string) => void;
  onPickStock?: (code6: string) => void;
}

type SortDir = 'asc' | 'desc';

function extractCellValue(
  asset: StockCompareItem,
  metric: CompareMetricMeta,
  data: StockCompareData,
): number | null {
  // 1. Check authoritative snapshots dict first
  const snapVal = data.snapshots?.[asset.symbol]?.[metric.key];
  if (snapVal !== undefined) return snapVal;
  // 2. For timeseries metrics without a dedicated snapshot key, show latest non-null point
  const tsArr = data.timeseries?.[metric.key]?.[asset.symbol];
  if (tsArr && tsArr.length > 0) {
    for (let i = tsArr.length - 1; i >= 0; i -= 1) {
      if (tsArr[i] != null) return tsArr[i];
    }
  }
  return null;
}

export function CompareMatrixTable({
  data,
  symbols,
  visibleSet,
  groups,
  selectedMetrics,
  catalogMetrics,
  onToggleVisible,
  onPickStock,
}: CompareMatrixTableProps) {
  const assets = data?.assets ?? data?.stocks ?? [];
  const autoTransposed = assets.length > 6;
  const [manualTranspose, setManualTranspose] = useState<boolean | null>(null);
  const assetsAsRows = manualTranspose !== null ? manualTranspose : autoTransposed;

  const [sortKey, setSortKey] = useState<string>('period_return_pct');
  const [sortDir, setSortDir] = useState<SortDir>('desc');

  const colorMap = useMemo(() => {
    const m = new Map<string, string>();
    symbols.forEach((s, idx) => m.set(s, COMPARE_COLORS[idx % COMPARE_COLORS.length]));
    return m;
  }, [symbols]);

  const groupColorMap = useMemo(() => new Map(groups.map((g) => [g.id, g.color])), [groups]);
  const groupLabelMap = useMemo(() => new Map(groups.map((g) => [g.id, g.label])), [groups]);

  // Displayable table metrics: all selected snapshot + timeseries metrics (ordered by group)
  const tableMetrics = useMemo(() => {
    const sel = new Set(selectedMetrics);
    const matched = catalogMetrics.filter(
      (m) => (m.kind === 'snapshot' || m.kind === 'timeseries') && sel.has(m.key),
    );
    if (matched.length > 0) return matched;
    return catalogMetrics.filter((m) =>
      ['period_return_pct', 'excess_return_pct', 'max_drawdown_pct', 'pe_ttm', 'roe_pct'].includes(m.key),
    );
  }, [catalogMetrics, selectedMetrics]);

  // Precompute min/max per metric column for soft extreme highlight (ADR-02 ignores null)
  const extremes = useMemo(() => {
    const map = new Map<string, { min: number; max: number }>();
    if (!data) return map;
    for (const m of tableMetrics) {
      const vals: number[] = [];
      for (const a of assets) {
        const v = extractCellValue(a, m, data);
        if (v != null && Number.isFinite(v)) vals.push(v);
      }
      if (vals.length >= 2) {
        const mn = Math.min(...vals);
        const mx = Math.max(...vals);
        if (mx > mn) map.set(m.key, { min: mn, max: mx });
      }
    }
    return map;
  }, [data, assets, tableMetrics]);

  const sortedAssets = useMemo(() => {
    if (!data || !assetsAsRows) return assets;
    const metricMeta = tableMetrics.find((m) => m.key === sortKey);
    if (!metricMeta) return assets;
    return [...assets].sort((a, b) => {
      const va = extractCellValue(a, metricMeta, data);
      const vb = extractCellValue(b, metricMeta, data);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      return sortDir === 'desc' ? vb - va : va - vb;
    });
  }, [assets, assetsAsRows, data, sortKey, sortDir, tableMetrics]);

  if (!data || assets.length === 0) return null;

  function handleSort(key: string) {
    if (sortKey === key) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
  }

  function handleAssetClick(asset: StockCompareItem) {
    if (asset.asset_type === 'index' || asset.asset_type === 'etf') {
      window.location.assign(`/?view=workspace&symbol=${encodeURIComponent(asset.symbol)}`);
      return;
    }
    if (onPickStock) {
      onPickStock(asset.code6);
    } else {
      window.location.assign(`/?view=stock&symbol=${encodeURIComponent(asset.code6)}`);
    }
  }

  function cellHighlightStyle(metricKey: string, val: number | null): React.CSSProperties {
    if (val == null) return {};
    const ext = extremes.get(metricKey);
    if (!ext) return {};
    if (val === ext.max) return { background: 'rgba(239, 68, 68, 0.10)', fontWeight: 700 };
    if (val === ext.min) return { background: 'rgba(16, 185, 129, 0.10)', fontWeight: 700 };
    return {};
  }

  return (
    <MagicCard className="p-4 space-y-2.5" data-testid="compare-metrics-table">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="inline-flex items-center gap-2">
          <strong style={{ color: 'var(--fg-primary)' }}>
            全量多维度对比矩阵表（共 {assets.length} 只标的 × {tableMetrics.length} 项指标）
          </strong>
          {assetsAsRows && (
            <span
              className="px-2 py-0.5 rounded-full text-[10px] font-semibold"
              style={{ background: 'rgba(56,189,248,0.14)', color: 'var(--accent)' }}
              data-testid="compare-transposed-badge"
            >
              标的为行 · 支持列排序与上图勾选
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => setManualTranspose((cur) => !(cur !== null ? cur : autoTransposed))}
          className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
          data-testid="compare-transpose-btn"
        >
          <Repeat2 size={12} />
          <span>{assetsAsRows ? '切换为「指标为行」' : '转置为「标的为行」'}</span>
        </button>
      </div>

      <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
        {assetsAsRows ? (
          <table className="w-full border-collapse text-xs tabular" data-testid="compare-table-assets-rows">
            <thead>
              <tr style={{ background: 'var(--surface-2-solid)', borderBottom: '1px solid var(--border-subtle)' }}>
                <th className="px-2.5 py-2 text-center font-bold w-10">上图</th>
                <th className="px-3 py-2 text-left font-bold sticky left-0 z-10" style={{ background: 'var(--surface-2-solid)' }}>
                  标的
                </th>
                {tableMetrics.map((m) => {
                  const gColor = groupColorMap.get(m.group) || '#64748b';
                  const isSorted = sortKey === m.key;
                  return (
                    <th
                      key={m.key}
                      className="px-3 py-2 text-right font-bold whitespace-nowrap"
                      style={{ borderTop: `2px solid ${gColor}` }}
                    >
                      <button
                        type="button"
                        onClick={() => handleSort(m.key)}
                        className="inline-flex items-center gap-1 bg-transparent border-0 p-0 cursor-pointer text-inherit font-bold"
                        title={`${groupLabelMap.get(m.group) || m.group} · 点击按「${m.label}」排序`}
                        data-testid={`compare-sort-${m.key}`}
                      >
                        <span>{m.label}</span>
                        {isSorted ? (
                          sortDir === 'desc' ? <ArrowDown size={11} /> : <ArrowUp size={11} />
                        ) : (
                          <ArrowUpDown size={10} style={{ opacity: 0.45 }} />
                        )}
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {sortedAssets.map((a) => {
                const color = colorMap.get(a.symbol) || COMPARE_COLORS[0];
                const isVis = visibleSet.has(a.symbol);
                return (
                  <tr key={a.symbol} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td className="px-2.5 py-2 text-center">
                      <input
                        type="checkbox"
                        checked={isVis}
                        onChange={() => onToggleVisible(a.symbol)}
                        aria-label={`图表显示 ${a.name}`}
                        data-testid={`compare-row-vis-${a.code6}`}
                      />
                    </td>
                    <td className="px-3 py-2 text-left whitespace-nowrap sticky left-0" style={{ background: 'var(--surface-1)' }}>
                      <button
                        type="button"
                        onClick={() => handleAssetClick(a)}
                        className="inline-flex items-center gap-1.5 bg-transparent border-0 p-0 cursor-pointer hover:underline text-inherit font-semibold"
                      >
                        <span className="w-2 h-2 rounded-full shrink-0" style={{ background: color }} />
                        <span
                          className="px-1 rounded text-[10px] font-bold"
                          style={{
                            background: `${assetTypeBadgeColor(a.asset_type)}22`,
                            color: assetTypeBadgeColor(a.asset_type),
                          }}
                        >
                          {assetTypeLabel(a.asset_type)}
                        </span>
                        <span>{a.name}</span>
                        <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                          {a.code6}
                        </span>
                      </button>
                    </td>
                    {tableMetrics.map((m) => {
                      const val = extractCellValue(a, m, data);
                      return (
                        <td
                          key={`${a.symbol}-${m.key}`}
                          className="px-3 py-2 text-right font-mono whitespace-nowrap"
                          style={{
                            color: val == null ? 'var(--fg-muted)' : 'var(--fg-primary)',
                            ...cellHighlightStyle(m.key, val),
                          }}
                        >
                          {fmtMetricValue(val, m.unit, m.key)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <table className="w-full border-collapse text-xs tabular" data-testid="compare-table-metrics-rows">
            <thead>
              <tr style={{ background: 'var(--surface-2-solid)', borderBottom: '1px solid var(--border-subtle)' }}>
                <th className="px-3 py-2 text-left font-bold">指标维度</th>
                {assets.map((a) => {
                  const color = colorMap.get(a.symbol) || COMPARE_COLORS[0];
                  return (
                    <th key={a.symbol} className="px-3 py-2 text-right font-bold whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => handleAssetClick(a)}
                        className="inline-flex items-center gap-1.5 bg-transparent border-0 p-0 cursor-pointer hover:underline text-inherit font-bold"
                      >
                        <span className="w-2 h-2 rounded-full" style={{ background: color }} />
                        <span
                          className="px-1 rounded text-[10px] font-bold"
                          style={{
                            background: `${assetTypeBadgeColor(a.asset_type)}22`,
                            color: assetTypeBadgeColor(a.asset_type),
                          }}
                        >
                          {assetTypeLabel(a.asset_type)}
                        </span>
                        <span>{a.name}</span>
                        <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                          {a.code6}
                        </span>
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {tableMetrics.map((m) => {
                const gColor = groupColorMap.get(m.group) || '#64748b';
                return (
                  <tr key={m.key} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td className="px-3 py-2 font-medium whitespace-nowrap" style={{ color: 'var(--fg-muted)' }}>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-1.5 h-3 rounded-sm inline-block" style={{ background: gColor }} />
                        <span>{m.label}</span>
                      </span>
                    </td>
                    {assets.map((a) => {
                      const val = extractCellValue(a, m, data);
                      return (
                        <td
                          key={`${m.key}-${a.symbol}`}
                          className="px-3 py-2 text-right font-mono whitespace-nowrap"
                          style={{
                            color: val == null ? 'var(--fg-muted)' : 'var(--fg-primary)',
                            ...cellHighlightStyle(m.key, val),
                          }}
                        >
                          {fmtMetricValue(val, m.unit, m.key)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </MagicCard>
  );
}
