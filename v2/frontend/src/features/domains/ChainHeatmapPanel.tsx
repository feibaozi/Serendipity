import { useState } from 'react';
import { Flame } from 'lucide-react';
import type { ChainHeatmapNode, DomainChainMarketHeatmap } from '../../api/client';
import { compactNumber } from '../shell/navigation';

type HeatmapMetricKey = 'pct_1d' | 'pct_5d' | 'pct_20d' | 'main_net_1d' | 'main_net_5d';
type WeightingMode = 'equal' | 'weighted';

const METRIC_OPTIONS: Array<{ key: HeatmapMetricKey; label: string }> = [
  { key: 'pct_1d', label: '1D 涨跌' },
  { key: 'pct_5d', label: '5D 涨跌' },
  { key: 'pct_20d', label: '20D 涨跌' },
  { key: 'main_net_1d', label: '1D 主力净额' },
  { key: 'main_net_5d', label: '5D 主力净额' },
];

function metricRawValue(
  node: ChainHeatmapNode,
  metric: HeatmapMetricKey,
  weighting: WeightingMode,
): number | null {
  if (weighting === 'weighted') {
    switch (metric) {
      case 'pct_1d':
        return node.weighted_pct_1d;
      case 'pct_5d':
        return node.weighted_pct_5d;
      case 'pct_20d':
        return node.weighted_pct_20d;
      case 'main_net_1d':
        return node.weighted_net_inflow_1d;
      case 'main_net_5d':
        return node.weighted_net_inflow_5d;
    }
  }
  switch (metric) {
    case 'pct_1d':
      return node.pct_1d_median;
    case 'pct_5d':
      return node.pct_5d_median;
    case 'pct_20d':
      return node.pct_20d_median;
    case 'main_net_1d':
      return node.main_net_1d_yuan;
    case 'main_net_5d':
      return node.main_net_5d_yuan;
  }
}

function formatMetricValue(val: number | null, metric: HeatmapMetricKey): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  if (metric === 'main_net_1d' || metric === 'main_net_5d') {
    return `${val > 0 ? '+' : ''}${compactNumber(val)}`;
  }
  return `${val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

function heatToneClass(val: number | null, metric: HeatmapMetricKey): string {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return 'border-[var(--border)] bg-[var(--surface-2)]/70';
  }
  const thresholdStrong = metric.startsWith('main_net') ? 1e8 : metric === 'pct_1d' ? 2.5 : 6;
  if (val >= thresholdStrong) {
    return 'border-rose-500/50 bg-rose-500/15';
  }
  if (val > 0) {
    return 'border-rose-400/35 bg-rose-500/8';
  }
  if (val <= -thresholdStrong) {
    return 'border-emerald-500/50 bg-emerald-500/15';
  }
  if (val < 0) {
    return 'border-emerald-400/35 bg-emerald-500/8';
  }
  return 'border-[var(--border)] bg-[var(--surface-2)]/70';
}

function valueTextClass(val: number | null): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'text-[var(--muted)]';
  if (val > 0) return 'text-rose-500 dark:text-rose-400';
  if (val < 0) return 'text-emerald-600 dark:text-emerald-400';
  return 'text-[var(--text)]';
}

export function ChainHeatmapPanel({
  heatmap,
  loading,
  error,
  selectedNodeId,
  onSelectNode,
}: {
  heatmap: DomainChainMarketHeatmap | null;
  loading: boolean;
  error: string | null;
  selectedNodeId: string;
  onSelectNode: (nodeId: string) => void;
}) {
  const [metric, setMetric] = useState<HeatmapMetricKey>('pct_1d');
  const [weighting, setWeighting] = useState<WeightingMode>('equal');

  return (
    <article className="panel space-y-3" data-testid="chain-heatmap-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="panel-title !mb-0">
          <Flame size={18} />
          <h2>QDC 产业链分层实时热力</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-[var(--border)] overflow-hidden" role="group" aria-label="口径权重切换">
            <button
              type="button"
              data-heatmap-weighting="equal"
              aria-pressed={weighting === 'equal'}
              onClick={() => setWeighting('equal')}
              className={`px-2 py-1 text-xs font-medium transition-colors ${
                weighting === 'equal'
                  ? 'bg-[var(--accent)] text-white'
                  : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
              }`}
            >
              等权中位
            </button>
            <button
              type="button"
              data-heatmap-weighting="weighted"
              aria-pressed={weighting === 'weighted'}
              onClick={() => setWeighting('weighted')}
              className={`px-2 py-1 text-xs font-medium transition-colors ${
                weighting === 'weighted'
                  ? 'bg-[var(--accent)] text-white'
                  : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
              }`}
            >
              纯度加权
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="热力指标切换">
          {METRIC_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              role="tab"
              aria-selected={metric === opt.key}
              data-heatmap-metric={opt.key}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                metric === opt.key
                  ? 'bg-[var(--accent)] text-white'
                  : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
              }`}
              onClick={() => setMetric(opt.key)}
            >
              {opt.label}
            </button>
          ))}
        </div>
        </div>
      </div>

      {loading ? (
        <div className="data-state">加载 QDC 产业链实时热力中…</div>
      ) : error ? (
        <div className="data-state data-state-error">{error}</div>
      ) : !heatmap || !heatmap.layers.length ? (
        <p className="muted">暂无产业链热力数据。</p>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--muted)]">
            <span>交易日 <strong>{heatmap.trade_date || '—'}</strong></span>
            <span>有效标的 <strong>{heatmap.summary.valid_ticker_count}/{heatmap.summary.total_unique_tickers}</strong></span>
            <span>领域成交额 <strong>{heatmap.summary.total_amount_yuan !== null ? compactNumber(heatmap.summary.total_amount_yuan) : '—'}</strong></span>
            <span>1D 主力净额 <strong className={valueTextClass(heatmap.summary.main_net_1d_yuan)}>{formatMetricValue(heatmap.summary.main_net_1d_yuan, 'main_net_1d')}</strong></span>
            <span>质量 <strong className="uppercase">{heatmap.summary.quality_status}</strong></span>
          </div>

          {heatmap.layers.map((layer) => (
            <div key={layer.layer} className="space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold text-[var(--muted)]">
                <span>Layer {layer.layer} · {layer.layer_name}</span>
                <span>{layer.node_count} 个节点</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2.5">
                {layer.nodes.map((node) => {
                  const val = metricRawValue(node, metric, weighting);
                  const active = selectedNodeId === node.node_id;
                  return (
                    <button
                      key={node.node_id}
                      type="button"
                      data-heatmap-node={node.node_id}
                      onClick={() => onSelectNode(node.node_id)}
                      className={`text-left rounded-lg border p-3 transition-all hover:shadow-sm ${heatToneClass(val, metric)} ${
                        active ? 'ring-2 ring-[var(--accent)]' : ''
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold text-sm text-[var(--text)] truncate">{node.node_name}</div>
                          <div className="text-[11px] text-[var(--muted)] mt-0.5 flex flex-wrap gap-1.5">
                            <span>上涨 {node.up_count !== null ? `${node.up_count}/${node.valid_count}` : '—'}</span>
                            <span>成交占比 {node.amount_share_pct !== null ? `${node.amount_share_pct.toFixed(1)}%` : '—'}</span>
                          </div>
                        </div>
                        <div className={`text-base font-bold tabular-nums shrink-0 ${valueTextClass(val)}`}>
                          {formatMetricValue(val, metric)}
                        </div>
                      </div>

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-[11px] text-[var(--muted)]">
                        <span>
                          主力1D{' '}
                          <strong className={valueTextClass(node.main_net_1d_yuan)}>
                            {formatMetricValue(node.main_net_1d_yuan, 'main_net_1d')}
                          </strong>
                        </span>
                        {node.object_id && (
                          <span className="px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[10px]">
                            已绑对象
                          </span>
                        )}
                      </div>

                      {node.top_leaders.length > 0 && (
                        <div className="mt-2 pt-1.5 border-t border-[var(--border)]/60 flex flex-wrap gap-1">
                          {node.top_leaders.slice(0, 3).map((leader) => (
                            <span
                              key={leader.code6}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[var(--surface)]/80 text-[10px] text-[var(--text)]"
                            >
                              <span>{leader.stock_name || leader.code6}</span>
                              <em className={`not-italic font-semibold tabular-nums ${valueTextClass(leader.pct_1d)}`}>
                                {leader.pct_1d !== null ? `${leader.pct_1d > 0 ? '+' : ''}${leader.pct_1d.toFixed(1)}%` : '—'}
                              </em>
                            </span>
                          ))}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </article>
  );
}
