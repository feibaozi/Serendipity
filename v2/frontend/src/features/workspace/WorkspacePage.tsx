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
    SharedMarketImpacts,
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
    setView,
    setSection,
    syncResearchUrl,
    researchFilters,
  } = context;

  const openDiscovery = () => {
    setView('discovery');
    setSection('radar');
    syncResearchUrl('discovery', researchFilters, undefined, 'radar');
  };

  const openAdmin = () => {
    setView('admin');
    setSection('overview');
    syncResearchUrl('admin', researchFilters, undefined, 'overview');
  };

  const dailyBriefZone = (
    <section className="workspace-domain-zone" aria-labelledby="workspace-domain-title">
      <div className="workspace-zone-inner">
        <div className="workspace-zone-heading domain-zone-heading">
          <div>
            <span className="workspace-zone-kicker">今日投研驾驶舱</span>
            <h2 id="workspace-domain-title">今日研究简报 · 当前领域</h2>
          </div>
          <span className="workspace-zone-meta">情绪温度计 · 全市场宽度 · 文本溯源 · 题材与动作</span>
        </div>
        <DailyResearchBriefPanel
          brief={dailyBrief}
          marketEnvironment={marketEnvironment}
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
          onOpenDiscovery={openDiscovery}
          onOpenAdmin={openAdmin}
        />
        {section === 'domain' && (
          <div className="workspace-research-link">
            <button
              type="button"
              className="quiet-button"
              disabled={!selectedDomain}
              onClick={() => {
                setView('domain');
                setSection('monitor');
                syncResearchUrl('domain', researchFilters, undefined, 'monitor');
              }}
            >
              <ArrowUpRight size={16} />
              进入领域研究
            </button>
          </div>
        )}
      </div>
    </section>
  );

  const publicMarketZone = (
    <section className="workspace-public-zone" aria-labelledby="workspace-public-title">
      <div className="workspace-zone-inner">
        <div className="workspace-zone-heading">
          <div>
            <span className="workspace-zone-kicker">公共市场层</span>
            <h2 id="workspace-public-title">全市场环境拆解与公共快照</h2>
          </div>
          <span className="workspace-zone-meta">五维因子拆解 · 宏观共享 · 市场快照 · 强势板块</span>
        </div>
        <MarketEnvironmentPanel data={marketEnvironment} />
        <SharedMarketImpacts />
        {section === 'overview' ? (
          <details
            className="workspace-market-details"
            open={marketDetailsOpen}
            onToggle={(event) => setMarketDetailsOpen(event.currentTarget.open)}
          >
            <summary>市场快照与事实依据</summary>
            {marketDetailsOpen && (
              <>
                <MarketSnapshotPanel
                  snapshot={snapshot}
                  evidence={marketEvidence}
                  evidenceDetail={marketEvidenceDetail}
                  evidenceSaving={marketEvidenceSaving}
                  onPickStock={pickStock}
                  onPersistEvidence={saveMarketEvidence}
                />
                <FactEvidencePanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} />
              </>
            )}
          </details>
        ) : (
          <>
            <MarketSnapshotPanel
              snapshot={snapshot}
              evidence={marketEvidence}
              evidenceDetail={marketEvidenceDetail}
              evidenceSaving={marketEvidenceSaving}
              onPickStock={pickStock}
              onPersistEvidence={saveMarketEvidence}
            />
            <FactEvidencePanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} />
          </>
        )}
      </div>
    </section>
  );

  return (
    <>
      {section === 'overview' && (
        <>
          {dailyBriefZone}
          {publicMarketZone}
        </>
      )}
      {section === 'market' && publicMarketZone}
      {section === 'domain' && dailyBriefZone}
    </>
  );
}
