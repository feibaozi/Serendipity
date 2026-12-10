import { Suspense, useState } from 'react';
import { Network } from 'lucide-react';
import { DomainTextEvidence } from '../../components/DomainTextEvidence';
import { ResearchActionBar } from '../../components/ui';

type PageContext = Record<string, any>;

export function DomainPage({ components, context }: { components: PageContext; context: PageContext }) {
  const [showFacts, setShowFacts] = useState(false);
  const {
    DomainConfigPanel,
    FactEvidencePanel,
    DataState,
    DomainOverviewPanel,
    StandardTargetImpacts,
    ChainOpportunityPanel,
    ThemeList,
    ThemeDetailPanel,
  } = components;
  const {
    section,
    selectedDomain,
    handleDomainConfigSaved,
    dailyBrief,
    loading,
    domainError,
    overview,
    chainOpportunities,
    chainOpportunityLoading,
    chainOpportunityError,
    selectedChainNode,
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

  return (
    <section className="domain-layout">
      {section === 'config' ? (
        <Suspense fallback={<div className="panel-loading">加载领域配置模块中</div>}>
          <DomainConfigPanel selectedDomain={selectedDomain} onSaved={handleDomainConfigSaved} />
        </Suspense>
      ) : <>
        {selectedDomain && (section === 'monitor' || section === 'themes') && (
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <ResearchActionBar
              compact
              payload={{
                kind: 'theme',
                title: themeDetail?.theme?.name || overview?.domain?.name || selectedDomain,
                sourceSurface: section === 'themes' ? '领域研究 · 题材详情' : '领域研究 · 领域监控',
                tradeDate: dailyBrief?.trade_date || undefined,
                domainId: selectedDomain,
                objectId: selectedTheme || undefined,
                symbols: Array.isArray(themeDetail?.top_stocks)
                  ? themeDetail.top_stocks.slice(0, 10).map((s: any) => String(s.stock_code || s.symbol || '')).filter(Boolean)
                  : [],
                summary: `研究领域 ${selectedDomain}${selectedTheme ? ` · 题材 ${themeDetail?.theme?.name || selectedTheme}` : ''}`,
              }}
            />
            <a
              href={`/?tool=visual-workbench&domain_id=${encodeURIComponent(selectedDomain)}`}
              className="quiet-button inline-flex items-center gap-1.5"
              data-action="open-domain-in-workbench"
            >
              <Network size={14} />
              <span>在图谱工作台打开本领域</span>
            </a>
          </div>
        )}
        {section === 'monitor' && <>
          <DataState loading={loading.domain} error={domainError}>
            <DomainOverviewPanel overview={overview} />
          </DataState>
          <DomainTextEvidence domainId={selectedDomain} themes={themes} onPickStock={pickStock} />
          <ChainOpportunityPanel
            domainId={selectedDomain}
            opportunities={chainOpportunities}
            loading={chainOpportunityLoading}
            error={chainOpportunityError}
            selectedNodeId={selectedChainNode}
            onSelect={setSelectedChainNode}
          />
        </>}
          {section === 'themes' && <section className="two-col wide-left">
            <ThemeList themes={themes} selectedThemeId={selectedTheme} onSelect={setSelectedTheme} />
            <div>
            {selectedTheme && <StandardTargetImpacts
              targetType="theme" targetId={selectedTheme} domainId={selectedDomain} themes={themes} onPickStock={pickStock}
            />}
            <DataState loading={loading.theme} error={themeError}>
              <ThemeDetailPanel
                domainId={selectedDomain}
                detail={themeDetail}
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
            </DataState>
            </div>
          </section>}
        <details className="domain-source-details" open={showFacts}
          onToggle={event => setShowFacts(event.currentTarget.open)}><summary>市场源事实覆盖</summary>
          {showFacts && <FactEvidencePanel title="市场源事实覆盖" tradeDate={dailyBrief?.trade_date} />}
        </details>
      </>}
    </section>
  );
}
