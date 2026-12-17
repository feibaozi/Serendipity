import { useMemo, useState } from 'react';
import { GitBranch, Target } from 'lucide-react';
import {
  type ChainOpportunity,
  type FactCoverageSummary,
  type ThemeSummary,
} from '../../api/client';
import { numberValue, textValue } from '../../utils/display';

export function ThemeList({
  themes,
  selectedThemeId,
  onSelect,
}: {
  themes: ThemeSummary[];
  selectedThemeId: string;
  onSelect: (themeId: string) => void;
}) {
  return (
    <article className="panel theme-list-panel">
      <div className="panel-title">
        <GitBranch size={18} />
        <h2>题材节点</h2>
      </div>
      <div className="theme-list">
        {themes.map((theme) => {
          const mainline = theme.mainline_score?.total_score;
          const bottleneck = theme.bottleneck_score?.total_score;
          return (
            <button
              className={selectedThemeId === theme.theme_id ? 'theme-row active' : 'theme-row'}
              key={theme.theme_id}
              type="button"
              onClick={() => onSelect(theme.theme_id)}
            >
              <span>
                <strong>{theme.theme_name}</strong>
                <small>
                  {theme.layer_name ?? `Layer ${theme.layer ?? '-'}`} / {theme.stock_count} 只股票
                </small>
              </span>
              <span className="theme-row-scores" aria-label={`${theme.theme_name}评分`}>
                <span className="theme-score-mini mainline">
                  <small>主线</small>
                  <strong>{numberValue(mainline, 1)}</strong>
                </span>
                <span className="theme-score-mini bottleneck">
                  <small>瓶颈</small>
                  <strong>{numberValue(bottleneck, 1)}</strong>
                </span>
              </span>
            </button>
          );
        })}
        {!themes.length && <p className="muted">暂无题材节点</p>}
      </div>
    </article>
  );
}

export function FactCoverageSummaryPanel({
  summary,
  loading = false,
  error = null,
  title = '关联个股事实覆盖',
}: {
  summary?: FactCoverageSummary | null;
  loading?: boolean;
  error?: string | null;
  title?: string;
}) {
  return (
    <div className="fact-coverage-panel">
      <div className="fact-coverage-head">
        <strong>{title}</strong>
        {summary && (
          <span className={`fact-coverage-status ${summary.status}`}>
            {textValue(summary.status, '未记录')}
          </span>
        )}
      </div>
      {loading ? (
        <p className="muted">读取事实覆盖中…</p>
      ) : error ? (
        <p className="quality-error">{error}</p>
      ) : !summary ? (
        <p className="muted">暂无关联个股事实覆盖。</p>
      ) : (
        <>
          <div className="fact-coverage-meta">
            <span>事实日 {summary.trade_date}</span>
            <span>
              完整覆盖 {summary.complete_stock_count}/{summary.stock_count}
            </span>
            <span>{numberValue(summary.coverage_pct, 1)}%</span>
            {summary.truncated && (
              <span>
                已截取 {summary.total_mapped_count} 只映射中的前 {summary.stock_count} 只
              </span>
            )}
          </div>
          <div className="fact-coverage-layers">
            {summary.layers.map((layer) => (
              <div className="fact-coverage-layer" key={layer.key}>
                <span>{layer.label}</span>
                <strong>
                  {layer.covered_stock_count}/{layer.stock_count}
                </strong>
                <em className={layer.status}>{numberValue(layer.coverage_pct, 1)}%</em>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export function ThemeFactScoreSummaryPanel({
  summary,
}: {
  summary?: ThemeSummary['fact_score_summary'];
}) {
  if (!summary) return null;
  const rows = summary.scores ?? [];
  return (
    <div className="fact-coverage-panel">
      <div className="fact-coverage-head">
        <strong>关联个股事实评分（v3 / 样本分布）</strong>
        <span className={`fact-coverage-status ${summary.status}`}>{summary.status}</span>
      </div>
      <div className="fact-coverage-meta">
        <span>事实日 {summary.trade_date || '—'}</span>
        <span>
          已评 {summary.scored_count}/{summary.sample_count}（映射 {summary.mapped_count}）
        </span>
      </div>
      {rows.length > 0 && (
        <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-1.5">
          {rows.map((item) => (
            <div
              key={item.stock_code}
              className="flex items-center justify-between text-xs px-2 py-1 rounded bg-[var(--surface)] border border-[var(--border)]"
            >
              <span>
                <strong>{item.stock_name || item.stock_code}</strong>{' '}
                <span className="text-[var(--muted)]">{item.stock_code}</span>
              </span>
              <span className="font-semibold tabular-nums">
                {item.total_score !== null && item.total_score !== undefined
                  ? `${numberValue(item.total_score, 1)} (${item.rating || '-'})`
                  : textValue(item.quality_status, '-')}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function ThemeRankPanel({
  themes,
  opportunities,
  selectedThemeId,
  loading,
  error,
  onSelectTheme,
}: {
  themes: ThemeSummary[];
  opportunities: ChainOpportunity[];
  selectedThemeId: string;
  loading?: boolean;
  error?: string | null;
  onSelectTheme: (themeId: string) => void;
}) {
  const [sortBy, setSortBy] = useState<'mainline' | 'bottleneck' | 'opportunity'>('opportunity');

  const oppByNode = useMemo(() => {
    const map = new Map<string, ChainOpportunity>();
    for (const opp of opportunities) {
      map.set(opp.node_id, opp);
    }
    return map;
  }, [opportunities]);

  const ranked = useMemo(() => {
    const list = themes.map((t) => {
      const opp = oppByNode.get(t.theme_id);
      return {
        theme: t,
        mainline: Number(t.mainline_score?.total_score ?? 0),
        bottleneck: Number(t.bottleneck_score?.total_score ?? 0),
        opportunity: Number(opp?.total_score ?? 0),
        rating: opp?.rating ?? t.mainline_score?.rating ?? '',
      };
    });
    list.sort((a, b) => b[sortBy] - a[sortBy]);
    return list;
  }, [themes, oppByNode, sortBy]);

  return (
    <article className="panel space-y-3" data-testid="theme-rank-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="panel-title !mb-0">
          <Target size={18} />
          <h2>主线题材与机会排行</h2>
        </div>
        <div className="flex items-center gap-1 text-xs">
          {(
            [
              { key: 'opportunity', label: '机会分' },
              { key: 'mainline', label: '主线分' },
              { key: 'bottleneck', label: '瓶颈分' },
            ] as const
          ).map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => setSortBy(opt.key)}
              className={`px-2 py-1 rounded text-xs transition-colors ${
                sortBy === opt.key
                  ? 'bg-[var(--accent)] text-white'
                  : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="data-state">加载主线题材与产业链机会中…</div>
      ) : error ? (
        <div className="data-state data-state-error">{error}</div>
      ) : !ranked.length ? (
        <p className="muted">暂无题材排行数据。</p>
      ) : (
        <div className="space-y-1.5 max-h-[640px] overflow-y-auto pr-1">
          {ranked.map((row, index) => {
            const active = selectedThemeId === row.theme.theme_id;
            return (
              <button
                key={row.theme.theme_id}
                type="button"
                data-theme-rank-row={row.theme.theme_id}
                onClick={() => onSelectTheme(row.theme.theme_id)}
                className={`w-full text-left flex items-center justify-between gap-2 px-3 py-2 rounded-lg border transition-colors ${
                  active
                    ? 'border-[var(--accent)] bg-[var(--accent)]/10'
                    : 'border-[var(--border)] bg-[var(--surface-2)]/50 hover:bg-[var(--surface-2)]'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[11px] font-mono text-[var(--muted)] w-5">
                      #{index + 1}
                    </span>
                    <strong className="text-sm text-[var(--text)] truncate">
                      {row.theme.theme_name}
                    </strong>
                    {row.rating && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] bg-[var(--surface)] border border-[var(--border)]">
                        {row.rating}
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-[var(--muted)] pl-6">
                    Layer {row.theme.layer ?? '-'} · {row.theme.stock_count} 只映射股
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0 text-xs tabular-nums">
                  <span className="px-1.5 py-0.5 rounded bg-[var(--surface)] text-[var(--text)]">
                    机 <strong>{row.opportunity ? row.opportunity.toFixed(1) : '—'}</strong>
                  </span>
                  <span className="px-1.5 py-0.5 rounded bg-[var(--surface)] text-[var(--text)]">
                    主 <strong>{row.mainline ? row.mainline.toFixed(1) : '—'}</strong>
                  </span>
                  <span className="px-1.5 py-0.5 rounded bg-[var(--surface)] text-[var(--text)]">
                    瓶 <strong>{row.bottleneck ? row.bottleneck.toFixed(1) : '—'}</strong>
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </article>
  );
}

export function ChainGraphView({
  opportunities,
  selectedNodeId,
  onSelect,
}: {
  opportunities: Array<{
    node_id: string;
    node_name: string;
    layer?: number | null;
    layer_name?: string | null;
    total_score?: number | null;
    rating?: string | null;
  }>;
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const grouped = useMemo(() => {
    const map = new Map<number, typeof opportunities>();
    for (const item of opportunities) {
      const layer = Number(item.layer ?? 0);
      const bucket = map.get(layer) ?? [];
      bucket.push(item);
      map.set(layer, bucket);
    }
    return Array.from(map.entries()).sort((a, b) => a[0] - b[0]);
  }, [opportunities]);

  return (
    <div className="space-y-3">
      {grouped.map(([layer, items]) => (
        <div key={layer} className="space-y-1.5">
          <div className="text-xs font-semibold text-[var(--muted)]">
            Layer {layer} · {items[0]?.layer_name || `第 ${layer} 层`}
          </div>
          <div className="flex flex-wrap gap-2">
            {items.map((node) => (
              <button
                key={node.node_id}
                type="button"
                onClick={() => onSelect(node.node_id)}
                className={`px-2.5 py-1.5 rounded-md border text-xs transition-colors ${
                  selectedNodeId === node.node_id
                    ? 'border-[var(--accent)] bg-[var(--accent)]/15 text-[var(--text)] font-semibold'
                    : 'border-[var(--border)] bg-[var(--surface-2)]/60 text-[var(--text)] hover:border-[var(--accent)]'
                }`}
              >
                <span>{node.node_name}</span>
                {node.total_score !== null && node.total_score !== undefined && (
                  <span className="ml-1.5 text-[var(--muted)] tabular-nums">
                    {numberValue(node.total_score, 1)}
                  </span>
                )}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

export function ChainOpportunityPanel({
  opportunities,
  loading,
  error,
  selectedNodeId,
  onSelect,
}: {
  domainId?: string;
  opportunities: ChainOpportunity[];
  loading: boolean;
  error: string | null;
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  return (
    <ThemeRankPanel
      themes={opportunities.map((opp) => ({
        theme_id: opp.node_id,
        theme_name: opp.node_name,
        parent_node_id: opp.parent_node_id,
        layer: opp.layer,
        layer_name: opp.layer_name,
        stock_count: opp.a_share_tickers?.length ?? 0,
        stocks: (opp.a_share_tickers ?? []).map((code, i) => ({
          stock_code: code,
          stock_name: opp.a_share_names?.[i] ?? null,
        })),
      }))}
      opportunities={opportunities}
      selectedThemeId={selectedNodeId}
      loading={loading}
      error={error}
      onSelectTheme={onSelect}
    />
  );
}
