import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { GitBranch, Maximize2, Minimize2, Minus, Plus, Scan } from 'lucide-react';
import type { ChainHeatmapNode, ChainOpportunity, DomainChainMarketHeatmap } from '../../api/client';
import { numberValue } from '../../utils/display';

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
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(() => new Set());
  const [zoom, setZoom] = useState<number>(1);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const frameRef = useRef<HTMLDivElement | null>(null);
  const dragStateRef = useRef<{ active: boolean; startX: number; startY: number; scrollLeft: number; scrollTop: number }>({
    active: false,
    startX: 0,
    startY: 0,
    scrollLeft: 0,
    scrollTop: 0,
  });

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
      if (pid && byId.has(pid) && pid !== item.node_id) {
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

  const descendantCountMap = useMemo(() => {
    const counts = new Map<string, number>();
    const countOf = (id: string, visiting = new Set<string>()): number => {
      if (counts.has(id)) return counts.get(id)!;
      if (visiting.has(id)) return 0;
      visiting.add(id);
      let total = 0;
      for (const child of childrenMap.get(id) ?? []) {
        total += 1 + countOf(child.node_id, visiting);
      }
      counts.set(id, total);
      return total;
    };
    for (const item of opportunities) {
      countOf(item.node_id);
    }
    return counts;
  }, [opportunities, childrenMap]);

  const minLayer = useMemo(
    () => opportunities.reduce((acc, item) => Math.min(acc, Number(item.layer ?? 99)), 99),
    [opportunities],
  );

  const spineCollapseSet = useCallback(() => {
    const next = new Set<string>();
    for (const item of opportunities) {
      const layer = Number(item.layer ?? 0);
      if (layer >= minLayer + 1 && (childrenMap.get(item.node_id)?.length ?? 0) > 0) {
        next.add(item.node_id);
      }
    }
    return next;
  }, [opportunities, minLayer, childrenMap]);

  // Reset fold & zoom smartly whenever domain opportunities change
  const oppSignature = useMemo(
    () => opportunities.map((o) => o.node_id).join('|'),
    [opportunities],
  );

  useEffect(() => {
    setZoom(1);
    if (opportunities.length > 24) {
      setCollapsedIds(spineCollapseSet());
    } else {
      setCollapsedIds(new Set());
    }
  }, [oppSignature, opportunities.length, spineCollapseSet]);

  useEffect(() => {
    if (!isFullscreen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isFullscreen]);

  const topSubchains = useMemo(() => {
    const roots = opportunities.filter((item) => !item.parent_node_id || !byId.has(item.parent_node_id));
    const layer1 = opportunities.filter((item) => Number(item.layer ?? -1) === minLayer + 1);
    const candidates = layer1.length > 0 ? layer1 : roots;
    return [...candidates].sort(
      (a, b) => (b.total_score ?? -1) - (a.total_score ?? -1) || a.node_name.localeCompare(b.node_name, 'zh-CN'),
    );
  }, [opportunities, byId, minLayer]);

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

  const scopeItems = useMemo(() => {
    if (scopeMode === 'global') return opportunities;
    const anchorId = scopeMode === 'subchain' ? focusSubchainId : focusNodeId;
    if (!anchorId || !byId.has(anchorId)) return opportunities;

    const included = new Set<string>();
    let cursor: string | null | undefined = anchorId;
    while (cursor && byId.has(cursor) && !included.has(cursor)) {
      included.add(cursor);
      cursor = byId.get(cursor)?.parent_node_id;
    }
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

  // Apply branch folding (only hides descendants of collapsed ancestors)
  const visibleItems = useMemo(() => {
    if (collapsedIds.size === 0) return scopeItems;
    const scopeSet = new Set(scopeItems.map((i) => i.node_id));
    const isHidden = (item: ChainOpportunity): boolean => {
      let cur = item.parent_node_id;
      const seen = new Set<string>([item.node_id]);
      while (cur && scopeSet.has(cur) && !seen.has(cur)) {
        if (collapsedIds.has(cur)) return true;
        seen.add(cur);
        cur = byId.get(cur)?.parent_node_id;
      }
      return false;
    };
    return scopeItems.filter((item) => !isHidden(item));
  }, [scopeItems, collapsedIds, byId]);

  const toggleCollapse = useCallback((nodeId: string) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(nodeId)) {
        next.delete(nodeId);
      } else {
        next.add(nodeId);
      }
      return next;
    });
  }, []);

  const expandNodeSubtree = useCallback((nodeId: string) => {
    setCollapsedIds((prev) => {
      if (prev.size === 0) return prev;
      const next = new Set(prev);
      const queue = [nodeId];
      while (queue.length > 0) {
        const cur = queue.shift()!;
        next.delete(cur);
        for (const child of childrenMap.get(cur) ?? []) {
          queue.push(child.node_id);
        }
      }
      return next;
    });
  }, [childrenMap]);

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

    // Compact geometry for crisp overview & higher information density
    const colWidth = 204;
    const nodeWidth = 166;
    const nodeHeight = 30;
    const rowStep = 38;
    const padX = 18;
    const padTop = 38;
    const padBottom = 18;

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
        x: padX + col * colWidth + (colWidth - nodeWidth) / 2 - 6,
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
      const dx = Math.max(22, Math.abs(x2 - x1) * 0.48);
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

    const svgWidth = Math.max(640, padX * 2 + layerNums.length * colWidth);
    const svgHeight = Math.max(210, padTop + (maxRowIdx + 1) * rowStep + padBottom);

    return {
      lanes,
      nodes: Array.from(nodePositions.values()),
      edges,
      svgWidth,
      svgHeight,
    };
  }, [visibleItems]);

  const handleFitToView = useCallback(() => {
    const el = frameRef.current;
    if (!el) return;
    const availW = Math.max(320, el.clientWidth - 16);
    const availH = Math.max(200, el.clientHeight - 16);
    const ratio = Math.min(availW / layout.svgWidth, availH / layout.svgHeight, 1.05);
    setZoom(Math.max(0.45, Math.min(1.15, Math.round(ratio * 100) / 100)));
  }, [layout.svgWidth, layout.svgHeight]);

  const handleGoParent = () => {
    const curId = scopeMode === 'node' ? focusNodeId : scopeMode === 'subchain' ? focusSubchainId : '';
    const parentId = curId ? byId.get(curId)?.parent_node_id : null;
    if (parentId && byId.has(parentId)) {
      setScopeMode('node');
      setFocusNodeId(parentId);
      expandNodeSubtree(parentId);
      onSelect(parentId);
    } else {
      setScopeMode('global');
      setFocusNodeId('');
      setFocusSubchainId('');
    }
  };

  const handleFrameMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const target = e.target as Element | null;
    if (target?.closest('.chain-graph-node, .chain-graph-fold-btn, button, select')) return;
    const el = frameRef.current;
    if (!el) return;
    dragStateRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      scrollLeft: el.scrollLeft,
      scrollTop: el.scrollTop,
    };
    setIsDragging(true);
  };

  const handleFrameMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const st = dragStateRef.current;
    if (!st.active) return;
    const el = frameRef.current;
    if (!el) return;
    el.scrollLeft = st.scrollLeft - (e.clientX - st.startX);
    el.scrollTop = st.scrollTop - (e.clientY - st.startY);
  };

  const stopDragging = () => {
    if (dragStateRef.current.active) {
      dragStateRef.current.active = false;
      setIsDragging(false);
    }
  };

  const handleFrameWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const delta = e.deltaY > 0 ? -0.1 : 0.1;
    setZoom((prev) => Math.max(0.45, Math.min(1.8, Math.round((prev + delta) * 100) / 100)));
  };

  if (opportunities.length === 0) {
    return <p className="muted">当前领域暂无产业链图谱节点。</p>;
  }

  const hasCollapsed = collapsedIds.size > 0;
  const renderedWidth = Math.round(layout.svgWidth * zoom);
  const renderedHeight = Math.round(layout.svgHeight * zoom);

  return (
    <div
      className={`chain-graph-workspace${isFullscreen ? ' is-fullscreen' : ''}`}
      data-testid="chain-mindmap-workspace"
    >
      {/* Single-row compact toolbar */}
      <div className="chain-graph-bar">
        <div className="chain-graph-bar-left">
          <strong className="chain-graph-title">
            <GitBranch size={14} />
            <span>{visibleItems.length}/{opportunities.length} 节点</span>
          </strong>

          <button
            type="button"
            className={`chain-graph-action${scopeMode === 'global' ? ' active' : ''}`}
            onClick={() => {
              setScopeMode('global');
              setFocusNodeId('');
              setFocusSubchainId('');
            }}
          >
            全局
          </button>

          {topSubchains.length > 0 && (
            <select
              className="chain-graph-select"
              aria-label="一级子链筛选"
              value={scopeMode === 'subchain' ? focusSubchainId : ''}
              onChange={(e) => {
                const val = e.target.value;
                if (!val) {
                  setScopeMode('global');
                  setFocusSubchainId('');
                } else {
                  setFocusSubchainId(val);
                  setScopeMode('subchain');
                  expandNodeSubtree(val);
                  onSelect(val);
                }
              }}
            >
              <option value="">一级子链（全部）</option>
              {topSubchains.map((item) => (
                <option key={item.node_id} value={item.node_id}>
                  {item.node_name}
                </option>
              ))}
            </select>
          )}

          <select
            className="chain-graph-select"
            aria-label="聚焦节点筛选"
            value={scopeMode === 'node' ? focusNodeId : ''}
            onChange={(e) => {
              const val = e.target.value;
              if (!val) {
                setScopeMode('global');
                setFocusNodeId('');
              } else {
                setFocusNodeId(val);
                setScopeMode('node');
                expandNodeSubtree(val);
                onSelect(val);
              }
            }}
          >
            <option value="">聚焦节点…</option>
            {opportunities.map((item) => (
              <option key={item.node_id} value={item.node_id}>
                L{item.layer ?? 0} · {item.node_name}
              </option>
            ))}
          </select>

          {scopeMode !== 'global' && (
            <button type="button" className="chain-graph-action" onClick={handleGoParent}>
              返回上级
            </button>
          )}
        </div>

        <div className="chain-graph-bar-right">
          <div className="chain-graph-btn-group" role="group" aria-label="分支展开控制">
            <button
              type="button"
              className={`chain-graph-action${hasCollapsed ? ' active' : ''}`}
              title="仅保留 L0-L1 主干，折叠深层分支"
              onClick={() => setCollapsedIds(spineCollapseSet())}
            >
              主干
            </button>
            <button
              type="button"
              className={`chain-graph-action${!hasCollapsed ? ' active' : ''}`}
              title="展开全部产业链分支"
              onClick={() => setCollapsedIds(new Set())}
            >
              全展开
            </button>
          </div>

          <div className="chain-graph-btn-group" role="group" aria-label="画布缩放控制">
            <button
              type="button"
              className="chain-graph-icon-btn"
              title="缩小（Ctrl+滚轮）"
              aria-label="缩小"
              onClick={() => setZoom((z) => Math.max(0.45, Math.round((z - 0.15) * 100) / 100))}
            >
              <Minus size={12} />
            </button>
            <button
              type="button"
              className="chain-graph-zoom-label"
              title="点击重置为 100%"
              onClick={() => setZoom(1)}
            >
              {Math.round(zoom * 100)}%
            </button>
            <button
              type="button"
              className="chain-graph-icon-btn"
              title="放大（Ctrl+滚轮）"
              aria-label="放大"
              onClick={() => setZoom((z) => Math.min(1.8, Math.round((z + 0.15) * 100) / 100))}
            >
              <Plus size={12} />
            </button>
            <button
              type="button"
              className="chain-graph-icon-btn"
              title="适配当前画布视野"
              aria-label="适配画布"
              onClick={handleFitToView}
            >
              <Scan size={12} />
            </button>
          </div>

          <button
            type="button"
            className="chain-graph-action inline-flex items-center gap-1"
            title={isFullscreen ? '退出全屏（Esc）' : '全屏精读思维导图'}
            onClick={() => setIsFullscreen((v) => !v)}
          >
            {isFullscreen ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
            <span>{isFullscreen ? '退出全屏' : '全屏'}</span>
          </button>
        </div>
      </div>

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
                  expandNodeSubtree(node.node_id);
                  onSelect(node.node_id);
                }}
              >
                {node.node_name}
              </button>
            </span>
          ))}
        </div>
      )}

      <div
        ref={frameRef}
        className={`chain-graph-frame${isDragging ? ' is-dragging' : ''}`}
        onMouseDown={handleFrameMouseDown}
        onMouseMove={handleFrameMouseMove}
        onMouseUp={stopDragging}
        onMouseLeave={stopDragging}
        onWheel={handleFrameWheel}
      >
        <svg
          className="chain-graph-svg"
          width={renderedWidth}
          height={renderedHeight}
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
                  y={8}
                  width={lane.width}
                  height={layout.svgHeight - 16}
                  rx={10}
                />
                <text className="chain-graph-layer-label" x={lane.x + 10} y={26}>
                  L{lane.layer} · {truncateGraphLabel(lane.label, 12)}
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
              const hiddenDescCount = descendantCountMap.get(item.node_id) ?? 0;
              const isCollapsed = collapsedIds.has(item.node_id);
              const stockCount = item.a_share_tickers?.length ?? heat?.valid_count ?? 0;

              return (
                <g key={item.node_id} transform={`translate(${x}, ${y})`}>
                  <g
                    className={`chain-graph-node${selected ? ' selected' : ''}${heatClass}`}
                    role="button"
                    tabIndex={0}
                    aria-label={`${item.node_name} ${metricLabel}`}
                    onClick={() => onSelect(item.node_id)}
                    onDoubleClick={() => {
                      if (childCount > 0) {
                        setFocusNodeId(item.node_id);
                        setScopeMode('node');
                        expandNodeSubtree(item.node_id);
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
                        childCount > 0 ? '（点右侧圆点折叠/展开，双击聚焦子链）' : ''
                      }`}
                    </title>
                    <rect width={width} height={height} rx={8} />
                    <text className="chain-graph-node-name" x={9} y={19}>
                      {truncateGraphLabel(item.node_name, 9)}
                    </text>
                    <text className="chain-graph-node-score" x={width - 8} y={19} textAnchor="end">
                      {metricLabel}
                    </text>
                  </g>

                  {childCount > 0 && (
                    <g
                      className={`chain-graph-fold-btn${isCollapsed ? ' is-collapsed' : ''}`}
                      transform={`translate(${width + 10}, ${height / 2})`}
                      role="button"
                      tabIndex={0}
                      aria-label={isCollapsed ? `展开 ${item.node_name} 下级 ${hiddenDescCount} 个节点` : `收起 ${item.node_name} 下级分支`}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleCollapse(item.node_id);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          e.stopPropagation();
                          toggleCollapse(item.node_id);
                        }
                      }}
                    >
                      <title>{isCollapsed ? `点击展开 ${hiddenDescCount} 个下级节点` : '点击收起下级分支'}</title>
                      <rect x={-11} y={-8} width={22} height={16} rx={8} />
                      <text x={0} y={3.5} textAnchor="middle">
                        {isCollapsed ? `+${hiddenDescCount}` : '−'}
                      </text>
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        </svg>
      </div>
    </div>
  );
}

export default ChainGraphView;
