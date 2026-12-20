import { useEffect, useMemo, useRef, useState } from 'react';
import ForceGraph3D, { type ForceGraphMethods } from 'react-force-graph-3d';
import type { GraphNode, GraphEdge } from '../../api/workbench';
import { useTheme } from '../../features/theme/ThemeProvider';
import { positionNodes, nodeColor } from './layout';
import type { ImpactMark } from './semantics';
import { edgeColor, type EdgeColorMode } from './edgeSemantics';

export default function GraphCanvas({
  nodes,
  edges,
  selected,
  highlights,
  newsMode,
  onSelect,
  reset,
  layered = false,
  edgeColorMode = 'kind',
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selected: string;
  highlights: Map<string, ImpactMark>;
  newsMode: boolean;
  onSelect: (id: string) => void;
  reset: number;
  layered?: boolean;
  edgeColorMode?: EdgeColorMode;
}) {
  const { theme, reducedMotion } = useTheme();
  const isDark = theme === 'dark';
  const host = useRef<HTMLDivElement>(null);
  const graph = useRef<ForceGraphMethods | undefined>(undefined);
  const [size, setSize] = useState({ width: 600, height: 600 });

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height }),
    );
    if (host.current) observer.observe(host.current);
    return () => observer.disconnect();
  }, []);

  const data = useMemo(
    () => ({
      nodes: positionNodes(nodes, layered).map((node) => ({
        ...node,
        fx: node.x,
        fy: node.y,
        fz: node.z,
      })),
      links: edges.map((edge) => ({ ...edge })),
    }),
    [nodes, edges, layered],
  );

  // Reset camera overview
  useEffect(() => {
    const radius = Math.max(200, ...data.nodes.map((n) => Math.hypot(n.x, n.y, n.z) + 35));
    const distance = Math.max(
      580,
      radius / (Math.tan(Math.PI / 7.2) * Math.min(1, size.width / Math.max(1, size.height))),
    );
    graph.current?.cameraPosition(
      layered
        ? { x: distance * 0.42, y: distance * 0.25, z: distance * 0.87 }
        : { x: 0, y: 0, z: distance },
      { x: 0, y: 0, z: 0 },
      reducedMotion ? 0 : 400,
    );
  }, [reset, data, size, layered, reducedMotion]);

  // Smoothly focus camera on selected node
  useEffect(() => {
    if (!selected) return;
    const target = data.nodes.find((n) => n.id === selected);
    if (!target) return;
    const dist = 260;
    const norm = Math.hypot(target.x, target.y, target.z) || 1;
    const ratio = 1 + dist / norm;
    graph.current?.cameraPosition(
      {
        x: target.x * ratio + 40,
        y: target.y * ratio + 30,
        z: target.z * ratio + (Math.abs(target.z) < 40 ? dist : 0),
      },
      { x: target.x, y: target.y, z: target.z },
      reducedMotion ? 0 : 520,
    );
  }, [selected, data, reducedMotion]);

  return (
    <div className="wb-canvas" ref={host} aria-label="匹配图谱三维画布">
      <ForceGraph3D
        ref={graph}
        {...size}
        graphData={data}
        backgroundColor={isDark ? '#070b14' : '#f4f6f8'}
        showNavInfo={false}
        enableNodeDrag={false}
        cooldownTicks={0}
        nodeRelSize={4}
        nodeLabel={(node) => {
          const el = document.createElement('span');
          el.textContent = `${node.name} · ${
            highlights.get(String(node.id))?.label || (newsMode ? '无最终影响记录' : '')
          }`;
          return el.innerHTML;
        }}
        nodeColor={(node) => nodeColor(node as GraphNode, selected, highlights, newsMode)}
        nodeVal={(node) => (node.id === selected ? 3.2 : highlights.has(String(node.id)) ? 2 : 1)}
        linkVisibility={(link) =>
          !selected
          || (typeof link.source === 'object' ? link.source?.id : link.source) === selected
          || (typeof link.target === 'object' ? link.target?.id : link.target) === selected
        }
        linkColor={(link) => edgeColor(link as GraphEdge, edgeColorMode, isDark)}
        linkDirectionalArrowLength={2.5}
        linkDirectionalArrowRelPos={1}
        onNodeClick={(node) => onSelect(String(node.id))}
      />
    </div>
  );
}
