import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Group, Panel, Separator } from 'react-resizable-panels';
import {
  ArrowDownRight,
  ArrowLeft,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Compass,
  Expand,
  FlaskConical,
  Layers,
  Maximize,
  Minimize2,
  Moon,
  Network,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  Sun,
  Wind,
  X,
} from 'lucide-react';
import type { Trace } from '../components/workbench/WorkflowView';
import { readWorkbench, type ArticleRecord, type WorkbenchGraph } from '../api/workbench';
import { FluidTabs, MagicCard, ResearchActionBar } from '../components/ui';
import { useTheme } from '../features/theme/ThemeProvider';
import { impactMarks, directionNames } from '../components/workbench/semantics';
import { nodeColor } from '../components/workbench/layout';
import './visualWorkbench.css';

const GraphCanvas = lazy(() => import('../components/workbench/GraphCanvas'));
const GraphCanvas2D = lazy(() => import('../components/workbench/GraphCanvas2D'));
const WorkflowView = lazy(() => import('../components/workbench/WorkflowView'));
const LiveWorkflow = lazy(() => import('../components/workbench/LiveWorkflow'));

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

type CanvasMode = '3d' | '2d' | 'subgraph';
type LeftTab = 'objects' | 'news';
type KindFilter = 'all' | 'industry' | 'company' | 'structure';

const directions = directionNames;

export default function VisualWorkbench() {
  const { theme, toggleTheme, reducedMotion, toggleReducedMotion } = useTheme();
  const initial = useMemo(() => new URLSearchParams(location.search), []);

  const [run, setRun] = useState(initial.get('run_key') || '');
  const [domain, setDomain] = useState(initial.get('domain_id') || '');
  // Support both new ?object_id=<oid> deep link and legacy ?selected=<oid>
  const [selected, setSelected] = useState(initial.get('object_id') || initial.get('selected') || '');
  const [chainSelected, setChainSelected] = useState(initial.get('node_id') || '');
  const [view, setView] = useState(
    ['chain', 'workflow', 'live'].includes(initial.get('graph_view') || '')
      ? initial.get('graph_view')!
      : 'global',
  );
  const [canvasMode, setCanvasMode] = useState<CanvasMode>(
    initial.get('layout') === '2d'
      ? '2d'
      : initial.get('layout') === 'subgraph'
        ? 'subgraph'
        : '3d',
  );
  const [leftTab, setLeftTab] = useState<LeftTab>('objects');
  const [kindFilter, setKindFilter] = useState<KindFilter>('all');
  const [immersive, setImmersive] = useState(false);
  const [showArticleExcerpt, setShowArticleExcerpt] = useState(false);

  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(Number(initial.get('news_offset')) || 0);
  const [taskOffset, setTaskOffset] = useState(Number(initial.get('task_offset')) || 0);
  const [taskKey, setTaskKey] = useState(initial.get('task_key') || '');
  const [trace, setTrace] = useState<Trace | null>(null);
  const restoring = useRef(false);
  const mounted = useRef(false);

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

  function chooseRun(key: string) {
    setRun(key);
    setTaskOffset(0);
    setTaskKey('');
    setSelected('');
    setChainSelected('');
    setShowArticleExcerpt(false);
  }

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

  const scopeEdges = useMemo(
    () =>
      view === 'chain'
        ? data?.chains.find((c) => c.domain_id === domain)?.edges || []
        : data?.edges.filter(
            (e) => scopeNodes.some((n) => n.id === e.source) && scopeNodes.some((n) => n.id === e.target),
          ) || [],
    [data, domain, view, scopeNodes],
  );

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

  // For 'subgraph' mode: show focused node + 1-hop upstream/downstream neighbors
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
    return scopeNodes.filter((n) => {
      if (q && !n.name.toLowerCase().includes(q) && !n.id.toLowerCase().includes(q)) return false;
      if (kindFilter === 'industry') return n.kind !== 'company' && n.kind !== 'structure';
      if (kindFilter === 'company') return n.kind === 'company';
      if (kindFilter === 'structure') return n.kind === 'structure';
      return true;
    });
  }, [scopeNodes, query, kindFilter]);

  const upstreamEdges = useMemo(
    () => (node ? scopeEdges.filter((e) => e.target === node.id) : []),
    [node, scopeEdges],
  );
  const downstreamEdges = useMemo(
    () => (node ? scopeEdges.filter((e) => e.source === node.id) : []),
    [node, scopeEdges],
  );

  function chooseNode(id: string) {
    const chosen = scopeNodes.find((n) => n.id === id) || data?.nodes.find((n) => n.id === id);
    setTaskKey('');
    setChainSelected(view === 'chain' ? id : '');
    setSelected(chosen?.object_id || chosen?.id || '');
    setShowArticleExcerpt(false);
  }

  function chooseView(next: string) {
    setView(next);
    setChainSelected('');
    if (next === 'chain' && !domain) setDomain(domains[0] || '');
  }

  function clearSelection() {
    setSelected('');
    setChainSelected('');
  }

  const impact = data?.article?.objects.find((o) => o.object_id === selected);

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

  const prefillResearchUrl = node
    ? `/?${new URLSearchParams({
        tool: 'research-lab',
        prefill_title: `${node.name} 产业链传导与量化核查`,
        prefill_prompt: `请基于 QDC 发布数据与标准对象图谱上下文，核查「${node.name}」（${node.object_id || node.id}，领域：${domain || '全局'}）的上下游传导特征与历史走势表现，先核查数据覆盖边界再提交 submit_plan。`,
        prefill_source: 'visual-workbench',
      })}`
    : '/?tool=research-lab';

  return (
    <main className="workbench" data-page="visual-workbench">
      {/* Glassmorphic Product Header */}
      <header className="wb-header">
        <div className="wb-brand">
          <a href="/" title="返回主站" aria-label="返回主站" className="wb-icon-btn">
            <ArrowLeft size={16} />
          </a>
          <Network size={18} style={{ color: 'var(--accent)' }} />
          <h1>图谱工作台</h1>
          <span className="wb-pill-badge">QDC 双库只读 · 版本 {data?.revision ?? '…'}</span>
        </div>

        {view !== 'workflow' && (
          <FluidTabs<CanvasMode>
            layoutId="wb-canvas-mode-tabs"
            ariaLabel="图谱画布模式"
            size="sm"
            value={canvasMode}
            onChange={(next) => {
              setCanvasMode(next);
              if (next === 'subgraph' && !displaySelected && scopeNodes[0]) {
                chooseNode(scopeNodes[0].id);
              }
            }}
            options={[
              { id: '3d', label: '3D 力导向' },
              { id: '2d', label: '2D 分层拓扑' },
              { id: 'subgraph', label: '聚焦子图' },
            ]}
          />
        )}

        <div className="wb-header-controls">
          {view !== 'workflow' && (
            <>
              <select
                className="wb-select"
                aria-label="领域选择"
                value={domain}
                onChange={(e) => {
                  setDomain(e.target.value);
                  setChainSelected('');
                }}
              >
                {view === 'global' ? (
                  <option value="">全局对象 ({data?.nodes.length ?? 0})</option>
                ) : (
                  <option value="" disabled>选择领域</option>
                )}
                {domains.map((d) => (
                  <option key={d} value={d}>
                    领域：{d}
                  </option>
                ))}
              </select>

              <label className="wb-input-wrap" aria-label="节点检索">
                <Search size={13} />
                <input
                  type="search"
                  placeholder="检索标准对象…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  className="w-32 sm:w-40"
                />
              </label>
            </>
          )}

          <button
            type="button"
            className="wb-icon-btn"
            onClick={toggleTheme}
            title={theme === 'dark' ? '切换浅色研报主题' : '切换暗夜终端主题'}
            aria-label="切换主题"
          >
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={reducedMotion}
            onClick={toggleReducedMotion}
            title={reducedMotion ? '已开启减弱动效' : '开启减弱动效'}
            aria-label="减弱动效开关"
          >
            <Wind size={15} />
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={immersive}
            onClick={() => setImmersive((v) => !v)}
            title={immersive ? '退出沉浸全屏（恢复左右栏）' : '沉浸全屏（折叠左右栏）'}
            aria-label="沉浸全屏切换"
            data-action="toggle-immersive"
          >
            {immersive ? <Minimize2 size={15} /> : <Expand size={15} />}
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            title="浏览器全屏切换"
            aria-label="浏览器全屏切换"
            onClick={() => {
              const taskPromise = document.fullscreenElement
                ? document.exitFullscreen()
                : document.documentElement.requestFullscreen();
              taskPromise.catch((e) => setError(String(e)));
            }}
          >
            <Maximize size={15} />
          </button>
        </div>
      </header>

      {/* Secondary view bar (preserves global / chain / workflow / live) */}
      <div className="wb-subbar">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="图谱语义视图">
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'global'}
            onClick={() => chooseView('global')}
          >
            匹配网络
          </button>
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'chain'}
            onClick={() => chooseView('chain')}
          >
            <Layers size={13} />
            产业链拓扑
          </button>
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'workflow'}
            onClick={() => chooseView('workflow')}
          >
            新闻流程
          </button>
          <button type="button" className="wb-icon-btn" onClick={() => setView('live')}>
            实时流水线
          </button>
        </div>
        <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
          {data
            ? `${visibleNodes.length} ${view === 'chain' ? '研究节点' : '标准对象'} · ${visibleEdges.length} ${view === 'chain' ? '层级边' : '业务边'}${domain ? ` · 领域 ${domain}` : ''}`
            : '读取图谱中…'}
        </span>
      </div>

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

      {/* Draggable 3-Column Resizable Workbench */}
      <div className="wb-body">
        <Group orientation="horizontal" className="w-full h-full">
          {!immersive && (
            <>
              <Panel id="wb-left" defaultSize="22%" minSize="15%" maxSize="36%">
                <aside className="wb-panel-scroll" aria-label="对象树与已保存新闻">
                  <div className="p-2.5 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
                    <FluidTabs<LeftTab>
                      layoutId="wb-left-tabs"
                      ariaLabel="左栏视图"
                      size="sm"
                      value={leftTab}
                      onChange={setLeftTab}
                      options={[
                        { id: 'objects', label: `对象树 (${filteredTreeNodes.length})` },
                        { id: 'news', label: `新闻快照 (${articles?.total ?? '…'})` },
                      ]}
                    />
                  </div>

                  {leftTab === 'objects' ? (
                    <>
                      <div className="wb-filter-pills" role="group" aria-label="对象类型筛选">
                        {(
                          [
                            ['all', '全部'],
                            ['industry', '产业对象'],
                            ['company', '公司终点'],
                            ['structure', '结构分组'],
                          ] as const
                        ).map(([k, label]) => (
                          <button
                            key={k}
                            type="button"
                            className="wb-filter-pill"
                            aria-pressed={kindFilter === k}
                            onClick={() => setKindFilter(k)}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                      <div className="wb-panel-body">
                        {filteredTreeNodes.length ? (
                          filteredTreeNodes.map((n) => (
                            <button
                              key={n.id}
                              type="button"
                              className="wb-tree-btn"
                              aria-pressed={displaySelected === n.id}
                              onClick={() => chooseNode(n.id)}
                            >
                              <span className="flex items-center gap-1.5 font-semibold">
                                <span
                                  style={{
                                    color: nodeColor(n, displaySelected, highlights, !!data?.article),
                                  }}
                                >
                                  ●
                                </span>
                                <span className="truncate">{n.name}</span>
                              </span>
                              {view === 'chain' && (
                                <small>
                                  {n.layer_name || `层级 ${n.layer ?? '未记录'}`} ·{' '}
                                  {n.binding_status === 'bound'
                                    ? '已绑定'
                                    : n.binding_status === 'structural'
                                      ? '结构分组'
                                      : '未绑定'}
                                </small>
                              )}
                              {data?.article && (
                                <small>{highlights.get(n.id)?.label || '无最终影响记录'}</small>
                              )}
                            </button>
                          ))
                        ) : (
                          <p className="text-xs m-2" style={{ color: 'var(--fg-muted)' }}>
                            无匹配标准对象
                          </p>
                        )}
                      </div>
                    </>
                  ) : (
                    <div className="wb-panel-body">
                      <button
                        type="button"
                        className="wb-tree-btn"
                        aria-pressed={!run}
                        onClick={() => chooseRun('')}
                      >
                        <span className="font-semibold">当前发布图（无新闻叠加）</span>
                        <small>仅浏览标准对象拓扑关系</small>
                      </button>
                      {articles ? (
                        articles.records.map((a) => (
                          <button
                            type="button"
                            className="wb-tree-btn"
                            key={a.run_key}
                            aria-pressed={run === a.run_key}
                            onClick={() => chooseRun(a.run_key)}
                          >
                            <span className="font-medium leading-snug">{a.title}</span>
                            <small className="tabular">
                              {a.published_at.slice(0, 10)} · 关联 {a.related_count} · 待研究{' '}
                              {a.unknown_count}
                            </small>
                          </button>
                        ))
                      ) : (
                        <p className="text-xs m-2" style={{ color: 'var(--fg-muted)' }}>
                          加载新闻快照…
                        </p>
                      )}
                      <div className="wb-paging">
                        <button
                          type="button"
                          className="wb-icon-btn"
                          aria-label="上一页新闻"
                          disabled={offset === 0}
                          onClick={() => setOffset((v) => Math.max(0, v - 20))}
                        >
                          <ChevronLeft size={15} />
                        </button>
                        <span className="tabular">
                          {offset + 1} / {articles?.total ?? '…'}
                        </span>
                        <button
                          type="button"
                          className="wb-icon-btn"
                          aria-label="下一页新闻"
                          disabled={!articles || offset + 20 >= articles.total}
                          onClick={() => setOffset((v) => v + 20)}
                        >
                          <ChevronRight size={15} />
                        </button>
                      </div>
                    </div>
                  )}
                </aside>
              </Panel>
              <Separator className="wb-resize-handle" aria-label="调整左栏宽度" />
            </>
          )}

          {/* Center Canvas Stage + Translucent Floating HUD */}
          <Panel id="wb-center" defaultSize={immersive ? '100%' : '52%'} minSize="32%">
            <section className="wb-stage" aria-label="图谱画布">
              {view === 'workflow' ? (
                <div className="h-full overflow-auto p-3">
                  <Suspense fallback={<p className="p-4 text-xs">加载流程…</p>}>
                    <WorkflowView
                      runKey={run}
                      graph={data}
                      onSnapshot={setLiveArticle}
                      offset={taskOffset}
                      setOffset={setTaskOffset}
                      onTask={(key, id) => {
                        setTaskKey(key);
                        setSelected(id);
                        setChainSelected('');
                        setDomain('');
                        setView('global');
                        setCanvasMode('2d');
                      }}
                      onObject={(id) => {
                        setTaskKey('');
                        setSelected(id);
                        setChainSelected('');
                        setDomain('');
                        setView('global');
                      }}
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
                          onClick={clearSelection}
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
                        onClick={() => {
                          clearSelection();
                          setReset((v) => v + 1);
                        }}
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
                            onSelect={chooseNode}
                            reset={reset}
                            layered={view === 'chain'}
                          />
                        ) : (
                          <GraphCanvas2D
                            key={`${view}/${domain}/${run}/${canvasMode}/${displaySelected}/${reset}`}
                            nodes={visibleNodes}
                            edges={visibleEdges}
                            focusedEdge={view === 'global' ? focusedEdge?.id : undefined}
                            selected={displaySelected}
                            highlights={highlights}
                            newsMode={!!data.article}
                            onSelect={chooseNode}
                            layered={view === 'chain' || canvasMode === '2d'}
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
                      {data?.article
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
          </Panel>

          {/* Right Panel: MagicCard Sectioned Object Details (0 bare <details>) */}
          {!immersive && (
            <>
              <Separator className="wb-resize-handle" aria-label="调整右栏宽度" />
              <Panel id="wb-right" defaultSize="26%" minSize="18%" maxSize="42%">
                <aside className="wb-panel-scroll" aria-label="对象详情面板" data-panel="workbench-details">
                  <div className="wb-panel-body space-y-3">
                    {!node ? (
                      <MagicCard className="rounded-2xl p-4 space-y-2">
                        <div className="flex items-center gap-2">
                          <Sparkles size={16} style={{ color: 'var(--accent)' }} />
                          <strong className="text-sm">选择标准对象以查看详情</strong>
                        </div>
                        <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
                          点击画布节点或左侧对象树条目，即可查看该对象的标准定义、所属领域映射、上下游传导邻接列表及盘后新闻 Citations。
                        </p>
                      </MagicCard>
                    ) : (
                      <>
                        {/* Section 1: Object Profile & Domain/Security Bindings */}
                        <MagicCard className="rounded-2xl p-4 space-y-2.5" data-card="object-profile">
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <span className="wb-pill-badge">
                                {node.kind === 'company'
                                  ? '公司终点'
                                  : node.kind === 'structure'
                                    ? '结构分组'
                                    : '产业标准对象'}
                              </span>
                              <h2 className="text-base font-bold mt-1.5 mb-0" style={{ color: 'var(--fg-primary)' }}>
                                {node.name}
                              </h2>
                            </div>
                            <button
                              type="button"
                              className="wb-icon-btn"
                              aria-label="关闭对象详情"
                              onClick={clearSelection}
                            >
                              <X size={14} />
                            </button>
                          </div>

                          <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
                            {node.definition || '暂无对象定义说明。'}
                          </p>

                          <div data-slot="workbench-action-bar" className="pt-1">
                            <ResearchActionBar
                              compact
                              payload={{
                                kind: 'object',
                                title: node.name,
                                sourceSurface: '图谱工作台 · 对象详情',
                                domainId: domain || undefined,
                                objectId: node.object_id || node.id,
                                symbols: /^\d{6}/.test(node.id) ? [node.id] : [],
                                summary: node.definition || undefined,
                                facts: [
                                  { label: '对象 ID', value: node.object_id || node.id },
                                  { label: '对象类型', value: node.kind },
                                  ...(domain ? [{ label: '当前领域', value: domain }] : []),
                                ],
                              }}
                            />
                          </div>

                          {view === 'chain' && (
                            <p className="text-xs m-0 font-mono" style={{ color: 'var(--fg-muted)' }}>
                              {node.layer_name || `层级 ${node.layer ?? '未记录'}`} · {node.node_id}
                            </p>
                          )}

                          {taskKey && (
                            <div
                              className="rounded-xl p-2.5 text-xs space-y-1"
                              style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}
                            >
                              <strong className="block">已存筛选判断</strong>
                              {task ? (
                                <>
                                  <p className="m-0">{trace?.events.find((e) => e.event_id === task.event_id)?.claim || '事件未记录'}</p>
                                  <p className="m-0">
                                    {task.source_name || '入口'} → {task.target_name}：
                                    {task.decision === 'include' ? '筛选纳入' : task.decision === 'exclude' ? '筛选排除' : '未完成'}
                                  </p>
                                </>
                              ) : (
                                <p className="m-0" style={{ color: 'var(--fg-muted)' }}>判断回执未加载或不在本页</p>
                              )}
                            </div>
                          )}

                          <div className="pt-2 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                            <span className="text-[11px] font-semibold uppercase" style={{ color: 'var(--fg-muted)' }}>
                              领域与节点映射
                            </span>
                            <div className="flex flex-wrap gap-1.5">
                              {!data?.bindings_recorded ? (
                                <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>历史映射未记录</span>
                              ) : data.bindings.filter((b) => b.object_id === (node.object_id || node.id)).length ? (
                                data.bindings
                                  .filter((b) => b.object_id === (node.object_id || node.id))
                                  .map((b) => (
                                    <button
                                      key={`${b.domain_id}/${b.node_id}`}
                                      type="button"
                                      className="wb-filter-pill"
                                      onClick={() => setDomain(b.domain_id)}
                                      title="筛选至该领域"
                                    >
                                      {b.domain_id} / {b.node_id}
                                    </button>
                                  ))
                              ) : (
                                <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                                  {node.binding_status === 'structural' ? '结构分组，无标准对象绑定' : '未绑定领域节点'}
                                </span>
                              )}
                            </div>
                          </div>
                        </MagicCard>

                        {/* Section 2: Upstream Inputs & Downstream Propagation (clickable focus jump) */}
                        <MagicCard className="rounded-2xl p-4 space-y-3" data-card="object-adjacency">
                          <h3 className="text-xs font-bold m-0 uppercase tracking-wide" style={{ color: 'var(--fg-primary)' }}>
                            上下游传导邻接（点击飞跃聚焦）
                          </h3>

                          <div className="space-y-1.5">
                            <span className="text-[11px] font-semibold flex items-center gap-1" style={{ color: 'var(--accent-2)' }}>
                              <ArrowDownRight size={13} />
                              上游输入（{upstreamEdges.length}）
                            </span>
                            {upstreamEdges.length ? (
                              <div className="space-y-1.5">
                                {upstreamEdges.map((e) => {
                                  const srcNode = scopeNodes.find((n) => n.id === e.source);
                                  return (
                                    <button
                                      key={e.id}
                                      type="button"
                                      className="wb-neighbor-btn"
                                      onClick={() => chooseNode(e.source)}
                                    >
                                      <strong className="text-xs">{srcNode?.name || e.source} → {node.name}</strong>
                                      {e.mechanism && <small style={{ color: 'var(--fg-secondary)' }}>{e.mechanism}</small>}
                                      {e.condition && <small style={{ color: 'var(--fg-muted)' }}>条件：{e.condition}</small>}
                                    </button>
                                  );
                                })}
                              </div>
                            ) : (
                              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>无上游输入边</p>
                            )}
                          </div>

                          <div className="space-y-1.5 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                            <span className="text-[11px] font-semibold flex items-center gap-1" style={{ color: 'var(--accent)' }}>
                              <ArrowUpRight size={13} />
                              下游传导（{downstreamEdges.length}）
                            </span>
                            {downstreamEdges.length ? (
                              <div className="space-y-1.5">
                                {downstreamEdges.map((e) => {
                                  const tgtNode = scopeNodes.find((n) => n.id === e.target);
                                  return (
                                    <button
                                      key={e.id}
                                      type="button"
                                      className="wb-neighbor-btn"
                                      onClick={() => chooseNode(e.target)}
                                    >
                                      <strong className="text-xs">{node.name} → {tgtNode?.name || e.target}</strong>
                                      {e.mechanism && <small style={{ color: 'var(--fg-secondary)' }}>{e.mechanism}</small>}
                                      {e.condition && <small style={{ color: 'var(--fg-muted)' }}>条件：{e.condition}</small>}
                                    </button>
                                  );
                                })}
                              </div>
                            ) : (
                              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>无下游传导边</p>
                            )}
                          </div>
                        </MagicCard>

                        {/* Section 3: Associated News Citations & EOD Scope Badge */}
                        <MagicCard className="rounded-2xl p-4 space-y-2.5" data-card="object-citations">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                              关联新闻 Citations
                            </h3>
                            <span
                              className="inline-flex items-center gap-1 text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                              style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                            >
                              <ShieldAlert size={11} />
                              仅日级/盘后研究口径
                            </span>
                          </div>

                          {data?.article && node.object_id ? (
                            <div className="space-y-2">
                              <div className="text-xs font-semibold" style={{ color: 'var(--accent)' }}>
                                {marks.get(selected)?.label || '不在本次最终候选中'}
                              </div>
                              <p className="text-xs font-medium m-0" style={{ color: 'var(--fg-primary)' }}>
                                {data.article.news?.title}
                              </p>
                              {impact?.groups.map((g, idx) => (
                                <div
                                  key={idx}
                                  className="rounded-xl p-2.5 text-xs space-y-1"
                                  style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}
                                >
                                  <strong>
                                    {impact.status === 'related'
                                      ? directions[g.direction] || g.direction
                                      : '待研究线索（非已确认影响）'}
                                  </strong>
                                  <p className="m-0" style={{ color: 'var(--fg-secondary)' }}>{g.path}</p>
                                  {g.condition && (
                                    <p className="m-0 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                                      条件：{g.condition}
                                    </p>
                                  )}
                                </div>
                              ))}
                              <button
                                type="button"
                                className="wb-filter-pill"
                                onClick={() => setShowArticleExcerpt((v) => !v)}
                              >
                                {showArticleExcerpt ? '收起原文材料' : '展开原文材料'}
                              </button>
                              {showArticleExcerpt && (
                                <p
                                  className="text-xs leading-relaxed whitespace-pre-wrap p-2.5 rounded-xl m-0"
                                  style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
                                >
                                  {data.article.news?.content || data.article.news?.summary || '未记录'}
                                </p>
                              )}
                            </div>
                          ) : (
                            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                              在左栏切换「新闻快照」选中一篇已保存新闻后，此处将展示该对象的盘后传导 Citations（不用于盘中时序）。
                            </p>
                          )}
                        </MagicCard>

                        {/* Section 4: Quick Research Action Slot (ready for P5 Action Bus) */}
                        <MagicCard className="rounded-2xl p-4 space-y-2.5" data-slot="workbench-action-bar">
                          <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                            快捷研究动作
                          </h3>
                          <div className="flex flex-wrap gap-2">
                            {node.object_id && data?.as_of && (
                              <a
                                href={`/?${new URLSearchParams({
                                  view: 'research',
                                  object_id: node.object_id,
                                  as_of: data.as_of,
                                })}`}
                                className="wb-icon-btn"
                              >
                                <ArrowUpRight size={14} />
                                <span>进入对象研究</span>
                              </a>
                            )}
                            <a href={prefillResearchUrl} className="wb-icon-btn">
                              <FlaskConical size={14} />
                              <span>送入单 Agent（仅预填）</span>
                            </a>
                          </div>
                        </MagicCard>
                      </>
                    )}
                  </div>
                </aside>
              </Panel>
            </>
          )}
        </Group>
      </div>

      <footer>
        <span>
          {data?.scope === 'frozen_run' ? '新闻冻结图' : '当前发布图'} ·{' '}
          {data?.network_id?.slice(0, 12) || '版本未记录'} ·{' '}
          {data?.article ? `筛选状态 ${data.article.screening_status}` : '未选新闻'}
        </span>
        <span>历史只读快照，不作轨迹回放</span>
      </footer>
    </main>
  );
}
