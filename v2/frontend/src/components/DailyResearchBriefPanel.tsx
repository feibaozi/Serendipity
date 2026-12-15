import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Calendar, FileClock, FilePlus2, GitCompareArrows, ListChecks, MessageSquareText, RefreshCw, Sparkles, Target, Zap } from 'lucide-react';

import type {
  CausalHmmPulse,
  DailyBriefCatalyst,
  DailyBriefExplanationAction,
  DailyBriefOpportunity,
  DailyBriefOpportunityChange,
  DailyBriefTheme,
  DailyBriefThemeChange,
  DailyBriefComment,
  DailyResearchBrief,
  MarketEnvironmentData,
  ResearchEventPreview,
} from '../api/client';
import { DailyBriefTextEvidence } from './DailyBriefTextEvidence';
import { ThemeReviewContextPanel } from './ThemeReviewContextPanel';
import { SentimentGaugeCard } from './brief/SentimentGaugeCard';
import { BreadthDistributionCard } from './brief/BreadthDistributionCard';
import { TurnoverWatermarkCard } from './brief/TurnoverWatermarkCard';
import { FluidTabs, NumberTicker, ResearchActionBar, ShimmerButton, toast, type FluidTabOption } from './ui';


const actionLabels: Record<string, string> = {
  candidate: '候选',
  research: '深研',
  track: '跟踪',
  observe: '观察',
  avoid: '回避',
};

const statusLabels: Record<string, string> = {
  passed: '输入完整',
  partial: '部分可用',
  blocked: '存在阻断',
  missing: '无可用数据',
  unavailable: '暂不可用',
};

const directionLabels: Record<string, string> = {
  positive: '正向',
  neutral: '中性',
  negative: '负向',
  risk: '风险',
};

function score(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(1) : '-';
}

function count(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString('zh-CN') : '-';
}

function delta(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '-';
  return `${parsed > 0 ? '+' : ''}${parsed.toFixed(1)}`;
}

function percentage(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '-';
  return `${parsed > 0 ? '+' : ''}${parsed.toFixed(1)}%`;
}

function researchFeedbackClass(status?: string) {
  if (status === 'observed') return 'feedback-observed';
  if (status === 'partial') return 'feedback-partial';
  if (status === 'insufficient') return 'feedback-insufficient';
  return 'feedback-unavailable';
}

function researchFeedbackLine(theme: DailyBriefTheme) {
  const feedback = theme.research_feedback;
  if (!feedback || feedback.event_count === 0) {
    return `${feedback?.label || '暂无历史验证'} · 不使用当前数据补造`;
  }
  const horizonSummary = [5, 10, 20].map((horizon) => {
    const item = feedback.horizons[String(horizon)];
    if (!item) return `T+${horizon} 无记录`;
    if (item.average_excess_return_pct != null) {
      return `T+${horizon} 超额 ${percentage(item.average_excess_return_pct)}`;
    }
    return `T+${horizon} ${item.settled_event_count}/${item.event_count} 已结算`;
  });
  return `${feedback.label} · ${feedback.event_count} 个事件 · ${horizonSummary.join(' · ')}`;
}

function sourceType(metadata: Record<string, unknown>) {
  const context = metadata.source_context;
  if (context && typeof context === 'object' && !Array.isArray(context)) {
    const value = (context as Record<string, unknown>).source_type;
    if (value) return String(value);
  }
  return metadata.source_type ? String(metadata.source_type) : 'theme_push';
}

function evidenceValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

interface DailyResearchBriefPanelProps {
  brief: DailyResearchBrief | null;
  marketEnvironment?: MarketEnvironmentData | null;
  domainName: string;
  loading: boolean;
  error: string | null;
  comment: DailyBriefComment | null;
  commentLoading: boolean;
  commentError: string | null;
  researchSaving: boolean;
  researchPreview: ResearchEventPreview | null;
  researchPreviewLoading: boolean;
  researchPreviewError: string | null;
  tradeDate: string;
  onRefresh: () => void;
  onSelectTradeDate: (tradeDate: string) => void;
  onGenerateComment: () => void;
  onPickStock: (stockCode: string, context?: { domainId?: string; themeId?: string; snapshotDate?: string; actionLabel?: string }) => void;
  onOpenTheme: (theme: DailyBriefTheme | DailyBriefThemeChange) => void;
  onOpenChainNode: (item: DailyBriefOpportunity | DailyBriefOpportunityChange) => void;
  onOpenCatalyst: (event: DailyBriefCatalyst) => void;
  onOpenSignalReview: (filters: { domainId?: string; themeId?: string; actionLabel?: string; horizonDays?: number }) => void;
  onOpenExplanationAction: (action: DailyBriefExplanationAction) => void;
  onPreviewResearchFromBrief: () => void;
  onCreateResearchFromBrief: () => void;
  onOpenResearchEvent: (researchEventId: string, context?: { domainId?: string; themeId?: string; snapshotDate?: string }) => void;
  onOpenDiscovery?: () => void;
  onOpenAdmin?: () => void;
  onOpenNewsCenter?: () => void;
  publicEnvironmentSlot?: ReactNode;
  causalHmm?: CausalHmmPulse | null;
  indicesAndStylesSlot?: ReactNode;
  dualWingSlot?: ReactNode;
  headerExtraActions?: ReactNode;
  lowerWorkbenchSlot?: ReactNode;
}

function isIsoDate(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

export function DailyResearchBriefPanel({
  brief,
  marketEnvironment,
  domainName,
  loading,
  error,
  comment,
  commentLoading,
  commentError,
  researchSaving,
  researchPreview,
  researchPreviewLoading,
  researchPreviewError,
  tradeDate,
  onRefresh,
  onSelectTradeDate,
  onGenerateComment,
  onPickStock,
  onOpenTheme,
  onOpenChainNode,
  onOpenCatalyst,
  onOpenSignalReview,
  onOpenExplanationAction,
  onPreviewResearchFromBrief,
  onCreateResearchFromBrief,
  onOpenResearchEvent,
  onOpenDiscovery,
  onOpenAdmin,
  onOpenNewsCenter,
  publicEnvironmentSlot,
  causalHmm,
  indicesAndStylesSlot,
  dualWingSlot,
  headerExtraActions,
  lowerWorkbenchSlot,
}: DailyResearchBriefPanelProps) {
  const effectiveDate = tradeDate || brief?.trade_date || '';
  const [draftDate, setDraftDate] = useState(effectiveDate);
  const [isEditingDate, setIsEditingDate] = useState(false);
  const [showAllBoards, setShowAllBoards] = useState(false);
  const [lowerTab, setLowerTab] = useState<'themes' | 'sectors' | 'explanation' | 'public_env'>('themes');
  const debounceTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!isEditingDate) {
      setDraftDate(effectiveDate);
    }
  }, [effectiveDate, isEditingDate]);

  useEffect(() => () => {
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
    }
  }, []);

  function clearDateTimer() {
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
      debounceTimerRef.current = null;
    }
  }

  function commitDate(nextValue: string) {
    clearDateTimer();
    const clean = nextValue.trim();
    if (!isIsoDate(clean)) return;
    if (clean === effectiveDate && brief) return;
    onSelectTradeDate(clean);
  }

  const environment = brief?.market.environment;
  const breadth = brief?.market.breadth;
  const domain = brief?.domain;
  const comparison = brief?.comparison;
  const envHistory = marketEnvironment?.history ?? [];

  const matchedEnvHistory = useMemo(
    () => envHistory.find((item) => item.trade_date === (brief?.trade_date || effectiveDate)) ?? null,
    [envHistory, brief?.trade_date, effectiveDate],
  );

  const quickDateOptions = useMemo<Array<FluidTabOption<string>>>(() => {
    const candidates: Array<{ date: string; score?: number | null; regime?: string }> = [];
    const seen = new Set<string>();
    const pushDate = (d?: string | null, s?: number | null, r?: string) => {
      const clean = (d || '').trim().slice(0, 10);
      if (!isIsoDate(clean) || seen.has(clean)) return;
      seen.add(clean);
      candidates.push({ date: clean, score: s, regime: r });
    };

    const sortedHistory = [...envHistory]
      .filter((item) => isIsoDate(item.trade_date))
      .sort((a, b) => b.trade_date.localeCompare(a.trade_date));

    const maxWmDay = brief?.market.qdc_watermarks?.stock_daily?.source_max_day;
    if (maxWmDay) {
      const match = sortedHistory.find((item) => item.trade_date === maxWmDay);
      pushDate(maxWmDay, match?.total_score, match?.regime_label);
    }

    const recentSeries = [...(brief?.market.recent_breadth_series ?? [])].reverse();
    for (const row of recentSeries.slice(0, 4)) {
      const match = sortedHistory.find((item) => item.trade_date === row.trade_date);
      pushDate(row.trade_date, match?.total_score, match?.regime_label);
    }

    for (const item of sortedHistory.slice(0, 4)) {
      pushDate(item.trade_date, item.total_score, item.regime_label);
    }

    if (brief?.trade_date) {
      pushDate(brief.trade_date, brief.market.environment?.total_score, brief.market.environment?.regime_label);
    }
    if (comparison?.previous_trade_date) {
      const prevMatch = sortedHistory.find((item) => item.trade_date === comparison.previous_trade_date);
      pushDate(comparison.previous_trade_date, prevMatch?.total_score, prevMatch?.regime_label);
    }

    const topPresets = candidates.slice(0, 3);
    if (isIsoDate(effectiveDate) && !topPresets.some((item) => item.date === effectiveDate)) {
      topPresets.push({
        date: effectiveDate,
        score: brief?.trade_date === effectiveDate ? brief.market.environment?.total_score : undefined,
        regime: brief?.trade_date === effectiveDate ? brief.market.environment?.regime_label : undefined,
      });
    }

    return topPresets.map((item) => ({
      id: item.date,
      label: (
        <span className="tabular">
          {item.date}
          {item.score != null && Number.isFinite(Number(item.score))
            ? ` · ${Number(item.score).toFixed(1)}`
            : ''}
        </span>
      ),
      title: item.regime ? `${item.date}（${item.regime}）` : `切换至 ${item.date}`,
    }));
  }, [envHistory, brief?.market.qdc_watermarks?.stock_daily?.source_max_day, brief?.market.recent_breadth_series, brief?.trade_date, brief?.market.environment, comparison?.previous_trade_date, effectiveDate]);

  const themeUp = comparison?.theme_changes.score_up ?? [];
  const themeDown = comparison?.theme_changes.score_down ?? [];
  const stageChanged = comparison?.theme_changes.stage_changed ?? [];
  const signalUp = comparison?.signal_changes.upgraded ?? [];
  const signalNew = comparison?.signal_changes.new ?? [];
  const catalysts = comparison?.catalysts ?? [];
  const primarySignal = signalUp[0] ?? signalNew[0] ?? null;
  const reviewHint = brief?.review_hint;
  const explanation = brief?.explanation;
  const followUp = brief?.follow_up_observations;
  const topTheme = domain?.top_themes?.[0] ?? null;
  const topThemeReviewContext = topTheme && brief
    ? brief.theme_review_contexts?.[topTheme.theme_id]
    : null;
  const topResearchEvent = topTheme && brief
    ? brief.research_events.find((event) => (
      event.theme_id === topTheme.theme_id
      && event.event_time.slice(0, 10) === brief.trade_date
      && sourceType(event.metadata) === 'daily_brief'
    ))
    : null;
  return (
    <article className="panel daily-brief-panel space-y-5">
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <span className="daily-brief-kicker">DECISION BRIEF · QDC 统一双库驱动</span>
            <div className="panel-title mt-0.5 mb-1">
              <Target size={19} />
              <h2>每日投研决策简报</h2>
              <span className={`state-chip state-${brief?.status ?? 'unknown'}`}>
                {statusLabels[brief?.status ?? ''] ?? (loading ? '读取中' : '等待数据')}
              </span>
              {loading && (
                <span className="text-xs font-semibold px-2 py-0.5 rounded-full" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                  同步中…
                </span>
              )}
            </div>
            <p className="text-xs m-0 tabular" style={{ color: 'var(--fg-muted)' }}>
              {domainName || '全市场'} · 事实日 <strong style={{ color: 'var(--fg-primary)' }}>{brief?.trade_date || effectiveDate || '暂无简报日'}</strong>
              {brief?.version_contract && (
                <> · 版本链 {brief.version_contract.theme_score_version} / {brief.version_contract.theme_stage_version} / {brief.version_contract.trade_signal_version}</>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {headerExtraActions}
            <ShimmerButton
              disabled={loading}
              onClick={() => {
                onRefresh();
                toast.info(`正在刷新 ${effectiveDate || '最新'} 日 QDC 全市场截面`, {
                  description: '只读本地统一双库 · 0 外部行情请求',
                });
              }}
              title="刷新每日投研简报"
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
              <span>刷新当日截面（0 外部请求）</span>
            </ShimmerButton>
          </div>
        </div>

        {/* FluidTabs Quick Date Selector + Anti-Bounce Draft Date Input */}
        <div
          className="surface-2-card rounded-xl p-2.5 flex flex-wrap items-center justify-between gap-3"
          aria-label="简报日期切换工具栏"
        >
          {quickDateOptions.length > 0 && (
            <FluidTabs<string>
              options={quickDateOptions}
              value={effectiveDate}
              onChange={(nextDate) => {
                setIsEditingDate(false);
                setDraftDate(nextDate);
                commitDate(nextDate);
              }}
              ariaLabel="快捷交易日切换"
              layoutId="daily-brief-quick-dates"
            />
          )}

          <label className="daily-brief-date-filter m-0 inline-flex items-center gap-2 text-xs">
            <Calendar size={14} style={{ color: 'var(--accent)' }} />
            <span className="font-semibold whitespace-nowrap" style={{ color: 'var(--fg-muted)' }}>
              简报日期
            </span>
            <input
              type="date"
              aria-label="简报日期"
              value={draftDate}
              onFocus={() => setIsEditingDate(true)}
              onChange={(event) => {
                const next = event.target.value;
                setDraftDate(next);
                clearDateTimer();
                if (isIsoDate(next)) {
                  debounceTimerRef.current = window.setTimeout(() => {
                    debounceTimerRef.current = null;
                    onSelectTradeDate(next);
                  }, 350);
                }
              }}
              onBlur={() => {
                setIsEditingDate(false);
                if (isIsoDate(draftDate)) {
                  commitDate(draftDate);
                } else {
                  setDraftDate(effectiveDate);
                }
              }}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  setIsEditingDate(false);
                  commitDate(draftDate);
                }
              }}
              className="rounded-lg border px-2.5 py-1 text-xs font-mono tabular"
            />
            <button
              type="button"
              className="px-3 py-1 rounded-lg border text-xs font-semibold"
              title="按选定日期查询简报"
              disabled={loading || !isIsoDate(draftDate)}
              onClick={() => {
                setIsEditingDate(false);
                commitDate(draftDate);
              }}
            >
              查询
            </button>
          </label>
        </div>
      </div>

      {error && <div className="error-banner"><AlertTriangle size={16} />{error}</div>}
      {!brief && !error ? (
        <p className="muted">{loading ? '正在汇总市场、题材、产业链与个股动作信号…' : '当前没有可用的每日决策事实。'}</p>
      ) : brief && (
        <>
          <div
            className="rounded-xl border px-3 py-2 flex flex-wrap items-center justify-between gap-2"
            style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
          >
            <span className="text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
              研究动作总线 · {topTheme ? `核心题材「${topTheme.theme_name}」` : `交易日 ${brief.trade_date}`}
            </span>
            <ResearchActionBar
              compact
              payload={{
                kind: topTheme ? 'theme' : 'sector',
                title: topTheme
                  ? `${topTheme.theme_name}（${brief.trade_date} 简报）`
                  : `每日投研简报 · ${brief.trade_date}`,
                sourceSurface: '今日工作台 · 每日投研简报',
                tradeDate: brief.trade_date,
                domainId: brief.domain_id || undefined,
                objectId: topTheme?.theme_id || undefined,
                symbols: primarySignal?.stock_code ? [primarySignal.stock_code] : [],
                summary: explanation?.summary || undefined,
                facts: [
                  { label: '交易日', value: brief.trade_date },
                  ...(brief.market.environment?.regime_label
                    ? [{ label: '市场环境', value: `${brief.market.environment.regime_label} (${brief.market.environment.total_score ?? '—'})` }]
                    : []),
                  ...(topTheme
                    ? [{ label: 'Top 题材', value: `${topTheme.theme_name} (${topTheme.total_score ?? '—'})` }]
                    : []),
                ],
              }}
            />
          </div>
          {/* Hero 12-Col MagicCard Bento: Sentiment Gauge + Real Breadth Distribution + Turnover/Watermarks */}
          <section
            className="grid grid-cols-1 lg:grid-cols-12 gap-4"
            aria-label="决策简报全景驾驶舱"
            style={{ opacity: loading ? 0.82 : 1, transition: 'opacity 0.22s ease' }}
          >
            <SentimentGaugeCard
              environment={environment}
              tradeDate={brief.trade_date}
              matchedEnvHistory={matchedEnvHistory}
              causalHmm={causalHmm}
              loading={loading}
            />
            <BreadthDistributionCard
              breadth={breadth}
              tradeDate={brief.trade_date}
            />
            <TurnoverWatermarkCard
              brief={brief}
              breadth={breadth}
              envHistory={envHistory}
              matchedEnvHistory={matchedEnvHistory}
              onOpenDiscovery={onOpenDiscovery}
              onOpenAdmin={onOpenAdmin}
            />
          </section>

          {indicesAndStylesSlot}

          {/* Domain Action Signal Summary Strip */}
          <section
            className="surface-2-card rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs tabular"
            aria-label="领域动作信号摘要"
          >
            <div className="flex flex-wrap items-center gap-4">
              <span>
                <span style={{ color: 'var(--fg-muted)' }}>当前领域动作信号 </span>
                <strong className="text-sm font-black" style={{ color: 'var(--fg-primary)' }}>
                  <NumberTicker value={domain?.signal_count ?? 0} />
                </strong>
              </span>
              <span>
                <span style={{ color: 'var(--fg-muted)' }}>候选 </span>
                <strong style={{ color: 'var(--up)' }}>{count(domain?.action_counts.candidate)}</strong>
              </span>
              <span>
                <span style={{ color: 'var(--fg-muted)' }}>深研 </span>
                <strong style={{ color: 'var(--accent)' }}>{count(domain?.action_counts.research)}</strong>
              </span>
              <span>
                <span style={{ color: 'var(--fg-muted)' }}>题材 / 产业链 </span>
                <strong>{count(domain?.theme_count)} / {count(domain?.opportunity_count)}</strong>
              </span>
            </div>
            <span style={{ color: 'var(--fg-muted)' }}>
              {brief.risk_flags.length > 0 ? `质量与口径提示 ${brief.risk_flags.length} 项` : '核心输入无质量阻断'}
            </span>
          </section>

          {/* 30-second cockpit: 5-card Change Strip + Slim Top-5 Citations + Drawer trigger */}
          <section className="daily-brief-change-strip" aria-label="今日变化">
            <div className="daily-brief-change-title">
              <GitCompareArrows size={16} />
              <span>今日变化</span>
              <small>
                {comparison?.status === 'comparable'
                  ? `对比 ${comparison.previous_trade_date}`
                  : comparison?.unavailable_reason
                    ? '缺少前一可比快照'
                    : '等待对比数据'}
              </small>
            </div>
            <div className="daily-brief-change-groups">
              <button type="button" disabled={!themeUp[0]} onClick={() => themeUp[0] && onOpenTheme(themeUp[0])}>
                <span><ArrowUpRight size={14} />题材升温</span>
                <strong>{count(themeUp.length)}</strong>
                <small>{themeUp[0] ? `${themeUp[0].theme_name} ${delta(themeUp[0].score_delta)}` : '暂无显著上升'}</small>
              </button>
              <button type="button" disabled={!themeDown[0]} onClick={() => themeDown[0] && onOpenTheme(themeDown[0])}>
                <span><ArrowDownRight size={14} />题材降温</span>
                <strong>{count(themeDown.length)}</strong>
                <small>{themeDown[0] ? `${themeDown[0].theme_name} ${delta(themeDown[0].score_delta)}` : '暂无显著回落'}</small>
              </button>
              <button type="button" disabled={!stageChanged[0]} onClick={() => stageChanged[0] && onOpenTheme(stageChanged[0])}>
                <span><GitCompareArrows size={14} />阶段变化</span>
                <strong>{count(stageChanged.length)}</strong>
                <small>{stageChanged[0] ? `${stageChanged[0].theme_name} ${stageChanged[0].previous_stage_label || '-'}→${stageChanged[0].stage_label || '-'}` : '暂无阶段切换'}</small>
              </button>
              <button
                type="button"
                disabled={!primarySignal}
                onClick={() => primarySignal && onPickStock(primarySignal.stock_code, {
                  domainId: primarySignal.domain_id ?? undefined,
                  themeId: primarySignal.theme_id ?? undefined,
                  snapshotDate: primarySignal.snapshot_date ?? undefined,
                  actionLabel: primarySignal.action_label ?? undefined,
                })}
              >
                <span><Target size={14} />动作增强</span>
                <strong>{count(signalUp.length + signalNew.length)}</strong>
                <small>{primarySignal ? `${primarySignal.stock_name || primarySignal.stock_code} ${primarySignal.previous_action_label ? `${primarySignal.previous_action_label}→` : ''}${primarySignal.action_label}` : '暂无新增或升级'}</small>
              </button>
              <button type="button" disabled={!catalysts[0]} onClick={() => catalysts[0] && onOpenCatalyst(catalysts[0])}>
                <span><Zap size={14} />新增催化</span>
                <strong>{count(catalysts.length)}</strong>
                <small>{catalysts[0]?.title || '暂无新催化'}</small>
              </button>
            </div>
          </section>

          <DailyBriefTextEvidence brief={brief} onOpenNewsCenter={onOpenNewsCenter} />

          {dualWingSlot}

          {brief.market.sector_observations_status === 'unavailable' && brief.market.sector_observations_unavailable_reason && (
            <div
              className="surface-2-card rounded-xl px-3.5 py-2.5 text-xs flex items-center gap-2"
              style={{ color: 'var(--gold)', borderColor: 'color-mix(in srgb, var(--gold) 35%, transparent)' }}
              role="status"
            >
              <AlertTriangle size={14} />
              <span>
                已发布板块观察在当前日期暂不可用（{brief.market.sector_observations_unavailable_reason}），其余简报数据不受影响。
              </span>
            </div>
          )}

          {/* Lower Workbench: Replaced by 5-Accordion matrix when lowerWorkbenchSlot is supplied */}
          {lowerWorkbenchSlot ? (
            lowerWorkbenchSlot
          ) : (
            <section className="space-y-4" aria-label="简报深度分区" data-panel="daily-brief-lower-tabs">
            <div className="surface-2-card rounded-xl p-2 flex flex-wrap items-center justify-between gap-2">
              <FluidTabs<'themes' | 'sectors' | 'explanation' | 'public_env'>
                layoutId="daily-brief-lower-section-tabs"
                ariaLabel="简报深度分区切换"
                size="sm"
                value={lowerTab}
                onChange={setLowerTab}
                options={[
                  {
                    id: 'themes',
                    label: `核心题材与动作 (${count(brief.priority_signals.length)})`,
                  },
                  {
                    id: 'sectors',
                    label: `东财板块观察 (${count(brief.market.sector_observations?.length ?? 0)})`,
                  },
                  {
                    id: 'explanation',
                    label: '今日判断依据与评论',
                  },
                  ...(publicEnvironmentSlot
                    ? [{ id: 'public_env' as const, label: '公共环境与快照' }]
                    : []),
                ]}
              />
              <span className="text-[11px] px-2 tabular" style={{ color: 'var(--fg-muted)' }}>
                按需切换深读 · 保持首屏 30 秒决策节奏
              </span>
            </div>

            {lowerTab === 'sectors' && (
              <div className="space-y-3" data-tab-panel="sectors">
                {brief.market.sector_observations?.length ? (
                  <section aria-label="已发布板块行情">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', marginBottom: '0.75rem' }}>
                      <h3 className="m-0">板块行情与覆盖（共 {brief.market.sector_observations.length} 个东财板块）</h3>
                      {brief.market.sector_observations.length > 20 && (
                        <button type="button" className="quiet-button compact" onClick={() => setShowAllBoards((v) => !v)}>
                          {showAllBoards ? '仅显示前 20' : `展开前 100（共 ${brief.market.sector_observations.length}）`}
                        </button>
                      )}
                    </div>
                    <table>
                      <thead><tr><th>板块</th><th>行情涨跌幅</th><th>目录涨幅</th><th>成员覆盖</th></tr></thead>
                      <tbody>{brief.market.sector_observations.slice(0, showAllBoards ? 100 : 20).map((item) => (
                        <tr key={`${item.system}-${item.board_code}`}>
                          <td>{item.name || item.board_code}<small> · {item.system} · {item.trade_date} · 发布 {item.publication_id}</small></td>
                          <td>{item.pct_change == null ? '-' : `${item.pct_change.toFixed(2)}%`}</td>
                          <td>{item.directory_pct_change == null ? '-' : `${item.directory_pct_change.toFixed(2)}%`}</td>
                          <td>已观察 {item.observed_member_count}，匹配日线 {item.matched_member_count ?? '未核对'}，未匹配 {item.unmatched_member_count ?? '未核对'}。
                            {item.expected_member_count == null && '完整名单待核。'}
                            {!item.member_ranking_ready && '全体成员排名因完整分母未知不可用。'}</td>
                        </tr>
                      ))}</tbody>
                    </table>
                  </section>
                ) : (
                  <p className="muted">当前日期暂无可用的东财已发布板块观察记录。</p>
                )}
              </div>
            )}

            {lowerTab === 'explanation' && (
              <div className="space-y-4" data-tab-panel="explanation">
                {explanation && (
                  <section className="daily-brief-explanation" aria-label="今日判断依据">
                    <div className="daily-brief-explanation-main">
                      <span className={`daily-brief-verdict verdict-${explanation.verdict.severity}`}>
                        {explanation.verdict.label}
                      </span>
                      <strong>今日判断依据</strong>
                      <p>{explanation.summary}</p>
                    </div>
                    <div className="daily-brief-driver-list">
                      {explanation.drivers.slice(0, 5).map((driver) => (
                        <div className={`daily-brief-driver driver-${driver.direction}`} key={driver.driver_id}>
                          <span>{driver.label}<em>{directionLabels[driver.direction] || driver.direction}</em></span>
                          <strong>{driver.value_label || (driver.value == null ? '-' : score(driver.value))}</strong>
                          <small>{driver.rationale}</small>
                          {driver.fact_score_summary && (
                            <div className="daily-brief-fact-score">
                              <div className="daily-brief-fact-score-head">
                                <span>关联个股事实评分</span>
                                <em>{statusLabels[driver.fact_score_summary.status] || driver.fact_score_summary.status}</em>
                              </div>
                              <p>
                                事实日 {driver.fact_score_summary.trade_date || '-'} · 样本 {driver.fact_score_summary.scored_count}/{driver.fact_score_summary.sample_count} · 完整覆盖 {driver.fact_score_summary.complete_coverage_count}/{driver.fact_score_summary.scored_count}
                              </p>
                              <strong>
                                中位 {score(driver.fact_score_summary.median_score)}
                                <small>均值 {score(driver.fact_score_summary.average_score)} · 区间 {score(driver.fact_score_summary.min_score)}–{score(driver.fact_score_summary.max_score)}</small>
                              </strong>
                              {driver.fact_score_summary.scores?.length ? (
                                <details>
                                  <summary>展开样本评分</summary>
                                  {driver.fact_score_summary.scores.map((row) => (
                                    <div key={`${driver.driver_id}-fact-${row.stock_code}`}>
                                      <span>{row.stock_name || row.stock_code}</span>
                                      <strong>{score(row.total_score)}</strong>
                                    </div>
                                  ))}
                                </details>
                              ) : null}
                            </div>
                          )}
                          {driver.evidence_refs?.length ? (
                            <details className="daily-brief-driver-evidence">
                              <summary>查看证据 · {driver.evidence_refs.length} 条</summary>
                              {driver.evidence_refs.map((ref, index) => (
                                <div key={`${driver.driver_id}-evidence-${index}`}>
                                  <span>{ref.source_table || '来源未标注'} · {ref.source_date || '-'}</span>
                                  <small>{ref.source_id || '记录 ID 未标注'}</small>
                                  <p>{Object.entries(ref.fields || {}).map(([key, value]) => `${key}=${evidenceValue(value)}`).join(' · ') || '字段未展开'}</p>
                                </div>
                              ))}
                            </details>
                          ) : null}
                        </div>
                      ))}
                    </div>
                    <div className="daily-brief-action-hints">
                      <span><ListChecks size={15} />建议动作</span>
                      {(explanation.actions.length ? explanation.actions : []).slice(0, 3).map((action) => (
                        <button type="button" key={action.action_id} onClick={() => onOpenExplanationAction(action)}>
                          <strong>{action.label}</strong>
                          <small>{action.rationale}</small>
                        </button>
                      ))}
                      {!explanation.actions.length && <small>暂无额外动作建议。</small>}
                    </div>
                    <div className="daily-brief-create-research">
                      <button
                        type="button"
                        disabled={!topTheme || researchSaving || researchPreviewLoading}
                        onClick={() => topResearchEvent
                          ? onOpenResearchEvent(topResearchEvent.research_event_id, {
                            domainId: topResearchEvent.domain_id || brief.domain_id || undefined,
                            themeId: topResearchEvent.theme_id || topTheme?.theme_id,
                            snapshotDate: topResearchEvent.event_time.slice(0, 10),
                          })
                          : onPreviewResearchFromBrief()}
                        title={topResearchEvent ? '打开该简报已创建的研究事件' : topTheme ? '先查看将要固定的研究篮子，再确认生成研究事件' : '暂无可推送题材'}
                      >
                        {topResearchEvent ? <FileClock size={15} /> : <FilePlus2 size={15} />}
                        <span>{researchPreviewLoading ? '读取篮子' : researchSaving ? '生成中' : topResearchEvent ? '查看研究' : '查看并推送研究'}</span>
                      </button>
                      <small>
                        {topTheme
                          ? `${topTheme.theme_name} · ${brief.trade_date}${topResearchEvent ? ` · ${topResearchEvent.review_summary?.conclusion_readiness?.label || topResearchEvent.review_summary?.tracking?.label || '已创建研究'}` : ''}`
                          : '需要先有头部题材'}
                      </small>
                      {researchPreviewError && <div className="daily-brief-research-preview-error"><AlertTriangle size={14} />{researchPreviewError}</div>}
                      {researchPreview && (
                        <div className="daily-brief-research-preview">
                          <div className="daily-brief-research-preview-head">
                            <div>
                              <strong>研究篮子预览</strong>
                              <small>{researchPreview.event.event_date} · {researchPreview.theme.theme_name}</small>
                            </div>
                            <span>{researchPreview.already_exists ? '已有同日记录' : '待确认写入'}</span>
                          </div>
                          <div className="daily-brief-research-preview-meta">
                            <span>标的 {researchPreview.basket.length} 只</span>
                            <span>权重 {researchPreview.policy.weight_mode === 'equal' ? '等权' : researchPreview.policy.weight_mode}</span>
                            <span>基准 {researchPreview.event.benchmark_name || researchPreview.event.benchmark_symbol || '-'}</span>
                            <span>范围 {researchPreview.universe_scope.status === 'resolved' ? '已解析' : researchPreview.universe_scope.status}</span>
                          </div>
                          <div className="daily-brief-research-preview-stocks">
                            {researchPreview.basket.map((stock) => (
                              <div key={`${researchPreview.event.research_event_id}-${stock.stock_code}`}>
                                <span><strong>{stock.stock_name || stock.stock_code}</strong><small>{stock.stock_code}</small></span>
                                <em>{(stock.weight * 100).toFixed(1)}%</em>
                              </div>
                            ))}
                          </div>
                          <div className="daily-brief-research-preview-actions">
                            <button
                              type="button"
                              onClick={() => researchPreview.already_exists && researchPreview.existing_research_event_id
                                ? onOpenResearchEvent(researchPreview.existing_research_event_id, {
                                  domainId: researchPreview.event.domain_id,
                                  themeId: researchPreview.event.theme_id,
                                  snapshotDate: researchPreview.event.event_date,
                                })
                                : onCreateResearchFromBrief()}
                              disabled={researchSaving}
                            >
                              <FilePlus2 size={14} />
                              {researchPreview.already_exists ? '查看已有研究' : '确认生成研究事件'}
                            </button>
                            <small>预览只读，不计算收益；确认后才写入事件、篮子和初始结算记录。</small>
                          </div>
                        </div>
                      )}
                    </div>
                  </section>
                )}

                <section className="daily-brief-ai-comment" aria-label="AI辅助短评">
                  <div className="daily-brief-ai-comment-head">
                    <div>
                      <span className="daily-brief-ai-comment-title"><Sparkles size={15} />AI辅助短评</span>
                      <small>只基于本页简报事实，不改变规则评分与动作信号</small>
                    </div>
                    <button type="button" onClick={onGenerateComment} disabled={commentLoading || !brief}>
                      <MessageSquareText size={15} />
                      {commentLoading ? '生成中…' : '生成 AI 短评'}
                    </button>
                  </div>
                  {commentError && <div className="daily-brief-ai-comment-error"><AlertTriangle size={14} />{commentError}</div>}
                  {!comment && !commentError && <p className="muted">点击按钮后，系统会基于当前简报生成结论、驱动、风险与后续观察。</p>}
                  {comment && comment.status === 'success' && (
                    <div className="daily-brief-ai-comment-body">
                      <div className="daily-brief-ai-comment-content">{comment.content || '模型未返回可展示内容。'}</div>
                      <div className="daily-brief-ai-comment-meta">
                        <span>{comment.caption || 'LLM 来源未标注'}</span>
                        <span>事实日 {comment.trade_date}</span>
                        <span>输入质量 {statusLabels[comment.input_quality_status] || comment.input_quality_status}</span>
                        {comment.cache_source === 'database' && <span>已保存，可直接复用{comment.persisted_at ? ` · ${comment.persisted_at}` : ''}</span>}
                      </div>
                      <details>
                        <summary>查看短评来源</summary>
                        <p>{comment.source_tables.join(' · ')}</p>
                        <p>{Object.entries(comment.source_dates).filter(([, value]) => value).map(([key, value]) => `${key}: ${value}`).join(' · ') || '暂无来源日期'}</p>
                      </details>
                    </div>
                  )}
                </section>

                <details className="daily-brief-sources">
                  <summary>数据依据与口径</summary>
                  <p>动作信号只认 {brief.trade_date} 当日；市场、题材和产业链读取该日前最近快照，日期错位会进入风险提示。</p>
                  <span>{brief.source_tables.join(' · ')}</span>
                </details>
              </div>
            )}

            {lowerTab === 'themes' && (
              <div className="space-y-4" data-tab-panel="themes">
                <div className="daily-brief-grid">
                  <section className="daily-brief-section">
                    <header><h3>主线与产业链</h3><span>按评分排序</span></header>
                    <div className="daily-brief-ranked-list">
                      {(domain?.top_themes ?? []).slice(0, 4).map((theme) => (
                        <button type="button" key={`${theme.domain_id}-${theme.theme_id}`} onClick={() => onOpenTheme(theme)}>
                          <span>
                            <strong>{theme.theme_name}</strong>
                            <small>{theme.stage_label || '阶段待定'}</small>
                            <small
                              className={`daily-brief-research-feedback ${researchFeedbackClass(theme.research_feedback?.status)}`}
                              title={theme.research_feedback?.reason || '暂无历史验证说明'}
                            >
                              历史参考：{researchFeedbackLine(theme)}
                            </small>
                          </span>
                          <em>{score(theme.total_score)}</em>
                        </button>
                      ))}
                      {(domain?.top_opportunities ?? []).slice(0, 3).map((item) => (
                        <button type="button" className="is-chain" key={`${item.domain_id}-${item.node_id}`} onClick={() => onOpenChainNode(item)}>
                          <span><strong>{item.node_name}</strong><small>{item.layer_name || '产业链机会'}</small></span>
                          <em>{score(item.total_score)}</em>
                        </button>
                      ))}
                      {!domain?.top_themes.length && !domain?.top_opportunities.length && <p className="muted">暂无题材或产业链评分。</p>}
                    </div>
                  </section>

                  <section className="daily-brief-section">
                    <header><h3>优先动作</h3><span>仅展示研究标签</span></header>
                    <div className="daily-brief-signal-list">
                      {brief.priority_signals.slice(0, 6).map((signal) => (
                        <button type="button" key={signal.snapshot_id} onClick={() => onPickStock(signal.stock_code, {
                          domainId: signal.domain_id ?? undefined,
                          themeId: signal.theme_id ?? undefined,
                          snapshotDate: signal.snapshot_date,
                          actionLabel: signal.action_label,
                        })}>
                          <span className={`daily-brief-action action-${signal.action_label}`}>{actionLabels[signal.action_label] || signal.action_label}</span>
                          <span><strong>{signal.stock_name || signal.stock_code}</strong><small>{signal.stock_code} · {signal.action_reason || '查看评分依据'}</small></span>
                          <em>{score(signal.total_score)}</em>
                          <ArrowUpRight size={15} />
                        </button>
                      ))}
                      {!brief.priority_signals.length && <p className="muted">简报日暂无动作信号。</p>}
                    </div>
                  </section>

                  <section className="daily-brief-section daily-brief-watch">
                    <header><h3>风险与跟踪</h3><span>{brief.risk_flags.length} 项提示</span></header>
                    <div className="daily-brief-risk-list">
                      {brief.risk_flags.slice(0, 5).map((flag) => (
                        <div className={flag.severity === 'blocking' ? 'is-blocking' : ''} key={flag.code}>
                          <AlertTriangle size={14} />
                          <span>{flag.label}</span>
                        </div>
                      ))}
                      {!brief.risk_flags.length && <div className="is-clear"><span>当前输入未发现质量阻断</span></div>}
                    </div>
                    <div className="daily-brief-research-list">
                      {brief.research_events.slice(0, 3).map((event) => (
                        <button
                          type="button"
                          key={event.research_event_id}
                          onClick={() => onOpenResearchEvent(event.research_event_id, {
                            domainId: event.domain_id || brief.domain_id || undefined,
                            themeId: event.theme_id || undefined,
                            snapshotDate: event.event_time.slice(0, 10),
                          })}
                        >
                          <FileClock size={14} />
                          <span>{String(event.metadata?.theme_name || event.theme_id || '研究事件')}</span>
                          <small>
                            {event.event_time.slice(0, 10)} · {event.review_summary?.conclusion?.label || event.review_summary?.tracking?.label || '已创建研究'}
                            {event.review_summary?.conclusion_readiness?.label ? ` · 结论${event.review_summary.conclusion_readiness.label}` : ''}
                          </small>
                        </button>
                      ))}
                    </div>
                  </section>
                </div>

                <section className="daily-brief-review-hint" aria-label="历史复盘提示">
                  <div className="daily-brief-review-head">
                    <span><FileClock size={16} />历史表现提示</span>
                    <small>
                      {reviewHint?.status === 'observed'
                        ? `样本至 ${reviewHint.source_date_range.max_snapshot_date || reviewHint.scope.before_trade_date}`
                        : reviewHint?.status === 'no_current_signal'
                          ? '当前无动作信号'
                          : '历史样本不足'}
                    </small>
                  </div>
                  <div className="daily-brief-review-list">
                    {(reviewHint?.horizon_metrics ?? []).map((metric) => (
                      <button
                        type="button"
                        key={metric.horizon_days}
                        disabled={!metric.review_count}
                        onClick={() => onOpenSignalReview({
                          domainId: reviewHint?.primary_context.domain_id ?? reviewHint?.scope.domain_id ?? undefined,
                          themeId: reviewHint?.primary_context.theme_id ?? reviewHint?.scope.theme_ids[0] ?? undefined,
                          actionLabel: reviewHint?.primary_context.action_label ?? reviewHint?.scope.action_labels[0] ?? undefined,
                          horizonDays: metric.horizon_days,
                        })}
                      >
                        <strong>T+{metric.horizon_days}</strong>
                        <span>{count(metric.settled_count)} / {count(metric.review_count)}</span>
                        <small>收益 {score(metric.average_forward_return_pct)}% · 超额 {score(metric.average_excess_return_pct)}%</small>
                        <em>胜率 {score(metric.benchmark_win_rate_pct)}%</em>
                      </button>
                    ))}
                    {!reviewHint?.horizon_metrics?.length && <p className="muted">暂无历史动作复盘。</p>}
                  </div>
                </section>

                {topThemeReviewContext && (
                  <ThemeReviewContextPanel
                    context={topThemeReviewContext}
                    compact
                    onOpenResearchEvent={onOpenResearchEvent}
                    onPickStock={onPickStock}
                  />
                )}

                <section className="daily-brief-observation" aria-label="后续观察">
                  <div className="daily-brief-observation-head">
                    <div>
                      <span><ListChecks size={16} />后续观察</span>
                      <small>
                        {followUp
                          ? `${followUp.available_point_count} / ${followUp.point_count} 条有样本 · 截止 ${followUp.as_of_date}`
                          : '等待观察数据'}
                      </small>
                    </div>
                    <em>{followUp?.status === 'passed' ? '样本完整' : followUp?.status === 'partial' ? '部分可用' : '样本不足'}</em>
                  </div>
                  <div className="daily-brief-observation-list">
                    {(followUp?.rows ?? []).slice(0, 6).map((row) => (
                      <button
                        type="button"
                        className={`daily-brief-observation-card observation-${row.status}`}
                        key={`${row.research_event_id}-${row.horizon_days}`}
                        onClick={() => onOpenResearchEvent(row.research_event_id, {
                          domainId: row.domain_id || brief.domain_id || undefined,
                          themeId: row.theme_id || undefined,
                          snapshotDate: row.event_date,
                        })}
                      >
                        <div className="daily-brief-observation-title">
                          <strong>{row.theme_name}</strong>
                          <small>{row.event_date} · T+{row.horizon_days}</small>
                        </div>
                        <span className="daily-brief-observation-label">{row.label}</span>
                        <div className="daily-brief-observation-metrics">
                          <span>超额 {score(row.observed.average_excess_return_pct)}%</span>
                          <span>胜率 {score(row.observed.win_rate_pct)}%</span>
                          <span>样本 {count(row.observed.settled_case_count)}</span>
                        </div>
                        <p>{row.reason}</p>
                        <ArrowUpRight size={14} />
                      </button>
                    ))}
                    {!followUp?.rows?.length && <p className="muted">当前简报没有可展示的历史相似案例观察。</p>}
                  </div>
                  {followUp?.policy?.disclaimer && <small className="daily-brief-observation-note">{followUp.policy.disclaimer} 量化观察日 {brief.trade_date}，文本观察截止 {brief.text_observation_cutoff}。</small>}
                </section>
              </div>
            )}

            {lowerTab === 'public_env' && publicEnvironmentSlot && (
              <div className="space-y-4" data-tab-panel="public_env">
                {publicEnvironmentSlot}
              </div>
            )}
          </section>
          )}
        </>
      )}
    </article>
  );
}
