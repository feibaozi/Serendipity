import { ArrowUpRight } from 'lucide-react';

type PageContext = Record<string, any>;

export function WorkspacePage({ components, context }: { components: PageContext; context: PageContext }) {
  const {
    MarketEnvironmentPanel,
    MarketSnapshotPanel,
    FactEvidencePanel,
    DailyResearchBriefPanel,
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

  const openNewsCenter = () => {
    setView('admin');
    setSection('evidence');
    syncResearchUrl('admin', researchFilters, undefined, 'evidence');
  };

  const publicEnvironmentContent = (
    <div className="space-y-4">
      <MarketEnvironmentPanel data={marketEnvironment} />
      <MarketSnapshotPanel
        snapshot={snapshot}
        evidence={marketEvidence}
        evidenceDetail={marketEvidenceDetail}
        evidenceSaving={marketEvidenceSaving}
        onPickStock={pickStock}
        onPersistEvidence={saveMarketEvidence}
      />
      <FactEvidencePanel title="公共事实依据" tradeDate={dailyBrief?.trade_date} />
    </div>
  );

  const dailyBriefZone = (
    <section className="workspace-domain-zone" aria-labelledby="workspace-domain-title">
      <div className="workspace-zone-inner">
        <div className="workspace-zone-heading domain-zone-heading">
          <div>
            <span className="workspace-zone-kicker">今日投研驾驶舱</span>
            <h2 id="workspace-domain-title">今日研究简报 · 当前领域</h2>
          </div>
          <span className="workspace-zone-meta">30 秒首屏驾驶舱 · 文本溯源抽屉 · 统一分区深读</span>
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
          onOpenNewsCenter={openNewsCenter}
          publicEnvironmentSlot={section === 'overview' ? publicEnvironmentContent : undefined}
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
          <span className="workspace-zone-meta">五维因子拆解 · 市场快照 · 公共事实依据</span>
        </div>
        {publicEnvironmentContent}
      </div>
    </section>
  );

  return (
    <>
      {section === 'overview' && dailyBriefZone}
      {section === 'market' && publicMarketZone}
      {section === 'domain' && dailyBriefZone}
    </>
  );
}
