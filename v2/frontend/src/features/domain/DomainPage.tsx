import { lazy, Suspense, useEffect, useMemo, useState, type ComponentType } from 'react';
import { Flame, GitBranch } from 'lucide-react';
import type {
  ChainOpportunity,
  DailyResearchBrief,
  DomainChainMarketHeatmap,
  DomainListItem,
  DomainOverview,
  ScoreEvidenceDetail,
  StockEvidenceData,
  ThemeDetail,
  ThemeScoreHistory,
  ThemeStageHistory,
  ThemeSummary,
} from '../../api/client';
import type { DomainConfigPanelProps } from '../../components/DomainConfigPanel';
import { DomainTextEvidence } from '../../components/DomainTextEvidence';
import { ThemeReviewContextPanel } from '../../components/ThemeReviewContextPanel';
import { Accordion, AccordionItem, KeepAlivePane } from '../../components/ui';
import type { SectionKey } from '../shell/navigation';
import { ChainHeatmapPanel } from '../domains/ChainHeatmapPanel';
import { DomainNodeDetailDrawer } from '../domains/DomainNodeDetailDrawer';
import { DomainOverviewBar, DomainOverviewPanel } from '../domains/DomainOverviewBar';
import { FactCoverageSummaryPanel, ThemeRankPanel } from '../domains/ThemeRankPanel';

const ChainGraphView = lazy(() => import('../domains/ChainGraphView'));
const ResearchNoteAndSignalsCard = lazy(() => import('../../components/research/ResearchNoteAndSignalsCard'));

export interface DomainPageContext {
  section: SectionKey;
  domains: DomainListItem[];
  selectedDomain: string;
  setSelectedDomain: (domainId: string) => void;
  handleDomainConfigSaved: (domainId: string) => Promise<void>;
  dailyBrief?: DailyResearchBrief | null;
  loading: { domain?: boolean; theme?: boolean };
  domainError: string | null;
  overview: DomainOverview | null;
  chainOpportunities: ChainOpportunity[];
  chainOpportunityLoading: boolean;
  chainOpportunityError: string | null;
  chainHeatmap: DomainChainMarketHeatmap | null;
  chainHeatmapLoading: boolean;
  chainHeatmapError: string | null;
  refreshingSnapshots: boolean;
  refreshSnapshots: (lookbackDays: number) => Promise<void>;
  selectedChainNode: string;
  setSelectedChainNode: (nodeId: string) => void;
  themes: ThemeSummary[];
  selectedTheme: string;
  setSelectedTheme: (themeId: string) => void;
  themeError: string | null;
  themeDetail: ThemeDetail | null;
  themeEvidence: StockEvidenceData | null;
  themeEvidenceDetail: ScoreEvidenceDetail | null;
  themeEvidenceSaving: boolean;
  themeDynamicLoading: boolean;
  themeScoreHistory: ThemeScoreHistory | null;
  themeStageHistory: ThemeStageHistory | null;
  researchSaving: boolean;
  researchEventDate: string;
  setResearchEventDate: (value: string) => void;
  pickStock: (symbol: string) => void;
  saveThemeEvidence: () => void;
  saveDynamicThemeScoreSnapshot: () => void;
  pushThemeToResearch: () => void;
  openResearch: (params: { domainId?: string; themeId?: string }) => void;
  openResearchEvent: (eventId: string) => void;
}

export interface DomainPageProps {
  DomainConfigPanel: ComponentType<DomainConfigPanelProps>;
  ObjectGraphExplorerTab?: ComponentType<{
    domains: DomainListItem[];
    selectedDomain: string;
    onSelectDomain: (domainId: string) => void;
    onPickStock: (symbol: string) => void;
  }>;
  FactEvidencePanel: ComponentType<{ title: string; tradeDate?: string }>;
  DataState: ComponentType<{ loading?: boolean; error?: string | null; children: React.ReactNode }>;
  context: DomainPageContext;
}

export function DomainPage({
  DomainConfigPanel,
  ObjectGraphExplorerTab,
  FactEvidencePanel,
  DataState,
  context,
}: DomainPageProps) {
  const {
    section,
    domains,
    selectedDomain,
    setSelectedDomain,
    handleDomainConfigSaved,
    dailyBrief,
    loading,
    domainError,
    overview,
    chainOpportunities,
    chainOpportunityLoading,
    chainOpportunityError,
    chainHeatmap,
    chainHeatmapLoading,
    chainHeatmapError,
    refreshingSnapshots,
    refreshSnapshots,
    setSelectedChainNode,
    themes,
    selectedTheme,
    setSelectedTheme,
    themeError,
    themeDetail,
    themeEvidence,
    themeEvidenceDetail,
    themeEvidenceSaving,
    themeDynamicLoading,
    themeScoreHistory,
    themeStageHistory,
    researchSaving,
    researchEventDate,
    setResearchEventDate,
    pickStock,
    saveThemeEvidence,
    saveDynamicThemeScoreSnapshot,
    pushThemeToResearch,
    openResearch,
    openResearchEvent,
  } = context;

  // Preserve 100% compatibility with legacy ?view=domain&section=themes deep link:
  // auto-open the right-side detail drawer on landing.
  const [drawerOpen, setDrawerOpen] = useState<boolean>(() => {
    const raw = new URLSearchParams(window.location.search).get('section');
    return raw === 'themes';
  });
  const [heroMode, setHeroMode] = useState<'mindmap' | 'heatmap'>('mindmap');

  useEffect(() => {
    if (section === 'themes') {
      setDrawerOpen(true);
    }
  }, [section]);

  const activeOpportunity = useMemo(
    () => chainOpportunities.find((o) => o.node_id === selectedTheme) ?? null,
    [chainOpportunities, selectedTheme],
  );
  const activeHeatmapNode = useMemo(
    () => chainHeatmap?.nodes.find((n) => n.node_id === selectedTheme) ?? null,
    [chainHeatmap, selectedTheme],
  );

  function handleInspectNode(nodeId: string) {
    setSelectedTheme(nodeId);
    setSelectedChainNode(nodeId);
    setDrawerOpen(true);
  }

  const isConfig = section === 'config';
  const isObjects = section === 'objects';
  const isMonitor = !isConfig && !isObjects;

  return (
    <section className="domain-layout space-y-4">
      <KeepAlivePane active={isConfig} paneId="domain-config">
        <Suspense fallback={<div className="panel-loading">加载领域配置与编辑工坊中…</div>}>
          <DomainConfigPanel selectedDomain={selectedDomain} onSaved={handleDomainConfigSaved} />
        </Suspense>
      </KeepAlivePane>

      <KeepAlivePane active={isObjects} paneId="domain-objects">
        {ObjectGraphExplorerTab ? (
          <Suspense fallback={<div className="panel-loading">加载全局标准对象百科中…</div>}>
            <ObjectGraphExplorerTab
              domains={domains}
              selectedDomain={selectedDomain}
              onSelectDomain={setSelectedDomain}
              onPickStock={pickStock}
            />
          </Suspense>
        ) : (
          <div className="panel">全局标准对象百科模块加载中…</div>
        )}
      </KeepAlivePane>

      <KeepAlivePane active={isMonitor} paneId="domain-monitor">
        <div className="space-y-4">
          <DomainOverviewBar
            domains={domains}
            selectedDomain={selectedDomain}
            onSelectDomain={setSelectedDomain}
            overview={overview}
            heatmap={chainHeatmap}
            themeDetail={themeDetail}
            selectedTheme={selectedTheme}
            tradeDate={dailyBrief?.trade_date}
            refreshingSnapshots={refreshingSnapshots}
            onRefreshSnapshots={refreshSnapshots}
          />

          {/* Full-Width Hero: Interactive Industry Chain Mind-Map Graph (default) ↔ QDC Heatmap Cards */}
          <div className="min-w-0 space-y-2.5" data-testid="domain-heatmap-fullwidth">
            <div className="flex flex-wrap items-center justify-between gap-2 px-1">
              <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="tablist" aria-label="产业链视图模式">
                <button
                  type="button"
                  role="tab"
                  aria-selected={heroMode === 'mindmap'}
                  onClick={() => setHeroMode('mindmap')}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold transition-colors ${
                    heroMode === 'mindmap'
                      ? 'bg-[var(--accent)] text-white'
                      : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
                  }`}
                  data-testid="domain-hero-mode-mindmap"
                >
                  <GitBranch size={13} />
                  <span>产业链思维导图</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={heroMode === 'heatmap'}
                  onClick={() => setHeroMode('heatmap')}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold transition-colors ${
                    heroMode === 'heatmap'
                      ? 'bg-[var(--accent)] text-white'
                      : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
                  }`}
                  data-testid="domain-hero-mode-heatmap"
                >
                  <Flame size={13} />
                  <span>QDC 分层热力卡片</span>
                </button>
              </div>
              <span className="text-[11px] text-[var(--muted)]">
                {heroMode === 'mindmap'
                  ? '节点已叠加最新 1D 涨跌色标；单击查明细抽屉，双击聚焦子链'
                  : '支持等权中位 / 纯度加权与多周期涨跌、主力净额热力对比'}
              </span>
            </div>

            {heroMode === 'mindmap' ? (
              <article className="panel" data-testid="domain-chain-mindmap-panel">
                <Suspense fallback={<div className="data-state">加载产业链思维导图中…</div>}>
                  <ChainGraphView
                    opportunities={chainOpportunities}
                    heatmap={chainHeatmap}
                    selectedNodeId={selectedTheme}
                    onSelect={handleInspectNode}
                  />
                </Suspense>
              </article>
            ) : (
              <ChainHeatmapPanel
                heatmap={chainHeatmap}
                loading={chainHeatmapLoading}
                error={chainHeatmapError}
                selectedNodeId={selectedTheme}
                onSelectNode={handleInspectNode}
              />
            )}
          </div>

          {/* 7:5 Bento: Left 7 cols ThemeRankPanel, Right 5 cols DomainTextEvidence + ResearchNoteAndSignalsCard */}
          <div className="sp-bento-12" data-testid="domain-research-bento">
            <div className="sp-col-7 min-w-0" data-testid="domain-rank-col">
              <ThemeRankPanel
                themes={themes}
                opportunities={chainOpportunities}
                selectedThemeId={selectedTheme}
                loading={chainOpportunityLoading || Boolean(loading.domain)}
                error={chainOpportunityError || domainError}
                onSelectTheme={handleInspectNode}
              />
            </div>
            <div className="sp-col-5 space-y-4 min-w-0" data-testid="domain-evidence-col">
              {selectedDomain && (
                <Suspense fallback={null}>
                  <ResearchNoteAndSignalsCard
                    subjectType="domain"
                    subjectKey={selectedDomain}
                    subjectTitle={domains.find((d) => d.domain_id === selectedDomain)?.name || selectedDomain}
                    obsidianKind="theme"
                    domainId={selectedDomain}
                    compact
                  />
                </Suspense>
              )}
              <DomainTextEvidence domainId={selectedDomain} themes={themes} onPickStock={pickStock} />
            </div>
          </div>

          <Accordion
            type="multiple"
            persistKey="serendipity.domain.accordions.v1"
            defaultValue={[]}
          >
            <AccordionItem id="domain-overview" title="领域概览与产业链配置摘要">
              <DataState loading={loading.domain} error={domainError}>
                <DomainOverviewPanel overview={overview} />
              </DataState>
            </AccordionItem>
            <AccordionItem id="review-context" title="核心题材历史复盘上下文">
              <ThemeReviewContextPanel
                context={themeDetail?.review_context}
                onOpenResearchEvent={openResearchEvent}
              />
            </AccordionItem>
            <AccordionItem id="fact-coverage" title="关联个股事实覆盖与市场源覆盖">
              <div className="space-y-3">
                <FactCoverageSummaryPanel
                  summary={themeDetail?.theme?.fact_coverage ?? null}
                  title="当前题材关联个股事实覆盖"
                />
                <FactEvidencePanel title="市场源事实覆盖" tradeDate={dailyBrief?.trade_date} />
              </div>
            </AccordionItem>
          </Accordion>

          <DomainNodeDetailDrawer
            open={drawerOpen}
            onClose={() => setDrawerOpen(false)}
            domainId={selectedDomain}
            detail={themeDetail}
            opportunity={activeOpportunity}
            heatmapNode={activeHeatmapNode}
            themes={themes}
            loading={Boolean(loading.theme)}
            error={themeError}
            evidence={themeEvidence}
            evidenceDetail={themeEvidenceDetail}
            evidenceSaving={themeEvidenceSaving}
            dynamicLoading={themeDynamicLoading}
            scoreHistory={themeScoreHistory}
            stageHistory={themeStageHistory}
            researchSaving={researchSaving}
            researchEventDate={researchEventDate}
            onResearchEventDateChange={setResearchEventDate}
            onPickStock={pickStock}
            onPersistEvidence={saveThemeEvidence}
            onRefreshDynamicScore={saveDynamicThemeScoreSnapshot}
            onCreateResearch={pushThemeToResearch}
            onOpenResearch={() => openResearch({ domainId: selectedDomain, themeId: selectedTheme })}
            onOpenResearchEvent={openResearchEvent}
          />
        </div>
      </KeepAlivePane>
    </section>
  );
}
