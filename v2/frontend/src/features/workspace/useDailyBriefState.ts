import { useEffect, useRef, useState } from 'react';
import {
  fetchDailyBriefComment,
  fetchDailyResearchBrief,
  fetchThemeResearchPreview,
  generateDailyBriefComment as generateDailyBriefCommentApi,
  type DailyBriefComment,
  type DailyResearchBrief,
  type ResearchEventPreview,
} from '../../api/client';

type UseDailyBriefStateParams = {
  selectedDomain: string;
  researchEventTimeFromDate: (tradeDate: string) => string | undefined;
};

export function useDailyBriefState({
  selectedDomain,
  researchEventTimeFromDate,
}: UseDailyBriefStateParams) {
  const [dailyBrief, setDailyBrief] = useState<DailyResearchBrief | null>(null);
  const dailyBriefRequestSeq = useRef(0);
  const dailyBriefCommentRequestSeq = useRef(0);
  const dailyBriefPreviewRequestSeq = useRef(0);
  const [dailyBriefDate, setDailyBriefDate] = useState('');
  const [dailyBriefLoading, setDailyBriefLoading] = useState(false);
  const [dailyBriefError, setDailyBriefError] = useState<string | null>(null);
  const [dailyBriefComment, setDailyBriefComment] = useState<DailyBriefComment | null>(null);
  const [dailyBriefCommentLoading, setDailyBriefCommentLoading] = useState(false);
  const [dailyBriefCommentError, setDailyBriefCommentError] = useState<string | null>(null);
  const [dailyBriefResearchPreview, setDailyBriefResearchPreview] = useState<ResearchEventPreview | null>(null);
  const [dailyBriefResearchPreviewLoading, setDailyBriefResearchPreviewLoading] = useState(false);
  const [dailyBriefResearchPreviewError, setDailyBriefResearchPreviewError] = useState<string | null>(null);

  function loadDailyBrief(tradeDate?: string, options: { keepPrevious?: boolean } = {}) {
    const requestSeq = ++dailyBriefRequestSeq.current;
    const commentRequestSeq = ++dailyBriefCommentRequestSeq.current;
    dailyBriefPreviewRequestSeq.current++;
    const requestedTradeDate = (tradeDate ?? dailyBriefDate).trim() || undefined;
    if (!options.keepPrevious) {
      setDailyBrief(null);
    }
    setDailyBriefCommentLoading(false);
    setDailyBriefResearchPreviewLoading(false);
    setDailyBriefResearchPreview(null);
    setDailyBriefResearchPreviewError(null);
    setDailyBriefComment(null);
    setDailyBriefCommentError(null);
    setDailyBriefLoading(true);
    setDailyBriefError(null);
    fetchDailyResearchBrief({
      tradeDate: requestedTradeDate,
      domainId: selectedDomain || undefined,
      limit: 8,
    })
      .then((result) => {
        if (requestSeq !== dailyBriefRequestSeq.current) return;
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取每日投研简报失败');
        }
        setDailyBrief(result.data);
        if (!requestedTradeDate) {
          setDailyBriefDate(result.data.trade_date);
        }
        fetchDailyBriefComment({
          tradeDate: result.data.trade_date,
          domainId: result.data.domain_id || selectedDomain || undefined,
        })
          .then((commentResult) => {
            if (commentRequestSeq !== dailyBriefCommentRequestSeq.current) return;
            if (!commentResult.ok) {
              setDailyBriefCommentError(commentResult.error || '读取已保存的 AI 短评失败');
              return;
            }
            setDailyBriefComment(commentResult.data || null);
          })
          .catch((err: Error) => {
            if (commentRequestSeq === dailyBriefCommentRequestSeq.current) {
              setDailyBriefCommentError(err.message);
            }
          });
      })
      .catch((err: Error) => {
        if (requestSeq === dailyBriefRequestSeq.current) setDailyBriefError(err.message);
      })
      .finally(() => {
        if (requestSeq === dailyBriefRequestSeq.current) setDailyBriefLoading(false);
      });
  }

  function refreshDailyBrief() {
    loadDailyBrief(dailyBriefDate || dailyBrief?.trade_date || undefined, { keepPrevious: true });
  }

  function selectDailyBriefDate(tradeDate: string) {
    if (!tradeDate) return;
    setDailyBriefDate(tradeDate);
    loadDailyBrief(tradeDate, { keepPrevious: true });
  }

  function generateDailyBriefComment() {
    if (!dailyBrief || dailyBriefCommentLoading) return;
    if (!window.confirm('确认消耗少量付费 LLM 额度，基于当前简报事实生成 AI 辅助短评？')) {
      return;
    }
    const requestSeq = ++dailyBriefCommentRequestSeq.current;
    setDailyBriefCommentLoading(true);
    setDailyBriefCommentError(null);
    generateDailyBriefCommentApi({
      tradeDate: dailyBrief.trade_date,
      domainId: dailyBrief.domain_id || selectedDomain || undefined,
      limit: 8,
      confirmPaidLlm: true,
    })
      .then((result) => {
        if (requestSeq !== dailyBriefCommentRequestSeq.current) return;
        if (!result.ok || !result.data) {
          throw new Error(result.error || '生成每日简报 AI 短评失败');
        }
        setDailyBriefComment(result.data);
      })
      .catch((err: Error) => {
        if (requestSeq !== dailyBriefCommentRequestSeq.current) return;
        setDailyBriefComment(null);
        setDailyBriefCommentError(err.message);
      })
      .finally(() => {
        if (requestSeq === dailyBriefCommentRequestSeq.current) setDailyBriefCommentLoading(false);
      });
  }

  function previewResearchFromDailyBrief() {
    const brief = dailyBrief;
    if (!brief) return;
    const theme = brief.domain.top_themes[0];
    const domainId = theme?.domain_id || brief.domain_id || selectedDomain;
    if (!domainId || !theme?.theme_id || dailyBriefResearchPreviewLoading) return;
    const requestSeq = ++dailyBriefPreviewRequestSeq.current;
    setDailyBriefResearchPreviewLoading(true);
    setDailyBriefResearchPreviewError(null);
    fetchThemeResearchPreview(domainId, theme.theme_id, {
      stock_limit: 5,
      weight_mode: 'equal',
      event_time: researchEventTimeFromDate(brief.trade_date),
      benchmark_symbol: '000300.XSHG',
      benchmark_name: '沪深300',
      source_context: {
        source_type: 'daily_brief',
        entry_point: 'daily_research_brief',
        brief_date: brief.trade_date,
        verdict: brief.explanation?.verdict?.code || null,
        verdict_label: brief.explanation?.verdict?.label || null,
        theme_score: theme.total_score,
        theme_stage: theme.stage_label || null,
        signal_count: brief.domain.signal_count,
      },
    })
      .then((result) => {
        if (requestSeq !== dailyBriefPreviewRequestSeq.current) return;
        if (!result.ok || !result.data) throw new Error(result.error || '读取研究篮子预览失败');
        setDailyBriefResearchPreview(result.data);
      })
      .catch((err: Error) => {
        if (requestSeq !== dailyBriefPreviewRequestSeq.current) return;
        setDailyBriefResearchPreview(null);
        setDailyBriefResearchPreviewError(err.message);
      })
      .finally(() => {
        if (requestSeq === dailyBriefPreviewRequestSeq.current) setDailyBriefResearchPreviewLoading(false);
      });
  }

  useEffect(() => {
    loadDailyBrief();
    return () => {
      dailyBriefRequestSeq.current++;
      dailyBriefCommentRequestSeq.current++;
      dailyBriefPreviewRequestSeq.current++;
    };
  }, [selectedDomain]);

  return {
    dailyBrief,
    dailyBriefDate,
    dailyBriefLoading,
    dailyBriefError,
    setDailyBriefError,
    dailyBriefComment,
    dailyBriefCommentLoading,
    dailyBriefCommentError,
    dailyBriefResearchPreview,
    dailyBriefResearchPreviewLoading,
    dailyBriefResearchPreviewError,
    loadDailyBrief,
    refreshDailyBrief,
    selectDailyBriefDate,
    generateDailyBriefComment,
    previewResearchFromDailyBrief,
  };
}
