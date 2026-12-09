import { useEffect, useRef, useState } from 'react';
import {
  fetchStockEvaluation,
  fetchStockScoreEvidence,
  fetchStockTradeSignalReview,
  persistStockScoreEvidence,
  searchStockBasic,
  type ScoreEvidenceDetail,
  type StockAlphaData,
  type StockEvidenceData,
  type StockFactScoreData,
  type StockProfileData,
  type StockScoreData,
  type StockSearchItem,
  type TradeSignalData,
  type TradeSignalReviewData,
} from '../../api/client';

export type StockResearchContext = {
  domainId?: string;
  themeId?: string;
  snapshotDate?: string;
  actionLabel?: string;
  cohortKey?: string;
  contributionPctPoints?: number | null;
  forwardReturnPct?: number | null;
};

type UseStockResearchStateParams = {
  selectedDomain: string;
  universeScopeId: string;
  initialContext: StockResearchContext | null;
  todayDateValue: () => string;
  onStockLoadingChange: (loading: boolean) => void;
  onGlobalError: (message: string | null) => void;
};

export function useStockResearchState({
  selectedDomain,
  universeScopeId,
  initialContext,
  todayDateValue,
  onStockLoadingChange,
  onGlobalError,
}: UseStockResearchStateParams) {
  const [stockSymbol, setStockSymbol] = useState('');
  const [stockSelectedCode, setStockSelectedCode] = useState('');
  const [stockSearchCandidates, setStockSearchCandidates] = useState<StockSearchItem[]>([]);
  const [stockSearchLoading, setStockSearchLoading] = useState(false);
  const [stockSearchError, setStockSearchError] = useState<string | null>(null);
  const [stockError, setStockError] = useState<string | null>(null);
  const stockSearchRequestSeq = useRef(0);
  const stockRequestSeq = useRef(0);
  const [stockProfile, setStockProfile] = useState<StockProfileData | null>(null);
  const [stockChainNodeId, setStockChainNodeId] = useState('');
  const [stockNodeOptions, setStockNodeOptions] = useState<Array<{ node_id: string; name: string }>>([]);
  const [stockScore, setStockScore] = useState<StockScoreData | null>(null);
  const [stockFactScore, setStockFactScore] = useState<StockFactScoreData | null>(null);
  const [stockAlphaScore, setStockAlphaScore] = useState<StockAlphaData | null>(null);
  const [stockTradeSignal, setStockTradeSignal] = useState<TradeSignalData | null>(null);
  const [stockTradeReview, setStockTradeReview] = useState<TradeSignalReviewData | null>(null);
  const [stockResearchContext, setStockResearchContext] = useState<StockResearchContext | null>(initialContext);
  const [stockObservationDate, setStockObservationDate] = useState(
    () => initialContext?.snapshotDate || todayDateValue(),
  );
  const [stockEvidence, setStockEvidence] = useState<StockEvidenceData | null>(null);
  const [stockEvidenceDetail, setStockEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [evidenceSaving, setEvidenceSaving] = useState(false);

  function loadStock(
    symbol: string,
    domainIdOverride?: string,
    observationDateOverride?: string,
    chainNodeOverride?: string,
  ) {
    const requestSeq = ++stockRequestSeq.current;
    const normalizedSymbol = symbol.trim();
    const stockDomainId = domainIdOverride || selectedDomain || undefined;
    const effectiveObservationDate = observationDateOverride || stockResearchContext?.snapshotDate || stockObservationDate;
    onStockLoadingChange(Boolean(normalizedSymbol));
    setEvidenceSaving(false);
    setStockError(null);
    setStockProfile(null);
    setStockScore(null);
    setStockEvidence(null);
    setStockEvidenceDetail(null);
    setStockFactScore(null);
    setStockAlphaScore(null);
    setStockTradeSignal(null);
    setStockTradeReview(null);
    if (!normalizedSymbol) return;
    const asOf = new Date(
      Math.min(
        effectiveObservationDate ? new Date(`${effectiveObservationDate}T23:59:59+08:00`).getTime() : Date.now(),
        Date.now(),
      ),
    ).toISOString();
    const nodeId = chainNodeOverride ?? (stockAlphaScore?.context?.domain_id === stockDomainId ? stockChainNodeId : '');
    fetchStockEvaluation(normalizedSymbol, asOf, universeScopeId || undefined, stockDomainId, nodeId || undefined)
      .then(async (result) => {
        if (requestSeq !== stockRequestSeq.current) return;
        if (!result.ok || !result.data) throw new Error(result.error || '个股评价不可用');
        const data = result.data;
        const base = {
          profile: data.profile,
          universe_snapshot_id: data.context.universe_snapshot_id,
          scope_status: data.context.universe_snapshot_id ? 'resolved' : 'missing',
        };
        setStockProfile(data.profile);
        setStockNodeOptions(data.context.node_options);
        setStockChainNodeId(data.research_fit?.evaluation_context?.chain_node_id || '');
        const fact = data.fact_score ? { ...base, score: data.fact_score } : null;
        setStockScore(fact);
        setStockFactScore(fact ? { ...fact, fact_evidence: data.fact_evidence ?? null } : null);
        setStockAlphaScore(data.research_fit ? { ...base, context: data.context, score: data.research_fit } : null);
        setStockTradeSignal(data.signal ? { ...base, context: data.context, signal: data.signal } : null);
        if (data.quality.status === 'blocked') setStockError(data.quality.missing_inputs.join('、'));
        const context = data.fact_score?.evaluation_context;
        if (context) {
          const evidence = await fetchStockScoreEvidence(context);
          if (requestSeq === stockRequestSeq.current) setStockEvidenceDetail(evidence.ok ? evidence.data : null);
        }
        if (data.research_fit?.evaluation_context) {
          const scope = data.research_fit.evaluation_context;
          const review = await fetchStockTradeSignalReview(
            normalizedSymbol,
            scope.domain_id,
            scope.universe_snapshot_id,
            scope.analysis_cutoff,
            scope.chain_node_id,
          );
          if (requestSeq === stockRequestSeq.current) setStockTradeReview(review.ok ? review.data : null);
        }
      })
      .catch((err: Error) => {
        if (requestSeq === stockRequestSeq.current) setStockError(err.message);
      })
      .finally(() => {
        if (requestSeq === stockRequestSeq.current) onStockLoadingChange(false);
      });
  }

  function changeStockChainNode(value: string) {
    setStockChainNodeId(value);
    if (stockSelectedCode) loadStock(stockSelectedCode, undefined, stockObservationDate, value);
  }

  function changeStockInput(value: string) {
    stockRequestSeq.current++;
    stockSearchRequestSeq.current++;
    onStockLoadingChange(false);
    setStockSearchCandidates([]);
    setStockSearchLoading(false);
    setEvidenceSaving(false);
    setStockSymbol(value);
    setStockSelectedCode('');
    setStockSearchError(null);
    setStockError(null);
    setStockProfile(null);
    setStockScore(null);
    setStockFactScore(null);
    setStockAlphaScore(null);
    setStockTradeSignal(null);
    setStockTradeReview(null);
    setStockEvidence(null);
    setStockEvidenceDetail(null);
  }

  function changeStockObservationDate(value: string) {
    const nextObservationDate = value || todayDateValue();
    setStockObservationDate(nextObservationDate);
    if (stockSelectedCode && !stockResearchContext?.snapshotDate) {
      loadStock(stockSelectedCode, undefined, nextObservationDate);
    }
  }

  function saveStockEvidence() {
    const symbol = stockSymbol.trim();
    if (!symbol) return;
    const requestSeq = stockRequestSeq.current;
    setEvidenceSaving(true);
    onGlobalError(null);
    const context = stockFactScore?.score.evaluation_context;
    if (!context) {
      setEvidenceSaving(false);
      return;
    }
    persistStockScoreEvidence(symbol, context)
      .then((result) => {
        if (requestSeq !== stockRequestSeq.current) return;
        if (!result.ok || !result.data) throw new Error(result.error || '保存证据失败');
        setStockEvidence(result.data.evidence);
        setStockEvidenceDetail(result.data.evidence_detail);
      })
      .catch((err: Error) => {
        if (requestSeq === stockRequestSeq.current) onGlobalError(err.message);
      })
      .finally(() => {
        if (requestSeq === stockRequestSeq.current) setEvidenceSaving(false);
      });
  }

  useEffect(() => {
    const requestSeq = ++stockSearchRequestSeq.current;
    const query = stockSymbol.trim();
    setStockSearchCandidates([]);
    setStockSearchError(null);
    if (!query || query === stockSelectedCode) {
      setStockSearchCandidates([]);
      setStockSearchLoading(false);
      return;
    }
    const timer = window.setTimeout(() => {
      setStockSearchLoading(true);
      setStockSearchError(null);
      searchStockBasic(query, 12)
        .then((result) => {
          if (requestSeq !== stockSearchRequestSeq.current) return;
          if (!result.ok) throw new Error(result.error || '读取股票候选失败');
          setStockSearchCandidates(result.data?.items ?? []);
        })
        .catch((err: Error) => {
          if (requestSeq === stockSearchRequestSeq.current) {
            setStockSearchCandidates([]);
            setStockSearchError(err.message);
          }
        })
        .finally(() => {
          if (requestSeq === stockSearchRequestSeq.current) setStockSearchLoading(false);
        });
    }, 220);
    return () => {
      window.clearTimeout(timer);
      stockSearchRequestSeq.current++;
    };
  }, [stockSymbol, stockSelectedCode]);

  useEffect(() => {
    if (stockSelectedCode) loadStock(stockSelectedCode);
    return () => {
      stockRequestSeq.current++;
    };
  }, [universeScopeId, selectedDomain]);

  return {
    stockSymbol,
    setStockSymbol,
    stockSelectedCode,
    setStockSelectedCode,
    stockSearchCandidates,
    setStockSearchCandidates,
    stockSearchLoading,
    stockSearchError,
    setStockSearchError,
    stockError,
    setStockError,
    stockProfile,
    stockChainNodeId,
    stockNodeOptions,
    stockScore,
    stockFactScore,
    stockAlphaScore,
    stockTradeSignal,
    stockTradeReview,
    stockResearchContext,
    setStockResearchContext,
    stockObservationDate,
    setStockObservationDate,
    stockEvidence,
    stockEvidenceDetail,
    evidenceSaving,
    loadStock,
    changeStockChainNode,
    changeStockInput,
    changeStockObservationDate,
    saveStockEvidence,
  };
}
