import type { ComponentType } from 'react';
import type { CompareCarryContext } from '../../api/stocks';
import type {
  ChainOpportunity,
  DomainListItem,
  ResearchComparisonData,
  ResearchComparisonMatrixData,
  ResearchDomainComparisonData,
  ResearchEventAiReport,
  ResearchEventComparisonData,
  ResearchEventDetail,
  ResearchEventExplanation,
  ResearchEventSummary,
  ResearchObservationPointsData,
  ResearchProjectChain,
  ResearchRecognitionComparisonData,
  ResearchReviewSummary,
  ResearchSampleReadiness,
  ResearchSimilarCasesData,
  ResearchStabilitySummary,
  ScoreEvidenceDetail,
  StockAlphaData,
  StockEvidenceData,
  StockFactScoreData,
  StockProfileData,
  StockScoreData,
  StockSearchItem,
  ThemeSummary,
  TradeSignalData,
  TradeSignalReviewCohort,
  TradeSignalReviewCohortData,
  TradeSignalReviewData,
  TradeSignalSummaryData,
} from '../../api/client';
import type { ResearchFilterState, SectionKey } from '../shell/navigation';
import type {
  ResearchComparisonPanelProps,
  ResearchPanelProps,
  ResearchSampleReadinessPanelProps,
  ResearchSettlementBatchProgress,
} from './ResearchTrackingPanels';
import type { StockPanelProps, TradeSignalSummaryPanelProps } from './StockPanel';
import type { StockResearchContext } from './useStockResearchState';

export interface ResearchPageComponents {
  ResearchSampleReadinessPanel: ComponentType<ResearchSampleReadinessPanelProps>;
  TradeSignalSummaryPanel: ComponentType<TradeSignalSummaryPanelProps>;
  ResearchComparisonPanel: ComponentType<ResearchComparisonPanelProps>;
  ResearchPanel: ComponentType<ResearchPanelProps>;
  StockPanel: ComponentType<StockPanelProps>;
}

export interface ResearchPageContext {
  section: SectionKey;
  compareContext?: CompareCarryContext;
  researchSampleReadiness: ResearchSampleReadiness | null;
  domains: DomainListItem[];
  researchEvents: ResearchEventSummary[];
  researchSampleReadinessLoading: boolean;
  researchSampleReadinessError: string | null;
  refreshResearchSampleReadiness: () => void;
  selectResearchEvent: (eventId: string) => void;
  openDomainWorkspace: (domainId: string) => void;
  settleResearchEventsBatch: (eventIds: string[]) => void;
  researchSettlementBatchProgress: ResearchSettlementBatchProgress | null;
  researchSettlementLoading: boolean;
  tradeSignalSummary: TradeSignalSummaryData | null;
  tradeSignalCohorts: TradeSignalReviewCohortData | null;
  themes: ThemeSummary[];
  researchFilters: ResearchFilterState;
  changeResearchFilters: (patch: Partial<ResearchFilterState>) => void;
  pickStock: (symbol: string, context?: StockResearchContext) => void;
  researchComparison: ResearchComparisonData | null;
  researchDomainComparison: ResearchDomainComparisonData | null;
  researchRecognitionComparison: ResearchRecognitionComparisonData | null;
  researchComparisonMatrix: ResearchComparisonMatrixData | null;
  researchEventComparison: ResearchEventComparisonData | null;
  researchStability: ResearchStabilitySummary | null;
  chainOpportunities: ChainOpportunity[];
  selectedResearchEvent: string;
  researchDetail: ResearchEventDetail | null;
  researchExplanation: ResearchEventExplanation | null;
  researchReviewSummary: ResearchReviewSummary | null;
  researchReviewSummaryLoading: boolean;
  researchReviewSummaryError: string | null;
  researchSimilarCases: ResearchSimilarCasesData | null;
  researchSimilarCasesLoading: boolean;
  researchSimilarCasesError: string | null;
  researchObservationPoints: ResearchObservationPointsData | null;
  researchObservationPointsLoading: boolean;
  researchObservationPointsError: string | null;
  researchProjectChain: ResearchProjectChain | null;
  researchProjectChainLoading: boolean;
  researchProjectChainError: string | null;
  researchExplanationLoading: boolean;
  researchExplanationError: string | null;
  researchAiReport: ResearchEventAiReport | null;
  researchAiReportLoading: boolean;
  researchAiReportError: string | null;
  researchAiReportGenerating: boolean;
  generateResearchEventReport: (confirmPaidLlm: boolean) => void;
  researchAiReportFeedbackSaving: boolean;
  researchAiReportFeedbackError: string | null;
  submitResearchEventReportFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
  tradeSignalLinkCohorts: TradeSignalReviewCohort[];
  researchLoading: boolean;
  researchError: string | null;
  loadResearchEvents: (autoSelect?: boolean) => void;
  settleResearchEvent: (eventId: string) => void;
  researchSettlementError: string | null;
  stockSymbol: string;
  stockProfile: StockProfileData | null;
  stockScore: StockScoreData | null;
  stockFactScore: StockFactScoreData | null;
  stockAlphaScore: StockAlphaData | null;
  stockTradeSignal: TradeSignalData | null;
  stockTradeReview: TradeSignalReviewData | null;
  stockResearchContext: StockResearchContext | null;
  stockObservationDate: string;
  stockChainNodeId: string;
  stockNodeOptions: Array<{ node_id: string; name: string }>;
  changeStockChainNode: (value: string) => void;
  changeStockObservationDate: (value: string) => void;
  stockEvidence: StockEvidenceData | null;
  stockEvidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  loading: { stock: boolean };
  stockError: string | null;
  stockSearchCandidates: StockSearchItem[];
  stockSearchLoading: boolean;
  stockSearchError: string | null;
  stockSelectedCode: string;
  changeStockInput: (value: string) => void;
  selectStockCandidate: (candidate: StockSearchItem) => void;
  loadStock: (symbol: string, domainIdOverride?: string, observationDateOverride?: string) => void;
  saveStockEvidence: () => void;
  backToResearch: () => void;
}

export function ResearchPage({
  components,
  context,
}: {
  components: ResearchPageComponents;
  context: ResearchPageContext;
}) {
  const {
    ResearchSampleReadinessPanel,
    TradeSignalSummaryPanel,
    ResearchComparisonPanel,
    ResearchPanel,
    StockPanel,
  } = components;
  const {
    section,
    researchSampleReadiness,
    domains,
    researchEvents,
    researchSampleReadinessLoading,
    researchSampleReadinessError,
    refreshResearchSampleReadiness,
    selectResearchEvent,
    openDomainWorkspace,
    settleResearchEventsBatch,
    researchSettlementBatchProgress,
    researchSettlementLoading,
    tradeSignalSummary,
    tradeSignalCohorts,
    themes,
    researchFilters,
    changeResearchFilters,
    pickStock,
    researchComparison,
    researchDomainComparison,
    researchRecognitionComparison,
    researchComparisonMatrix,
    researchEventComparison,
    researchStability,
    chainOpportunities,
    selectedResearchEvent,
    researchDetail,
    researchExplanation,
    researchReviewSummary,
    researchReviewSummaryLoading,
    researchReviewSummaryError,
    researchSimilarCases,
    researchSimilarCasesLoading,
    researchSimilarCasesError,
    researchObservationPoints,
    researchObservationPointsLoading,
    researchObservationPointsError,
    researchProjectChain,
    researchProjectChainLoading,
    researchProjectChainError,
    researchExplanationLoading,
    researchExplanationError,
    researchAiReport,
    researchAiReportLoading,
    researchAiReportError,
    researchAiReportGenerating,
    generateResearchEventReport,
    researchAiReportFeedbackSaving,
    researchAiReportFeedbackError,
    submitResearchEventReportFeedback,
    tradeSignalLinkCohorts,
    researchLoading,
    researchError,
    loadResearchEvents,
    settleResearchEvent,
    researchSettlementError,
    stockSymbol,
    stockProfile,
    stockScore,
    stockFactScore,
    stockAlphaScore,
    stockTradeSignal,
    stockTradeReview,
    stockResearchContext,
    stockObservationDate,
    stockChainNodeId,
    stockNodeOptions,
    changeStockChainNode,
    changeStockObservationDate,
    stockEvidence,
    stockEvidenceDetail,
    evidenceSaving,
    loading,
    stockError,
    stockSearchCandidates,
    stockSearchLoading,
    stockSearchError,
    stockSelectedCode,
    changeStockInput,
    selectStockCandidate,
    loadStock,
    saveStockEvidence,
    backToResearch,
  } = context;

  if (section === 'profile' || section === 'signals') {
    return (
      <StockPanel
        nodeOptions={stockNodeOptions}
        chainNodeId={stockChainNodeId}
        onChainNodeChange={changeStockChainNode}
        symbol={stockSymbol}
        profile={stockProfile}
        score={stockScore}
        factScore={stockFactScore}
        alphaScore={stockAlphaScore}
        tradeSignal={stockTradeSignal}
        tradeReview={stockTradeReview}
        researchContext={stockResearchContext}
        observationDate={stockObservationDate}
        observationDateLocked={Boolean(stockResearchContext?.snapshotDate)}
        evidence={stockEvidence}
        evidenceDetail={stockEvidenceDetail}
        evidenceSaving={evidenceSaving}
        loading={loading.stock}
        error={stockError}
        searchCandidates={stockSearchCandidates}
        searchLoading={stockSearchLoading}
        searchError={stockSearchError}
        stockSelected={Boolean(stockSelectedCode)}
        onSymbolChange={changeStockInput}
        onSelectCandidate={selectStockCandidate}
        onObservationDateChange={changeStockObservationDate}
        onSearch={() => loadStock(stockSelectedCode, undefined, stockObservationDate)}
        onPersistEvidence={saveStockEvidence}
        onBackToResearch={backToResearch}
        section={section === 'signals' ? 'signals' : 'profile'}
      />
    );
  }

  return (
    <>
      {section === 'settlement' && (
        <>
          <ResearchSampleReadinessPanel
            readiness={researchSampleReadiness}
            domains={domains}
            events={researchEvents}
            loading={researchSampleReadinessLoading}
            error={researchSampleReadinessError}
            onRefresh={refreshResearchSampleReadiness}
            onSelectEvent={selectResearchEvent}
            onOpenDomain={(domainId: string) => openDomainWorkspace(domainId)}
            onBatchSettle={settleResearchEventsBatch}
            batchSettlementProgress={researchSettlementBatchProgress}
            settlementLoading={researchSettlementLoading}
          />
          <TradeSignalSummaryPanel
            summary={tradeSignalSummary}
            cohorts={tradeSignalCohorts}
            domains={domains}
            themes={themes}
            filters={researchFilters}
            onChangeFilters={changeResearchFilters}
            onPickStock={pickStock}
          />
        </>
      )}
      {section === 'comparison' && (
        <ResearchComparisonPanel
          events={researchEvents}
          domains={domains}
          comparison={researchComparison}
          domainComparison={researchDomainComparison}
          recognitionComparison={researchRecognitionComparison}
          matrix={researchComparisonMatrix}
          eventComparison={researchEventComparison}
          stability={researchStability}
          filters={researchFilters}
          chainNodes={chainOpportunities}
          onChangeFilters={changeResearchFilters}
          selectedEventId={selectedResearchEvent}
          onSelect={selectResearchEvent}
        />
      )}
      {section === 'projects' && (
        <ResearchPanel
          events={researchEvents}
          domains={domains}
          readiness={researchSampleReadiness}
          readinessLoading={researchSampleReadinessLoading}
          readinessError={researchSampleReadinessError}
          onRefreshReadiness={refreshResearchSampleReadiness}
          comparison={researchComparison}
          domainComparison={researchDomainComparison}
          recognitionComparison={researchRecognitionComparison}
          matrix={researchComparisonMatrix}
          eventComparison={researchEventComparison}
          stability={researchStability}
          filters={researchFilters}
          chainNodes={chainOpportunities}
          onChangeFilters={changeResearchFilters}
          selectedEventId={selectedResearchEvent}
          detail={researchDetail}
          explanation={researchExplanation}
          reviewSummary={researchReviewSummary}
          reviewSummaryLoading={researchReviewSummaryLoading}
          reviewSummaryError={researchReviewSummaryError}
          similarCases={researchSimilarCases}
          similarCasesLoading={researchSimilarCasesLoading}
          similarCasesError={researchSimilarCasesError}
          observationPoints={researchObservationPoints}
          observationPointsLoading={researchObservationPointsLoading}
          observationPointsError={researchObservationPointsError}
          projectChain={researchProjectChain}
          projectChainLoading={researchProjectChainLoading}
          projectChainError={researchProjectChainError}
          explanationLoading={researchExplanationLoading}
          explanationError={researchExplanationError}
          aiReport={researchAiReport}
          aiReportLoading={researchAiReportLoading}
          aiReportError={researchAiReportError}
          aiReportGenerating={researchAiReportGenerating}
          onGenerateAiReport={generateResearchEventReport}
          aiReportFeedbackSaving={researchAiReportFeedbackSaving}
          aiReportFeedbackError={researchAiReportFeedbackError}
          onSubmitAiReportFeedback={submitResearchEventReportFeedback}
          signalCohorts={tradeSignalLinkCohorts}
          loading={researchLoading}
          error={researchError}
          onSelect={selectResearchEvent}
          onRefresh={() => loadResearchEvents(false)}
          onPickStock={pickStock}
          onSettle={settleResearchEvent}
          onBatchSettle={settleResearchEventsBatch}
          batchSettlementProgress={researchSettlementBatchProgress}
          settlementLoading={researchSettlementLoading}
          settlementError={researchSettlementError}
          showComparison={false}
        />
      )}
    </>
  );
}
