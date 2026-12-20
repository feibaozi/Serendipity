import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { Group, Panel, Separator } from 'react-resizable-panels';
import { ArrowLeft } from 'lucide-react';
import type { Trace } from '../components/workbench/WorkflowView';
import { readWorkbench, type ArticleRecord, type WorkbenchGraph } from '../api/workbench';
import { useTheme } from '../features/theme/ThemeProvider';
import { impactMarks } from '../components/workbench/semantics';
import { WorkbenchToolbar } from '../components/workbench/WorkbenchToolbar';
import { WorkbenchSidebar } from '../components/workbench/WorkbenchSidebar';
import { WorkbenchStage } from '../components/workbench/WorkbenchStage';
import { WorkbenchInspector } from '../components/workbench/WorkbenchInspector';
import type {
  CanvasMode,
  EdgeColorMode,
  KindFilter,
  LeftTab,
  PolarityFilter,
  RoleFilter,
} from '../components/workbench/edgeSemantics';
import './visualWorkbench.css';

const LiveWorkflow = lazy(() => import('../components/workbench/LiveWorkflow'));

export default function VisualWorkbench() {
  const { theme, toggleTheme, reducedMotion, toggleReducedMotion } = useTheme();
  const initial = useMemo(() => new URLSearchParams(location.search), []);

  const [run, setRun] = useState(initial.get('run_key') || '');
  const [domain, setDomain] = useState(initial.get('domain_id') || '');
  const [selected, setSelected] = useState(initial.get('object_id') || initial.get('selected') || '');
  const [chainSelected, setChainSelected] = useState(initial.get('node_id') || '');
  const [view, setView] = useState(
    ['chain', 'workflow', 'live'].includes(initial.get('graph_view') || '') ? initial.get('graph_view')! : 'global',
  );
  const [canvasMode, setCanvasMode] = useState<CanvasMode>(
    initial.get('layout') === '2d' ? '2d' : initial.get('layout') === 'subgraph' ? 'subgraph' : '3d',
  );
  const [edgeColorMode, setEdgeColorMode] = useState<EdgeColorMode>('kind');
  const [leftTab, setLeftTab] = useState<LeftTab>('objects');
  const [kindFilter, setKindFilter] = useState<KindFilter>('all');
  const [roleFilter, setRoleFilter] = useState<RoleFilter>('all');
  const [polarityFilter, setPolarityFilter] = useState<PolarityFilter>('all');
  const [immersive, setImmersive] = useState(false);
  const [showArticleExcerpt, setShowArticleExcerpt] = useState(false);

  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(Number(initial.get('news_offset')) || 0);
  const [taskOffset, setTaskOffset] = useState(Number(initial.get('task_offset')) || 0);
  const [taskKey, setTaskKey] = useState(initial.get('task_key') || '');
  const [trace, setTrace] = useState<Trace | null>(null);
  const restoring = useRef(false);
  const mounted = useRef(false);

  const [articles, setArticles] = useState<{ records: ArticleRecord[]; total: number } | null>(null);
  const [baseData, setData] = useState<WorkbenchGraph | null>(null);
  const [liveArticle, setLiveArticle] = useState<WorkbenchGraph['article']>(null);
  const data = useMemo(
    () => (baseData ? { ...baseData, article: liveArticle?.run_key === run ? liveArticle : baseData.article } : null),
    [baseData, liveArticle, run],
  );
  const [error, setError] = useState('');
  const [listError, setListError] = useState('');
  const [reset, setReset] = useState(0);

  useEffect(() => {
    const restore = () => {
      const p = new URLSearchParams(location.search);
      restoring.current = true;
      setRun(p.get('run_key') || '');
      setDomain(p.get('domain_id') || '');
      setSelected(p.get('object_id') || p.get('selected') || '');
      setChainSelected(p.get('node_id') || '');
      setView(p.get('graph_view') || 'global');
      const l = p.get('layout');
      setCanvasMode(l === '2d' ? '2d' : l === 'subgraph' ? 'subgraph' : '3d');
      setOffset(Number(p.get('news_offset')) || 0);
      setTaskOffset(Number(p.get('task_offset')) || 0);
      setTaskKey(p.get('task_key') || '');
    };
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, []);

  useEffect(() => {
    setTrace(null);
    if (!run || !taskKey) return;
    const c = new AbortController();
    readWorkbench<Trace>(`trace?${new URLSearchParams({ run_key: run, offset: String(taskOffset) })}`, c.signal)
      .then(setTrace)
      .catch((e) => {
        if (!c.signal.aborted) setError(String(e));
      });
    return () => c.abort();
  }, [run, taskKey, taskOffset]);

  useEffect(() => {
    const controller = new AbortController();
    setArticles(null);
    setListError('');
    readWorkbench<{ records: ArticleRecord[]; total: number }>(`articles?offset=${offset}`, controller.signal)
      .then(setArticles)
      .catch((e) => {
        if (!controller.signal.aborted) setListError(String(e));
      });
    return () => controller.abort();
  }, [offset]);

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError('');
    readWorkbench<WorkbenchGraph>(`graph${run ? `?run_key=${encodeURIComponent(run)}` : ''}`, controller.signal)
      .then(setData)
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      });
    return () => controller.abort();
  }, [run]);

  useEffect(() => {
    const params = new URLSearchParams({ tool: 'visual-workbench' });
    if (run) params.set('run_key', run);
    if (domain) params.set('domain_id', domain);
    if (selected) params.set('object_id', selected);
    params.set('graph_view', view);
    params.set('layout', canvasMode);
    if (chainSelected) params.set('node_id', chainSelected);
    if (offset) params.set('news_offset', String(offset));
    if (taskOffset) params.set('task_offset', String(taskOffset));
    if (taskKey) params.set('task_key', taskKey);
    if (restoring.current) {
      restoring.current = false;
      return;
    }
    const url = `?${params}`;
    if (!mounted.current) {
      history.replaceState(null, '', url);
      mounted.current = true;
    } else if (location.search !== url) {
      history.pushState(null, '', url);
    }
  }, [run, domain, selected, view, canvasMode, chainSelected, offset, taskOffset, taskKey]);

  const task = trace?.tasks.items.find((t) => t.task_key === taskKey);
  const focusedEdge = task?.edge_id
    ? data?.edges.find((e) => e.id === task.edge_id && e.source === task.source_id && e.target === task.target_id)
    : undefined;

  const domains = data?.chains.map((c) => c.domain_id) || [];
  const chain = data?.chains.find((c) => c.domain_id === domain);

  const scopeNodes = useMemo(
    () =>
      view === 'chain'
        ? data?.chains.find((c) => c.domain_id === domain)?.nodes || []
        : data?.nodes.filter(
            (n) => !domain || data.bindings.some((b) => b.domain_id === domain && b.object_id === n.id),
          ) || [],
    [data, domain, view],
  );

  const scopeEdges = useMemo(() => {
    const base =
      view === 'chain'
        ? data?.chains.find((c) => c.domain_id === domain)?.edges || []
        : data?.edges.filter(
            (e) => scopeNodes.some((n) => n.id === e.source) && scopeNodes.some((n) => n.id === e.target),
          ) || [];
    if (view !== 'global') return base;
    return base.filter((e) => {
      if (roleFilter !== 'all' && e.role_type !== roleFilter) return false;
      if (polarityFilter === 'positive' && (e.polarity ?? 0) <= 0) return false;
      if (polarityFilter === 'negative' && (e.polarity ?? 0) >= 0) return false;
      return true;
    });
  }, [data, domain, view, scopeNodes, roleFilter, polarityFilter]);

  const marks = useMemo(() => impactMarks(data?.article || null), [data]);
  const highlights = useMemo(
    () => new Map(scopeNodes.filter((n) => n.object_id && marks.has(n.object_id)).map((n) => [n.id, marks.get(n.object_id!)!])),
    [marks, scopeNodes],
  );

  const node =
    view === 'workflow'
      ? undefined
      : view === 'chain'
        ? scopeNodes.find((n) => n.id === chainSelected && (!selected || n.object_id === selected))
          || scopeNodes.find((n) => n.object_id === selected)
        : data?.nodes.find((n) => n.id === selected);
  const displaySelected = node?.id || '';

  const { visibleNodes, visibleEdges } = useMemo(() => {
    if (canvasMode !== 'subgraph' || !displaySelected) {
      return { visibleNodes: scopeNodes, visibleEdges: scopeEdges };
    }
    const neighborEdges = scopeEdges.filter((e) => e.source === displaySelected || e.target === displaySelected);
    const keepIds = new Set<string>([displaySelected]);
    for (const e of neighborEdges) {
      keepIds.add(e.source);
      keepIds.add(e.target);
    }
    return {
      visibleNodes: scopeNodes.filter((n) => keepIds.has(n.id)),
      visibleEdges: neighborEdges,
    };
  }, [canvasMode, displaySelected, scopeNodes, scopeEdges]);

  const filteredTreeNodes = useMemo(() => {
    const q = query.trim().toLowerCase();
    const edgeNodeIds =
      view === 'global' && (roleFilter !== 'all' || polarityFilter !== 'all')
        ? new Set(scopeEdges.flatMap((e) => [e.source, e.target]))
        : null;
    return scopeNodes.filter((n) => {
      if (edgeNodeIds && !edgeNodeIds.has(n.id)) return false;
      if (q && !n.name.toLowerCase().includes(q) && !n.id.toLowerCase().includes(q)) return false;
      if (kindFilter === 'industry') return n.kind !== 'company' && n.kind !== 'structure';
      if (kindFilter === 'company') return n.kind === 'company';
      if (kindFilter === 'structure') return n.kind === 'structure';
      return true;
    });
  }, [scopeNodes, scopeEdges, query, kindFilter, view, roleFilter, polarityFilter]);

  const upstreamEdges = useMemo(
    () => (node ? scopeEdges.filter((e) => e.target === node.id) : []),
    [node, scopeEdges],
  );
  const downstreamEdges = useMemo(
    () => (node ? scopeEdges.filter((e) => e.source === node.id) : []),
    [node, scopeEdges],
  );

  function chooseRun(key: string) {
    setRun(key); setTaskOffset(0); setTaskKey(''); setSelected(''); setChainSelected(''); setShowArticleExcerpt(false);
  }
  function chooseNode(id: string) {
    const chosen = scopeNodes.find((n) => n.id === id) || data?.nodes.find((n) => n.id === id);
    setTaskKey(''); setChainSelected(view === 'chain' ? id : '');
    setSelected(chosen?.object_id || chosen?.id || ''); setShowArticleExcerpt(false);
  }
  function chooseView(next: string) {
    setView(next); setChainSelected('');
    if (next === 'chain' && !domain) setDomain(domains[0] || '');
  }
  function clearSelection() { setSelected(''); setChainSelected(''); }

  if (view === 'live') {
    return (
      <main className="workbench">
        <header className="wb-header">
          <button type="button" className="wb-icon-btn" onClick={() => setView('global')}>
            <ArrowLeft size={15} />
            <span>返回图谱</span>
          </button>
          <h1 className="text-base font-bold m-0">实时流水线</h1>
        </header>
        <div className="flex-1 overflow-auto p-4">
          <Suspense fallback={<p className="text-xs">加载中…</p>}>
            <LiveWorkflow />
          </Suspense>
        </div>
      </main>
    );
  }

  return (
    <main className="workbench" data-page="visual-workbench">
      <WorkbenchToolbar
        data={data}
        view={view}
        canvasMode={canvasMode}
        edgeColorMode={edgeColorMode}
        domain={domain}
        domains={domains}
        query={query}
        visibleNodeCount={visibleNodes.length}
        visibleEdgeCount={visibleEdges.length}
        theme={theme}
        reducedMotion={reducedMotion}
        immersive={immersive}
        onCanvasModeChange={(next) => {
          setCanvasMode(next);
          if (next === 'subgraph' && !displaySelected && scopeNodes[0]) {
            chooseNode(scopeNodes[0].id);
          }
        }}
        onEdgeColorModeChange={setEdgeColorMode}
        onDomainChange={(next) => {
          setDomain(next);
          setChainSelected('');
        }}
        onQueryChange={setQuery}
        onViewChange={chooseView}
        onOpenLive={() => setView('live')}
        onToggleTheme={toggleTheme}
        onToggleReducedMotion={toggleReducedMotion}
        onToggleImmersive={() => setImmersive((v) => !v)}
        onFullscreenError={setError}
      />

      {(error || listError) && (
        <p role="alert" className="wb-notice" style={{ color: 'var(--up)' }}>
          {error || listError}
        </p>
      )}
      {view === 'chain' && data && (!chain || chain.status !== 'ready') && (
        <p role="status" className="wb-notice">
          该范围的产业链版本不可用，未用当前配置替代历史结构。
        </p>
      )}
      {view === 'chain' && !!chain?.missing_edge_count && (
        <p className="wb-notice">{chain.missing_edge_count} 条层级引用缺少端点，未补造节点。</p>
      )}
      {selected && !scopeNodes.some((n) => n.object_id === selected || n.id === selected) && (
        <p className="wb-notice">当前领域未绑定选中的标准对象，可切回「全局对象」查看。</p>
      )}

      <div className="wb-body">
        <Group orientation="horizontal" className="w-full h-full">
          {!immersive && (
            <>
              <Panel id="wb-left" defaultSize="22%" minSize="15%" maxSize="36%">
                <WorkbenchSidebar
                  data={data}
                  view={view}
                  leftTab={leftTab}
                  kindFilter={kindFilter}
                  roleFilter={roleFilter}
                  polarityFilter={polarityFilter}
                  filteredTreeNodes={filteredTreeNodes}
                  displaySelected={displaySelected}
                  highlights={highlights}
                  articles={articles}
                  run={run}
                  offset={offset}
                  onLeftTabChange={setLeftTab}
                  onKindFilterChange={setKindFilter}
                  onRoleFilterChange={setRoleFilter}
                  onPolarityFilterChange={setPolarityFilter}
                  onChooseNode={chooseNode}
                  onChooseRun={chooseRun}
                  onOffsetChange={setOffset}
                />
              </Panel>
              <Separator className="wb-resize-handle" aria-label="调整左栏宽度" />
            </>
          )}

          <Panel id="wb-center" defaultSize={immersive ? '100%' : '52%'} minSize="32%">
            <WorkbenchStage
              data={data}
              error={error}
              view={view}
              domain={domain}
              run={run}
              canvasMode={canvasMode}
              edgeColorMode={edgeColorMode}
              visibleNodes={visibleNodes}
              visibleEdges={visibleEdges}
              displaySelected={displaySelected}
              focusedEdgeId={focusedEdge?.id}
              highlights={highlights}
              reset={reset}
              taskOffset={taskOffset}
              onTaskOffsetChange={setTaskOffset}
              onSnapshot={setLiveArticle}
              onSelectNode={chooseNode}
              onClearSelection={clearSelection}
              onResetCamera={() => {
                clearSelection();
                setReset((v) => v + 1);
              }}
              onWorkflowTask={(key, id) => {
                setTaskKey(key);
                setSelected(id);
                setChainSelected('');
                setDomain('');
                setView('global');
                setCanvasMode('2d');
              }}
              onWorkflowObject={(id) => {
                setTaskKey('');
                setSelected(id);
                setChainSelected('');
                setDomain('');
                setView('global');
              }}
            />
          </Panel>

          {!immersive && (
            <>
              <Separator className="wb-resize-handle" aria-label="调整右栏宽度" />
              <Panel id="wb-right" defaultSize="26%" minSize="18%" maxSize="42%">
                <WorkbenchInspector
                  data={data}
                  view={view}
                  domain={domain}
                  node={node}
                  scopeNodes={scopeNodes}
                  upstreamEdges={upstreamEdges}
                  downstreamEdges={downstreamEdges}
                  selected={selected}
                  taskKey={taskKey}
                  trace={trace}
                  marks={marks}
                  showArticleExcerpt={showArticleExcerpt}
                  onToggleArticleExcerpt={() => setShowArticleExcerpt((v) => !v)}
                  onChooseNode={chooseNode}
                  onClearSelection={clearSelection}
                  onSelectDomain={setDomain}
                />
              </Panel>
            </>
          )}
        </Group>
      </div>

      <footer>
        <span>
          {data?.scope === 'frozen_run' ? '新闻冻结图' : '当前发布图'} ·{' '}
          rev={data?.revision ?? '…'} · {data?.network_id?.slice(0, 12) || '版本未记录'} ·{' '}
          {data?.article ? `筛选状态 ${data.article.screening_status}` : '未选新闻'}
        </span>
        <span>历史只读快照，不作轨迹回放</span>
      </footer>
    </main>
  );
}
