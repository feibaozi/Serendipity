import React, { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { StockQuantReferenceCard } from '../quant/StockQuantReferenceCard';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookmarkPlus,
  BookmarkCheck,
  CalendarClock,
  CheckCircle2,
  Database,
  FilePlus2,
  FileText,
  LineChart,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Target,
} from 'lucide-react';
import {
  deleteWorkspaceWatchlistItem,
  fetchWorkspaceWatchlist,
  quickCreateResearchEvent,
  upsertWorkspaceWatchlistItem,
  type DomainListItem,
  type FactCoverageSummary,
  type ScoreEvidenceDetail,
  type StockAlphaData,
  type StockEvidenceData,
  type StockFactScoreData,
  type StockProfileData,
  type StockScoreData,
  type StockSearchItem,
  type ThemeSummary,
  type TradeSignalData,
  type TradeSignalReviewCohort,
  type TradeSignalReviewCohortData,
  type TradeSignalReviewData,
  type TradeSignalSummaryData,
} from '../../api/client';
import type { AnomalySignalTag, KlineEventAnchor } from '../../api/stocks';
import type { StockDailyBarInput } from '../../components/charts/TradingViewKlineChart';
import { EvidencePanel } from '../../components/EvidencePanel';
import { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { Accordion, AccordionItem, DataAuditBadge, ResearchActionBar, toast } from '../../components/ui';
import { StockRadarCard } from '../../components/research/StockRadarCard';
import { StandardObjectImpacts } from '../../components/StandardObjectImpacts';
import { StandardTargetImpacts } from '../../components/StandardTargetImpacts';
import { FactCoverageSummaryPanel } from '../domains/DomainPanels';
import { StockGraphExposureCard } from './StockGraphExposureCard';
import { signedClass } from './ResearchTrackingPanels';
import type { StockResearchContext } from './useStockResearchState';
import { historyDate, numberValue, recordValue, textValue } from '../../utils/display';
import {
  DataState,
  Metric,
  ResearchFilterState,
  SourceBadges,
  compactNumber,
  constraintObservedText,
  percentValue,
  scoreWeightMeta,
  tradeConstraintStatusLabel,
  universeScopeStatusLabel,
} from '../shell/navigation';

const TradingViewKlineChart = lazy(() => import('../../components/charts/TradingViewKlineChart'));
const StockFundamentalsDeepPanel = lazy(() => import('./StockFundamentalsDeepPanel'));
const StockQdcIntelPanel = lazy(() => import('./StockQdcIntelPanel'));
const StockChipAndInstPanel = lazy(() => import('./StockChipAndInstPanel'));
const StockEtfPassiveFlowPanel = lazy(() => import('./StockEtfPassiveFlowPanel'));
const StockHeatAndCbPanel = lazy(() => import('./StockHeatAndCbPanel'));
const ResearchNoteAndSignalsCard = lazy(() => import('../../components/research/ResearchNoteAndSignalsCard'));
const CatalystCalendarCard = lazy(() => import('../../components/research/CatalystCalendarCard'));
const TearSheetModal = lazy(() => import('../../components/research/TearSheetModal'));

export interface StockPanelProps {
  nodeOptions: Array<{ node_id: string; name: string }>;
  chainNodeId: string;
  onChainNodeChange: (value: string) => void;
  symbol: string;
  profile: StockProfileData | null;
  score: StockScoreData | null;
  factScore: StockFactScoreData | null;
  alphaScore: StockAlphaData | null;
  tradeSignal: TradeSignalData | null;
  tradeReview: TradeSignalReviewData | null;
  researchContext?: StockResearchContext | null;
  observationDate: string;
  observationDateLocked: boolean;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  loading: boolean;
  error: string | null;
  searchCandidates: StockSearchItem[];
  searchLoading: boolean;
  searchError: string | null;
  stockSelected: boolean;
  onSymbolChange: (value: string) => void;
  onSelectCandidate: (candidate: StockSearchItem) => void;
  onObservationDateChange: (value: string) => void;
  onSearch: () => void;
  onPersistEvidence: () => void;
  onBackToResearch: () => void;
  section: 'profile' | 'signals';
}

export function StockPanel({ nodeOptions, chainNodeId, onChainNodeChange, symbol, profile, score, factScore, alphaScore, tradeSignal, tradeReview, researchContext, observationDate, observationDateLocked, evidence, evidenceDetail, evidenceSaving, loading, error, searchCandidates, searchLoading, searchError, stockSelected, onSymbolChange, onSelectCandidate, onObservationDateChange, onSearch, onPersistEvidence, onBackToResearch, section }: StockPanelProps) {
  const identity = profile?.identity ?? {};
  const quote = profile?.quote ?? {};
  const daily = profile?.daily_summary ?? {};
  const coverage = daily.observation_coverage as Record<string, unknown> | undefined;
  const dailyProduct = daily.product as Record<string, unknown> | undefined;
  const missingObservationDays = Array.isArray(coverage?.missing_observation_days) ? coverage.missing_observation_days : [];
  const unknownCalendarDays = Array.isArray(coverage?.unknown_calendar_days) ? coverage.unknown_calendar_days : [];
  const coverageLabels: Record<string, string> = { observed_complete: '窗口行情观测齐全', partial: '窗口行情观测不完整',
    calendar_unknown: '窗口日历不完整', calendar_unverified: '尚未核对日历', no_confirmed_open_days: '窗口无已确认开市日' };
  const financial = profile?.financial_summary ?? {};
  const financialBoundary = profile?.financial_boundary;
  const qdcDomains = profile?.qdc_five_domains ?? factScore?.score?.qdc_five_domains ?? null;
  const qdcPrice = (qdcDomains?.price_liquidity ?? null) as Record<string, unknown> | null;
  const qdcValuation = (qdcDomains?.valuation ?? null) as Record<string, unknown> | null;
  const qdcMainflow = (qdcDomains?.mainflow ?? null) as Record<string, unknown> | null;
  const qdcFinancial = (qdcDomains?.financial_current ?? null) as Record<string, unknown> | null;
  const qdcRisk = (qdcDomains?.trading_risk ?? null) as Record<string, unknown> | null;
  const formatCnyYuan = (value: unknown): string => {
    const num = Number(value);
    if (value == null || value === '' || !Number.isFinite(num)) return '-';
    const abs = Math.abs(num);
    if (abs >= 1e8) return `${(num / 1e8).toFixed(2)} 亿元`;
    if (abs >= 1e4) return `${(num / 1e4).toFixed(2)} 万元`;
    return `${num.toFixed(0)} 元`;
  };
  const qdcRiskLabel = (status: unknown): string => {
    if (status === 'restricted') return '受限（停牌/跌停）';
    if (status === 'warning') return '关注（ST/涨停）';
    if (status === 'normal') return '正常交易';
    return textValue(status, '-');
  };

  const resolvedCode6 = (() => {
    const raw = textValue(identity.stock_code, textValue(profile?.symbol, symbol));
    const m = raw.match(/(\d{6})/);
    return m ? m[1] : '';
  })();
  const resolvedStockName = textValue(identity.stock_name, textValue(quote.stock_name, resolvedCode6 || symbol));

  const [watchlistItemId, setWatchlistItemId] = useState<string | null>(null);
  const [watchlistBusy, setWatchlistBusy] = useState(false);
  const [primaryDomainId, setPrimaryDomainId] = useState<string | null>(null);
  const [klineAnchors, setKlineAnchors] = useState<KlineEventAnchor[]>([]);
  const [anomalySignals, setAnomalySignals] = useState<AnomalySignalTag[]>([]);
  const [valuationSummary, setValuationSummary] = useState<string>('');
  const [tearSheetOpen, setTearSheetOpen] = useState<boolean>(false);
  const [hypothesisOpen, setHypothesisOpen] = useState(false);
  const [hypothesisTitle, setHypothesisTitle] = useState('');
  const [hypothesisNote, setHypothesisNote] = useState('');
  const [hypothesisSaving, setHypothesisSaving] = useState(false);
  const [createdHypothesisId, setCreatedHypothesisId] = useState<string | null>(null);

  const handlePrimaryDomainResolved = useCallback((domId: string | null) => {
    setPrimaryDomainId(domId);
  }, []);

  const handleKlineAnchorsLoaded = useCallback((anchors: KlineEventAnchor[]) => {
    setKlineAnchors(anchors);
  }, []);

  const handleSignalsLoaded = useCallback((signals: AnomalySignalTag[], valSummary: string) => {
    setAnomalySignals(signals);
    setValuationSummary(valSummary);
  }, []);

  useEffect(() => {
    setCreatedHypothesisId(null);
    setHypothesisOpen(false);
    if (!resolvedCode6) {
      setWatchlistItemId(null);
      return;
    }
    let active = true;
    fetchWorkspaceWatchlist()
      .then((resp) => {
        if (!active || !resp.ok || !resp.data) return;
        const found = (resp.data.items ?? []).find((item) => item.stock_code === resolvedCode6);
        setWatchlistItemId(found?.item_id ?? null);
      })
      .catch(() => {
        if (active) setWatchlistItemId(null);
      });
    return () => {
      active = false;
    };
  }, [resolvedCode6]);

  async function handleToggleWatchlist() {
    if (!resolvedCode6 || watchlistBusy) return;
    setWatchlistBusy(true);
    try {
      if (watchlistItemId) {
        const res = await deleteWorkspaceWatchlistItem(watchlistItemId);
        if (!res.ok) throw new Error(res.error || '移出自选池失败');
        setWatchlistItemId(null);
        toast.info(`已将 ${resolvedStockName} (${resolvedCode6}) 移出个人自选池`);
      } else {
        const res = await upsertWorkspaceWatchlistItem({
          stock_code: resolvedCode6,
          stock_name: resolvedStockName,
          group_name: '重点跟踪',
          note: primaryDomainId ? `所属领域：${primaryDomainId}` : '',
        });
        if (!res.ok || !res.data) throw new Error(res.error || '加入自选池失败');
        setWatchlistItemId(res.data.item.item_id);
        toast.success(`已将 ${resolvedStockName} (${resolvedCode6}) 加入个人自选池`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '自选池操作失败');
    } finally {
      setWatchlistBusy(false);
    }
  }

  async function handleSubmitHypothesis(event: React.FormEvent) {
    event.preventDefault();
    if (!resolvedCode6 || hypothesisSaving) return;
    const title = hypothesisTitle.trim() || `${resolvedStockName} (${resolvedCode6}) 研究假设`;
    setHypothesisSaving(true);
    try {
      const res = await quickCreateResearchEvent({
        title,
        symbols: [resolvedCode6],
        hypothesis_note: hypothesisNote.trim(),
        source_surface: 'stock',
        domain_id: primaryDomainId || researchContext?.domainId || null,
        theme_id: chainNodeId || researchContext?.themeId || null,
        entry_date: textValue(factScore?.score?.trade_date ?? quote.trade_date, '') || null,
      });
      if (!res.ok || !res.data) throw new Error(res.error || '创建研究假设失败');
      const eid = res.data.event.research_event_id;
      setCreatedHypothesisId(eid);
      setHypothesisOpen(false);
      toast.success(
        res.data.already_exists
          ? `已存在同日同标的假设（${eid}），可直接前往研究跟踪结算`
          : `已记录研究假设「${title}」（0 LLM），可前往研究跟踪执行 T+5/10/20 结算`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '记录研究假设失败');
    } finally {
      setHypothesisSaving(false);
    }
  }

  const backtestQuickUrl = primaryDomainId
    ? `/?view=backtest&source_type=domain_theme&domain_id=${encodeURIComponent(primaryDomainId)}&symbols=${encodeURIComponent(resolvedCode6)}`
    : `/?view=backtest&symbols=${encodeURIComponent(resolvedCode6)}`;
  return (
    <section className="stock-layout">
      <article className="panel stock-search-panel">
        <div className="stock-search-toolbar">
          <div className="stock-search-primary">
            <div className="panel-title">
              <Search size={18} />
              <h2>个股研究</h2>
            </div>
            <div className="search-box stock-search-box">
              <div className="stock-search-combobox">
                <input
                  value={symbol}
                  onChange={(event) => onSymbolChange(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.preventDefault();
                      if (!stockSelected && searchCandidates.length === 1) onSelectCandidate(searchCandidates[0]);
                    }
                  }}
                  placeholder="输入股票代码或名称，如 000001 / 平安银行"
                  autoComplete="off"
                  role="combobox"
                  aria-expanded={!stockSelected && symbol.trim().length > 0}
                  aria-autocomplete="list"
                />
                {!stockSelected && symbol.trim().length > 0 && (
                  <div className="stock-search-options" role="listbox">
                    {searchLoading && <div className="stock-search-empty">正在搜索库内股票…</div>}
                    {!searchLoading && searchCandidates.map((candidate) => (
                      <button
                        type="button"
                        role="option"
                        key={candidate.stock_code}
                        onClick={() => onSelectCandidate(candidate)}
                      >
                        <strong>{candidate.stock_code} {candidate.stock_name || ''}</strong>
                        <small>{candidate.market || candidate.industry || 'A 股标的'}</small>
                      </button>
                    ))}
                    {!searchLoading && !searchCandidates.length && (
                      <div className="stock-search-empty">库内未找到匹配股票，请修改代码或名称。</div>
                    )}
                  </div>
                )}
              </div>
              <button type="button" disabled={!stockSelected || loading} onClick={onSearch}>
                <Search size={16} />
                查询
              </button>
            </div>
          </div>
          <div className="stock-observation-control">
            <div className="stock-observation-control-head">
              <label htmlFor="stock-observation-date">证据观察日</label>
              <span>{observationDateLocked ? '信号日已锁定' : '可切换历史日期'}</span>
            </div>
            <input
              id="stock-observation-date"
              type="date"
              value={observationDate}
              disabled={observationDateLocked}
              onChange={(event) => onObservationDateChange(event.target.value)}
            />
            <small>
              观察日与行情基准日分别显示；所有评分使用同一观察截点。
            </small>
          </div>
          {nodeOptions.length > 0 && (
            <label className="stock-node-select-control">
              <span>研究节点</span>
              <select value={chainNodeId} onChange={(event) => onChainNodeChange(event.target.value)}>
                <option value="">请选择研究节点</option>
                {nodeOptions.map((node) => <option key={node.node_id} value={node.node_id}>{node.name}</option>)}
              </select>
            </label>
          )}
        </div>
        {stockSelected ? (
          <small className="stock-search-hint">已选择库内股票，可查看个股评分与研究数据。</small>
        ) : symbol.trim() ? (
          <small className="stock-search-hint">请从下拉候选中选择库内股票后再查询。</small>
        ) : (
          <small className="stock-search-hint">仅支持库内股票代码或名称，不会按任意文本生成个股页面。</small>
        )}
        {searchError && <small className="quality-error">股票候选搜索失败：{searchError}</small>}
        {error && <small className="quality-error">{profile ? '评分暂不可用：' : '个股查询失败：'}{error}</small>}
      </article>
      {researchContext && (researchContext.domainId || researchContext.themeId || researchContext.snapshotDate) && (
        <article className="panel stock-research-context">
          <div className="panel-title split">
            <span>
              <CalendarClock size={17} />
              <h2>来自信号日组合</h2>
            </span>
            <button type="button" className="quiet-button" onClick={onBackToResearch}>
              <CalendarClock size={14} />
              返回信号复盘
            </button>
          </div>
          <div className="scope-inline-meta">
            <span>领域 {textValue(researchContext.domainId)}</span>
            <span>题材 {textValue(researchContext.themeId)}</span>
            <span>信号日 {historyDate(researchContext.snapshotDate)}</span>
            {researchContext.actionLabel && <span>动作 {researchContext.actionLabel}</span>}
            {researchContext.cohortKey && <small>组合 {researchContext.cohortKey}</small>}
          </div>
          {(researchContext.contributionPctPoints !== undefined || researchContext.forwardReturnPct !== undefined) && (
            <p className="quality-coverage-note">
              贡献 {percentValue(researchContext.contributionPctPoints)} · 信号后收益 {percentValue(researchContext.forwardReturnPct)}
            </p>
          )}
        </article>
      )}
      {section === 'profile' && stockSelected && (
        <StandardTargetImpacts targetType="stock" targetId={symbol} />
      )}
      <DataState loading={loading} error={profile ? null : error}>
        {section === 'profile' && <div className="stock-profile-stack">
        {/* Wave 3 · R5: One-line Analyst Executive Summary & 0-LLM Anomaly Signals Strip */}
        {resolvedCode6 && (
          <div
            className="rounded-xl border px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs"
            style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
            data-testid="stock-executive-summary-strip"
          >
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <strong style={{ color: 'var(--fg-primary)' }}>
                {resolvedStockName} ({resolvedCode6})
              </strong>
              <span style={{ color: 'var(--fg-secondary)' }}>
                {valuationSummary || `最新价 ${numberValue(quote.price, 2)} · 20日 ${numberValue(daily.return_20d, 2)}%`}
              </span>
              {anomalySignals.map((sig) => (
                <span
                  key={sig.code}
                  title={sig.evidence}
                  data-testid="stock-anomaly-signal-tag"
                  className="px-2 py-0.5 rounded-full text-[11px] font-semibold"
                  style={{
                    background:
                      sig.tone === 'risk'
                        ? 'rgba(244,63,94,0.14)'
                        : sig.tone === 'warning'
                          ? 'rgba(245,158,11,0.14)'
                          : 'rgba(16,185,129,0.14)',
                    color:
                      sig.tone === 'risk'
                        ? 'var(--up)'
                        : sig.tone === 'warning'
                          ? '#f59e0b'
                          : 'var(--down)',
                  }}
                >
                  {sig.label}
                </span>
              ))}
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
                data-action="stock-open-tear-sheet"
                onClick={() => setTearSheetOpen(true)}
              >
                <FileText size={13} />
                <span>生成一页纸</span>
              </button>
              <DataAuditBadge
                source="qdc_market.sqlite + QDC 估值/财务/筹码/ETF/热词零拷贝"
                timeMode="最新交易日收盘与财报 notice_date 口径（ADR-01）"
                missingPolicy="局部缺失自动重归一化、绝不填零（ADR-02）"
              />
            </div>
          </div>
        )}

        {/* L1 Row 1: Hero 8:4 Bento — Left 8 cols K-line, Right 4 cols Summary Header + 5D Radar */}
        <section
          className="sp-bento-12 sp-bento-stretch stock-hero-bento"
          data-testid="stock-hero-bento"
          aria-label="个股交互 K 线与摘要雷达"
        >
          <div className="sp-col-8 stock-hero-chart-col min-w-0">
            <Suspense
              fallback={
                <div className="magic-card rounded-2xl p-6 h-full flex items-center justify-center text-xs" style={{ minHeight: 420, color: 'var(--fg-muted)' }}>
                  正在按需加载 TradingView 专业 K 线引擎…
                </div>
              }
            >
              <TradingViewKlineChart
                symbol={textValue(profile?.symbol, symbol)}
                stockName={textValue(identity.stock_name, textValue(quote.stock_name, ''))}
                bars={Array.isArray(daily.recent_rows) ? (daily.recent_rows as StockDailyBarInput[]) : []}
                suspensions={Array.isArray(qdcRisk?.suspensions) ? (qdcRisk.suspensions as Array<Record<string, unknown>>) : []}
                stIntervals={Array.isArray(qdcRisk?.st_intervals) ? (qdcRisk.st_intervals as Array<Record<string, unknown>>) : []}
                eventAnchors={klineAnchors}
              />
            </Suspense>
          </div>
          <div className="sp-col-4 stock-hero-side-col min-w-0">
            <article className="panel stock-main-panel stock-hero-summary-card">
              <div className="stock-header stock-hero-header">
                <div className="min-w-0">
                  <span className="muted">{textValue(profile?.symbol)}</span>
                  <h2 className="truncate">{resolvedStockName}</h2>
                </div>
                <div className="score-large stock-hero-score">
                  <span>个股事实评分</span>
                  <strong>{numberValue(score?.score.total_score, 1)}</strong>
                  <em>{score?.score.rating ?? '-'}</em>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {resolvedCode6 && (
                  <>
                    <button
                      type="button"
                      className="quiet-button"
                      data-action="stock-toggle-watchlist"
                      disabled={watchlistBusy}
                      onClick={() => void handleToggleWatchlist()}
                    >
                      {watchlistItemId ? <BookmarkCheck size={14} /> : <BookmarkPlus size={14} />}
                      <span>{watchlistBusy ? '处理中…' : watchlistItemId ? '已在自选' : '加入自选池'}</span>
                    </button>
                    <button
                      type="button"
                      className="quiet-button"
                      data-action="stock-open-hypothesis"
                      onClick={() => {
                        if (!hypothesisTitle.trim()) {
                          setHypothesisTitle(`${resolvedStockName} (${resolvedCode6}) 深度跟踪假设`);
                        }
                        setHypothesisOpen((prev) => !prev);
                      }}
                    >
                      <FilePlus2 size={14} />
                      <span>记一笔研究假设</span>
                    </button>
                    <a
                      href={backtestQuickUrl}
                      className="quiet-button"
                      data-action="stock-jump-chain-backtest"
                      style={{ textDecoration: 'none' }}
                    >
                      <Play size={14} />
                      <span>{primaryDomainId ? `产业链快检 (${primaryDomainId})` : '拉起标的快检'}</span>
                    </a>
                  </>
                )}
                <ResearchActionBar
                  compact
                  payload={{
                    kind: 'stock',
                    title: `${resolvedStockName} (${textValue(profile?.symbol, symbol)})`,
                    sourceSurface: '个股研究 · QDC 五维事实',
                    tradeDate: observationDate || undefined,
                    domainId: primaryDomainId || researchContext?.domainId || undefined,
                    symbols: [textValue(profile?.symbol, symbol)],
                    noteSubject: resolvedCode6
                      ? { subjectType: 'stock', subjectKey: resolvedCode6 }
                      : undefined,
                    facts: [
                      { label: '股票代码', value: textValue(profile?.symbol, symbol) },
                      { label: '证据观察日', value: observationDate || '最新交易日' },
                      ...(factScore?.score?.total_score != null
                        ? [{ label: 'QDC 事实分', value: numberValue(factScore.score.total_score, 1) }]
                        : []),
                    ],
                  }}
                />
              </div>
              {hypothesisOpen && resolvedCode6 && (
                <form
                  onSubmit={(ev) => void handleSubmitHypothesis(ev)}
                  data-panel="stock-quick-hypothesis-form"
                  className="rounded-xl border p-3 my-1 space-y-2.5 text-xs"
                  style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong style={{ color: 'var(--fg-primary)' }}>
                      记一笔研究假设（0 LLM · 自动接入 T+5/10/20）
                    </strong>
                    <button type="button" className="quiet-button" onClick={() => setHypothesisOpen(false)}>
                      收起
                    </button>
                  </div>
                  <div className="grid grid-cols-1 gap-2">
                    <label className="flex flex-col gap-1">
                      <span style={{ color: 'var(--fg-muted)' }}>假设标题</span>
                      <input
                        type="text"
                        required
                        maxLength={200}
                        value={hypothesisTitle}
                        onChange={(e) => setHypothesisTitle(e.target.value)}
                        placeholder="如：云端芯片放量催化 20 日超额"
                        className="rounded-lg border px-2.5 py-1.5"
                      />
                    </label>
                    <label className="flex flex-col gap-1">
                      <span style={{ color: 'var(--fg-muted)' }}>核心逻辑与验证观察点（可选）</span>
                      <input
                        type="text"
                        maxLength={500}
                        value={hypothesisNote}
                        onChange={(e) => setHypothesisNote(e.target.value)}
                        placeholder="如：跟踪主营毛利率与 Q4 业绩预告兑现"
                        className="rounded-lg border px-2.5 py-1.5"
                      />
                    </label>
                  </div>
                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="submit"
                      className="quiet-button"
                      data-action="stock-submit-hypothesis"
                      disabled={hypothesisSaving}
                      style={{ background: 'var(--accent)', color: '#ffffff', borderColor: 'var(--accent)' }}
                    >
                      <CheckCircle2 size={14} />
                      <span>{hypothesisSaving ? '保存中…' : '确认记录假设'}</span>
                    </button>
                  </div>
                </form>
              )}
              {createdHypothesisId && (
                <div
                  className="rounded-xl border px-3 py-2 text-xs flex items-center justify-between gap-2"
                  data-panel="stock-hypothesis-created-banner"
                  style={{ background: 'rgba(16, 185, 129, 0.12)', borderColor: 'rgba(16, 185, 129, 0.35)', color: 'var(--fg-primary)' }}
                >
                  <span>研究假设已入账（{createdHypothesisId}），可在研究跟踪页结算。</span>
                  <a
                    href={`/?view=research&research_event_id=${encodeURIComponent(createdHypothesisId)}`}
                    className="underline font-semibold shrink-0"
                    style={{ color: 'var(--accent)' }}
                  >
                    前往跟踪 →
                  </a>
                </div>
              )}
              <div className="stock-hero-kpi-grid">
                <Metric label="最新价" value={numberValue(quote.price, 2)} />
                <Metric label="涨跌幅" value={`${numberValue(quote.pct_change, 2)}%`} />
                <Metric label="20日收益" value={`${numberValue(daily.return_20d, 2)}%`} />
                <Metric label="ROE" value={`${numberValue(financial.roe, 2)}%`} />
                <Metric label={daily.latest_volume_unit === 'shares' ? '成交量(股)' : '日成交量'} value={numberValue(daily.latest_volume, 0)} />
              </div>
              {coverage ? <p className="quality-coverage-note stock-hero-coverage-note">
                {coverageLabels[String(coverage.status)]}；已观察 {numberValue(coverage.observed_day_count, 0)} 日至 {textValue(coverage.continuous_observed_through)}。
                {missingObservationDays.length > 0 ? ` 缺观测：${missingObservationDays.join('、')}。` : ''}
                {unknownCalendarDays.length > 0 ? ` 日历未核：${unknownCalendarDays.length}日。` : ''}
              </p> : null}
              {dailyProduct?.pause_reason ? <p className="quality-coverage-note stock-hero-coverage-note">
                产品暂停推进，保留最后可信发布：{textValue(dailyProduct.pause_reason)}
              </p> : null}
              <SourceBadges sources={profile?.source_summary} />
            </article>
            <StockRadarCard
              symbol={textValue(profile?.symbol, symbol)}
              stockName={textValue(identity.stock_name, textValue(quote.stock_name, symbol))}
              factScore={factScore?.score ?? score?.score ?? null}
              qdcDomains={qdcDomains}
            />
          </div>
        </section>

        {/* Wave 1 · R1: 6:6 Valuation Percentile Band + 8-12Q Financial Trends & Revenue Structure */}
        {resolvedCode6 && (
          <Suspense
            fallback={
              <article className="panel">
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                  正在按需加载个股 3–5 年估值分位带与多季财务趋势面板…
                </p>
              </article>
            }
          >
            <StockFundamentalsDeepPanel
              symbol={resolvedCode6}
              asOfDate={observationDate || researchContext?.snapshotDate}
              onAnchorsLoaded={handleKlineAnchorsLoaded}
              onSignalsLoaded={handleSignalsLoaded}
            />
          </Suspense>
        )}

        {/* L1 Row 2: Hero-Rail — Left Primary Research Stream (~66%) + Right Sticky Research Rail (~34%) */}
        <section
          className="sp-hero-rail stock-research-rail"
          data-testid="stock-research-rail"
          style={{ '--sp-aside-w': 'clamp(340px, 34%, 440px)' } as React.CSSProperties}
          aria-label="个股深度拆解与粘性研究侧栏"
        >
          <div className="stock-main-rail space-y-4 min-w-0">
            {financialBoundary?.is_boundary && (
              <article className="panel stock-boundary-panel" aria-label="个股财务数据边界">
                <div className="panel-title split">
                  <span>
                    <ShieldAlert size={18} />
                    <h2>个股财务数据边界</h2>
                  </span>
                  <span className="panel-title-note">不参与评分</span>
                </div>
                <p className="quality-coverage-note">
                  已确认 {financialBoundary.cell_count} 个字段单元属于该股票的数据边界，本次不生成伪造分数，也不影响其他股票的聚合结果。
                </p>
                <div className="stock-boundary-cells">
                  {financialBoundary.cells.map((cell, index) => (
                    <div className="scope-inline-meta" key={`${cell.report_period}-${cell.field}-${index}`}>
                      <strong>{cell.report_period || '-'}</strong>
                      <span>{cell.field || '-'}</span>
                      <small>核验 {String(cell.last_checked_at || cell.evidence?.verified_at || '-')}</small>
                    </div>
                  ))}
                </div>
              </article>
            )}
            {qdcDomains && (
              <article className="panel stock-qdc-five-domains-panel" aria-label="QDC 5 域原生事实">
                <div className="panel-title split">
                  <span>
                    <Database size={18} />
                    <h2>QDC 5 域原生事实</h2>
                  </span>
                  <span className="panel-title-note flex items-center gap-2">
                    <DataAuditBadge
                      label="口径说明"
                      source={`qdc_market.sqlite (${factScore?.score.score_version ?? 'stock_fact_rule_v3'})`}
                      timeMode={`估值/主力/财务均为当前修订版 (${textValue(factScore?.score.time_mode, 'current_revision')})`}
                      missingPolicy="ADR-02 局部缺失重归一化不补零；新文本影响不改量化总分"
                    />
                  </span>
                </div>
                <div className="scope-inline-meta">
                  <strong>行情交易日</strong>
                  <span>{textValue(factScore?.score.trade_date ?? quote.trade_date, '-')}</span>
                  <strong>平台更新水位</strong>
                  <span>{textValue(factScore?.score.platform_updated_at, '-')}</span>
                  {factScore?.score.weights_renormalized && (
                    <span>ADR-02 局部缺失已重归一化（{factScore.score.available_dimension_count ?? '-'}/{factScore.score.total_dimension_count ?? 4} 维，不填 0）</span>
                  )}
                  <small>估值/主力/财务均为当前修订版（current_revision），非历史公告时点版；新文本影响不改量化总分。</small>
                </div>
                <div className="metric-grid four">
                  <Metric label="收盘价 / 复权因子" value={`${numberValue(qdcPrice?.close, 2)} / ${numberValue(qdcPrice?.hfq_factor, 4)}`} />
                  <Metric label="当日成交额（元）" value={formatCnyYuan(qdcPrice?.amount_yuan)} />
                  <Metric label="5日/20日/60日(后复权)" value={`${numberValue(qdcPrice?.return_5d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_20d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_60d_hfq_pct, 2)}%`} />
                  <Metric label="20日年化波动率" value={`${numberValue(qdcPrice?.volatility_20d_pct, 2)}%`} />
                </div>
                <div className="metric-grid four">
                  <Metric label="PE_TTM / PB（current_revision）" value={`${numberValue(qdcValuation?.pe_ttm, 2)} / ${numberValue(qdcValuation?.pb, 2)}`} />
                  <Metric label="流通市值" value={formatCnyYuan(qdcValuation?.circulating_market_cap)} />
                  <Metric label="自算流通换手率" value={`${numberValue(qdcValuation?.circulating_turnover_pct, 2)}%`} />
                  <Metric label="主力净流入（超大+大单）" value={`${formatCnyYuan(qdcMainflow?.main_net_amount)} (${numberValue(qdcMainflow?.main_net_ratio, 2)}%)`} />
                </div>
                <div className="metric-grid four">
                  <Metric label="近5日主力净流入" value={`${formatCnyYuan(qdcMainflow?.main_net_amount_5d_sum)} (均 ${numberValue(qdcMainflow?.main_net_ratio_5d_avg, 2)}%)`} />
                  <Metric label="财务报告期 / 公告日" value={`${textValue(qdcFinancial?.report_period, '-')} / ${textValue(qdcFinancial?.notice_date, '-')}`} />
                  <Metric label="加权ROE / 毛利率 / 净利率" value={`${numberValue(qdcFinancial?.weighted_roe_pct, 2)}% / ${numberValue(qdcFinancial?.sales_gross_margin_pct, 2)}% / ${numberValue(qdcFinancial?.sales_net_margin_pct, 2)}%`} />
                  <Metric label="营收同比 / 归母净利同比 / 负债率" value={`${numberValue(qdcFinancial?.total_operating_revenue_yoy_pct, 2)}% / ${numberValue(qdcFinancial?.parent_netprofit_yoy_pct, 2)}% / ${numberValue(qdcFinancial?.debt_to_assets_pct, 2)}%`} />
                </div>
                <div className="scope-inline-meta">
                  <strong>交易约束与风险状态</strong>
                  <span>{qdcRiskLabel(qdcRisk?.risk_status)}</span>
                  <span>ST：{qdcRisk?.is_st ? '是' : '否'}</span>
                  <span>停牌：{qdcRisk?.is_suspended ? '是' : '否'}</span>
                  <span>涨停/跌停：{qdcRisk?.close_limit_up ? '涨停' : qdcRisk?.close_limit_down ? '跌停' : '否'}</span>
                  {Array.isArray(qdcRisk?.risk_flags) && qdcRisk.risk_flags.length > 0 && (
                    <small>风险标记：{(qdcRisk.risk_flags as string[]).join('、')}</small>
                  )}
                </div>
              </article>
            )}
            {!qdcDomains && (
              <FactEvidencePanel
                stockCode={textValue(profile?.symbol, symbol)}
                tradeDate={observationDate || researchContext?.snapshotDate}
                initialData={factScore?.fact_evidence ?? null}
                loadWhenMissing={false}
              />
            )}
            {resolvedCode6 && (
              <Suspense
                fallback={
                  <article className="panel">
                    <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                      正在按需加载筹码供给排雷与机构暗线玻璃箱面板…
                    </p>
                  </article>
                }
              >
                <StockChipAndInstPanel
                  symbol={resolvedCode6}
                  asOfDate={observationDate || researchContext?.snapshotDate}
                />
              </Suspense>
            )}
            {resolvedCode6 && (
              <Suspense
                fallback={
                  <article className="panel">
                    <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                      正在按需加载 ETF 每日 PCF 穿透被动资金流面板…
                    </p>
                  </article>
                }
              >
                <StockEtfPassiveFlowPanel
                  symbol={resolvedCode6}
                  tradeDate={observationDate || researchContext?.snapshotDate}
                />
              </Suspense>
            )}
          </div>

          <aside className="sp-sticky-rail stock-aside-rail" data-testid="stock-sticky-rail" aria-label="粘性研究侧栏">
            {resolvedCode6 && (
              <Suspense fallback={null}>
                <ResearchNoteAndSignalsCard
                  subjectType="stock"
                  subjectKey={resolvedCode6}
                  subjectTitle={`${resolvedStockName} (${resolvedCode6})`}
                  obsidianKind="stock"
                  symbols={[resolvedCode6]}
                  domainId={primaryDomainId || undefined}
                  compact={true}
                />
              </Suspense>
            )}
            {resolvedCode6 && (
              <Suspense fallback={null}>
                <CatalystCalendarCard
                  symbol={resolvedCode6}
                  domainId={primaryDomainId || undefined}
                  asOfDate={observationDate || researchContext?.snapshotDate}
                  compact={true}
                />
              </Suspense>
            )}
            {resolvedCode6 && (
              <StockGraphExposureCard
                symbol={resolvedCode6}
                compact={true}
                onPrimaryDomainResolved={handlePrimaryDomainResolved}
              />
            )}
            {symbol ? <StockQuantReferenceCard symbol={symbol} /> : null}
          </aside>
        </section>

        {/* L1 Row 3: Bottom 6:6 Bento — Left QDC 4D Intel, Right Concept Heat & Convertible Bond 1m */}
        {resolvedCode6 && (
          <section className="sp-bento-12 stock-bottom-bento" data-testid="stock-bottom-bento" aria-label="QDC深度情报与热词可转债对照">
            <div className="sp-col-6 min-w-0">
              <Suspense
                fallback={
                  <article className="panel">
                    <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                      正在按需加载 QDC 4 维个股深度情报面板（主营构成 / 公告 / 业绩预告 / 研报 / 30日热度）…
                    </p>
                  </article>
                }
              >
                <StockQdcIntelPanel symbol={resolvedCode6} />
              </Suspense>
            </div>
            <div className="sp-col-6 min-w-0">
              <Suspense fallback={null}>
                <StockHeatAndCbPanel
                  symbol={resolvedCode6}
                  tradeDate={observationDate || researchContext?.snapshotDate}
                />
              </Suspense>
            </div>
          </section>
        )}

        {resolvedCode6 && tearSheetOpen && (
          <Suspense fallback={null}>
            <TearSheetModal
              open={tearSheetOpen}
              onClose={() => setTearSheetOpen(false)}
              kind="stock"
              title={`${resolvedStockName} (${resolvedCode6}) 个股研究一页纸`}
              subtitle={`所属领域：${primaryDomainId || '全市场'} · 事实评分 ${numberValue(score?.score.total_score, 1)} (${score?.score.rating ?? '-'})`}
              asOfDate={textValue(factScore?.score?.trade_date ?? quote.trade_date, observationDate || '')}
              summaryLine={valuationSummary || `最新价 ${numberValue(quote.price, 2)} · 涨跌幅 ${numberValue(quote.pct_change, 2)}% · 20日收益 ${numberValue(daily.return_20d, 2)}%`}
              signals={anomalySignals}
              sections={[
                {
                  heading: '核心行情与交易水位',
                  items: [
                    { label: '最新收盘价', value: numberValue(quote.price, 2) },
                    { label: '当日涨跌幅', value: `${numberValue(quote.pct_change, 2)}%` },
                    { label: '5日/20日/60日(后复权)', value: `${numberValue(qdcPrice?.return_5d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_20d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_60d_hfq_pct, 2)}%` },
                    { label: '当日成交额', value: formatCnyYuan(qdcPrice?.amount_yuan) },
                  ],
                },
                {
                  heading: '估值水位与资金流向',
                  items: [
                    { label: 'PE-TTM / PB', value: `${numberValue(qdcValuation?.pe_ttm, 2)}x / ${numberValue(qdcValuation?.pb, 2)}x` },
                    { label: '流通市值', value: formatCnyYuan(qdcValuation?.circulating_market_cap) },
                    { label: '当日主力净流入', value: formatCnyYuan(qdcMainflow?.main_net_amount) },
                    { label: '近5日主力净流入', value: formatCnyYuan(qdcMainflow?.main_net_amount_5d_sum) },
                  ],
                },
                {
                  heading: '财务盈利与负债质量',
                  items: [
                    { label: '报告期 / 披露日', value: `${textValue(qdcFinancial?.report_period, '-')} / ${textValue(qdcFinancial?.notice_date, '-')}` },
                    { label: '加权 ROE', value: `${numberValue(qdcFinancial?.weighted_roe_pct, 2)}%` },
                    { label: '毛利率 / 净利率', value: `${numberValue(qdcFinancial?.sales_gross_margin_pct, 2)}% / ${numberValue(qdcFinancial?.sales_net_margin_pct, 2)}%` },
                    { label: '营收同比 / 归母净利同比', value: `${numberValue(qdcFinancial?.total_operating_revenue_yoy_pct, 2)}% / ${numberValue(qdcFinancial?.parent_netprofit_yoy_pct, 2)}%` },
                  ],
                },
                {
                  heading: '风险约束与交易状态',
                  items: [
                    { label: '交易状态', value: qdcRiskLabel(qdcRisk?.risk_status) },
                    { label: 'ST / 停牌', value: `${qdcRisk?.is_st ? '是' : '否'} / ${qdcRisk?.is_suspended ? '是' : '否'}` },
                    { label: '20日年化波动率', value: `${numberValue(qdcPrice?.volatility_20d_pct, 2)}%` },
                    { label: '资产负债率', value: `${numberValue(qdcFinancial?.debt_to_assets_pct, 2)}%` },
                  ],
                },
              ]}
            />
          </Suspense>
        )}

        <Accordion
          type="multiple"
          defaultValue={[]}
          persistKey="serendipity.stock.accordions.v1"
          ariaLabel="历史规则兼容参考"
        >
          <AccordionItem
            id="legacy-rules-reference"
            title="历史规则兼容参考（事实因子明细 / 保存证据链 / L4 研究适配分）"
            subtitle="默认收纳以聚焦主盘；点击展开查看因子权重、证据保存与 L4 兼容分"
            icon={<ShieldCheck size={16} />}
          >
            <div className="space-y-4">
              <article className="panel stock-fact-score-panel">
                <div className="panel-title split">
                  <span>
                    <CheckCircle2 size={18} />
                    <h2>事实融合评分因子明细</h2>
                  </span>
                  <span className="panel-title-note">{factScore?.score.score_version ?? '未计算'}</span>
                </div>
                {factScore?.score ? (
                  <>
                    {factScore.score.formula && <p className="panel-copy"><b>计算公式：</b>{factScore.score.formula}</p>}
                    {factScore.score.methodology && <p className="panel-copy"><b>口径：</b>{factScore.score.methodology}</p>}
                    <FactCoverageSummaryPanel
                      summary={(factScore.score.source_quality?.fact_coverage as FactCoverageSummary | undefined) ?? null}
                      title="评分使用的事实覆盖"
                    />
                    <FactorTable factors={factScore.score.factors ?? []} />
                    {factScore.score.missing_items?.length ? (
                      <p className="quality-coverage-note">缺失因子：{factScore.score.missing_items.join('、')}。</p>
                    ) : null}
                  </>
                ) : (
                  <p className="muted">事实融合评分明细暂不可用。</p>
                )}
              </article>
              <article className="panel">
                <div className="panel-title split">
                  <span>
                    <ShieldCheck size={18} />
                    <h2>评分解释（保存证据链）</h2>
                  </span>
                  <div className="action-row">
                    <button type="button" disabled={!score || score.score.total_score == null || evidenceSaving} onClick={onPersistEvidence}>
                      <Database size={15} />
                      {evidenceSaving ? '保存中' : '保存证据链'}
                    </button>
                  </div>
                </div>
                <FactorTable factors={score?.score.factors ?? []} />
                <EvidencePanel
                  summary={evidence}
                  detail={evidenceDetail}
                  title="证据明细"
                  emptyText="保存证据链后可查看每个因子的来源与贡献。"
                />
              </article>
              <article className="panel stock-alpha-panel">
                <div className="panel-title split">
                  <span>
                    <Activity size={18} />
                    <h2>研究适配分（L4 兼容规则）</h2>
                  </span>
                  <span className="panel-title-note">L4 · {alphaScore?.score.score_version ?? '未计算'}</span>
                </div>
                {alphaScore ? (
                  <>
                    <div className="metric-grid four">
                      <Metric label="研究适配分" value={numberValue(alphaScore.score.total_score, 1)} />
                      <Metric label="评级" value={textValue(alphaScore.score.rating)} />
                      <Metric label="质量" value={textValue(alphaScore.score.source_quality?.quality_status, '-')} />
                      <Metric label="产业链节点" value={textValue(alphaScore.context?.chain_node_name, '未匹配')} />
                    </div>
                    <FactorTable factors={alphaScore.score.factors ?? []} />
                  </>
                ) : (
                  <p className="muted">请选择已映射的研究节点，且确保当日输入可用。</p>
                )}
              </article>
            </div>
          </AccordionItem>
        </Accordion>
        </div>}
        {section === 'signals' && <article className="panel stock-signal-panel">
          <div className="panel-title split">
            <span>
              <Target size={18} />
              <h2>交易可执行性</h2>
            </span>
            <span className="panel-title-note">L5 · 研究提示</span>
          </div>
          {tradeSignal ? (
            <>
              <div className="metric-grid four">
                <Metric label="执行性总分" value={numberValue(tradeSignal.signal.total_score, 1)} />
                <Metric label="行动标签" value={textValue(tradeSignal.signal.action_label, '-')} />
                <Metric label="数据质量" value={textValue(tradeSignal.signal.quality_status, '-')} />
                <Metric label="版本" value={textValue(tradeSignal.signal.score_version, '-')} />
              </div>
              <p className="quality-coverage-note">{textValue(tradeSignal.signal.action_reason, '暂无行动建议')}。该标签只用于研究分层，不是买卖指令。</p>
              <FactorTable factors={tradeSignal.signal.factors ?? []} />
          {tradeSignal.signal.missing_items?.length ? (
                <p className="quality-coverage-note">缺失因子：{tradeSignal.signal.missing_items.join('、')}。</p>
              ) : null}
              {(() => {
                const constraints = tradeSignal.constraints ?? tradeSignal.signal.constraints;
                if (!constraints) {
                  return <p className="quality-coverage-note">交易约束检查尚未返回。</p>;
                }
                return (
                  <div className="trade-constraints-panel">
                    <div className="trade-constraints-header">
                      <strong>交易约束检查</strong>
                      <span className={`constraint-status ${constraints.status}`}>
                        {constraints.is_executable === true ? '可执行' : constraints.is_executable === false ? '不可执行' : '待核验'} · {tradeConstraintStatusLabel(constraints.status)}
                      </span>
                    </div>
                    <div className="constraint-check-list">
                      {constraints.checks.map((check) => (
                        <div className={`constraint-check-row ${check.status}`} key={check.check_id}>
                          <span>{check.label}</span>
                          <strong>{tradeConstraintStatusLabel(check.status)}</strong>
                          <small>观测：{constraintObservedText(check.observed)} · 规则：{check.rule}</small>
                        </div>
                      ))}
                    </div>
                    <p className="quality-coverage-note">{constraints.disclaimer}</p>
                  </div>
                );
              })()}
              {tradeReview ? (
                <TradeSignalReviewPanel review={tradeReview} />
              ) : (
                <p className="quality-coverage-note">暂无动作历史复盘数据。</p>
              )}
            </>
          ) : (
            <p className="muted">当前暂无交易可执行性结果。</p>
          )}
        </article>}
        {section === 'signals' && symbol ? <StockQuantReferenceCard symbol={symbol} /> : null}
      </DataState>
    </section>
  );
}

export function FactorTable({ factors, compact = false }: { factors: Array<Record<string, unknown> | import('../../api/client').ScoreFactorV2>; compact?: boolean }) {
  if (!factors.length) {
    return <p className="muted">暂无评分因子</p>;
  }
  return (
    <div className={compact ? 'factor-table compact' : 'factor-table'}>
      {factors.map((factor, index) => {
        const meta = compact
          ? `权重 ${percentValue(Number(factor.weight) * 100, 1)}`
          : `权重 ${percentValue(Number(factor.weight) * 100, 1)} / 贡献 ${numberValue(factor.contribution, 2)} / 来源 ${textValue(factor.source_field)}`;
        return (
          <div className="factor-row" key={`${factor.factor_id}-${index}`}>
            <span>{textValue(factor.label ?? factor.factor_id)}</span>
            <strong>{numberValue(factor.normalized_score ?? factor.score, 1)}</strong>
            <small>{meta}</small>
            {!compact && <em>{textValue(factor.rule)}</em>}
          </div>
        );
      })}
    </div>
  );
}



export function TradeSignalReviewPanel({ review }: { review: TradeSignalReviewData }) {
  const latest = review.snapshots.slice(-6).reverse();
  const averageFor = (bucket: TradeSignalReviewData['by_action'][number], horizon: number, field: 'average_forward_return_pct' | 'average_max_drawdown_pct' | 'average_excess_return_pct' | 'benchmark_win_rate_pct') =>
    bucket.horizons[String(horizon)]?.[field];
  return (
    <div className="trade-review-panel">
      <div className="trade-constraints-header">
        <strong>动作历史复盘</strong>
        <span className={`constraint-status ${review.coverage_status}`}>{review.settled_count}/{review.review_count} 已结算</span>
      </div>
      {review.by_action.length ? (
        <div className="trade-review-summary">
          {review.by_action.map((bucket) => (
            <div className="trade-review-summary-row" key={bucket.action_label}>
              <strong>{bucket.action_label}</strong>
              <span>{bucket.snapshot_count} 次</span>
              <small>T+5 {numberValue(averageFor(bucket, 5, 'average_forward_return_pct'))}% · T+5 超额 {numberValue(averageFor(bucket, 5, 'average_excess_return_pct'))}% · 胜率 {numberValue(averageFor(bucket, 5, 'benchmark_win_rate_pct'))}%</small>
            </div>
          ))}
        </div>
      ) : null}
      <div className="trade-review-list">
        <div className="trade-review-row header"><span>信号日</span><span>动作</span><span>T+5</span><span>T+10</span><span>T+20</span></div>
        {latest.map((snapshot) => (
          <div className="trade-review-row" key={snapshot.snapshot_id}>
            <span>{snapshot.snapshot_date}</span>
            <strong>{textValue(snapshot.action_label, '-')}</strong>
            {[5, 10, 20].map((horizon) => {
              const row = snapshot.horizons.find((item) => item.horizon_days === horizon);
              return <span key={horizon}>{row?.forward_return_pct == null ? '待结算' : `${numberValue(row.forward_return_pct)}%`}</span>;
            })}
          </div>
        ))}
      </div>
      <p className="quality-coverage-note">收益按信号日后的首个有效开盘价入场，使用原始价格；未结算周期不计入平均收益。</p>
    </div>
  );
}

export interface TradeSignalSummaryPanelProps {
  summary: TradeSignalSummaryData | null;
  cohorts: TradeSignalReviewCohortData | null;
  domains: DomainListItem[];
  themes: ThemeSummary[];
  filters: ResearchFilterState;
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
}

export function TradeSignalSummaryPanel({ summary, cohorts, domains, themes, filters, onChangeFilters, onPickStock }: TradeSignalSummaryPanelProps) {
  const availableHorizons = summary?.horizon_days ?? [];
  const horizon = filters.horizonDays || availableHorizons[0] || 5;
  const data = summary?.by_horizon[String(horizon)];
  const cohortRows = (cohorts?.cohorts ?? []).filter((row) => row.horizon_days === horizon).slice(0, 8);
  const groups = [
    { title: '按动作', rows: data?.by_action ?? [] },
    { title: '按领域', rows: data?.by_domain ?? [] },
    { title: '按题材', rows: data?.by_theme ?? [] },
    { title: '按个股', rows: data?.by_stock ?? [] },
  ];
  return (
    <article className="panel trade-signal-summary-panel">
      <div className="trade-signal-filter-bar">
        <label>
          <span>领域</span>
          <select value={filters.domainId} onChange={(event) => onChangeFilters({ domainId: event.target.value, themeId: '', chainNodeId: '' })}>
            <option value="">全部领域</option>
            {domains.map((domain) => <option key={domain.domain_id} value={domain.domain_id}>{domain.name}</option>)}
          </select>
        </label>
        <label>
          <span>题材</span>
          <select value={filters.themeId} onChange={(event) => onChangeFilters({ themeId: event.target.value })}>
            <option value="">全部题材</option>
            {themes.map((theme) => <option key={theme.theme_id} value={theme.theme_id}>{theme.theme_name}</option>)}
          </select>
        </label>
        <label>
          <span>动作</span>
          <select value={filters.actionLabel} onChange={(event) => onChangeFilters({ actionLabel: event.target.value })}>
            <option value="">全部动作</option>
            {['observe', 'track', 'research', 'candidate', 'avoid'].map((label) => <option key={label} value={label}>{label}</option>)}
          </select>
        </label>
        <label>
          <span>信号日</span>
          <input type="date" value={filters.snapshotDate} onChange={(event) => onChangeFilters({ snapshotDate: event.target.value })} />
        </label>
        <label>
          <span>复盘周期</span>
          <select value={horizon} onChange={(event) => onChangeFilters({ horizonDays: Number(event.target.value) })}>
            {(availableHorizons.length ? availableHorizons : [5, 10, 20]).map((item) => <option key={item} value={item}>T+{item}</option>)}
          </select>
        </label>
        {(filters.domainId || filters.themeId || filters.actionLabel || filters.snapshotDate || filters.chainNodeId || filters.recognitionMode || filters.startDate || filters.endDate) && (
          <button type="button" className="quiet-button" onClick={() => onChangeFilters({ domainId: '', themeId: '', actionLabel: '', snapshotDate: '', chainNodeId: '', recognitionMode: '', startDate: '', endDate: '' })}>清空筛选</button>
        )}
      </div>
      <div className="panel-title split">
        <span>
          <Target size={18} />
          <h2>组合级动作信号统计 · T+{horizon}</h2>
        </span>
      </div>
      {!summary || !data || data.overall.review_count === 0 ? (
        <p className="muted">T+{horizon} 暂无已落库的动作复盘。完成该周期的个股复盘后，这里会按领域、题材和个股汇总。</p>
      ) : (
        <>
          <div className="metric-grid four trade-signal-summary-metrics">
            <Metric label="复盘行数" value={String(data.overall.review_count)} />
            <Metric label="结算覆盖" value={`${data.overall.settled_count}/${data.overall.review_count} · ${percentValue(data.overall.coverage_pct)}`} />
            <Metric label="平均收益" value={percentValue(data.overall.average_forward_return_pct)} />
            <Metric label="平均超额" value={percentValue(data.overall.average_excess_return_pct)} />
          </div>
          <div className="trade-signal-summary-groups">
            {groups.map((group) => (
              <section key={group.title} className="trade-signal-summary-group">
                <strong>{group.title}</strong>
                {group.rows.slice(0, 6).map((row) => (
                  <div className="trade-signal-summary-row" key={row.key}>
                    <span title={row.key}>{row.label}</span>
                    <small>{row.settled_count}/{row.review_count} · 收益 {percentValue(row.average_forward_return_pct)} · 超额 {percentValue(row.average_excess_return_pct)}</small>
                  </div>
                ))}
                {!group.rows.length && <small className="muted">暂无数据</small>}
              </section>
            ))}
          </div>
          <section className="trade-signal-cohort-section">
            <div className="trade-signal-cohort-title">
              <strong>T+{horizon} 信号日组合复盘</strong>
              <small>未结算成员保留现金，贡献按目标成员数计算</small>
            </div>
            {cohortRows.length ? (
              <div className="trade-signal-cohort-list">
                <div className="trade-signal-cohort-row header">
                  <span>信号日 / 题材</span>
                  <span>状态</span>
                  <span>组合收益</span>
                  <span>超额</span>
                  <span>主要贡献</span>
                </div>
                {cohortRows.map((row) => {
                  const top = row.top_contributors[0];
                  const explanation = row.explanation;
                  return (
                    <React.Fragment key={row.cohort_key}>
                      <div className="trade-signal-cohort-row">
                        <span title={`${row.domain_id} / ${row.theme_id}`}>
                          <strong>{row.snapshot_date}</strong> · {textValue(row.theme_id)} / {textValue(row.action_label)}
                        </span>
                        <span>{row.settled_count}/{row.member_count} · {row.status}</span>
                        <span className={signedClass(row.portfolio_return_pct)}>{percentValue(row.portfolio_return_pct)}</span>
                        <span className={signedClass(row.excess_return_pct)}>{percentValue(row.excess_return_pct)}</span>
                        <span title={top ? `${top.stock_code} ${top.stock_name ?? ''}` : undefined}>
                          {top ? (
                            <button
                              type="button"
                              className="text-action"
                              onClick={() => onPickStock(top.stock_code, {
                                domainId: row.domain_id ?? undefined,
                                themeId: row.theme_id ?? undefined,
                                snapshotDate: row.snapshot_date ?? undefined,
                                actionLabel: row.action_label ?? undefined,
                                cohortKey: row.cohort_key,
                                contributionPctPoints: top.contribution_pct_points,
                                forwardReturnPct: top.forward_return_pct,
                              })}
                            >
                              {top.stock_code} {textValue(top.stock_name, '')}
                            </button>
                          ) : '-'}
                        </span>
                      </div>
                      {explanation && (
                        <details className="trade-signal-explanation">
                          <summary>
                            <span className={`explanation-severity ${explanation.verdict.severity}`}>{explanation.verdict.label}</span>
                            <span>{explanation.verdict.summary}</span>
                          </summary>
                          <div className="trade-signal-explanation-body">
                            <div className="trade-signal-rule-list">
                              {explanation.rules.map((rule) => (
                                <div className="trade-signal-rule" key={rule.rule_id}>
                                  <strong>{rule.label}</strong>
                                  <span>{rule.status === 'hit' ? '命中' : rule.status === 'not_hit' ? '未命中' : '不可用'}</span>
                                  <small>阈值：{rule.threshold} · 观测：{textValue(rule.observed, '暂无')} · {rule.rationale}</small>
                                </div>
                              ))}
                            </div>
                            {explanation.risk_flags.length > 0 && (
                              <div className="trade-signal-risk-list">
                                <strong>风险提示</strong>
                                {explanation.risk_flags.map((flag) => <small key={flag.rule_id}>{flag.label}：{flag.rationale}</small>)}
                              </div>
                            )}
                          </div>
                        </details>
                      )}
                    </React.Fragment>
                  );
                })}
              </div>
            ) : <p className="muted">当前周期暂无信号日组合记录。</p>}
          </section>
          <p className="quality-coverage-note">仅统计已落库的动作复盘；未结算行不进入收益均值，超额和胜率仅在基准可比时计算。</p>
        </>
      )}
    </article>
  );
}
