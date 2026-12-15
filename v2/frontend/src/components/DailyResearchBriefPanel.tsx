import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, Calendar, RefreshCw, Target } from 'lucide-react';

import type {
  CausalHmmPulse,
  DailyResearchBrief,
  MarketEnvironmentData,
} from '../api/client';
import { DailyBriefTextEvidence } from './DailyBriefTextEvidence';
import { SentimentGaugeCard } from './brief/SentimentGaugeCard';
import { BreadthDistributionCard } from './brief/BreadthDistributionCard';
import { TurnoverWatermarkCard } from './brief/TurnoverWatermarkCard';
import {
  FluidTabs,
  NumberTicker,
  ResearchActionBar,
  ShimmerButton,
  toast,
  type FluidTabOption,
} from './ui';

const statusLabels: Record<string, string> = {
  passed: '输入完整',
  partial: '部分可用',
  blocked: '存在阻断',
  missing: '无可用数据',
  unavailable: '暂不可用',
};

function count(value: unknown): string {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString('zh-CN') : '-';
}

function isIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

export interface DailyResearchBriefPanelProps {
  brief: DailyResearchBrief | null;
  marketEnvironment?: MarketEnvironmentData | null;
  domainName: string;
  loading: boolean;
  error: string | null;
  tradeDate: string;
  onRefresh: () => void;
  onSelectTradeDate: (tradeDate: string) => void;
  onOpenDiscovery?: () => void;
  onOpenAdmin?: () => void;
  onOpenNewsCenter?: () => void;
  causalHmm?: CausalHmmPulse | null;
  indicesAndStylesSlot?: ReactNode;
  dualWingSlot?: ReactNode;
  headerExtraActions?: ReactNode;
  lowerWorkbenchSlot?: ReactNode;
}

export function DailyResearchBriefPanel({
  brief,
  marketEnvironment,
  domainName,
  loading,
  error,
  tradeDate,
  onRefresh,
  onSelectTradeDate,
  onOpenDiscovery,
  onOpenAdmin,
  onOpenNewsCenter,
  causalHmm,
  indicesAndStylesSlot,
  dualWingSlot,
  headerExtraActions,
  lowerWorkbenchSlot,
}: DailyResearchBriefPanelProps) {
  const effectiveDate = tradeDate || brief?.trade_date || '';
  const [draftDate, setDraftDate] = useState(effectiveDate);
  const [isEditingDate, setIsEditingDate] = useState(false);
  const debounceTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!isEditingDate) {
      setDraftDate(effectiveDate);
    }
  }, [effectiveDate, isEditingDate]);

  useEffect(
    () => () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
      }
    },
    [],
  );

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
    () =>
      envHistory.find((item) => item.trade_date === (brief?.trade_date || effectiveDate)) ?? null,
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
      pushDate(
        brief.trade_date,
        brief.market.environment?.total_score,
        brief.market.environment?.regime_label,
      );
    }
    if (comparison?.previous_trade_date) {
      const prevMatch = sortedHistory.find(
        (item) => item.trade_date === comparison.previous_trade_date,
      );
      pushDate(comparison.previous_trade_date, prevMatch?.total_score, prevMatch?.regime_label);
    }

    const topPresets = candidates.slice(0, 3);
    if (isIsoDate(effectiveDate) && !topPresets.some((item) => item.date === effectiveDate)) {
      topPresets.push({
        date: effectiveDate,
        score:
          brief?.trade_date === effectiveDate ? brief.market.environment?.total_score : undefined,
        regime:
          brief?.trade_date === effectiveDate ? brief.market.environment?.regime_label : undefined,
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
  }, [
    envHistory,
    brief?.market.qdc_watermarks?.stock_daily?.source_max_day,
    brief?.market.recent_breadth_series,
    brief?.trade_date,
    brief?.market.environment,
    comparison?.previous_trade_date,
    effectiveDate,
  ]);

  const signalUp = comparison?.signal_changes.upgraded ?? [];
  const signalNew = comparison?.signal_changes.new ?? [];
  const primarySignal = signalUp[0] ?? signalNew[0] ?? null;
  const topTheme = domain?.top_themes?.[0] ?? null;
  const explanation = brief?.explanation;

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
                <span
                  className="text-xs font-semibold px-2 py-0.5 rounded-full"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  同步中…
                </span>
              )}
            </div>
            <p className="text-xs m-0 tabular" style={{ color: 'var(--fg-muted)' }}>
              {domainName || '全市场'} · 事实日{' '}
              <strong style={{ color: 'var(--fg-primary)' }}>
                {brief?.trade_date || effectiveDate || '暂无简报日'}
              </strong>
              {brief?.version_contract && (
                <>
                  {' '}
                  · 版本链 {brief.version_contract.theme_score_version} /{' '}
                  {brief.version_contract.theme_stage_version} /{' '}
                  {brief.version_contract.trade_signal_version}
                </>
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

      {error && (
        <div className="error-banner">
          <AlertTriangle size={16} />
          {error}
        </div>
      )}

      {!brief && !error ? (
        <p className="muted">
          {loading ? '正在汇总市场、题材、产业链与个股动作信号…' : '当前没有可用的每日决策事实。'}
        </p>
      ) : (
        brief && (
          <>
            <div
              className="rounded-xl border px-3 py-2 flex flex-wrap items-center justify-between gap-2"
              style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
            >
              <span className="text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
                研究动作总线 ·{' '}
                {topTheme ? `核心题材「${topTheme.theme_name}」` : `交易日 ${brief.trade_date}`}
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
                      ? [
                          {
                            label: '市场环境',
                            value: `${brief.market.environment.regime_label} (${brief.market.environment.total_score ?? '—'})`,
                          },
                        ]
                      : []),
                    ...(topTheme
                      ? [
                          {
                            label: 'Top 题材',
                            value: `${topTheme.theme_name} (${topTheme.total_score ?? '—'})`,
                          },
                        ]
                      : []),
                  ],
                }}
              />
            </div>

            {/* Layer 2: Hero 12-Col Bento + Broad Indices & Lite-Barra 8 Styles */}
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
              <BreadthDistributionCard breadth={breadth} tradeDate={brief.trade_date} />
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
                  <strong style={{ color: 'var(--up)' }}>
                    {count(domain?.action_counts.candidate)}
                  </strong>
                </span>
                <span>
                  <span style={{ color: 'var(--fg-muted)' }}>深研 </span>
                  <strong style={{ color: 'var(--accent)' }}>
                    {count(domain?.action_counts.research)}
                  </strong>
                </span>
                <span>
                  <span style={{ color: 'var(--fg-muted)' }}>题材 / 产业链 </span>
                  <strong>
                    {count(domain?.theme_count)} / {count(domain?.opportunity_count)}
                  </strong>
                </span>
              </div>
              <span style={{ color: 'var(--fg-muted)' }}>
                {brief.risk_flags.length > 0
                  ? `质量与口径提示 ${brief.risk_flags.length} 项`
                  : '核心输入无质量阻断'}
              </span>
            </section>

            {/* Layer 3: Slim Top-5 Citations + Watchlist & Quant Paper Dual-Wing */}
            <DailyBriefTextEvidence brief={brief} onOpenNewsCenter={onOpenNewsCenter} />

            {dualWingSlot}

            {/* Lower 5-Accordion Deep Folding Matrix */}
            {lowerWorkbenchSlot}
          </>
        )
      )}
    </article>
  );
}
