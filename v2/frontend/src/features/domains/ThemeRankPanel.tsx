import { useEffect, useMemo, useState } from 'react';
import { GitBranch, Target } from 'lucide-react';
import {
  type ChainHeatmapNode,
  type ChainOpportunity,
  type DomainChainMarketHeatmap,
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

function truncateGraphLabel(text: string, maxChars: number): string {
  const clean = text.trim();
  if (clean.length <= maxChars) return clean;
  return `${clean.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function ChainGraphView({
  opportunities,
  heatmap = null,
  selectedNodeId,
  onSelect,
}: {
  opportunities: ChainOpportunity[];
  heatmap?: DomainChainMarketHeatmap | null;
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const [scopeMode, setScopeMode] = useState<'global' | 'subchain' | 'node'>('global');
  const [focusSubchainId, setFocusSubchainId] = useState<string>('');
  const [focusNodeId, setFocusNodeId] = useState<string>('');

  const byId = useMemo(() => {
    const map = new Map<string, ChainOpportunity>();
    for (const item of opportunities) {
      map.set(item.node_id, item);
    }
    return map;
  }, [opportunities]);

  const heatmapById = useMemo(() => {
    const map = new Map<string, ChainHeatmapNode>();
    if (!heatmap) return map;
    for (const layer of heatmap.layers) {
      for (const node of layer.nodes) {
        map.set(node.node_id, node);
      }
    }
    return map;
  }, [heatmap]);

  const childrenMap = useMemo(() => {
    const map = new Map<string, ChainOpportunity[]>();
    for (const item of opportunities) {
      const pid = item.parent_node_id;
      if (pid && byId.has(pid)) {
        const list = map.get(pid) ?? [];
        list.push(item);
        map.set(pid, list);
      }
    }
    for (const list of map.values()) {
      list.sort((a, b) => (b.total_score ?? -1) - (a.total_score ?? -1) || a.node_name.localeCompare(b.node_name, 'zh-CN'));
    }
    return map;
  }, [opportunities, byId]);

  const topSubchains = useMemo(() => {
    const minLayer = opportunities.reduce((acc, item) => Math.min(acc, Number(item.layer ?? 99)), 99);
    const roots = opportunities.filter((item) => !item.parent_node_id || !byId.has(item.parent_node_id));
    const layer1 = opportunities.filter((item) => Number(item.layer ?? -1) === minLayer + 1);
    const candidates = layer1.length > 0 ? layer1 : roots;
    return [...candidates].sort(
      (a, b) => (b.total_score ?? -1) - (a.total_score ?? -1) || a.node_name.localeCompare(b.node_name, 'zh-CN'),
    );
  }, [opportunities, byId]);

  useEffect(() => {
    if (focusSubchainId && !byId.has(focusSubchainId)) {
      setFocusSubchainId('');
      if (scopeMode === 'subchain') setScopeMode('global');
    }
    if (focusNodeId && !byId.has(focusNodeId)) {
      setFocusNodeId('');
      if (scopeMode === 'node') setScopeMode('global');
    }
  }, [byId, focusNodeId, focusSubchainId, scopeMode]);

  const visibleItems = useMemo(() => {
    if (scopeMode === 'global') return opportunities;
    const anchorId = scopeMode === 'subchain' ? focusSubchainId : focusNodeId;
    if (!anchorId || !byId.has(anchorId)) return opportunities;

    const included = new Set<string>();
    // Include ancestors up to root
    let cursor: string | null | undefined = anchorId;
    while (cursor && byId.has(cursor) && !included.has(cursor)) {
      included.add(cursor);
      cursor = byId.get(cursor)?.parent_node_id;
    }
    // Include descendants recursively
    const queue = [anchorId];
    while (queue.length > 0) {
      const current = queue.shift()!;
      for (const child of childrenMap.get(current) ?? []) {
        if (!included.has(child.node_id)) {
          included.add(child.node_id);
          queue.push(child.node_id);
        }
      }
    }
    return opportunities.filter((item) => included.has(item.node_id));
  }, [opportunities, scopeMode, focusSubchainId, focusNodeId, byId, childrenMap]);

  const breadcrumb = useMemo(() => {
    const anchorId =
      scopeMode === 'node'
        ? focusNodeId
        : scopeMode === 'subchain'
          ? focusSubchainId
          : selectedNodeId;
    if (!anchorId || !byId.has(anchorId)) return [];
    const chain: ChainOpportunity[] = [];
    const seen = new Set<string>();
    let cur: string | null | undefined = anchorId;
    while (cur && byId.has(cur) && !seen.has(cur)) {
      seen.add(cur);
      const item: ChainOpportunity = byId.get(cur)!;
      chain.unshift(item);
      cur = item.parent_node_id;
    }
    return chain;
  }, [scopeMode, focusNodeId, focusSubchainId, selectedNodeId, byId]);

  const layout = useMemo(() => {
    const visibleById = new Map(visibleItems.map((item) => [item.node_id, item]));
    const layerNums = Array.from(new Set(visibleItems.map((item) => Number(item.layer ?? 0)))).sort((a, b) => a - b);
    const layerIndexMap = new Map(layerNums.map((layer, idx) => [layer, idx]));

    const layerLabels = new Map<number, string>();
    for (const item of visibleItems) {
      const layer = Number(item.layer ?? 0);
      if (!layerLabels.has(layer)) {
        layerLabels.set(layer, item.layer_name || `Layer ${layer}`);
      }
    }

    const colWidth = 236;
    const nodeWidth = 192;
    const nodeHeight = 40;
    const rowStep = 56;
    const padX = 24;
    const padTop = 50;
    const padBottom = 24;

    // Build visible children map for DFS mind-map centering
    const visChildren = new Map<string, ChainOpportunity[]>();
    const roots: ChainOpportunity[] = [];
    for (const item of visibleItems) {
      const pid = item.parent_node_id;
      if (pid && visibleById.has(pid) && pid !== item.node_id) {
        const list = visChildren.get(pid) ?? [];
        list.push(item);
        visChildren.set(pid, list);
      } else {
        roots.push(item);
      }
    }
    const sortNodes = (list: ChainOpportunity[]) =>
      list.sort(
        (a, b) =>
          Number(a.layer ?? 0) - Number(b.layer ?? 0) ||
          (b.total_score ?? -1) - (a.total_score ?? -1) ||
          a.node_name.localeCompare(b.node_name, 'zh-CN'),
      );
    sortNodes(roots);
    for (const list of visChildren.values()) sortNodes(list);

    const rowY = new Map<string, number>();
    const visited = new Set<string>();
    let nextLeafRow = 0;

    const placeDfs = (node: ChainOpportunity): number => {
      if (visited.has(node.node_id)) return rowY.get(node.node_id) ?? nextLeafRow;
      visited.add(node.node_id);
      const kids = (visChildren.get(node.node_id) ?? []).filter((k) => !visited.has(k.node_id));
      if (kids.length === 0) {
        const yIdx = nextLeafRow;
        nextLeafRow += 1;
        rowY.set(node.node_id, yIdx);
        return yIdx;
      }
      const childYs = kids.map((k) => placeDfs(k));
      const mid = (Math.min(...childYs) + Math.max(...childYs)) / 2;
      rowY.set(node.node_id, mid);
      return mid;
    };

    for (const root of roots) {
      placeDfs(root);
    }
    for (const item of visibleItems) {
      if (!visited.has(item.node_id)) {
        placeDfs(item);
      }
    }

    // Prevent any vertical overlap within the same column
    const nodesByCol = new Map<number, ChainOpportunity[]>();
    for (const item of visibleItems) {
      const col = layerIndexMap.get(Number(item.layer ?? 0)) ?? 0;
      const list = nodesByCol.get(col) ?? [];
      list.push(item);
      nodesByCol.set(col, list);
    }
    let maxRowIdx = Math.max(0, nextLeafRow - 1);
    for (const list of nodesByCol.values()) {
      list.sort((a, b) => (rowY.get(a.node_id) ?? 0) - (rowY.get(b.node_id) ?? 0));
      let prevY = -Infinity;
      for (const item of list) {
        let curY = rowY.get(item.node_id) ?? 0;
        if (curY < prevY + 1) {
          curY = prevY + 1;
          rowY.set(item.node_id, curY);
        }
        prevY = curY;
        if (curY > maxRowIdx) maxRowIdx = curY;
      }
    }

    const nodePositions = new Map<
      string,
      { item: ChainOpportunity; x: number; y: number; width: number; height: number }
    >();
    for (const item of visibleItems) {
      const col = layerIndexMap.get(Number(item.layer ?? 0)) ?? 0;
      const yIdx = rowY.get(item.node_id) ?? 0;
      nodePositions.set(item.node_id, {
        item,
        x: padX + col * colWidth + (colWidth - nodeWidth) / 2,
        y: padTop + yIdx * rowStep,
        width: nodeWidth,
        height: nodeHeight,
      });
    }

    const edges: Array<{ id: string; fromId: string; toId: string; d: string }> = [];
    for (const item of visibleItems) {
      const pid = item.parent_node_id;
      if (!pid || !nodePositions.has(pid) || pid === item.node_id) continue;
      const parentPos = nodePositions.get(pid)!;
      const childPos = nodePositions.get(item.node_id)!;
      const x1 = parentPos.x + parentPos.width;
      const y1 = parentPos.y + parentPos.height / 2;
      const x2 = childPos.x;
      const y2 = childPos.y + childPos.height / 2;
      const dx = Math.max(28, Math.abs(x2 - x1) * 0.48);
      edges.push({
        id: `${pid}->${item.node_id}`,
        fromId: pid,
        toId: item.node_id,
        d: `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`,
      });
    }

    const lanes = layerNums.map((layer, idx) => ({
      layer,
      label: layerLabels.get(layer) ?? `Layer ${layer}`,
      x: padX + idx * colWidth,
      width: colWidth - 10,
    }));

    const svgWidth = Math.max(760, padX * 2 + layerNums.length * colWidth);
    const svgHeight = Math.max(260, padTop + (maxRowIdx + 1) * rowStep + padBottom);

    return {
      lanes,
      nodes: Array.from(nodePositions.values()),
      edges,
      svgWidth,
      svgHeight,
    };
  }, [visibleItems]);

  const handleGoParent = () => {
    const curId = scopeMode === 'node' ? focusNodeId : scopeMode === 'subchain' ? focusSubchainId : '';
    const parentId = curId ? byId.get(curId)?.parent_node_id : null;
    if (parentId && byId.has(parentId)) {
      setScopeMode('node');
      setFocusNodeId(parentId);
      onSelect(parentId);
    } else {
      setScopeMode('global');
      setFocusNodeId('');
      setFocusSubchainId('');
    }
  };

  if (opportunities.length === 0) {
    return <p className="muted">当前领域暂无产业链图谱节点。</p>;
  }

  return (
    <div className="chain-graph-workspace" data-testid="chain-mindmap-workspace">
      <div className="chain-graph-toolbar">
        <div>
          <strong className="flex items-center gap-1.5">
            <GitBranch size={15} />
            <span>产业链思维导图（{visibleItems.length}/{opportunities.length} 节点 · {layout.edges.length} 脉络）</span>
          </strong>
          {breadcrumb.length > 0 && (
            <div className="chain-graph-breadcrumb">
              <button
                type="button"
                className="text-left hover:underline"
                onClick={() => {
                  setScopeMode('global');
                  setFocusNodeId('');
                  setFocusSubchainId('');
                }}
              >
                全局产业链
              </button>
              {breadcrumb.map((node) => (
                <span key={node.node_id}>
                  {' / '}
                  <button
                    type="button"
                    className="hover:underline"
                    onClick={() => {
                      setScopeMode('node');
                      setFocusNodeId(node.node_id);
                      onSelect(node.node_id);
                    }}
                  >
                    {node.node_name}
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
        <div className="chain-graph-toolbar-actions">
          {scopeMode !== 'global' && (
            <>
              <button type="button" className="chain-graph-action" onClick={handleGoParent}>
                返回上级
              </button>
              <button
                type="button"
                className="chain-graph-action"
                onClick={() => {
                  setScopeMode('global');
                  setFocusNodeId('');
                  setFocusSubchainId('');
                }}
              >
                全局视角
              </button>
            </>
          )}
        </div>
      </div>

      <div className="chain-graph-scope-nav">
        <button
          type="button"
          className={`chain-graph-action ${scopeMode === 'global' ? 'active' : ''}`}
          onClick={() => {
            setScopeMode('global');
            setFocusNodeId('');
            setFocusSubchainId('');
          }}
        >
          全局产业链
        </button>

        {topSubchains.length > 0 && (
          <label className="chain-graph-scope-field">
            <span>一级子链</span>
            <select
              value={scopeMode === 'subchain' ? focusSubchainId : ''}
              onChange={(e) => {
                const val = e.target.value;
                if (!val) {
                  setScopeMode('global');
                  setFocusSubchainId('');
                } else {
                  setFocusSubchainId(val);
                  setScopeMode('subchain');
                  onSelect(val);
                }
              }}
            >
              <option value="">全部子链</option>
              {topSubchains.map((item) => (
                <option key={item.node_id} value={item.node_id}>
                  {item.node_name}
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="chain-graph-scope-field">
          <span>聚焦节点</span>
          <select
            value={scopeMode === 'node' ? focusNodeId : ''}
            onChange={(e) => {
              const val = e.target.value;
              if (!val) {
                setScopeMode('global');
                setFocusNodeId('');
              } else {
                setFocusNodeId(val);
                setScopeMode('node');
                onSelect(val);
              }
            }}
          >
            <option value="">不限（展开全图）</option>
            {opportunities.map((item) => (
              <option key={item.node_id} value={item.node_id}>
                L{item.layer ?? 0} · {item.node_name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="chain-graph-frame">
        <svg
          className="chain-graph-svg"
          width={layout.svgWidth}
          height={layout.svgHeight}
          viewBox={`0 0 ${layout.svgWidth} ${layout.svgHeight}`}
          role="img"
          aria-label="产业链层级思维导图"
          data-testid="chain-mindmap-svg"
        >
          <g className="chain-graph-lanes">
            {layout.lanes.map((lane) => (
              <g key={lane.layer}>
                <rect
                  className="chain-graph-lane"
                  x={lane.x}
                  y={10}
                  width={lane.width}
                  height={layout.svgHeight - 20}
                  rx={12}
                />
                <text className="chain-graph-layer-label" x={lane.x + 12} y={32}>
                  L{lane.layer} · {truncateGraphLabel(lane.label, 14)}
                </text>
              </g>
            ))}
          </g>

          <g className="chain-graph-edges">
            {layout.edges.map((edge) => {
              const active = edge.fromId === selectedNodeId || edge.toId === selectedNodeId;
              return (
                <path
                  key={edge.id}
                  className={`chain-graph-edge${active ? ' is-active' : ''}`}
                  d={edge.d}
                />
              );
            })}
          </g>

          <g className="chain-graph-nodes">
            {layout.nodes.map(({ item, x, y, width, height }) => {
              const selected = item.node_id === selectedNodeId;
              const heat = heatmapById.get(item.node_id);
              const pct1d = heat?.pct_1d_median ?? null;
              const heatClass =
                pct1d !== null && Number.isFinite(pct1d)
                  ? pct1d > 0.05
                    ? ' heat-up'
                    : pct1d < -0.05
                      ? ' heat-down'
                      : ''
                  : '';
              const metricLabel =
                pct1d !== null && Number.isFinite(pct1d)
                  ? `${pct1d > 0 ? '+' : ''}${pct1d.toFixed(1)}%`
                  : item.total_score !== null && item.total_score !== undefined
                    ? numberValue(item.total_score, 1)
                    : '—';
              const childCount = childrenMap.get(item.node_id)?.length ?? 0;
              const stockCount = item.a_share_tickers?.length ?? heat?.valid_count ?? 0;

              return (
                <g
                  key={item.node_id}
                  className={`chain-graph-node${selected ? ' selected' : ''}${heatClass}`}
                  transform={`translate(${x}, ${y})`}
                  role="button"
                  tabIndex={0}
                  aria-label={`${item.node_name} ${metricLabel}`}
                  onClick={() => onSelect(item.node_id)}
                  onDoubleClick={() => {
                    if (childCount > 0) {
                      setFocusNodeId(item.node_id);
                      setScopeMode('node');
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onSelect(item.node_id);
                    }
                  }}
                >
                  <title>
                    {`${item.node_name} (L${item.layer ?? 0} ${item.layer_name ?? ''})\n1D 涨跌: ${
                      pct1d !== null && Number.isFinite(pct1d) ? `${pct1d > 0 ? '+' : ''}${pct1d.toFixed(2)}%` : '—'
                    } | 评分: ${item.total_score !== null && item.total_score !== undefined ? numberValue(item.total_score, 1) : '—'} | 标的: ${stockCount} 只${
                      childCount > 0 ? '（双击聚焦子链）' : ''
                    }`}
                  </title>
                  <rect width={width} height={height} rx={10} />
                  <text className="chain-graph-node-name" x={12} y={24}>
                    {truncateGraphLabel(item.node_name, 11)}
                  </text>
                  <text className="chain-graph-node-score" x={width - 10} y={24} textAnchor="end">
                    {metricLabel}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>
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
