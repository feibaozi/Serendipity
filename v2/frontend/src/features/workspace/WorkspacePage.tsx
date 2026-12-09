import { ArrowUpRight } from 'lucide-react';
import { useState } from 'react';

type PageContext = Record<string, any>;

export function WorkspacePage({ components, context }: { components: PageContext; context: PageContext }) {
  const [marketDetailsOpen, setMarketDetailsOpen] = useState(false);
  const {
    MarketEnvironmentPanel,
    MarketSnapshotPanel,
    FactEvidencePanel,
    DailyResearchBriefPanel,
    NewsPolicyPanel,
    ChainOpportunityPanel,
    DomainOverviewPanel,
    StandardTargetImpacts,
    SharedMarketImpacts,
    ThemeList,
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
    newsFeed,
    catalystEvents,
    newsEvidence,
    newsEvidenceDetail,
    newsLoading,
    newsEvidenceSaving,
    loadNewsPolicy,
    saveNewsEvidence,
    chainOpportunities,
    chainOpportunityLoading,
    chainOpportunityError,
    selectedChainNode,
    setSelectedChainNode,
    overview,
    selectedTheme,
    setSelectedTheme,
    setView,
    setSection,
    syncResearchUrl,
    researchFilters,
  } = context;

  return (
    <>
      {(section === 'overview' || section === 'market') && <section className="workspace-public-zone" aria-labelledby="workspace-public-title">
        <div className="workspace-zone-inner">
          <div className="workspace-zone-heading">
            <div>
              <span className="workspace-zone-kicker">公共市场层</span>
              <h2 id="workspace-public-title">全市场公共信息</h2>
            </div>
            <span className="workspace-zone-meta">市场环境 · 市场快照 · 强势板块</span>
          </div>
          <MarketEnvironmentPanel data={marketEnvironment} />
          <SharedMarketImpacts />
          {section === 'overview' ? <details className="workspace-market-details" open={marketDetailsOpen}
            onToggle={event => setMarketDetailsOpen(event.currentTarget.open)}><summary>市场快照与事实依据</summary>
            {marketDetailsOpen && <><MarketSnapshotPanel snapshot={snapshot} evidence={marketEvidence} evidenceDetail={marketEvidenceDetail}
              evidenceSaving={marketEvidenceSaving} onPickStock={pickStock} onPersistEvidence={saveMarketEvidence} />
            <FactEvidencePanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} /></>}
          </details> : <><MarketSnapshotPanel
            snapshot={snapshot}
            evidence={marketEvidence}
            evidenceDetail={marketEvidenceDetail}
            evidenceSaving={marketEvidenceSaving}
            onPickStock={pickStock}
            onPersistEvidence={saveMarketEvidence}
          />
          <FactEvidencePanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} /></>}
        </div>
      </section>}

      {(section === 'overview' || section === 'domain') && <section className="workspace-domain-zone" aria-labelledby="workspace-domain-title">
        <div className="workspace-zone-inner">
          <div className="workspace-zone-heading domain-zone-heading">
            <div>
              <span className="workspace-zone-kicker">领域研究层</span>
              <h2 id="workspace-domain-title">当前领域</h2>
            </div>
            <span className="workspace-zone-meta">新闻政策 · 题材 · 产业链 · 个股</span>
          </div>
          <DailyResearchBriefPanel
            brief={dailyBrief}
            domainName={domains.find((domain: any) => domain.domain_id === selectedDomain)?.name || '全市场'}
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
            onRefresh={refreshDailyBrief}
            onSelectTradeDate={selectDailyBriefDate}
            onGenerateComment={generateDailyBriefComment}
            onPickStock={pickStock}
            onOpenTheme={openBriefTheme}
            onOpenChainNode={openBriefChainNode}
            onOpenCatalyst={openBriefCatalyst}
            onOpenSignalReview={(filters: any) => openResearch(filters)}
            onOpenExplanationAction={openBriefExplanationAction}
            onPreviewResearchFromBrief={previewResearchFromDailyBrief}
            onCreateResearchFromBrief={createResearchFromDailyBrief}
            onOpenResearchEvent={openResearchEvent}
          />
          {section === 'domain' && <>
            <div className="workspace-research-link">
              <button type="button" className="quiet-button" disabled={!selectedDomain} onClick={() => {
                setView('domain'); setSection('monitor');
                syncResearchUrl('domain', researchFilters, undefined, 'monitor');
              }}><ArrowUpRight size={16} />进入领域研究</button>
            </div>
          </>}
        </div>
      </section>}
    </>
  );
}
