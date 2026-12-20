import { useEffect, useMemo } from 'react';
import * as echarts from 'echarts/core';
import { GraphChart } from 'echarts/charts';
import { TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { useECharts } from '../charts/useECharts';
import { useTheme } from '../../features/theme/ThemeProvider';
import type { GraphNode, GraphEdge } from '../../api/workbench';
import { positionNodes, nodeColor } from './layout';
import type { ImpactMark } from './semantics';
import { edgeColor, type EdgeColorMode } from './edgeSemantics';

echarts.use([GraphChart, TooltipComponent, CanvasRenderer]);

export default function GraphCanvas2D({
  nodes,
  edges,
  selected,
  highlights,
  newsMode,
  onSelect,
  layered,
  focusedEdge,
  edgeColorMode = 'kind',
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selected: string;
  highlights: Map<string, ImpactMark>;
  newsMode: boolean;
  onSelect: (id: string) => void;
  layered: boolean;
  focusedEdge?: string;
  edgeColorMode?: EdgeColorMode;
}) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const option = useMemo(
    () => ({
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        renderMode: 'richText',
        backgroundColor: isDark ? '#0f172a' : '#ffffff',
        borderColor: isDark ? '#334155' : '#cbd5e1',
        textStyle: { color: isDark ? '#f1f5f9' : '#0f172a', fontSize: 12 },
        formatter: (p: unknown) => {
          const item = p as { name?: string; data?: { id?: string }; dataType?: string };
          return `${item.name || ''}${
            item.dataType === 'node'
              ? ` · ${highlights.get(item.data?.id || '')?.label || (newsMode ? '无最终影响记录' : '')}`
              : ''
          }`;
        },
      },
      series: [
        {
          type: 'graph',
          layout: 'none',
          roam: true,
          scaleLimit: { min: 0.4, max: 8 },
          left: 35,
          right: 160,
          top: 40,
          bottom: 65,
          preserveAspect: 'contain',
          preserveAspectAlign: 'left',
          data: positionNodes(nodes, layered, true).map((n) => ({
            ...n,
            symbol: n.kind === 'structure' ? 'rect' : 'circle',
            symbolSize: n.id === selected ? 19 : 11,
            itemStyle: { color: nodeColor(n, selected, highlights, newsMode) },
            label: {
              show: layered || n.id === selected || nodes.length <= 24,
              position: 'right',
              width: 130,
              overflow: 'truncate',
              fontSize: 12,
              color: isDark ? '#e2e8f0' : '#1e293b',
            },
            emphasis: { label: { show: true } },
          })),
          links: edges
            .filter((e) => !selected || e.source === selected || e.target === selected)
            .map((e) => ({
              ...e,
              lineStyle:
                e.id === focusedEdge
                  ? { color: '#f59e0b', width: 4, opacity: 1 }
                  : edgeColorMode === 'role_polarity'
                    ? { color: edgeColor(e, edgeColorMode, isDark), width: 2, opacity: 0.85 }
                    : undefined,
              name: `${nodes.find((n) => n.id === e.source)?.name} → ${
                nodes.find((n) => n.id === e.target)?.name
              }`,
            })),
          edgeSymbol: ['none', 'arrow'],
          edgeSymbolSize: 6,
          lineStyle: {
            color: isDark ? '#64748b' : '#94a3b8',
            opacity: 0.68,
            curveness: 0.06,
          },
          labelLayout: { hideOverlap: true },
        },
      ],
    }),
    [nodes, edges, selected, highlights, newsMode, layered, focusedEdge, isDark, edgeColorMode],
  );

  const host = useECharts(echarts, option);

  useEffect(() => {
    const chart = host.current ? echarts.getInstanceByDom(host.current) : undefined;
    const handler = (p: { data?: unknown; dataType?: string }) => {
      if (p.dataType === 'node') onSelect((p.data as GraphNode).id);
    };
    chart?.on('click', handler);
    return () => {
      if (chart && !chart.isDisposed()) chart.off('click', handler);
    };
  }, [onSelect, host]);

  return (
    <div className="wb-canvas wb-flat-frame">
      <div className="wb-flat-chart" ref={host} aria-label="图谱二维画布" />
    </div>
  );
}
