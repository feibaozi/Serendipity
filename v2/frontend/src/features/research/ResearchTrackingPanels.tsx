/**
 * Thin compatibility layer for M4 Research Tracking panels (SOP 21 Package R2).
 *
 * The former 2,656-line monolith has been decomposed into:
 * - ResearchEventLedger.tsx (clean hypothesis ledger + quick-create + T+5/10/20 settlement)
 * - ResearchEventDrawer.tsx (SlideOverDrawer with SVG curve, attribution & confirm_paid_llm AI report)
 * - ResearchDeepDiagnostics.tsx (React.lazy() chunk with default-collapsed <Accordion>)
 * - researchFormatters.ts (shared formatting helpers)
 */
import { lazy, Suspense } from 'react';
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
  TradeSignalReviewCohort,
} from '../../api/client';
import type { ResearchFilterState } from '../shell/navigation';
import {
  ResearchEventLedger,
  type ResearchSettlementBatchProgress,
} from './ResearchEventLedger';
import { signedClass } from './researchFormatters';
import type { StockResearchContext } from './useStockResearchState';

const ResearchDeepDiagnostics = lazy(() => import('./ResearchDeepDiagnostics'));

export { signedClass, type ResearchSettlementBatchProgress };

export interface ResearchComparisonPanelProps {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  filters: ResearchFilterState;
  chainNodes: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  selectedEventId: string;
  onSelect: (eventId: string) => void;
}

export function ResearchComparisonPanel(props: ResearchComparisonPanelProps) {
  return (
    <Suspense fallback={<div className="panel text-xs">正在加载横向比较矩阵…</div>}>
      <ResearchDeepDiagnostics
        events={props.events}
        domains={props.domains}
        comparison={props.comparison}
        domainComparison={props.domainComparison}
        recognitionComparison={props.recognitionComparison}
        matrix={props.matrix}
        eventComparison={props.eventComparison}
        stability={props.stability}
        filters={props.filters}
        chainNodes={props.chainNodes}
        onChangeFilters={props.onChangeFilters}
        onSelectEvent={props.onSelect}
        defaultOpenIds={['cross-comparison-matrix', 'stability-and-cost-sensitivity']}
      />
    </Suspense>
  );
}

export interface ResearchSampleReadinessPanelProps {
  readiness: ResearchSampleReadiness | null;
  domains: DomainListItem[];
  events: ResearchEventSummary[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onSelectEvent: (eventId: string) => void;
  onOpenDomain: (domainId: string) => void;
  onBatchSettle: (eventIds: string[]) => void;
  batchSettlementProgress: ResearchSettlementBatchProgress | null;
  settlementLoading: boolean;
}

export function ResearchSampleReadinessPanel(props: ResearchSampleReadinessPanelProps) {
  return (
    <Suspense fallback={<div className="panel text-xs">正在加载样本就绪度诊断…</div>}>
      <ResearchDeepDiagnostics
        readiness={props.readiness}
        readinessLoading={props.loading}
        readinessError={props.error}
        onRefreshReadiness={props.onRefresh}
        events={props.events}
        domains={props.domains}
        comparison={null}
        domainComparison={null}
        recognitionComparison={null}
        matrix={null}
        eventComparison={null}
        stability={null}
        filters={{
          domainId: '',
          themeId: '',
          actionLabel: '',
          snapshotDate: '',
          chainNodeId: '',
          recognitionMode: '',
          decisionChainStatus: '',
          startDate: '',
          endDate: '',
          asOfDate: '',
          horizonDays: 5,
        }}
        onChangeFilters={() => undefined}
        onSelectEvent={props.onSelectEvent}
        defaultOpenIds={['sample-readiness']}
      />
    </Suspense>
  );
}

export interface ResearchPanelProps {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  readiness?: ResearchSampleReadiness | null;
  readinessLoading?: boolean;
  readinessError?: string | null;
  onRefreshReadiness?: () => void;
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  filters: ResearchFilterState;
  chainNodes: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  selectedEventId: string;
  detail: ResearchEventDetail | null;
  explanation: ResearchEventExplanation | null;
  reviewSummary: ResearchReviewSummary | null;
  reviewSummaryLoading: boolean;
  reviewSummaryError: string | null;
  similarCases: ResearchSimilarCasesData | null;
  similarCasesLoading: boolean;
  similarCasesError: string | null;
  observationPoints: ResearchObservationPointsData | null;
  observationPointsLoading: boolean;
  observationPointsError: string | null;
  projectChain: ResearchProjectChain | null;
  projectChainLoading: boolean;
  projectChainError: string | null;
  explanationLoading: boolean;
  explanationError: string | null;
  aiReport: ResearchEventAiReport | null;
  aiReportLoading: boolean;
  aiReportError: string | null;
  aiReportGenerating: boolean;
  onGenerateAiReport: (confirmPaidLlm: boolean) => void;
  aiReportFeedbackSaving: boolean;
  aiReportFeedbackError: string | null;
  onSubmitAiReportFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
  signalCohorts: TradeSignalReviewCohort[];
  loading: boolean;
  error: string | null;
  onSelect: (eventId: string) => void;
  onRefresh: () => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onSettle: (eventId: string) => void;
  onBatchSettle?: (eventIds: string[]) => void;
  batchSettlementProgress?: ResearchSettlementBatchProgress | null;
  settlementLoading: boolean;
  settlementError: string | null;
  showComparison: boolean;
}

export function ResearchPanel(props: ResearchPanelProps) {
  return (
    <ResearchEventLedger
      events={props.events}
      domains={props.domains}
      readiness={props.readiness}
      readinessLoading={props.readinessLoading}
      readinessError={props.readinessError}
      onRefreshReadiness={props.onRefreshReadiness}
      comparison={props.comparison}
      domainComparison={props.domainComparison}
      recognitionComparison={props.recognitionComparison}
      matrix={props.matrix}
      eventComparison={props.eventComparison}
      stability={props.stability}
      similarCases={props.similarCases}
      observationPoints={props.observationPoints}
      filters={props.filters}
      chainNodes={props.chainNodes}
      onChangeFilters={props.onChangeFilters}
      selectedEventId={props.selectedEventId}
      detail={props.detail}
      explanation={props.explanation}
      explanationLoading={props.explanationLoading}
      explanationError={props.explanationError}
      reviewSummary={props.reviewSummary}
      aiReport={props.aiReport}
      aiReportLoading={props.aiReportLoading}
      aiReportError={props.aiReportError}
      aiReportGenerating={props.aiReportGenerating}
      onGenerateAiReport={props.onGenerateAiReport}
      aiReportFeedbackSaving={props.aiReportFeedbackSaving}
      aiReportFeedbackError={props.aiReportFeedbackError}
      onSubmitAiReportFeedback={props.onSubmitAiReportFeedback}
      loading={props.loading}
      error={props.error}
      onSelect={props.onSelect}
      onRefresh={props.onRefresh}
      onPickStock={props.onPickStock}
      onSettle={props.onSettle}
      onBatchSettle={props.onBatchSettle}
      batchSettlementProgress={props.batchSettlementProgress}
      settlementLoading={props.settlementLoading}
      settlementError={props.settlementError}
    />
  );
}
