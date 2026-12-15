import { useEffect, useMemo } from 'react';
import { Activity, ArrowUpRight, Network } from 'lucide-react';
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
  ResearchEventPreview,
  ScoreEvidenceDetail,
  StockEvidenceData,
} from '../../api/client';
import type { DailyResearchBriefPanel } from '../../components/DailyResearchBriefPanel';
import type { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { Accordion, AccordionItem } from '../../components/ui';
import type { StockResearchContext } from '../research/useStockResearchState';
import { defaultSections, type ResearchFilterState, type SectionKey, type ViewKey } from '../shell/navigation';
import type { MarketEnvironmentPanel, MarketSnapshotPanel } from './WorkspacePanels';
import { CommandStripBar } from './CommandStripBar';
import { MarketIndicesAndStylesBar } from './MarketIndicesAndStylesBar';
import { PersonalWatchlistCard } from './PersonalWatchlistCard';
import { QuantPaperPulseCard } from './QuantPaperPulseCard';
import { useWorkspaceCockpitState } from './useWorkspaceCockpitState';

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
    MarketSnapshotPanel: SnapPanel,
    FactEvidencePanel: FactPanel,
    DailyResearchBriefPanel: BriefPanel,
  } = components;

  const {
    section,
    marketEnvironment,
    snapshot,
    marketEvidence,
    marketEvidenceDetail,
    marketEvidenceSaving,
    pickStock,
    saveMarketEvidence,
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
  } = context;

  const effectiveTradeDate = dailyBrief?.trade_date || dailyBriefDate || undefined;
  const cockpit = useWorkspaceCockpitState({
    tradeDate: effectiveTradeDate,
    selectedDomain,
  });

  // Preserve legacy ?view=workspace&section=market|domain deep links via Accordion auto-expansion
  const deepLinkAccordionIds = useMemo<string[]>(() => {
    if (section === 'market') return ['market-environment'];
    if (section === 'domain') return ['cross-domain'];
    return [];
  }, [section]);

  useEffect(() => {
    if (section !== 'market' && section !== 'domain') return;
    const targetDomId =
      section === 'market' ? 'workspace-accordion-market' : 'workspace-accordion-domain';
    const timer = window.setTimeout(() => {
      document.getElementById(targetDomId)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [section]);

  function navigateView(nextView: ViewKey) {
    const nextSection = defaultSections[nextView];
    setView(nextView);
    setSection(nextSection);
    syncResearchUrl(nextView, researchFilters, undefined, nextSection);
  }

  const openDiscovery = () => navigateView('discovery');
  const openAdmin = () => navigateView('admin');
  const openNewsCenter = () => navigateView('news');
  const openQuant = () => navigateView('quant');
  const openDomainMonitor = () => navigateView('domain');

  const publicEnvironmentContent = (
    <div className="space-y-4">
      <EnvPanel data={marketEnvironment} />
      <SnapPanel
        snapshot={snapshot}
        evidence={marketEvidence}
        evidenceDetail={marketEvidenceDetail}
        evidenceSaving={marketEvidenceSaving}
        onPickStock={pickStock}
        onPersistEvidence={saveMarketEvidence}
      />
      <FactPanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} />
    </div>
  );

  const activeDomainName =
    domains.find((domain) => domain.domain_id === selectedDomain)?.name || '全市场';
  const domainPulseRows = cockpit.crossDomainPulse.data?.domains ?? [];

  const indicesAndStylesSlot = (
    <MarketIndicesAndStylesBar
      marketPulse={cockpit.marketPulse.data}
      marketPulseLoading={cockpit.marketPulse.loading}
      marketPulseError={cockpit.marketPulse.error}
      stylesPulse={cockpit.quantPulse.data?.styles ?? null}
      stylesLoading={cockpit.quantPulse.loading}
      stylesError={cockpit.quantPulse.error}
    />
  );

  const dualWingSlot = (
    <section
      className="grid grid-cols-1 lg:grid-cols-12 gap-4"
      aria-label="个人自选池与量化模拟盘双翼快览"
      data-panel="workspace-dual-wing"
    >
      <PersonalWatchlistCard
        data={cockpit.watchlist.data}
        loading={cockpit.watchlist.loading}
        error={cockpit.watchlist.error}
        mutating={cockpit.watchlistMutating}
        mutationError={cockpit.watchlistMutationError}
        tradeDate={effectiveTradeDate}
        onUpsert={cockpit.upsertWatchlist}
        onRemove={cockpit.removeWatchlist}
        onPickStock={(code) => pickStock(code)}
      />
      <QuantPaperPulseCard
        data={cockpit.quantPulse.data?.paper_portfolios ?? null}
        loading={cockpit.quantPulse.loading}
        error={cockpit.quantPulse.error}
        onOpenQuant={openQuant}
      />
    </section>
  );

  return (
    <div className="workspace-cockpit-shell space-y-4" data-workspace-mode="single-page-cockpit">
      {/* Layer 1: Full-Station Daily Command Strip */}
      <CommandStripBar
        data={cockpit.commandStrip.data}
        loading={cockpit.commandStrip.loading}
        error={cockpit.commandStrip.error}
        onNavigateView={navigateView}
        onRefresh={cockpit.refreshAll}
      />

      {/* Layer 2 & Layer 3: 30s Market Bento + Indices/Styles + Top-5 Citations + Watchlist & Paper Dual-Wing */}
      <section className="workspace-domain-zone" aria-labelledby="workspace-domain-title">
        <div className="workspace-zone-inner">
          <div className="workspace-zone-heading domain-zone-heading">
            <div>
              <span className="workspace-zone-kicker">全站投研总控台</span>
              <h2 id="workspace-domain-title">今日工作台 · 单页总控驾驶舱</h2>
            </div>
            <span className="workspace-zone-meta">
              30 秒全市场态势 · 宽基/8 风格/HMM 双印证 · 自选池与模拟盘双翼快览
            </span>
          </div>

          <BriefPanel
            brief={dailyBrief}
            marketEnvironment={marketEnvironment}
            domainName={activeDomainName}
            tradeDate={dailyBriefDate}
            loading={dailyBriefLoading}
            error={dailyBriefError}
            comment={dailyBriefComment}
            commentLoading={dailyBriefCommentLoading}
            commentError={dailyBriefCommentError}
            researchSaving={researchSaving}
            researchPreview={dailyBriefResearchPreview}
            researchPreviewLoading={dailyBriefResearchPreviewLoading}
            researchPreviewError={dailyBriefResearchPreviewError}
            onRefresh={() => {
              refreshDailyBrief();
              cockpit.refreshAll();
            }}
            onSelectTradeDate={selectDailyBriefDate}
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
            onOpenDiscovery={openDiscovery}
            onOpenAdmin={openAdmin}
            onOpenNewsCenter={openNewsCenter}
            publicEnvironmentSlot={publicEnvironmentContent}
            causalHmm={cockpit.quantPulse.data?.regime_hmm ?? null}
            indicesAndStylesSlot={indicesAndStylesSlot}
            dualWingSlot={dualWingSlot}
          />
        </div>
      </section>

      <Accordion
        type="multiple"
        persistKey="workspace-cockpit-shell-v1"
        defaultValue={[]}
        forceOpenIds={deepLinkAccordionIds}
        ariaLabel="工作台深度折叠分区"
      >
        <AccordionItem
          id="cross-domain"
          domId="workspace-accordion-domain"
          icon={<Network size={16} />}
          title="跨领域全景脉搏与切换"
          subtitle="汇总全部已建领域在当前有效 config_hash 下的头部题材、优先动作与近 7 日冻结文本引用"
          badge={
            cockpit.crossDomainPulse.loading
              ? '加载中'
              : `${domainPulseRows.length} 个领域`
          }
          headerActions={
            <button
              type="button"
              className="quiet-button"
              disabled={!selectedDomain}
              onClick={openDomainMonitor}
            >
              <ArrowUpRight size={15} />
              进入领域研究
            </button>
          }
        >
          {cockpit.crossDomainPulse.error ? (
            <p className="muted">{cockpit.crossDomainPulse.error}</p>
          ) : domainPulseRows.length ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {domainPulseRows.map((dom) => {
                const isSelected = dom.domain_id === selectedDomain;
                return (
                  <button
                    key={dom.domain_id}
                    type="button"
                    className="text-left rounded-xl p-3 border transition cursor-pointer"
                    style={{
                      background: isSelected ? 'var(--accent-soft)' : 'var(--surface-2)',
                      borderColor: isSelected ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                    onClick={() => {
                      if (setSelectedDomain && dom.domain_id !== selectedDomain) {
                        setSelectedDomain(dom.domain_id);
                      }
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
                        {dom.name}
                      </strong>
                      <span className="text-xs font-semibold tabular" style={{ color: 'var(--accent)' }}>
                        {dom.top_theme_score != null ? `${dom.top_theme_score.toFixed(1)} 分` : '暂无快照'}
                      </span>
                    </div>
                    <div className="mt-1.5 text-xs flex flex-wrap gap-x-3 gap-y-1" style={{ color: 'var(--fg-muted)' }}>
                      <span>升温 {dom.heating_count} / 降温 {dom.cooling_count}</span>
                      <span>优先动作 {dom.priority_action_count}</span>
                      <span>7日冻结引用 {dom.frozen_text_citations_7d}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="muted">暂无已建领域脉搏记录。</p>
          )}
        </AccordionItem>

        <AccordionItem
          id="market-environment"
          domId="workspace-accordion-market"
          icon={<Activity size={16} />}
          title="全市场环境拆解与公共快照"
          subtitle="五维环境因子拆解、市场快照证据留痕与公共事实依据（兼容旧深链 ?section=market）"
          badge={marketEnvironment?.latest?.regime_label || '公共市场层'}
        >
          {publicEnvironmentContent}
        </AccordionItem>
      </Accordion>
    </div>
  );
}
