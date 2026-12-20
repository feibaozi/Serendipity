import { Component, lazy, Suspense, type ReactNode } from 'react';
import { Compass, RotateCcw, X } from 'lucide-react';
import type { GraphEdge, GraphNode, WorkbenchGraph } from '../../api/workbench';
import type { ImpactMark } from './semantics';
import type { CanvasMode, EdgeColorMode } from './edgeSemantics';

const GraphCanvas = lazy(() => import('./GraphCanvas'));
const GraphCanvas2D = lazy(() => import('./GraphCanvas2D'));
const WorkflowView = lazy(() => import('./WorkflowView'));

class CanvasBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <p role="alert" className="p-4 text-xs" style={{ color: 'var(--up)' }}>
        三维画布不可用；仍可从左侧对象列表与右侧卡片查看完整详情，或切换至「2D 分层拓扑」。
      </p>
    ) : (
      this.props.children
    );
  }
}

interface WorkbenchStageProps {
  data: WorkbenchGraph | null;
  error: string;
  view: string;
  domain: string;
  run: string;
  canvasMode: CanvasMode;
  edgeColorMode: EdgeColorMode;
  visibleNodes: GraphNode[];
  visibleEdges: GraphEdge[];
  displaySelected: string;
  focusedEdgeId?: string;
  highlights: Map<string, ImpactMark>;
  reset: number;
  taskOffset: number;
  onTaskOffsetChange: (next: number) => void;
  onSnapshot: (article: WorkbenchGraph['article']) => void;
  onSelectNode: (id: string) => void;
  onClearSelection: () => void;
  onResetCamera: () => void;
  onWorkflowTask: (key: string, objectId: string) => void;
  onWorkflowObject: (objectId: string) => void;
}

export function WorkbenchStage({
  data,
  error,
  view,
  domain,
  run,
  canvasMode,
  edgeColorMode,
  visibleNodes,
  visibleEdges,
  displaySelected,
  focusedEdgeId,
  highlights,
  reset,
  taskOffset,
  onTaskOffsetChange,
  onSnapshot,
  onSelectNode,
  onClearSelection,
  onResetCamera,
  onWorkflowTask,
  onWorkflowObject,
}: WorkbenchStageProps) {
  return (
    <section className="wb-stage" aria-label="图谱画布">
      {view === 'workflow' ? (
        <div className="h-full overflow-auto p-3">
          <Suspense fallback={<p className="p-4 text-xs">加载流程…</p>}>
            <WorkflowView
              runKey={run}
              graph={data}
              onSnapshot={onSnapshot}
              offset={taskOffset}
              setOffset={onTaskOffsetChange}
              onTask={onWorkflowTask}
              onObject={onWorkflowObject}
            />
          </Suspense>
        </div>
      ) : (
        <>
          <div className="wb-hud-top" data-panel="workbench-hud">
            <div className="wb-hud-chip tabular">
              <Compass size={13} style={{ color: 'var(--accent)' }} />
              <span>
                {canvasMode === '3d'
                  ? '3D 力导向'
                  : canvasMode === '2d'
                    ? '2D 分层拓扑'
                    : '聚焦 1-Hop 子图'}
              </span>
              <span style={{ color: 'var(--fg-muted)' }}>·</span>
              <span>{visibleNodes.length} 节点</span>
              <span>{visibleEdges.length} 边</span>
            </div>
            <div className="flex items-center gap-1.5 pointer-events-auto">
              {displaySelected && (
                <button
                  type="button"
                  className="wb-icon-btn"
                  onClick={onClearSelection}
                  title="取消选中节点"
                >
                  <X size={13} />
                  <span>清除聚焦</span>
                </button>
              )}
              <button
                type="button"
                className="wb-icon-btn"
                title="重置视角"
                aria-label="重置视角"
                onClick={onResetCamera}
              >
                <RotateCcw size={14} />
                <span>重置视角</span>
              </button>
            </div>
          </div>

          {data ? (
            <CanvasBoundary key={canvasMode === '3d' ? '3d' : '2d'}>
              <Suspense fallback={<p className="p-6 text-xs">加载画布…</p>}>
                {canvasMode === '3d' ? (
                  <GraphCanvas
                    nodes={visibleNodes}
                    edges={visibleEdges}
                    selected={displaySelected}
                    highlights={highlights}
                    newsMode={!!data.article}
                    onSelect={onSelectNode}
                    reset={reset}
                    layered={view === 'chain'}
                    edgeColorMode={edgeColorMode}
                  />
                ) : (
                  <GraphCanvas2D
                    key={`${view}/${domain}/${run}/${canvasMode}/${displaySelected}/${edgeColorMode}/${reset}`}
                    nodes={visibleNodes}
                    edges={visibleEdges}
                    focusedEdge={view === 'global' ? focusedEdgeId : undefined}
                    selected={displaySelected}
                    highlights={highlights}
                    newsMode={!!data.article}
                    onSelect={onSelectNode}
                    layered={view === 'chain' || canvasMode === '2d'}
                    edgeColorMode={edgeColorMode}
                  />
                )}
              </Suspense>
            </CanvasBoundary>
          ) : (
            <p role="status" className="p-6 text-xs" style={{ color: 'var(--fg-muted)' }}>
              {error ? '图谱不可用' : '加载图谱…'}
            </p>
          )}

          <div className="wb-hud-legend">
            <div className="wb-hud-legend-pill">
              {edgeColorMode === 'role_polarity'
                ? '绿:需求拉动(+1) · 橙红:成本挤压(-1) · 紫:技术替代(-1) · 蓝:供应瓶颈(+1) · 金:公司暴露'
                : data?.article
                  ? '红:正向 · 绿:负向 · 紫:双向 · 蓝灰:中性 · 赭黄:待定 · 金/放大:选中'
                  : '蓝:产业对象 · 紫:公司终点 · 灰:结构分组 · 金:选中'}
              {' · '}
              {view === 'chain' ? '产业链层级边' : '潜在业务边'}
              {displaySelected ? ' · 仅显邻接边' : ''}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
