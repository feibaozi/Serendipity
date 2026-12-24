import { lazy, Suspense, useEffect, useState } from 'react';
import {
  fetchResearchComparison,
  fetchResearchComparisonMatrix,
  fetchResearchDomainComparison,
  fetchResearchEvent,
  fetchResearchEventAiReport,
  fetchResearchEventChain,
  fetchResearchEventComparison,
  fetchResearchEventExplanation,
  fetchResearchEvents,
  fetchResearchObservationPoints,
  fetchResearchRecognitionComparison,
  fetchResearchReviewSummary,
  fetchResearchSampleReadiness,
  fetchResearchSimilarCases,
  fetchResearchStabilitySummary,
  fetchTradeSignalReviewCohorts,
  fetchTradeSignalReviewSummary,
  generateResearchEventAiReport,
  settleResearchEvent as settleResearchEventReturns,
  submitResearchEventAiReportFeedback,
  type ResearchComparisonData,
  type ResearchComparisonMatrixData,
  type ResearchDomainComparisonData,
  type ResearchEventAiReport,
  type ResearchEventComparisonData,
  type ResearchEventDetail,
  type ResearchEventExplanation,
  type ResearchEventSummary,
  type ResearchObservationPointsData,
  type ResearchProjectChain,
  type ResearchRecognitionComparisonData,
  type ResearchReviewSummary,
  type ResearchSampleReadiness,
  type ResearchSimilarCasesData,
  type ResearchStabilitySummary,
  type TradeSignalReviewCohort,
  type TradeSignalReviewCohortData,
  type TradeSignalSummaryData,
} from '../../api/client';
import {
  researchEventIdFromUrl,
  todayDateValue,
  type ResearchFilterState,
  type ViewKey,
} from '../shell/navigation';
import { ResearchPage, type ResearchPageContext } from './ResearchPage';
import {
  ResearchComparisonPanel,
  ResearchPanel,
  ResearchSampleReadinessPanel,
  type ResearchSettlementBatchProgress,
} from './ResearchTrackingPanels';
import { StockPanel, TradeSignalSummaryPanel } from './StockPanel';

const StockCompareWorkbench = lazy(() => import('./StockCompareWorkbench'));

export function useResearchTrackingState({
  view,
  selectedDomain,
  researchFilters,
  onGlobalError,
}: {
  view: ViewKey;
  selectedDomain: string;
  researchFilters: ResearchFilterState;
  onGlobalError: (msg: string | null) => void;
}) {
  const [researchEvents, setResearchEvents] = useState<ResearchEventSummary[]>([]);
  const [selectedResearchEvent, setSelectedResearchEvent] = useState(() => researchEventIdFromUrl());
  const [researchDetail, setResearchDetail] = useState<ResearchEventDetail | null>(null);
  const [researchProjectChain, setResearchProjectChain] = useState<ResearchProjectChain | null>(null);
  const [researchProjectChainLoading, setResearchProjectChainLoading] = useState(false);
  const [researchProjectChainError, setResearchProjectChainError] = useState<string | null>(null);
  const [researchExplanation, setResearchExplanation] = useState<ResearchEventExplanation | null>(null);
  const [researchReviewSummary, setResearchReviewSummary] = useState<ResearchReviewSummary | null>(null);
  const [researchReviewSummaryLoading, setResearchReviewSummaryLoading] = useState(false);
  const [researchReviewSummaryError, setResearchReviewSummaryError] = useState<string | null>(null);
  const [researchSimilarCases, setResearchSimilarCases] = useState<ResearchSimilarCasesData | null>(null);
  const [researchSimilarCasesLoading, setResearchSimilarCasesLoading] = useState(false);
  const [researchSimilarCasesError, setResearchSimilarCasesError] = useState<string | null>(null);
  const [researchObservationPoints, setResearchObservationPoints] = useState<ResearchObservationPointsData | null>(null);
  const [researchObservationPointsLoading, setResearchObservationPointsLoading] = useState(false);
  const [researchObservationPointsError, setResearchObservationPointsError] = useState<string | null>(null);
  const [researchExplanationLoading, setResearchExplanationLoading] = useState(false);
  const [researchExplanationError, setResearchExplanationError] = useState<string | null>(null);
  const [researchAiReport, setResearchAiReport] = useState<ResearchEventAiReport | null>(null);
  const [researchAiReportLoading, setResearchAiReportLoading] = useState(false);
  const [researchAiReportError, setResearchAiReportError] = useState<string | null>(null);
  const [researchAiReportGenerating, setResearchAiReportGenerating] = useState(false);
  const [researchAiReportFeedbackSaving, setResearchAiReportFeedbackSaving] = useState(false);
  const [researchAiReportFeedbackError, setResearchAiReportFeedbackError] = useState<string | null>(null);
  const [researchSampleReadiness, setResearchSampleReadiness] = useState<ResearchSampleReadiness | null>(null);
  const [researchSampleReadinessLoading, setResearchSampleReadinessLoading] = useState(false);
  const [researchSampleReadinessError, setResearchSampleReadinessError] = useState<string | null>(null);
  const [researchLoading, setResearchLoading] = useState(false);
  const [researchError, setResearchError] = useState<string | null>(null);
  const [researchComparison, setResearchComparison] = useState<ResearchComparisonData | null>(null);
  const [researchDomainComparison, setResearchDomainComparison] = useState<ResearchDomainComparisonData | null>(null);
  const [researchRecognitionComparison, setResearchRecognitionComparison] = useState<ResearchRecognitionComparisonData | null>(null);
  const [researchComparisonMatrix, setResearchComparisonMatrix] = useState<ResearchComparisonMatrixData | null>(null);
  const [researchEventComparison, setResearchEventComparison] = useState<ResearchEventComparisonData | null>(null);
  const [researchStability, setResearchStability] = useState<ResearchStabilitySummary | null>(null);
  const [tradeSignalSummary, setTradeSignalSummary] = useState<TradeSignalSummaryData | null>(null);
  const [tradeSignalCohorts, setTradeSignalCohorts] = useState<TradeSignalReviewCohortData | null>(null);
  const [tradeSignalLinkCohorts, setTradeSignalLinkCohorts] = useState<TradeSignalReviewCohort[]>([]);
  const [researchSaving, setResearchSaving] = useState(false);
  const [researchSettlementLoading, setResearchSettlementLoading] = useState(false);
  const [researchSettlementError, setResearchSettlementError] = useState<string | null>(null);
  const [researchSettlementBatchProgress, setResearchSettlementBatchProgress] = useState<ResearchSettlementBatchProgress | null>(null);
  const [researchEventDate, setResearchEventDate] = useState(todayDateValue());

  function refreshTradeSignalLinkCohorts() {
    fetchTradeSignalReviewCohorts()
      .then((result) => setTradeSignalLinkCohorts(result.data?.cohorts ?? []))
      .catch(() => setTradeSignalLinkCohorts([]));
  }

  function refreshResearchSampleReadiness() {
    setResearchSampleReadinessLoading(true);
    setResearchSampleReadinessError(null);
    fetchResearchSampleReadiness()
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取研究样本准入状态失败');
        setResearchSampleReadiness(result.data);
      })
      .catch((err: Error) => setResearchSampleReadinessError(err.message))
      .finally(() => setResearchSampleReadinessLoading(false));
  }

  function loadResearchEvents(selectLatest = false) {
    setResearchLoading(true);
    setResearchError(null);
    fetchResearchEvents(100)
      .then((result) => {
        const rows = result.data?.events ?? [];
        setResearchEvents(rows);
        if (selectLatest && rows[0]?.research_event_id) {
          setSelectedResearchEvent(rows[0].research_event_id);
        } else if (
          (!selectedResearchEvent || !rows.some((row) => row.research_event_id === selectedResearchEvent)) &&
          rows[0]?.research_event_id
        ) {
          setSelectedResearchEvent(rows[0].research_event_id);
        }
        refreshResearchSampleReadiness();
      })
      .catch((err: Error) => setResearchError(err.message))
      .finally(() => setResearchLoading(false));
  }

  function selectResearchEvent(researchEventId: string) {
    setSelectedResearchEvent(researchEventId);
    window.requestAnimationFrame(() => {
      document.getElementById('research-detail-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  function settleResearchEvent(researchEventId: string) {
    if (!researchEventId || researchSettlementLoading) return;
    setResearchSettlementLoading(true);
    setResearchSettlementError(null);
    settleResearchEventReturns(researchEventId, [5, 10, 20])
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '收益结算失败');
        setResearchDetail({
          event: result.data.event,
          basket: result.data.basket,
          returns: result.data.returns,
        });
        return Promise.all([
          fetchResearchEventExplanation(researchEventId),
          fetchResearchReviewSummary(researchEventId),
        ]).then(([explanationResult, summaryResult]) => {
          setResearchExplanation(explanationResult.data);
          setResearchReviewSummary(summaryResult.data);
          setResearchSimilarCasesLoading(true);
          setResearchSimilarCasesError(null);
          fetchResearchSimilarCases(researchEventId, 5)
            .then((similarResult) => {
              if (!similarResult.ok || !similarResult.data) throw new Error(similarResult.error || '读取历史相似案例失败');
              setResearchSimilarCases(similarResult.data);
            })
            .catch((err: Error) => setResearchSimilarCasesError(err.message))
            .finally(() => setResearchSimilarCasesLoading(false));
          setResearchObservationPointsLoading(true);
          setResearchObservationPointsError(null);
          fetchResearchObservationPoints(researchEventId, 5)
            .then((observationResult) => {
              if (!observationResult.ok || !observationResult.data) throw new Error(observationResult.error || '读取规则化观察点失败');
              setResearchObservationPoints(observationResult.data);
            })
            .catch((err: Error) => setResearchObservationPointsError(err.message))
            .finally(() => setResearchObservationPointsLoading(false));
          loadResearchEvents(false);
          refreshResearchSampleReadiness();
        });
      })
      .catch((err: Error) => setResearchSettlementError(err.message))
      .finally(() => setResearchSettlementLoading(false));
  }

  function settleResearchEventsBatch(researchEventIds: string[]) {
    const eventIds = Array.from(new Set(researchEventIds.filter(Boolean)));
    if (!eventIds.length || researchSettlementLoading || researchSettlementBatchProgress?.running) return;
    if (
      !window.confirm(
        `将按当前已保存行情依次重新结算 ${eventIds.length} 条研究事件的 T+5、T+10、T+20。仍然不足的周期会保留为数据不足，确认继续吗？`,
      )
    ) {
      return;
    }
    setResearchSettlementLoading(true);
    setResearchSettlementError(null);
    setResearchSettlementBatchProgress({
      total: eventIds.length,
      completed: 0,
      settled: 0,
      stillIncomplete: 0,
      failed: 0,
      activeEventId: null,
      running: true,
    });
    (async () => {
      let firstError = '';
      for (const eventId of eventIds) {
        setResearchSettlementBatchProgress((previous) => (previous ? { ...previous, activeEventId: eventId } : previous));
        try {
          const result = await settleResearchEventReturns(eventId, [5, 10, 20]);
          if (!result.ok || !result.data) throw new Error(result.error || '收益结算失败');
          const fullySettled =
            result.data.returns.length === 3 && result.data.returns.every((row) => row.status === 'settled');
          setResearchSettlementBatchProgress((previous) =>
            previous
              ? {
                  ...previous,
                  completed: previous.completed + 1,
                  settled: previous.settled + (fullySettled ? 1 : 0),
                  stillIncomplete: previous.stillIncomplete + (fullySettled ? 0 : 1),
                }
              : previous,
          );
        } catch (err) {
          if (!firstError) firstError = err instanceof Error ? err.message : '收益结算失败';
          setResearchSettlementBatchProgress((previous) =>
            previous
              ? {
                  ...previous,
                  completed: previous.completed + 1,
                  failed: previous.failed + 1,
                }
              : previous,
          );
        }
      }
      return firstError;
    })()
      .then((firstError) => {
        if (firstError) setResearchSettlementError(`批量结算完成，但至少有一条请求失败：${firstError}`);
        loadResearchEvents(false);
        if (selectedResearchEvent && eventIds.includes(selectedResearchEvent)) {
          Promise.all([
            fetchResearchEvent(selectedResearchEvent),
            fetchResearchEventExplanation(selectedResearchEvent),
            fetchResearchReviewSummary(selectedResearchEvent),
          ]).then(([detailResult, explanationResult, summaryResult]) => {
            setResearchDetail(detailResult.data);
            setResearchExplanation(explanationResult.data);
            if (summaryResult.ok && summaryResult.data) setResearchReviewSummary(summaryResult.data);
          });
        }
      })
      .catch((err: Error) => setResearchSettlementError(`批量结算完成，但至少有一条请求失败：${err.message}`))
      .finally(() => {
        setResearchSettlementLoading(false);
        setResearchSettlementBatchProgress((previous) =>
          previous ? { ...previous, activeEventId: null, running: false } : previous,
        );
      });
  }

  function generateResearchEventReport(confirmPaidLlm = false) {
    if (!selectedResearchEvent || researchAiReportGenerating) return;
    if (!confirmPaidLlm) {
      setResearchAiReportError('请先勾选付费 LLM 确认门禁（confirm_paid_llm=true）后再生成复盘报告。');
      return;
    }
    setResearchAiReportGenerating(true);
    setResearchAiReportError(null);
    generateResearchEventAiReport(selectedResearchEvent, { confirmPaidLlm: true })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '研究事件复盘报告生成失败');
        setResearchAiReport(result.data);
      })
      .catch((err: Error) => setResearchAiReportError(err.message))
      .finally(() => setResearchAiReportGenerating(false));
  }

  function submitResearchEventReportFeedback(rating: 'helpful' | 'needs_revision', comment: string) {
    if (!selectedResearchEvent || !researchAiReport || researchAiReportFeedbackSaving) return;
    setResearchAiReportFeedbackSaving(true);
    setResearchAiReportFeedbackError(null);
    submitResearchEventAiReportFeedback(selectedResearchEvent, {
      reportId: researchAiReport.report_id,
      rating,
      comment,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '报告反馈提交失败');
        setResearchAiReport((previous) => (previous ? { ...previous, feedback: result.data } : previous));
      })
      .catch((err: Error) => setResearchAiReportFeedbackError(err.message))
      .finally(() => setResearchAiReportFeedbackSaving(false));
  }

  useEffect(() => {
    let active = true;
    fetchResearchEvents(100)
      .then((result) => {
        if (!active) return;
        const rows = result.data?.events ?? [];
        setResearchEvents(rows);
        if (rows[0]?.research_event_id) setSelectedResearchEvent(rows[0].research_event_id);
      })
      .catch((err: Error) => {
        if (active) onGlobalError(err.message);
      });
    refreshResearchSampleReadiness();
    refreshTradeSignalLinkCohorts();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (view === 'research' && selectedResearchEvent) {
      url.searchParams.set('research_event_id', selectedResearchEvent);
    } else {
      url.searchParams.delete('research_event_id');
    }
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
  }, [view, selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchDetail(null);
      setResearchProjectChain(null);
      setResearchProjectChainError(null);
      setResearchExplanation(null);
      setResearchReviewSummary(null);
      setResearchReviewSummaryError(null);
      setResearchAiReport(null);
      setResearchAiReportFeedbackError(null);
      return;
    }
    setResearchLoading(true);
    setResearchError(null);
    fetchResearchEvent(selectedResearchEvent)
      .then((result) => setResearchDetail(result.data))
      .catch((err: Error) => setResearchError(err.message))
      .finally(() => setResearchLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchProjectChain(null);
      setResearchProjectChainError(null);
      return;
    }
    let active = true;
    setResearchProjectChainLoading(true);
    setResearchProjectChainError(null);
    fetchResearchEventChain(selectedResearchEvent)
      .then((result) => {
        if (!active) return;
        if (!result.ok || !result.data) throw new Error(result.error || '读取研究项目产业链失败');
        setResearchProjectChain(result.data);
      })
      .catch((err: Error) => {
        if (active) {
          setResearchProjectChain(null);
          setResearchProjectChainError(err.message);
        }
      })
      .finally(() => {
        if (active) setResearchProjectChainLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchExplanation(null);
      setResearchExplanationError(null);
      return;
    }
    setResearchExplanationLoading(true);
    setResearchExplanationError(null);
    fetchResearchEventExplanation(selectedResearchEvent)
      .then((result) => setResearchExplanation(result.data))
      .catch((err: Error) => setResearchExplanationError(err.message))
      .finally(() => setResearchExplanationLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchReviewSummary(null);
      setResearchReviewSummaryError(null);
      return;
    }
    setResearchReviewSummaryLoading(true);
    setResearchReviewSummaryError(null);
    fetchResearchReviewSummary(selectedResearchEvent)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取统一复盘结论失败');
        setResearchReviewSummary(result.data);
      })
      .catch((err: Error) => setResearchReviewSummaryError(err.message))
      .finally(() => setResearchReviewSummaryLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchSimilarCases(null);
      setResearchSimilarCasesError(null);
      return;
    }
    setResearchSimilarCasesLoading(true);
    setResearchSimilarCasesError(null);
    fetchResearchSimilarCases(selectedResearchEvent, 5)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取历史相似案例失败');
        setResearchSimilarCases(result.data);
      })
      .catch((err: Error) => setResearchSimilarCasesError(err.message))
      .finally(() => setResearchSimilarCasesLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchObservationPoints(null);
      setResearchObservationPointsError(null);
      return;
    }
    setResearchObservationPointsLoading(true);
    setResearchObservationPointsError(null);
    fetchResearchObservationPoints(selectedResearchEvent, 5)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取规则化观察点失败');
        setResearchObservationPoints(result.data);
      })
      .catch((err: Error) => setResearchObservationPointsError(err.message))
      .finally(() => setResearchObservationPointsLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchAiReport(null);
      setResearchAiReportError(null);
      return;
    }
    let active = true;
    setResearchAiReportLoading(true);
    setResearchAiReportError(null);
    setResearchAiReportFeedbackError(null);
    fetchResearchEventAiReport(selectedResearchEvent)
      .then((result) => {
        if (!active) return;
        if (!result.ok) throw new Error(result.error || '研究事件复盘报告加载失败');
        setResearchAiReport(result.data);
      })
      .catch((err: Error) => {
        if (active) setResearchAiReportError(err.message);
      })
      .finally(() => {
        if (active) setResearchAiReportLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedResearchEvent]);

  useEffect(() => {
    setTradeSignalSummary(null);
    setTradeSignalCohorts(null);
    setResearchComparison(null);
    setResearchDomainComparison(null);
    setResearchRecognitionComparison(null);
    setResearchComparisonMatrix(null);
    setResearchEventComparison(null);
    setResearchStability(null);
    const reviewFilters = {
      domainId:
        view === 'research'
          ? researchFilters.domainId || undefined
          : researchFilters.domainId || selectedDomain || undefined,
      themeId: researchFilters.themeId || undefined,
      actionLabel: researchFilters.actionLabel || undefined,
      snapshotDate: researchFilters.snapshotDate || undefined,
    };
    Promise.all([
      fetchTradeSignalReviewSummary(reviewFilters),
      fetchTradeSignalReviewCohorts(reviewFilters),
      fetchResearchComparison({ ...reviewFilters, horizonDays: researchFilters.horizonDays }),
      fetchResearchDomainComparison({
        themeId: reviewFilters.themeId,
        snapshotDate: reviewFilters.snapshotDate,
        horizonDays: researchFilters.horizonDays,
      }),
      fetchResearchRecognitionComparison({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        snapshotDate: reviewFilters.snapshotDate,
      }),
      fetchResearchComparisonMatrix(reviewFilters),
      fetchResearchEventComparison({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        actionLabel: reviewFilters.actionLabel,
        chainNodeId: researchFilters.chainNodeId || undefined,
        recognitionMode: researchFilters.recognitionMode || undefined,
        startDate: researchFilters.startDate || undefined,
        endDate: researchFilters.endDate || undefined,
      }),
      fetchResearchStabilitySummary({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        actionLabel: reviewFilters.actionLabel,
        chainNodeId: researchFilters.chainNodeId || undefined,
        recognitionMode: researchFilters.recognitionMode || undefined,
        decisionChainStatus: researchFilters.decisionChainStatus || undefined,
        startDate: researchFilters.startDate || undefined,
        endDate: researchFilters.endDate || undefined,
        asOfDate: researchFilters.asOfDate || undefined,
      }),
    ])
      .then(
        ([
          summaryResult,
          cohortResult,
          comparisonResult,
          domainComparisonResult,
          recognitionComparisonResult,
          comparisonMatrixResult,
          eventComparisonResult,
          stabilityResult,
        ]) => {
          setTradeSignalSummary(summaryResult.data);
          setTradeSignalCohorts(cohortResult.data);
          setResearchComparison(comparisonResult.data);
          setResearchDomainComparison(domainComparisonResult.data);
          setResearchRecognitionComparison(recognitionComparisonResult.data);
          setResearchComparisonMatrix(comparisonMatrixResult.data);
          setResearchEventComparison(eventComparisonResult.data);
          setResearchStability(stabilityResult.data);
        },
      )
      .catch(() => {
        setTradeSignalSummary(null);
        setTradeSignalCohorts(null);
        setResearchComparison(null);
        setResearchDomainComparison(null);
        setResearchRecognitionComparison(null);
        setResearchComparisonMatrix(null);
        setResearchEventComparison(null);
        setResearchStability(null);
      });
  }, [
    view,
    selectedDomain,
    researchFilters.domainId,
    researchFilters.themeId,
    researchFilters.actionLabel,
    researchFilters.snapshotDate,
    researchFilters.chainNodeId,
    researchFilters.recognitionMode,
    researchFilters.decisionChainStatus,
    researchFilters.startDate,
    researchFilters.endDate,
    researchFilters.asOfDate,
    researchFilters.horizonDays,
  ]);

  return {
    researchEvents,
    setResearchEvents,
    selectedResearchEvent,
    setSelectedResearchEvent,
    researchDetail,
    setResearchDetail,
    researchProjectChain,
    researchProjectChainLoading,
    researchProjectChainError,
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
    researchExplanationLoading,
    researchExplanationError,
    researchAiReport,
    researchAiReportLoading,
    researchAiReportError,
    researchAiReportGenerating,
    researchAiReportFeedbackSaving,
    researchAiReportFeedbackError,
    researchSampleReadiness,
    researchSampleReadinessLoading,
    researchSampleReadinessError,
    researchLoading,
    researchError,
    researchComparison,
    researchDomainComparison,
    researchRecognitionComparison,
    researchComparisonMatrix,
    researchEventComparison,
    researchStability,
    tradeSignalSummary,
    tradeSignalCohorts,
    tradeSignalLinkCohorts,
    researchSaving,
    setResearchSaving,
    researchSettlementLoading,
    researchSettlementError,
    researchSettlementBatchProgress,
    researchEventDate,
    setResearchEventDate,
    refreshTradeSignalLinkCohorts,
    refreshResearchSampleReadiness,
    loadResearchEvents,
    selectResearchEvent,
    settleResearchEvent,
    settleResearchEventsBatch,
    generateResearchEventReport,
    submitResearchEventReportFeedback,
  };
}

export function StockResearchView({ context }: { context: ResearchPageContext }) {
  if (context.section === 'compare') {
    return (
      <Suspense fallback={<div className="data-state">正在按需加载多股同屏对比工作台…</div>}>
        <StockCompareWorkbench
          initialCompareState={context.compareContext}
          onPickStock={context.pickStock}
        />
      </Suspense>
    );
  }
  return (
    <ResearchPage
      components={{
        ResearchSampleReadinessPanel,
        TradeSignalSummaryPanel,
        ResearchComparisonPanel,
        ResearchPanel,
        StockPanel,
      }}
      context={context}
    />
  );
}
