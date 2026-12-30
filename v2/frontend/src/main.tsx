import React, { lazy, useCallback, useEffect, useMemo, useState } from 'react';
import ReactDOM from 'react-dom/client';
import {
  createSchedulerRun,
  createThemeResearchEvent,
  fetchHealth,
  fetchResearchEvents,
  fetchSchedulerRun,
  fetchSchedulerStatus,
  startQdcEodUpdate,
  startQdcPlatformSync,
  type DailyBriefExplanationAction,
  type HealthResponse,
  type PipelineRun,
  type QdcEodUpdateOptions,
  type SchedulerRuntime,
  type StockSearchItem,
} from './api/client';
import { ErrorBoundary, KeepAlivePane, SpotlightBackdrop, ToastProvider, toast } from './components/ui';
import { BacktestView, useBacktestWorkspaceState } from './features/backtests/BacktestView';
import { DomainSelector } from './features/domains/DomainPanels';
import { DomainResearchView, useDomainWorkspaceState } from './features/domains/DomainResearchView';
import type { CompareCarryContext } from './api/stocks';
import { StockResearchView, useResearchTrackingState } from './features/research/StockResearchView';
import { useStockResearchState, type StockResearchContext } from './features/research/useStockResearchState';
import { SideNav } from './features/shell/SideNav';
import { RecentFootprintsBar, recordFootprint } from './features/shell/RecentFootprintsBar';
import { TerminalHeader, TerminalOverlays } from './features/shell/TerminalHeader';
import { BackgroundTasksProvider, useBackgroundTasks, type BackgroundTaskItem } from './features/shell/backgroundTasks';
import { useAppNavigationHistory } from './features/shell/useAppNavigationHistory';
import type { NavHistoryEntry } from './features/shell/navigationHistory';
import { ThemeProvider } from './features/theme/ThemeProvider';
import {
  DataState,
  PageContextBar,
  ResearchScopeBar,
  SectionNav,
  ZoneSubNav,
  defaultSections,
  normalizeSection,
  readResearchFiltersFromUrl,
  readSectionFromUrl,
  readStockResearchContextFromUrl,
  researchEventTimeFromDate,
  researchViewFromUrl,
  syncResearchUrl,
  todayDateValue,
  type BriefCatalystTarget,
  type BriefChainTarget,
  type BriefThemeTarget,
  type ResearchFilterState,
  type SectionKey,
  type ViewKey,
} from './features/shell/navigation';
import { DailyBriefView } from './features/workspace/DailyBriefView';
import { useDailyBriefState } from './features/workspace/useDailyBriefState';
import './styles.css';

const VisualWorkbench = lazy(() => import('./pages/VisualWorkbench'));
const ResearchLab = lazy(() => import('./pages/ResearchLab'));
const NewsIntelligencePage = lazy(() =>
  import('./features/news/NewsIntelligencePage').then(({ NewsIntelligencePage: Component }) => ({
    default: Component,
  })),
);
const QuantStudioView = lazy(() => import('./features/quant/QuantStudioView'));
const GlobalRefPage = lazy(() => import('./features/globalRef/GlobalRefPage'));
const CoverLanding = lazy(() => import('./features/shell/CoverLanding'));
const AdminPage = lazy(() =>
  import('./pages/AdminPage').then(({ AdminPage: Component }) => ({ default: Component })),
);
const DataSourcesPanel = lazy(() =>
  import('./features/admin/DataSourcesPanel').then(({ DataSourcesPanel: Component }) => ({
    default: Component,
  })),
);
const MarketDiscoveryView = lazy(() =>
  import('./features/discovery/MarketDiscoveryView').then(({ MarketDiscoveryView: Component }) => ({
    default: Component,
  })),
);
const StandardObjectResearch = lazy(() =>
  import('./components/StandardObjectResearch').then(({ StandardObjectResearch: Component }) => ({
    default: Component,
  })),
);

function shouldShowCoverInitially(): boolean {
  const params = new URLSearchParams(window.location.search);
  if (params.get('cover') === '1') return true;
  if (params.has('view') || params.has('tool') || params.has('object_id') || params.has('symbol')) {
    return false;
  }
  return true;
}

function RootRouter() {
  const [showCover, setShowCover] = useState<boolean>(shouldShowCoverInitially);

  const handleEnterWorkbench = useCallback(() => {
    const params = new URLSearchParams(window.location.search);
    params.delete('cover');
    if (!params.get('view')) {
      params.set('view', 'workspace');
    }
    const query = params.toString();
    window.history.replaceState({}, '', `${window.location.pathname}${query ? `?${query}` : ''}`);
    setShowCover(false);
  }, []);

  if (showCover) {
    return (
      <React.Suspense fallback={null}>
        <CoverLanding onEnter={handleEnterWorkbench} />
      </React.Suspense>
    );
  }
  return <App />;
}

function App() {
  const [objectResearch] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return { id: params.get('object_id'), asOf: params.get('as_of') || new Date().toISOString() };
  });
  const [view, setView] = useState<ViewKey>(() => researchViewFromUrl());
  const [section, setSection] = useState<SectionKey>(() => readSectionFromUrl(researchViewFromUrl()));
  const [researchFilters, setResearchFilters] = useState<ResearchFilterState>(() => readResearchFiltersFromUrl());
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [pipelineRun, setPipelineRun] = useState<PipelineRun | null>(null);
  const [pipelineLoading, setPipelineLoading] = useState(false);
  const [schedulerRuntime, setSchedulerRuntime] = useState<SchedulerRuntime | null>(null);
  const [loading, setLoading] = useState({ boot: true, domain: false, theme: false, stock: false });
  const [error, setError] = useState<string | null>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const [quantTabExternal, setQuantTabExternal] = useState<string | undefined>(undefined);
  const [globalRefSync, setGlobalRefSync] = useState<{ tab?: string; key?: string; seq: number }>({ seq: 0 });
  const [adminPageSync, setAdminPageSync] = useState<{ page?: string; seq: number }>({ seq: 0 });
  const [terminalSync, setTerminalSync] = useState<{
    symbol?: string;
    mode?: '1d' | '1w' | '1M' | '1m' | '5m' | '15m' | '30m' | '60m';
    intradayDate?: string;
    seq: number;
  }>({ seq: 0 });
  const [compareCarryState, setCompareCarryState] = useState<CompareCarryContext | undefined>(undefined);

  const handleBootComplete = useCallback(() => setLoading((prev) => ({ ...prev, boot: false })), []);
  const handleDomainLoadingChange = useCallback((next: boolean) => setLoading((prev) => ({ ...prev, domain: next })), []);
  const handleThemeLoadingChange = useCallback((next: boolean) => setLoading((prev) => ({ ...prev, theme: next })), []);
  const handleStockLoadingChange = useCallback((next: boolean) => setLoading((prev) => ({ ...prev, stock: next })), []);

  const backtest = useBacktestWorkspaceState(pipelineRun, view === 'backtest');
  const { backtestEndDate } = backtest;

  const [dailyBriefDateMirror, setDailyBriefDateMirror] = useState('');

  const domainState = useDomainWorkspaceState({
    preferredDomainId: researchFilters.domainId,
    dailyBriefDate: dailyBriefDateMirror,
    loadDetails: view === 'domain' || view === 'research' || view === 'stock',
    setResearchFilters,
    onBootComplete: handleBootComplete,
    onDomainLoadingChange: handleDomainLoadingChange,
    onThemeLoadingChange: handleThemeLoadingChange,
    onGlobalError: setError,
  });
  const { selectedDomain, setSelectedDomain, domains } = domainState;

  const briefState = useDailyBriefState({
    selectedDomain,
    researchEventTimeFromDate,
  });

  useEffect(() => {
    setDailyBriefDateMirror(briefState.dailyBriefDate);
  }, [briefState.dailyBriefDate]);

  const initialStockContext = useMemo(() => readStockResearchContextFromUrl(), []);
  const stockState = useStockResearchState({
    selectedDomain,
    initialContext: initialStockContext,
    todayDateValue,
    onStockLoadingChange: handleStockLoadingChange,
    onGlobalError: setError,
  });

  const researchState = useResearchTrackingState({
    view,
    selectedDomain,
    researchFilters,
    onGlobalError: setError,
  });

  const handleApplyHistoryEntry = useCallback(
    (entry: NavHistoryEntry) => {
      setView(entry.view);
      setSection(normalizeSection(entry.view, entry.section));
      if (entry.domainId && entry.domainId !== selectedDomain) {
        setSelectedDomain(entry.domainId);
      }
      if (entry.view === 'stock' && entry.symbol) {
        if (entry.symbol !== stockState.stockSelectedCode) {
          stockState.setStockSymbol(entry.symbol);
          stockState.setStockSelectedCode(entry.symbol);
          stockState.loadStock(entry.symbol, entry.domainId, stockState.stockObservationDate || todayDateValue(), '');
        }
      }
      if (entry.view === 'quant') {
        setQuantTabExternal(entry.quantTab || 'factors');
      }
      if (entry.view === 'global_ref') {
        setGlobalRefSync((prev) => ({
          tab: entry.globalRefTab || 'commodity',
          key: entry.globalRefKey,
          seq: prev.seq + 1,
        }));
      }
      if (entry.view === 'admin') {
        setAdminPageSync((prev) => ({
          page: entry.adminPage || 'operations',
          seq: prev.seq + 1,
        }));
      }
      if (entry.view === 'workspace' && entry.section === 'terminal') {
        try {
          const parsedUrl = new URL(entry.url, window.location.origin);
          const tSym = parsedUrl.searchParams.get('t_sym') || undefined;
          const tMode = parsedUrl.searchParams.get('t_mode') as '1d' | '1w' | '1M' | '1m' | '5m' | '15m' | '30m' | '60m' | null;
          const tDay = parsedUrl.searchParams.get('t_day') || undefined;
          setTerminalSync((prev) => ({
            symbol: tSym,
            mode: tMode || '1d',
            intradayDate: tDay,
            seq: prev.seq + 1,
          }));
        } catch {
          // ignore malformed url
        }
      }
    },
    [selectedDomain, setSelectedDomain, stockState],
  );

  const navHistory = useAppNavigationHistory({
    initialView: view,
    initialSection: section,
    initialFilters: researchFilters,
    onApplyEntry: handleApplyHistoryEntry,
  });

  // Load initial stock if deep-linked via ?view=stock&symbol=...
  useEffect(() => {
    const initialSymbol = new URLSearchParams(window.location.search).get('symbol');
    if (view === 'stock' && initialSymbol && initialSymbol !== stockState.stockSelectedCode) {
      stockState.setStockSymbol(initialSymbol);
      stockState.setStockSelectedCode(initialSymbol);
      stockState.loadStock(initialSymbol, selectedDomain || undefined, todayDateValue(), '');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Cross-view bridge for ExternalSignalDetailDrawer "前往 06 外部参考" with full nav history push
  useEffect(() => {
    const handler = (ev: Event) => {
      const detail = (ev as CustomEvent<{ category?: string; key?: string }>).detail;
      if (!detail?.category) return;
      setView('global_ref');
      setSection('overview');
      setGlobalRefSync((prev) => ({ tab: detail.category, key: detail.key, seq: prev.seq + 1 }));
      navHistory.commitNavigation(
        {
          view: 'global_ref',
          section: 'overview',
          filters: researchFilters,
          globalRefTab: detail.category,
          globalRefKey: detail.key,
        },
        'push',
      );
    };
    window.addEventListener('serendipity:open-global-ref', handler);
    return () => window.removeEventListener('serendipity:open-global-ref', handler);
  }, [navHistory, researchFilters]);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((result) => {
        if (active) setHealth(result);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const adminStatusFetchedRef = React.useRef(false);
  useEffect(() => {
    if (view !== 'admin' || adminStatusFetchedRef.current) return;
    adminStatusFetchedRef.current = true;
    let active = true;
    fetchSchedulerStatus()
      .then((result) => {
        if (!active) return;
        setPipelineRun(result.data?.active_run ?? result.data?.latest_run ?? null);
        setSchedulerRuntime(result.data?.runtime ?? null);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [view]);

  const bgTasks = useBackgroundTasks();

  const handleNavigateToTask = useCallback(
    (task: BackgroundTaskItem) => {
      if (task.targetDomainId && task.targetDomainId !== selectedDomain) {
        setSelectedDomain(task.targetDomainId);
      }
      if (task.targetView === 'stock' && task.targetSymbol) {
        pickStock(task.targetSymbol);
        return;
      }
      navigateTo(task.targetView, task.targetSection);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [selectedDomain],
  );

  useEffect(() => {
    bgTasks.syncActiveLocation(view, section, handleNavigateToTask);
  }, [bgTasks, view, section, handleNavigateToTask]);

  // Read-only startup check (including after F5) to resume any active backend scheduler run
  useEffect(() => {
    let active = true;
    fetchSchedulerStatus()
      .then((result) => {
        if (!active || !result.data) return;
        setSchedulerRuntime(result.data.runtime ?? null);
        const activeRun = result.data.active_run;
        if (activeRun && ['queued', 'running'].includes(activeRun.status)) {
          setPipelineRun(activeRun);
          const profile = String(activeRun.config?.profile ?? '');
          const title =
            profile === 'qdc_eod_update'
              ? '今日盘后一键更新（0 LLM）'
              : profile === 'qdc_platform_sync'
                ? 'QDC 增量同步'
                : '后台调度流水线';
          bgTasks.registerTask({
            id: `scheduler:${activeRun.run_id}`,
            kind:
              profile === 'qdc_eod_update'
                ? 'qdc_eod_update'
                : profile === 'qdc_platform_sync'
                  ? 'qdc_platform_sync'
                  : 'scheduler_pipeline',
            title,
            stageText: `已自动续接运行 ${activeRun.run_id.slice(0, 8)}`,
            targetView: 'admin',
            backendRunId: activeRun.run_id,
          });
        } else if (result.data.latest_run) {
          setPipelineRun((prev) => prev ?? result.data?.latest_run ?? null);
        }
      })
      .catch(() => {
        // Silent read-only check on startup
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const activeRun = pipelineRun?.status === 'queued' || pipelineRun?.status === 'running';
    if (!pipelineRun?.run_id || !activeRun) return undefined;
    const taskId = `scheduler:${pipelineRun.run_id}`;
    const timer = window.setInterval(() => {
      fetchSchedulerRun(pipelineRun.run_id)
        .then((result) => {
          setPipelineRun(result.data);
          if (!result.data) return;
          const rawProg = result.data.summary?.pipeline_progress as Record<string, unknown> | undefined;
          const total = Number(rawProg?.total_tasks) || result.data.task_names?.length || 0;
          const completed = Math.min(total, Number(rawProg?.completed_count) || 0);
          const pct = total > 0 ? Math.round((completed / total) * 100) : undefined;
          const stage = typeof rawProg?.current_task === 'string' ? rawProg.current_task : result.data.status;

          if (['queued', 'running'].includes(result.data.status)) {
            bgTasks.updateTask(taskId, { progressPct: pct, stageText: stage });
          } else {
            if (result.data.status === 'failed') {
              bgTasks.failTask(taskId, result.data.error_message || '调度流水线执行失败');
            } else {
              bgTasks.completeTask(taskId, {
                progressPct: 100,
                stageText: result.data.status === 'partial' ? '部分完成' : '已完成',
              });
            }
            if (String(result.data.config?.profile ?? '') === 'historical_replay') {
              researchState.refreshTradeSignalLinkCohorts();
              researchState.loadResearchEvents(false);
            }
            if (String(result.data.config?.profile ?? '') === 'daily_closeout') {
              briefState.loadDailyBrief();
            }
          }
        })
        .catch((err: Error) => setError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pipelineRun?.run_id, pipelineRun?.status]);

  function startQdcSync(syncDomains?: string[]) {
    if (pipelineLoading) return;
    setPipelineLoading(true);
    setError(null);
    startQdcPlatformSync({ domains: syncDomains })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '触发 QDC 增量同步失败');
        setPipelineRun(result.data);
        bgTasks.registerTask({
          id: `scheduler:${result.data.run_id}`,
          kind: 'qdc_platform_sync',
          title: 'QDC 增量同步（0 LLM）',
          stageText: `运行 ID ${result.data.run_id.slice(0, 8)}`,
          targetView: 'admin',
          backendRunId: result.data.run_id,
        });
        toast.success('已启动 QDC 增量同步', { description: `运行 ID ${result.data.run_id.slice(0, 8)}` });
      })
      .catch((err: Error) => {
        setError(err.message);
        toast.error('触发 QDC 增量同步失败', { description: err.message });
      })
      .finally(() => setPipelineLoading(false));
  }

  function startQdcEod(options: QdcEodUpdateOptions) {
    if (pipelineLoading) return;
    setPipelineLoading(true);
    setError(null);
    startQdcEodUpdate(options)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '触发今日盘后一键更新失败');
        setPipelineRun(result.data);
        bgTasks.registerTask({
          id: `scheduler:${result.data.run_id}`,
          kind: 'qdc_eod_update',
          title: '今日盘后一键更新（0 LLM）',
          stageText: `运行 ID ${result.data.run_id.slice(0, 8)}`,
          targetView: 'admin',
          backendRunId: result.data.run_id,
        });
        toast.success('已启动今日盘后一键更新（0 LLM）', { description: `运行 ID ${result.data.run_id.slice(0, 8)}` });
      })
      .catch((err: Error) => {
        setError(err.message);
        toast.error('触发今日盘后一键更新失败', { description: err.message });
      })
      .finally(() => setPipelineLoading(false));
  }

  function startPipelineRun(
    tradeDate?: string,
    requestedProfile?: 'core_daily' | 'daily_closeout' | 'legacy',
    requestedTasks?: string[],
    requestedEndDate?: string,
  ) {
    setPipelineRun(null);
    setPipelineLoading(true);
    setError(null);
    const profile = requestedProfile ?? (tradeDate ? 'core_daily' : 'daily_closeout');
    const isAcceptanceRun = profile === 'core_daily';
    const isCustomTaskRun = Boolean(requestedTasks?.length);
    createSchedulerRun({
      fullMarket: isCustomTaskRun ? false : !isAcceptanceRun,
      profile,
      startDate: tradeDate,
      endDate: requestedEndDate ?? tradeDate,
      tasks: requestedTasks ?? (isAcceptanceRun ? ['market_universe_daily_update'] : undefined),
      themeDomainIds: isAcceptanceRun || !selectedDomain ? [] : [selectedDomain],
      themeLimit: isAcceptanceRun ? undefined : 3,
      themeWorkers: isAcceptanceRun ? undefined : 1,
      analysisStockLimit: isAcceptanceRun ? undefined : 5,
      enforceSourceBaseline: isAcceptanceRun ? true : undefined,
      formalMarketBreadthWrite: isAcceptanceRun ? true : undefined,
      financialMode: isAcceptanceRun ? undefined : 'daily_incremental',
      universeAsOfDate: tradeDate,
      universeDailyDryRun: !isAcceptanceRun,
      universeScanStartDate: tradeDate,
      universeScanEndDate: tradeDate,
      universeScanMaxDates: isAcceptanceRun ? 1 : 31,
    })
      .then((result) => {
        if (result.data) {
          setPipelineRun(result.data);
          bgTasks.registerTask({
            id: `scheduler:${result.data.run_id}`,
            kind: 'scheduler_pipeline',
            title: `调度流水线 (${profile})`,
            stageText: `运行 ID ${result.data.run_id.slice(0, 8)}`,
            targetView: 'admin',
            backendRunId: result.data.run_id,
          });
        }
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function navigateTo(
    nextView: ViewKey,
    nextSection?: SectionKey,
    detail?: {
      terminalSymbol?: string;
      terminalMode?: string;
      terminalIntradayDate?: string;
      terminalDetail?: string;
      compareContext?: CompareCarryContext;
    },
  ) {
    if (detail?.compareContext) {
      setCompareCarryState(detail.compareContext);
    }
    const nextFilters =
      nextView === 'research' && !researchFilters.domainId && selectedDomain
        ? { ...researchFilters, domainId: selectedDomain }
        : researchFilters;
    const resolvedSection = normalizeSection(nextView, nextSection ?? defaultSections[nextView]);
    setView(nextView);
    setSection(resolvedSection);
    if (nextFilters !== researchFilters) setResearchFilters(nextFilters);
    navHistory.commitNavigation(
      {
        view: nextView,
        section: resolvedSection,
        filters: nextFilters,
        domainId: nextFilters.domainId || selectedDomain || undefined,
        symbol: nextView === 'stock' ? stockState.stockSelectedCode || stockState.stockSymbol || undefined : undefined,
        terminalSymbol: detail?.terminalSymbol,
        terminalMode: detail?.terminalMode,
        terminalIntradayDate: detail?.terminalIntradayDate,
        terminalDetail: detail?.terminalDetail,
      },
      'push',
    );
  }

  function changeView(nextView: ViewKey) {
    navigateTo(nextView, defaultSections[nextView]);
  }

  function changeSection(nextSection: SectionKey) {
    const normalized = normalizeSection(view, nextSection);
    setSection(normalized);
    const stockContext =
      (view === 'stock' || (view === 'research' && (normalized === 'profile' || normalized === 'signals')))
        ? (stockState.stockResearchContext ?? undefined)
        : undefined;
    navHistory.commitNavigation(
      {
        view,
        section: normalized,
        filters: researchFilters,
        context: stockContext,
        domainId: selectedDomain || undefined,
        symbol: view === 'stock' ? stockState.stockSelectedCode || stockState.stockSymbol || undefined : undefined,
      },
      'push',
    );
  }

  function selectDomainWithHistory(domainId: string) {
    if (!domainId || domainId === selectedDomain) return;
    setSelectedDomain(domainId);
    const nextFilters = { ...researchFilters, domainId };
    setResearchFilters(nextFilters);
    const found = domains.find((d) => d.domain_id === domainId);
    navHistory.commitNavigation(
      {
        view,
        section,
        filters: nextFilters,
        domainId,
        label: found?.name ? `${view === 'domain' ? '产业图谱' : '盘面总控'} · ${found.name}` : undefined,
      },
      'push',
    );
  }

  function changeResearchFilters(patch: Partial<ResearchFilterState>) {
    const next = { ...researchFilters, ...patch };
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) setSelectedDomain(next.domainId);
    navHistory.commitNavigation({ view: 'research', section, filters: next, domainId: next.domainId || undefined }, 'replace');
  }

  function openResearch(filters: Partial<ResearchFilterState>, options: { preserveSelectedEvent?: boolean } = {}) {
    const next = { ...researchFilters, ...filters };
    if (!options.preserveSelectedEvent) researchState.setSelectedResearchEvent('');
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) setSelectedDomain(next.domainId);
    setView('research');
    setSection('projects');
    navHistory.commitNavigation({ view: 'research', section: 'projects', filters: next, domainId: next.domainId || undefined }, 'push');
  }

  function openDomainWorkspace(domainId: string) {
    if (!domainId) return;
    const nextFilters = {
      ...researchFilters,
      domainId,
      themeId: '',
      actionLabel: '',
      snapshotDate: '',
      chainNodeId: '',
      recognitionMode: '',
      startDate: '',
      endDate: '',
    };
    setSelectedDomain(domainId);
    domainState.setSelectedTheme('');
    domainState.setSelectedChainNode('');
    setResearchFilters(nextFilters);
    setView('workspace');
    setSection('domain');
    navHistory.commitNavigation({ view: 'workspace', section: 'domain', filters: nextFilters, domainId }, 'push');
  }

  function selectStockCandidate(candidate: StockSearchItem) {
    const nextObservationDate = todayDateValue();
    const nextFilters = {
      ...researchFilters,
      themeId: '',
      actionLabel: '',
      snapshotDate: '',
      chainNodeId: '',
      recognitionMode: '',
      decisionChainStatus: '',
      startDate: '',
      endDate: '',
      asOfDate: '',
    };
    stockState.setStockSymbol(candidate.stock_code);
    stockState.setStockSelectedCode(candidate.stock_code);
    stockState.setStockSearchCandidates([]);
    stockState.setStockSearchError(null);
    stockState.setStockError(null);
    stockState.setStockResearchContext(null);
    stockState.setStockObservationDate(nextObservationDate);
    researchState.setSelectedResearchEvent('');
    setResearchFilters(nextFilters);
    setView('stock');
    setSection('profile');
    navHistory.commitNavigation(
      {
        view: 'stock',
        section: 'profile',
        filters: nextFilters,
        symbol: candidate.stock_code,
        label: candidate.stock_name ? `个股 · ${candidate.stock_name} (${candidate.stock_code})` : `个股 · ${candidate.stock_code}`,
      },
      'push',
    );
    stockState.loadStock(candidate.stock_code, undefined, nextObservationDate, '');
  }

  // T2 fix: single atomic navigation commit with symbol in URL (zero ghost entries)
  function pickStock(symbol: string, context?: StockResearchContext) {
    if (!symbol) return;
    const nextObservationDate = context?.snapshotDate || todayDateValue();
    if (context?.domainId && context.domainId !== selectedDomain) setSelectedDomain(context.domainId);
    stockState.setStockResearchContext(context ?? null);
    stockState.setStockObservationDate(nextObservationDate);
    const nextFilters = context
      ? {
          ...researchFilters,
          domainId: context.domainId ?? researchFilters.domainId,
          themeId: context.themeId ?? researchFilters.themeId,
          actionLabel: context.actionLabel ?? researchFilters.actionLabel,
          snapshotDate: context.snapshotDate ?? researchFilters.snapshotDate,
        }
      : researchFilters;
    if (context) {
      setResearchFilters(nextFilters);
    } else {
      researchState.setSelectedResearchEvent('');
    }
    stockState.setStockSymbol(symbol);
    stockState.setStockSelectedCode(symbol);
    stockState.setStockSearchCandidates([]);
    stockState.setStockSearchError(null);
    stockState.setStockError(null);
    setView('stock');
    setSection('profile');
    navHistory.commitNavigation(
      {
        view: 'stock',
        section: 'profile',
        filters: nextFilters,
        context: context ?? undefined,
        domainId: nextFilters.domainId || undefined,
        symbol,
      },
      'push',
    );
    stockState.loadStock(symbol, context?.domainId, nextObservationDate, context?.themeId || '');
  }

  function openBriefTheme(target: BriefThemeTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) setSelectedDomain(domainId);
    const eventDate = target.snapshot_date || briefState.dailyBrief?.trade_date || '';
    if (eventDate) researchState.setResearchEventDate(eventDate);
    domainState.setSelectedTheme(target.theme_id);
    setView('domain');
    setSection('themes');
    navHistory.commitNavigation({ view: 'domain', section: 'themes', filters: researchFilters, domainId: domainId || undefined }, 'push');
  }

  function openBriefChainNode(target: BriefChainTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) setSelectedDomain(domainId);
    domainState.setSelectedChainNode(target.node_id);
    setView('domain');
    setSection('monitor');
    navHistory.commitNavigation({ view: 'domain', section: 'monitor', filters: researchFilters, domainId: domainId || undefined }, 'push');
  }

  function openBriefCatalyst(target: BriefCatalystTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) setSelectedDomain(domainId);
    if (target.theme_id) {
      const eventDate = briefState.dailyBrief?.trade_date || '';
      if (eventDate) researchState.setResearchEventDate(eventDate);
      domainState.setSelectedTheme(target.theme_id);
      setView('domain');
      setSection('themes');
      navHistory.commitNavigation({ view: 'domain', section: 'themes', filters: researchFilters, domainId: domainId || undefined }, 'push');
      return;
    }
    setView('workspace');
    setSection('domain');
    navHistory.commitNavigation({ view: 'workspace', section: 'domain', filters: researchFilters, domainId: domainId || undefined }, 'push');
    window.setTimeout(() => {
      document.getElementById('workspace-news-policy-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 0);
  }

  function openBriefExplanationAction(action: DailyBriefExplanationAction) {
    const targetId = String(action.target_id || '');
    const domainId = briefState.dailyBrief?.domain_id || selectedDomain;
    if (action.target_type === 'theme' && targetId) {
      openBriefTheme({
        domain_id: domainId,
        theme_id: targetId,
        theme_name: targetId,
        snapshot_date: briefState.dailyBrief?.trade_date,
        total_score: 0,
        scope_status: 'resolved',
        stage_changed: false,
      });
      return;
    }
    if (action.target_type === 'chain_node' && targetId) {
      openBriefChainNode({
        domain_id: domainId,
        node_id: targetId,
        node_name: targetId,
        snapshot_date: briefState.dailyBrief?.trade_date,
        total_score: 0,
        quality_status: 'passed',
        scope_status: 'resolved',
      });
      return;
    }
    if (action.target_type === 'stock' && targetId) {
      const signal = briefState.dailyBrief?.priority_signals.find((item) => item.stock_code === targetId);
      pickStock(targetId, {
        domainId: signal?.domain_id || domainId || undefined,
        themeId: signal?.theme_id || undefined,
        snapshotDate: signal?.snapshot_date || briefState.dailyBrief?.trade_date,
        actionLabel: signal?.action_label || undefined,
      });
      return;
    }
    if (action.target_type === 'signal_review') {
      const horizonDays = Number(targetId);
      const context = briefState.dailyBrief?.review_hint.primary_context;
      openResearch({
        domainId: context?.domain_id || domainId || undefined,
        themeId: context?.theme_id || briefState.dailyBrief?.review_hint.scope.theme_ids[0] || undefined,
        actionLabel: context?.action_label || briefState.dailyBrief?.review_hint.scope.action_labels[0] || undefined,
        snapshotDate: '',
        horizonDays: Number.isFinite(horizonDays) && horizonDays > 0 ? horizonDays : researchFilters.horizonDays,
      });
      return;
    }
    if (action.target_type === 'data_quality') {
      navigateTo('admin');
    }
  }

  function createResearchFromDailyBrief() {
    const theme = briefState.dailyBrief?.domain.top_themes[0];
    const domainId = theme?.domain_id || briefState.dailyBrief?.domain_id || selectedDomain;
    if (!domainId || !theme?.theme_id || researchState.researchSaving) return;
    researchState.setResearchSaving(true);
    briefState.setDailyBriefError(null);
    createThemeResearchEvent(domainId, theme.theme_id, {
      stock_limit: 5,
      weight_mode: 'equal',
      horizons: [1, 5, 10, 20, 60],
      event_time: researchEventTimeFromDate(briefState.dailyBrief?.trade_date || researchState.researchEventDate),
      benchmark_symbol: '000300.SH',
      benchmark_name: '沪深300',
      user_note: `从每日简报生成，简报日 ${briefState.dailyBrief?.trade_date || researchState.researchEventDate}`,
      source_context: {
        source_type: 'daily_brief',
        entry_point: 'daily_research_brief',
        brief_date: briefState.dailyBrief?.trade_date || researchState.researchEventDate,
        verdict: briefState.dailyBrief?.explanation?.verdict?.code || null,
        verdict_label: briefState.dailyBrief?.explanation?.verdict?.label || null,
        theme_score: theme.total_score,
        theme_stage: theme.stage_label || null,
        signal_count: briefState.dailyBrief?.domain.signal_count ?? 0,
      },
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '生成研究事件失败');
        const eventId = result.data.event.research_event_id;
        researchState.setResearchDetail(result.data);
        researchState.setSelectedResearchEvent(eventId);
        return fetchResearchEvents(100).then((eventsResult) => {
          researchState.setResearchEvents(eventsResult.data?.events ?? []);
          openResearch(
            { domainId, themeId: theme.theme_id, snapshotDate: briefState.dailyBrief?.trade_date || researchState.researchEventDate },
            { preserveSelectedEvent: true },
          );
        });
      })
      .catch((err: Error) => briefState.setDailyBriefError(err.message))
      .finally(() => researchState.setResearchSaving(false));
  }

  function pushThemeToResearch() {
    if (!selectedDomain || !domainState.selectedTheme) return;
    researchState.setResearchSaving(true);
    setError(null);
    createThemeResearchEvent(selectedDomain, domainState.selectedTheme, {
      stock_limit: 5,
      weight_mode: 'equal',
      horizons: [1, 5, 10, 20, 60],
      event_time: researchEventTimeFromDate(researchState.researchEventDate),
      benchmark_symbol: '000300.SH',
      benchmark_name: '沪深300',
      user_note: `从题材详情推送，事件日期 ${researchState.researchEventDate || '当前日期'}`,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建研究项目失败');
        const eventId = result.data.event.research_event_id;
        researchState.setResearchDetail(result.data);
        if (eventId) researchState.setSelectedResearchEvent(eventId);
        return fetchResearchEvents(100);
      })
      .then((result) => {
        researchState.setResearchEvents(result.data?.events ?? []);
        openResearch(
          { domainId: selectedDomain, themeId: domainState.selectedTheme, snapshotDate: researchState.researchEventDate },
          { preserveSelectedEvent: true },
        );
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => researchState.setResearchSaving(false));
  }

  function openResearchEvent(
    researchEventId: string,
    context?: { domainId?: string; themeId?: string; snapshotDate?: string },
  ) {
    if (!researchEventId) return;
    const next = {
      ...researchFilters,
      domainId: context?.domainId || researchFilters.domainId || selectedDomain,
      themeId: context?.themeId || researchFilters.themeId,
      snapshotDate: context?.snapshotDate || researchFilters.snapshotDate,
    };
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) setSelectedDomain(next.domainId);
    researchState.setSelectedResearchEvent(researchEventId);
    setView('research');
    setSection('projects');
    navHistory.commitNavigation({ view: 'research', section: 'projects', filters: next, domainId: next.domainId || undefined }, 'push');
    window.setTimeout(() => {
      document.getElementById('research-detail-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 0);
  }

  function backToResearch() {
    openResearch(
      {
        domainId: stockState.stockResearchContext?.domainId ?? researchFilters.domainId,
        themeId: stockState.stockResearchContext?.themeId ?? researchFilters.themeId,
        actionLabel: stockState.stockResearchContext?.actionLabel ?? researchFilters.actionLabel,
        snapshotDate: stockState.stockResearchContext?.snapshotDate ?? researchFilters.snapshotDate,
      },
      { preserveSelectedEvent: true },
    );
  }

  const isObjectResearch = view === 'research' && Boolean(new URLSearchParams(window.location.search).get('object_id'));

  return (
    <div className="aurora-stage min-h-screen">
      <SpotlightBackdrop />
      <main className="app-shell">
        <SideNav view={view} health={health} onChangeView={changeView} />

        <section className="content-shell">
          <TerminalHeader
            view={view}
            isObjectResearch={isObjectResearch}
            error={error}
            dailyBrief={briefState.dailyBrief}
            snapshot={domainState.snapshot}
            marketEnvironment={domainState.marketEnvironment}
            onOpenCommandPalette={() => setCommandOpen(true)}
            onPickStock={(code) => {
              recordFootprint({ id: code, kind: 'stock', label: code, target: code });
              pickStock(code);
            }}
            onOpenDiscovery={() => changeView('discovery')}
            onNavigateView={changeView}
            historyNav={{
              entries: navHistory.entries,
              cursor: navHistory.cursor,
              canGoBack: navHistory.canGoBack,
              canGoForward: navHistory.canGoForward,
              prevEntry: navHistory.prevEntry,
              nextEntry: navHistory.nextEntry,
              onBack: navHistory.goBack,
              onForward: navHistory.goForward,
              onJumpTo: navHistory.jumpTo,
            }}
          />

          {!isObjectResearch && (
            <RecentFootprintsBar
              onPickStock={(code) => {
                recordFootprint({ id: code, kind: 'stock', label: code, target: code });
                pickStock(code);
              }}
              onSelectDomain={(did) => {
                const found = domains.find((d) => d.domain_id === did);
                recordFootprint({ id: did, kind: 'domain', label: found?.name || did, target: did });
                setSelectedDomain(did);
              }}
              onNavigateView={changeView}
            />
          )}

          {!isObjectResearch && (
            <ZoneSubNav
              view={view}
              section={section}
              onChangeView={changeView}
              onChangeSection={changeSection}
              onNavigate={navigateTo}
            />
          )}

          {!isObjectResearch && (
            <PageContextBar
              view={view}
              section={section}
              domainName={domains.find((domain) => domain.domain_id === selectedDomain)?.name || ''}
              contextDate={
                view === 'backtest'
                  ? backtestEndDate
                  : view === 'stock' || (view === 'research' && (section === 'profile' || section === 'signals'))
                    ? stockState.stockResearchContext?.snapshotDate || stockState.stockObservationDate
                    : view === 'research'
                      ? stockState.stockResearchContext?.snapshotDate || researchFilters.snapshotDate || researchState.researchEventDate || briefState.dailyBriefDate
                      : briefState.dailyBriefDate
              }
              controls={
                view === 'domain' || view === 'workspace' ? (
                  <DomainSelector domains={domains} selectedDomain={selectedDomain} onSelect={selectDomainWithHistory} />
                ) : undefined
              }
            />
          )}

          {view === 'research' && !isObjectResearch && section !== 'profile' && section !== 'signals' && (
            <ResearchScopeBar filters={researchFilters} domains={domains} />
          )}

          {!isObjectResearch && <SectionNav view={view} section={section} onChange={changeSection} />}

          <DataState loading={loading.boot} error={error && !health ? error : null}>
            {isObjectResearch && objectResearch.id && (
              <ErrorBoundary
                scope="标准对象研究"
                resetKey={`obj:${objectResearch.id}:${objectResearch.asOf || ''}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载标准对象研究…</div>}>
                  <StandardObjectResearch objectId={objectResearch.id} asOf={objectResearch.asOf} />
                </React.Suspense>
              </ErrorBoundary>
            )}

            <KeepAlivePane active={view === 'workspace' && !isObjectResearch} paneId="view-workspace">
              <ErrorBoundary
                scope="01 市场总览与行情深度"
                resetKey={`workspace:${section}:${selectedDomain}`}
              >
                <DailyBriefView
                  context={{
                    section,
                    ...domainState,
                    ...briefState,
                    researchSaving: researchState.researchSaving,
                    pickStock,
                    openBriefTheme,
                    openBriefChainNode,
                    openBriefCatalyst,
                    openResearch,
                    openBriefExplanationAction,
                    createResearchFromDailyBrief,
                    openResearchEvent,
                    setView,
                    setSection,
                    syncResearchUrl,
                    researchFilters,
                    onNavigateTo: navigateTo,
                    terminalSync,
                  }}
                />
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'domain' && !isObjectResearch} paneId="view-domain">
              <ErrorBoundary
                scope="02 产业链与领域图谱"
                resetKey={`domain:${section}:${selectedDomain}`}
                onGoHome={() => changeView('workspace')}
              >
                <DomainResearchView
                  context={{
                    section,
                    ...domainState,
                    dailyBrief: briefState.dailyBrief,
                    loading,
                    researchSaving: researchState.researchSaving,
                    researchEventDate: researchState.researchEventDate,
                    setResearchEventDate: researchState.setResearchEventDate,
                    pickStock,
                    pushThemeToResearch,
                    openResearch,
                    openResearchEvent,
                  }}
                />
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'news' && !isObjectResearch} paneId="view-news">
              <ErrorBoundary
                scope="03 新闻情报中心"
                resetKey={`news:${section}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载新闻情报中心…</div>}>
                  <NewsIntelligencePage />
                </React.Suspense>
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane
              active={(view === 'stock' || view === 'research') && !isObjectResearch}
              paneId="view-stock-research"
            >
              <ErrorBoundary
                scope="04 个股研究与对比"
                resetKey={`stock:${view}:${section}:${stockState.stockSymbol}`}
                onGoHome={() => changeView('workspace')}
              >
                <StockResearchView
                  context={{
                    section: view === 'stock' && section !== 'signals' && section !== 'compare' ? 'profile' : section,
                    domains,
                    themes: domainState.themes,
                    chainOpportunities: domainState.chainOpportunities,
                    researchFilters,
                    changeResearchFilters,
                    openDomainWorkspace,
                    pickStock,
                    selectStockCandidate,
                    backToResearch,
                    compareContext: compareCarryState,
                    loading,
                    ...researchState,
                    ...stockState,
                  }}
                />
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'discovery' && !isObjectResearch} paneId="view-discovery">
              <ErrorBoundary
                scope="市场发现雷达"
                resetKey={`discovery:${section}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载市场发现雷达…</div>}>
                  <MarketDiscoveryView section={section} onPickStock={(code) => pickStock(code)} />
                </React.Suspense>
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'backtest' && !isObjectResearch} paneId="view-backtest">
              <ErrorBoundary
                scope="投资检验"
                resetKey={`backtest:${section}`}
                onGoHome={() => changeView('workspace')}
              >
                <BacktestView
                  section={section}
                  panelProps={backtest.panelProps}
                  onPickStock={(code) => pickStock(code)}
                />
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'quant' && !isObjectResearch} paneId="view-quant">
              <ErrorBoundary
                scope="05 量化工作坊"
                resetKey={`quant:${quantTabExternal || ''}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载量化工作坊…</div>}>
                  <QuantStudioView
                    externalTab={quantTabExternal}
                    onTabChange={(tab) => {
                      setQuantTabExternal(tab);
                      navHistory.commitNavigation({ view: 'quant', section: 'overview', filters: researchFilters, quantTab: tab }, 'push');
                    }}
                    onOpenStock={(code) => {
                      recordFootprint({ id: code, kind: 'stock', label: code, target: code });
                      pickStock(code);
                    }}
                    onCarryToCompare={(ctx) => {
                      navigateTo('stock', 'compare', { compareContext: ctx });
                    }}
                    onOpenTerminal1m={(symbol, tradeDate) => {
                      setView('workspace');
                      setSection('terminal');
                      setTerminalSync((prev) => ({
                        symbol,
                        mode: '1m',
                        intradayDate: tradeDate,
                        seq: prev.seq + 1,
                      }));
                      navHistory.commitNavigation(
                        {
                          view: 'workspace',
                          section: 'terminal',
                          filters: researchFilters,
                          symbol,
                          terminalSymbol: symbol,
                          terminalMode: '1m',
                          terminalIntradayDate: tradeDate,
                          terminalDetail: `${symbol} · ${tradeDate} 1m 分时`,
                        },
                        'push',
                      );
                    }}
                  />
                </React.Suspense>
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'global_ref' && !isObjectResearch} paneId="view-global-ref">
              <ErrorBoundary
                scope="06 外部参考"
                resetKey={`global_ref:${globalRefSync?.seq ?? 0}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载 06 外部参考…</div>}>
                  <GlobalRefPage
                    externalSync={globalRefSync}
                    onNavigateTab={(tab, key) => {
                      navHistory.commitNavigation(
                        { view: 'global_ref', section: 'overview', filters: researchFilters, globalRefTab: tab, globalRefKey: key },
                        'push',
                      );
                    }}
                  />
                </React.Suspense>
              </ErrorBoundary>
            </KeepAlivePane>

            <KeepAlivePane active={view === 'admin' && !isObjectResearch} paneId="view-admin">
              <ErrorBoundary
                scope="07 系统与数据管理"
                resetKey={`admin:${adminPageSync?.seq ?? 0}`}
                onGoHome={() => changeView('workspace')}
              >
                <React.Suspense fallback={<div className="panel-loading">加载系统管理工作台…</div>}>
                  <AdminPage>
                    <DataSourcesPanel
                      isActive={view === 'admin' && !isObjectResearch}
                      externalAdminSync={adminPageSync}
                      onAdminPageNavigate={(page) => {
                        navHistory.commitNavigation({ view: 'admin', section: 'overview', filters: researchFilters, adminPage: page }, 'push');
                      }}
                      pipelineRun={pipelineRun}
                      pipelineLoading={pipelineLoading}
                      runtime={schedulerRuntime}
                      onStartPipeline={startPipelineRun}
                      onStartQdcSync={startQdcSync}
                      onStartQdcEodUpdate={startQdcEod}
                    />
                  </AdminPage>
                </React.Suspense>
              </ErrorBoundary>
            </KeepAlivePane>
          </DataState>
        </section>
      </main>

      <TerminalOverlays
        view={view}
        commandOpen={commandOpen}
        onCommandOpenChange={setCommandOpen}
        domains={domains}
        selectedDomain={selectedDomain}
        onNavigateView={changeView}
        onSelectDomain={(did) => {
          const found = domains.find((d) => d.domain_id === did);
          recordFootprint({ id: did, kind: 'domain', label: found?.name || did, target: did });
          setSelectedDomain(did);
        }}
        onPickStock={(symbol) => {
          recordFootprint({ id: symbol, kind: 'stock', label: symbol, target: symbol });
          pickStock(symbol);
        }}
      />
    </div>
  );
}

const activeTool = new URLSearchParams(window.location.search).get('tool');
ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <ThemeProvider>
      <ErrorBoundary scope="Serendipity 主工作台" variant="root">
        {activeTool === 'visual-workbench' ? (
          <React.Suspense fallback={<p>加载工作台…</p>}><VisualWorkbench /></React.Suspense>
        ) : activeTool === 'research-lab' ? (
          <React.Suspense fallback={<p>加载实验室…</p>}><ResearchLab /></React.Suspense>
        ) : (
          <BackgroundTasksProvider>
            <RootRouter />
          </BackgroundTasksProvider>
        )}
      </ErrorBoundary>
      <ToastProvider />
    </ThemeProvider>
  </React.StrictMode>,
);
