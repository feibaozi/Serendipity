import React, { lazy, useCallback, useEffect, useMemo, useState } from 'react';
import { Check, Copy, FileText } from 'lucide-react';
import type { CompareCarryContext } from '../../api/stocks';
import type {
  DailyBriefCatalyst,
  DailyBriefComment,
  DailyBriefExplanationAction,
  DailyBriefOpportunity,
  DailyBriefOpportunityChange,
  DailyBriefTheme,
  DailyBriefThemeChange,
  DailyResearchBrief,
  DomainListItem,
  MarketEnvironmentData,
  MarketSnapshot,
  QdcSectorRotationItem,
  ResearchEventPreview,
  ScoreEvidenceDetail,
  StockEvidenceData,
} from '../../api/client';
import type { DailyResearchBriefPanel } from '../../components/DailyResearchBriefPanel';
import type { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { KeepAlivePane, toast } from '../../components/ui';
import {
  buildDailyWorkbenchObsidianMarkdown,
  copyTextToClipboard,
} from '../../utils/obsidianCard';
import type { StockResearchContext } from '../research/useStockResearchState';
import {
  defaultSections,
  type ResearchFilterState,
  type SectionKey,
  type ViewKey,
} from '../shell/navigation';
import type { MarketEnvironmentPanel, MarketSnapshotPanel } from './WorkspacePanels';
import { CommandStripBar } from './CommandStripBar';
import { CockpitMacroPulseStrip } from './CockpitMacroPulseStrip';
import { MarketIndicesAndStylesBar } from './MarketIndicesAndStylesBar';
import { PersonalWatchlistCard } from './PersonalWatchlistCard';
import { QuantPaperPulseCard } from './QuantPaperPulseCard';
import {
  WorkspaceQuickInspectDrawer,
  type QuickInspectTarget,
} from './WorkspaceQuickInspectDrawer';
import { useWorkspaceCockpitState } from './useWorkspaceCockpitState';

const WorkspaceDeepAccordions = lazy(() => import('./WorkspaceDeepAccordions'));
const MacroErpAnchorCard = lazy(() => import('./MacroErpAnchorCard'));
const CatalystCalendarCard = lazy(() => import('../../components/research/CatalystCalendarCard'));
const TearSheetModal = lazy(() => import('../../components/research/TearSheetModal'));
const MarketTerminalView = lazy(() => import('./MarketTerminalView'));
const MarketSentimentView = lazy(() => import('./MarketSentimentView'));

export interface WorkspacePageComponents {
  MarketEnvironmentPanel: typeof MarketEnvironmentPanel;
  MarketSnapshotPanel: typeof MarketSnapshotPanel;
  FactEvidencePanel: typeof FactEvidencePanel;
  DailyResearchBriefPanel: typeof DailyResearchBriefPanel;
}

export interface WorkspacePageContext {
  section: SectionKey;
  marketEnvironment: MarketEnvironmentData | null;
  snapshot: MarketSnapshot | null;
  marketEvidence: StockEvidenceData | null;
  marketEvidenceDetail: ScoreEvidenceDetail | null;
  marketEvidenceSaving: boolean;
  pickStock: (symbol: string, context?: StockResearchContext) => void;
  saveMarketEvidence: () => void;
  dailyBrief: DailyResearchBrief | null;
  domains: DomainListItem[];
  selectedDomain: string;
  setSelectedDomain?: (domainId: string) => void;
  dailyBriefDate: string;
  dailyBriefLoading: boolean;
  dailyBriefError: string | null;
  dailyBriefComment: DailyBriefComment | null;
  dailyBriefCommentLoading: boolean;
  dailyBriefCommentError: string | null;
  researchSaving: boolean;
  dailyBriefResearchPreview: ResearchEventPreview | null;
  dailyBriefResearchPreviewLoading: boolean;
  dailyBriefResearchPreviewError: string | null;
  refreshDailyBrief: () => void;
  selectDailyBriefDate: (tradeDate: string) => void;
  generateDailyBriefComment: () => void;
  openBriefTheme: (theme: DailyBriefTheme | DailyBriefThemeChange) => void;
  openBriefChainNode: (item: DailyBriefOpportunity | DailyBriefOpportunityChange) => void;
  openBriefCatalyst: (event: DailyBriefCatalyst) => void;
  openResearch: (filters: Partial<ResearchFilterState>) => void;
  openBriefExplanationAction: (action: DailyBriefExplanationAction) => void;
  previewResearchFromDailyBrief: () => void;
  createResearchFromDailyBrief: () => void;
  openResearchEvent: (
    researchEventId: string,
    context?: { domainId?: string; themeId?: string; snapshotDate?: string },
  ) => void;
  setView: (view: ViewKey) => void;
  setSection: (section: SectionKey) => void;
  syncResearchUrl: (
    view: ViewKey,
    filters: ResearchFilterState,
    context?: StockResearchContext,
    section?: SectionKey,
  ) => void;
  researchFilters: ResearchFilterState;
  onNavigateTo?: (
    nextView: ViewKey,
    nextSection?: SectionKey,
    detail?: {
      terminalSymbol?: string;
      terminalMode?: string;
      terminalIntradayDate?: string;
      terminalDetail?: string;
      compareContext?: CompareCarryContext;
    },
  ) => void;
  terminalSync?: { symbol?: string; mode?: '1d' | '1w' | '1M' | '1m' | '5m' | '15m' | '30m' | '60m'; intradayDate?: string; seq: number };
}

export function WorkspacePage({
  components,
  context,
}: {
  components: WorkspacePageComponents;
  context: WorkspacePageContext;
}) {
  const {
    MarketEnvironmentPanel: EnvPanel,
    DailyResearchBriefPanel: BriefPanel,
  } = components;

  const {
    section,
    marketEnvironment,
    pickStock,
    dailyBrief,
    domains,
    selectedDomain,
    setSelectedDomain,
    dailyBriefDate,
    dailyBriefLoading,
    dailyBriefError,
    dailyBriefComment,
    dailyBriefCommentLoading,
    dailyBriefCommentError,
    researchSaving,
    dailyBriefResearchPreview,
    dailyBriefResearchPreviewLoading,
    dailyBriefResearchPreviewError,
    refreshDailyBrief,
    selectDailyBriefDate,
    generateDailyBriefComment,
    openBriefTheme,
    openBriefChainNode,
    openBriefCatalyst,
    openResearch,
    openBriefExplanationAction,
    previewResearchFromDailyBrief,
    createResearchFromDailyBrief,
    openResearchEvent,
    setView,
    setSection,
    syncResearchUrl,
    researchFilters,
    onNavigateTo,
    terminalSync,
  } = context;

  const [inspectTarget, setInspectTarget] = useState<QuickInspectTarget | null>(null);
  const [obsidianCopied, setObsidianCopied] = useState<boolean>(false);
  const [dailyTearSheetOpen, setDailyTearSheetOpen] = useState<boolean>(false);
  const [topSectorsForExport, setTopSectorsForExport] = useState<QdcSectorRotationItem[]>([]);
  const [terminalSymbol, setTerminalSymbol] = useState<string>('000001.XSHG');

  const effectiveTradeDate = dailyBrief?.trade_date || dailyBriefDate || '';
  const cockpit = useWorkspaceCockpitState({
    tradeDate: effectiveTradeDate || undefined,
    selectedDomain,
  });

  // Preserve legacy ?view=workspace&section=market|domain deep links via Accordion auto-expansion
  const deepLinkAccordionIds = useMemo<string[]>(() => {
    if (section === 'market') return ['market-environment-review'];
    if (section === 'domain') return ['cross-domain-signals'];
    return [];
  }, [section]);

  useEffect(() => {
    if (section !== 'market' && section !== 'domain') return;
    const targetDomId =
      section === 'market' ? 'workspace-accordion-market' : 'workspace-accordion-domain';
    const timer = window.setTimeout(() => {
      document.getElementById(targetDomId)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [section]);

  const navigateView = useCallback(
    (nextView: ViewKey) => {
      const nextSection = defaultSections[nextView];
      if (onNavigateTo) {
        onNavigateTo(nextView, nextSection);
        return;
      }
      setView(nextView);
      setSection(nextSection);
      syncResearchUrl(nextView, researchFilters, undefined, nextSection);
    },
    [onNavigateTo, researchFilters, setSection, setView, syncResearchUrl],
  );

  const openDiscovery = useCallback(() => navigateView('discovery'), [navigateView]);
  const openAdmin = useCallback(() => navigateView('admin'), [navigateView]);
  const openNewsCenter = useCallback(() => navigateView('news'), [navigateView]);
  const openQuant = useCallback(() => navigateView('quant'), [navigateView]);
  const openDomainMonitor = useCallback(() => navigateView('domain'), [navigateView]);

  const activeDomainName =
    domains.find((domain) => domain.domain_id === selectedDomain)?.name || '全市场';

  async function handleCopyDailyObsidianBrief() {
    const textImpactObjects = dailyBrief?.domain.text_impact.objects ?? [];
    const seenNews = new Set<string>();
    const topCitations: Array<{ title: string; availableDate?: string | null; objects?: string[] }> = [];
    for (const obj of textImpactObjects) {
      const objName = obj.object_name || obj.object_id;
      for (const item of obj.items ?? []) {
        if (seenNews.has(item.news_id)) continue;
        seenNews.add(item.news_id);
        topCitations.push({
          title: item.title || item.news_id,
          availableDate: item.available_date ?? null,
          objects: [objName],
        });
        if (topCitations.length >= 5) break;
      }
      if (topCitations.length >= 5) break;
    }

    const md = buildDailyWorkbenchObsidianMarkdown({
      tradeDate: effectiveTradeDate || cockpit.marketPulse.data?.trade_date || '',
      domainName: activeDomainName,
      environment: dailyBrief?.market.environment
        ? {
            totalScore: dailyBrief.market.environment.total_score,
            regimeLabel: dailyBrief.market.environment.regime_label,
          }
        : null,
      breadth: dailyBrief?.market.breadth
        ? {
            upCount: dailyBrief.market.breadth.up_count,
            downCount: dailyBrief.market.breadth.down_count,
            limitUpCount: dailyBrief.market.breadth.limit_up_count,
            limitDownCount: dailyBrief.market.breadth.limit_down_count,
            amountYuan: dailyBrief.market.breadth.amount,
          }
        : null,
      causalHmm:
        cockpit.quantPulse.data?.regime_hmm?.status === 'ready'
          ? {
              dominantLabel: cockpit.quantPulse.data.regime_hmm.dominant_label,
              probabilities: cockpit.quantPulse.data.regime_hmm.probabilities,
              sampleAdequacyBadge: cockpit.quantPulse.data.regime_hmm.sample_adequacy?.badge,
            }
          : null,
      broadIndices: (cockpit.marketPulse.data?.broad_indices ?? []).map((idx) => ({
        name: idx.name,
        close: idx.close,
        pct1d: idx.pct_1d,
        pct5d: idx.pct_5d,
      })),
      scissors: cockpit.marketPulse.data?.scissors
        ? {
            largeVsSmall1d: cockpit.marketPulse.data.scissors.large_vs_small.diff_1d_pct,
            largeVsSmall5d: cockpit.marketPulse.data.scissors.large_vs_small.diff_5d_pct,
            valueVsStar1d: cockpit.marketPulse.data.scissors.value_vs_star.diff_1d_pct,
            valueVsStar5d: cockpit.marketPulse.data.scissors.value_vs_star.diff_5d_pct,
          }
        : null,
      styles: (cockpit.quantPulse.data?.styles.items ?? []).map((st) => ({
        shortLabel: st.short_label,
        spread1dPct: st.spread_1d_pct,
        spread5dPct: st.spread_5d_pct,
      })),
      topSectors: topSectorsForExport.slice(0, 5).map((sec) => ({
        name: sec.name,
        boardCode: sec.board_code,
        ret1d: sec.ret_1d,
        ret5d: sec.ret_5d,
        topLeader: sec.top_leaders[0]?.name ?? null,
      })),
      crossDomains: (cockpit.crossDomainPulse.data?.domains ?? []).map((dom) => ({
        name: dom.name,
        topThemeName: dom.top_theme?.theme_name ?? null,
        topThemeScore: dom.top_theme_score,
        heatingCount: dom.heating_count,
        coolingCount: dom.cooling_count,
        priorityActionCount: dom.priority_action_count,
      })),
      topCitations,
      watchlistItems: (cockpit.watchlist.data?.items ?? []).map((item) => ({
        stockCode: item.stock_code,
        stockName: item.stock_name,
        groupName: item.group_name,
        pct1d: item.pct_1d,
        factScore: item.fact_score,
        factRating: item.fact_rating,
        newsHitCount7d: item.news_hit_count_7d,
        note: item.note,
      })),
      paperPortfolios: (cockpit.quantPulse.data?.paper_portfolios.items ?? []).map((p) => ({
        name: p.name,
        latestNav: p.latest_nav,
        dailyReturnPct: p.daily_return_pct,
        dailyExcessPct: p.daily_excess_pct,
        pendingEod: p.pending_eod,
        pendingOrdersCount: p.pending_orders_count,
      })),
    });

    const ok = await copyTextToClipboard(md);
    if (ok) {
      setObsidianCopied(true);
      toast.success('已复制今日盘后完整日报（Obsidian Markdown）到剪贴板', {
        description: '纯前端生成 · 零自动写盘 · 零触碰 D:/个人知识库（ADR-10）',
      });
      window.setTimeout(() => setObsidianCopied(false), 2000);
    } else {
      toast.error('剪贴板复制失败，请检查浏览器剪贴板权限');
    }
  }

  const publicEnvironmentContent = (
    <div className="space-y-4">
      <EnvPanel data={marketEnvironment} />
    </div>
  );

  const openTerminalForIndex = useCallback(
    (indexCode: string) => {
      setTerminalSymbol(indexCode);
      if (onNavigateTo) {
        onNavigateTo('workspace', 'terminal', {
          terminalSymbol: indexCode,
          terminalMode: '1d',
          terminalDetail: `${indexCode} · 日K`,
        });
        return;
      }
      setSection('terminal');
      syncResearchUrl('workspace', researchFilters, undefined, 'terminal');
    },
    [onNavigateTo, researchFilters, setSection, syncResearchUrl],
  );

  const openSentimentTab = useCallback(() => {
    if (onNavigateTo) {
      onNavigateTo('workspace', 'sentiment');
      return;
    }
    setSection('sentiment');
    syncResearchUrl('workspace', researchFilters, undefined, 'sentiment');
  }, [onNavigateTo, researchFilters, setSection, syncResearchUrl]);

  const indicesAndStylesSlot = (
    <div className="space-y-4">
      <CockpitMacroPulseStrip
        tradeDate={effectiveTradeDate || undefined}
        onOpenTerminal={() => openTerminalForIndex('000001.XSHG')}
        onOpenSentiment={openSentimentTab}
      />

      {/* L2 Asymmetric 8:4 Bento: Macro ERP Anchor (8 cols) × Compact Broad Indices & Lite-Barra 8 Styles (4 cols) */}
      <section
        className="sp-bento-12 sp-bento-stretch workspace-macro-bento"
        data-testid="workspace-erp-styles-bento"
        aria-label="宏观股债 ERP 定价锚与核心指数 8 风格对照"
      >
        <div className="sp-col-8 min-w-0 flex flex-col">
          <React.Suspense
            fallback={
              <div className="surface-2-card rounded-xl p-4 text-xs" style={{ color: 'var(--fg-muted)', minHeight: 360 }}>
                正在加载宏观股债 ERP 定价锚…
              </div>
            }
          >
            <MacroErpAnchorCard tradeDate={effectiveTradeDate || undefined} />
          </React.Suspense>
        </div>
        <div className="sp-col-4 min-w-0">
          <MarketIndicesAndStylesBar
            marketPulse={cockpit.marketPulse.data}
            marketPulseLoading={cockpit.marketPulse.loading}
            marketPulseError={cockpit.marketPulse.error}
            stylesPulse={cockpit.quantPulse.data?.styles ?? null}
            stylesLoading={cockpit.quantPulse.loading}
            stylesError={cockpit.quantPulse.error}
            showStyles={true}
            compactAside={true}
            onSelectIndex={openTerminalForIndex}
          />
        </div>
      </section>
    </div>
  );

  const dualWingSlot = (
    <section
      className="sp-bento-12 sp-bento-stretch workspace-dual-wing-bento"
      aria-label="个人自选池与量化模拟盘双翼快览"
      data-panel="workspace-dual-wing"
      data-testid="workspace-dual-wing-bento"
    >
      <div className="sp-col-7 min-w-0 flex flex-col">
        <PersonalWatchlistCard
          data={cockpit.watchlist.data}
          loading={cockpit.watchlist.loading}
          error={cockpit.watchlist.error}
          mutating={cockpit.watchlistMutating}
          mutationError={cockpit.watchlistMutationError}
          tradeDate={effectiveTradeDate || undefined}
          onUpsert={cockpit.upsertWatchlist}
          onRemove={cockpit.removeWatchlist}
          onPickStock={(code) => pickStock(code)}
          onQuickInspectStock={(item) => setInspectTarget({ kind: 'stock', item })}
        />
      </div>
      <div className="sp-col-5 min-w-0 flex flex-col">
        <QuantPaperPulseCard
          data={cockpit.quantPulse.data?.paper_portfolios ?? null}
          loading={cockpit.quantPulse.loading}
          error={cockpit.quantPulse.error}
          onOpenQuant={openQuant}
        />
      </div>
    </section>
  );

  const obsidianDailyButton = (
    <div className="flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        onClick={() => setDailyTearSheetOpen(true)}
        data-action="workspace-open-tear-sheet"
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold cursor-pointer"
        style={{
          background: 'var(--accent-soft)',
          borderColor: 'var(--accent)',
          color: 'var(--accent)',
        }}
      >
        <FileText size={14} />
        <span>生成复盘一页纸</span>
      </button>
      <button
        type="button"
        onClick={() => void handleCopyDailyObsidianBrief()}
        data-action="copy-obsidian-daily-workbench"
        title="纯前端拼接今日盘后完整日报 Markdown 并复制到剪贴板（零写盘，ADR-10）"
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold cursor-pointer"
        style={{
          background: 'var(--surface-2)',
          borderColor: 'var(--border-strong)',
          color: 'var(--fg-primary)',
        }}
      >
        {obsidianCopied ? (
          <Check size={14} style={{ color: 'var(--down)' }} />
        ) : (
          <Copy size={14} style={{ color: 'var(--accent)' }} />
        )}
        <span>{obsidianCopied ? '已复制完整日报' : '复制今日盘后完整日报（Obsidian）'}</span>
      </button>
    </div>
  );

  const lowerWorkbenchSlot = (
    <div className="space-y-4">
      <React.Suspense
        fallback={
          <div className="surface-2-card rounded-xl p-4 text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在加载工作台深度折叠矩阵…
          </div>
        }
      >
        <WorkspaceDeepAccordions
        brief={dailyBrief}
        tradeDate={effectiveTradeDate}
        selectedDomain={selectedDomain}
        onSelectDomain={setSelectedDomain}
        crossDomainPulse={cockpit.crossDomainPulse.data}
        crossDomainLoading={cockpit.crossDomainPulse.loading}
        crossDomainError={cockpit.crossDomainPulse.error}
        marketPulse={cockpit.marketPulse.data}
        marketPulseLoading={cockpit.marketPulse.loading}
        deepLinkAccordionIds={deepLinkAccordionIds}
        publicEnvironmentSlot={publicEnvironmentContent}
        regimeLabel={marketEnvironment?.latest?.regime_label || undefined}
        comment={dailyBriefComment}
        commentLoading={dailyBriefCommentLoading}
        commentError={dailyBriefCommentError}
        researchSaving={researchSaving}
        researchPreview={dailyBriefResearchPreview}
        researchPreviewLoading={dailyBriefResearchPreviewLoading}
        researchPreviewError={dailyBriefResearchPreviewError}
        onGenerateComment={generateDailyBriefComment}
        onPickStock={pickStock}
        onOpenTheme={openBriefTheme}
        onOpenChainNode={openBriefChainNode}
        onOpenCatalyst={openBriefCatalyst}
        onOpenSignalReview={(filters) => openResearch(filters)}
        onOpenExplanationAction={openBriefExplanationAction}
        onPreviewResearchFromBrief={previewResearchFromDailyBrief}
        onCreateResearchFromBrief={createResearchFromDailyBrief}
        onOpenResearchEvent={openResearchEvent}
        onOpenDomainMonitor={openDomainMonitor}
        onOpenDiscovery={openDiscovery}
        onQuickInspectSector={(board, scopeNote) =>
          setInspectTarget({ kind: 'sector', item: board, scopeNote })
        }
        onTopSectorsReady={setTopSectorsForExport}
      />
      </React.Suspense>
    </div>
  );

  const isTerminal = section === 'terminal';
  const isSentiment = section === 'sentiment';
  const isOverview = !isTerminal && !isSentiment;

  return (
    <>
      <KeepAlivePane active={isTerminal} paneId="workspace-terminal">
        <div className="workspace-cockpit-shell space-y-4" data-workspace-mode="market-terminal">
          <React.Suspense
            fallback={
              <div className="surface-2-card rounded-xl p-6 text-xs" style={{ color: 'var(--fg-muted)' }}>
                正在加载行情与资金深度看盘终端…
              </div>
            }
          >
            <MarketTerminalView
              initialSymbol={terminalSymbol}
              tradeDate={effectiveTradeDate || undefined}
              externalSync={terminalSync}
              onSelectTradeDate={selectDailyBriefDate}
              onPickStock={(code) => pickStock(code)}
              onCarryToCompare={(ctx) => {
                onNavigateTo?.('stock', 'compare', { compareContext: ctx });
              }}
              onTerminalStateChange={(detail) => {
                onNavigateTo?.('workspace', 'terminal', {
                  terminalSymbol: detail.symbol,
                  terminalMode: detail.mode,
                  terminalIntradayDate: detail.intradayDate,
                  terminalDetail: detail.label,
                });
              }}
            />
          </React.Suspense>
        </div>
      </KeepAlivePane>

      <KeepAlivePane active={isSentiment} paneId="workspace-sentiment">
        <div className="workspace-cockpit-shell space-y-4" data-workspace-mode="market-sentiment">
          <React.Suspense
            fallback={
              <div className="surface-2-card rounded-xl p-6 text-xs" style={{ color: 'var(--fg-muted)' }}>
                正在加载情绪、连板与龙虎榜战情室…
              </div>
            }
          >
            <MarketSentimentView
              tradeDate={effectiveTradeDate || undefined}
              onSelectTradeDate={selectDailyBriefDate}
              onPickStock={(code) => pickStock(code)}
              onAddWatchlist={(code, name) => {
                void cockpit.upsertWatchlist({ stock_code: code, stock_name: name, group_name: '短线打板' });
                toast.success(`已加入自选池：${name} (${code})`, { description: '分组：短线打板' });
              }}
            />
          </React.Suspense>
        </div>
      </KeepAlivePane>

      <KeepAlivePane active={isOverview} paneId="workspace-overview">
        <div className="workspace-cockpit-shell space-y-4" data-workspace-mode="single-page-cockpit">
          {/* Layer 1: Full-Station Daily Command Strip */}
          <CommandStripBar
            data={cockpit.commandStrip.data}
            loading={cockpit.commandStrip.loading}
            error={cockpit.commandStrip.error}
            onNavigateView={navigateView}
            onRefresh={cockpit.refreshAll}
          />

          {/* Layer 2, Layer 3 & Lower 5-Accordion Matrix */}
          <section className="workspace-domain-zone" aria-labelledby="workspace-domain-title">
            <div className="workspace-zone-inner">
              <div className="workspace-zone-heading domain-zone-heading">
                <div>
                  <span className="workspace-zone-kicker">全站投研总控台</span>
                  <h2 id="workspace-domain-title">今日工作台 · 单页总控驾驶舱</h2>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="workspace-zone-meta">
                    30 秒全市场态势 · 宽基/8 风格/HMM 双印证 · 宏观 ERP 与深度手风琴
                  </span>
                  {obsidianDailyButton}
                </div>
              </div>

              <BriefPanel
                brief={dailyBrief}
                marketEnvironment={marketEnvironment}
                domainName={activeDomainName}
                tradeDate={dailyBriefDate}
                loading={dailyBriefLoading}
                error={dailyBriefError}
                onRefresh={() => {
                  refreshDailyBrief();
                  cockpit.refreshAll();
                }}
                onSelectTradeDate={selectDailyBriefDate}
                onOpenDiscovery={openDiscovery}
                onOpenAdmin={openAdmin}
                onOpenNewsCenter={openNewsCenter}
                causalHmm={cockpit.quantPulse.data?.regime_hmm ?? null}
                indicesAndStylesSlot={indicesAndStylesSlot}
                dualWingSlot={dualWingSlot}
              />

              {lowerWorkbenchSlot}

              <React.Suspense
                fallback={
                  <div className="surface-2-card rounded-xl p-4 text-xs" style={{ color: 'var(--fg-muted)' }}>
                    正在按需加载未来 30 天催化剂日历…
                  </div>
                }
              >
                <CatalystCalendarCard
                  domainId={selectedDomain || undefined}
                  domains={domains.map((d) => ({ domain_id: d.domain_id, name: d.name }))}
                  asOfDate={effectiveTradeDate || undefined}
                  onPickStock={(code) => pickStock(code)}
                />
              </React.Suspense>
            </div>
          </section>

          {/* Right-Side Quick-Inspect Slide-Over Drawer */}
          <WorkspaceQuickInspectDrawer
            target={inspectTarget}
            tradeDate={effectiveTradeDate || undefined}
            onClose={() => setInspectTarget(null)}
            onPickStock={(code) => pickStock(code)}
            onOpenDiscovery={openDiscovery}
          />

          {/* Wave 3 · R6: Daily Review One-Pager Tear Sheet Modal */}
          {dailyTearSheetOpen && (
            <React.Suspense fallback={null}>
              <TearSheetModal
                open={dailyTearSheetOpen}
                onClose={() => setDailyTearSheetOpen(false)}
                kind="daily_brief"
                title={`Serendipity 每日复盘一页纸（${effectiveTradeDate || '最新交易日'}）`}
                subtitle={`当前聚焦领域：${activeDomainName || selectedDomain || '全市场'} · 自选池 ${cockpit.watchlist.data?.items?.length ?? 0} 只`}
                asOfDate={effectiveTradeDate || undefined}
                summaryLine={
                  cockpit.quantPulse.data?.regime_hmm?.dominant_label
                    ? `因果 HMM 市场状态：${cockpit.quantPulse.data.regime_hmm.dominant_label} ｜ 全市场环境：${marketEnvironment?.latest?.regime_label || '中性'}`
                    : `市场环境判断：${marketEnvironment?.latest?.regime_label || '常规观测'}`
                }
                sections={[
                  {
                    heading: '宽基与市场水位',
                    items: (cockpit.marketPulse.data?.broad_indices ?? []).slice(0, 4).map((idx) => ({
                      label: idx.name,
                      value: `${idx.close != null ? idx.close.toFixed(1) : '—'} (${idx.pct_1d != null ? `${idx.pct_1d > 0 ? '+' : ''}${idx.pct_1d.toFixed(2)}%` : '—'})`,
                    })),
                  },
                  {
                    heading: '东财板块轮动领涨 Top 4',
                    items: topSectorsForExport.slice(0, 4).map((b) => ({
                      label: b.name,
                      value: b.ret_1d != null ? `${b.ret_1d > 0 ? '+' : ''}${b.ret_1d.toFixed(2)}%` : '—',
                    })),
                  },
                  {
                    heading: '跨领域主线脉冲',
                    items: (cockpit.crossDomainPulse.data?.domains ?? []).slice(0, 4).map((d) => ({
                      label: d.name,
                      value: d.top_theme ? `${d.top_theme.theme_name} (${d.top_theme.total_score?.toFixed(1) ?? '-'})` : '暂无快照',
                    })),
                  },
                  {
                    heading: '自选股重点跟踪',
                    items: (cockpit.watchlist.data?.items ?? []).slice(0, 4).map((w) => ({
                      label: `${w.stock_name || w.stock_code} (${w.stock_code})`,
                      value: w.close != null ? `${w.close.toFixed(2)}` : '—',
                    })),
                  },
                ]}
              />
            </React.Suspense>
          )}
        </div>
      </KeepAlivePane>
    </>
  );
}
