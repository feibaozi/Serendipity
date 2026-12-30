import { lazy, Suspense, useMemo, useState } from 'react';
import { ArrowUpRight, FilePlus2, Info, ShieldCheck } from 'lucide-react';
import {
  quickCreateResearchEvent,
  type BacktestAnalytics,
  type BacktestIndustryAttribution,
  type BacktestIndustryCurve,
  type BacktestRebalanceFrequency,
  type BacktestRun,
  type StockContributionItem,
} from '../../api/client';
import { MagicCard, NumberTicker, toast } from '../ui';
import { numberValue, policyLabel } from './BacktestTypes';

const ScenarioEquitySvgChart = lazy(() => import('./ScenarioEquitySvgChart'));
const StockContributionChart = lazy(() => import('./StockContributionChart'));

export interface BacktestResultSummaryProps {
  run: BacktestRun;
  analytics: BacktestAnalytics | null;
  analyticsLoading: boolean;
  analyticsError: string | null;
  industryAttribution: BacktestIndustryAttribution | null;
  industryAttributionLoading: boolean;
  industryAttributionError: string | null;
  onRefreshIndustryAttribution: (level: string) => void;
  industryCurve: BacktestIndustryCurve | null;
  industryCurveLoading: boolean;
  industryCurveError: string | null;
  onRefreshIndustryCurve: (level: string, mode: string) => void;
  pricingMode: 'hfq' | 'raw';
  onPricingModeSelect?: (value: 'hfq' | 'raw') => void;
  benchmarkCode: string;
  rebalanceFrequency: BacktestRebalanceFrequency;
  loading: boolean;
  section: 'run' | 'result' | 'attribution';
  resolvedDomainId?: string | null;
  resolvedMinWeight?: number | null;
  onPickStock?: (stockCode: string) => void;
}

const WEIGHT_MODE_LABELS: Record<string, string> = {
  equal: '等权',
  custom: '自定义权重',
  market_cap: '流通市值加权',
};

function fmtSignedPct(val: number | null | undefined, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}%`;
}

function toneColor(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return 'var(--fg-muted)';
  if (val > 0) return 'var(--up)';
  if (val < 0) return 'var(--down)';
  return 'var(--fg-primary)';
}

export function BacktestResultSummary({
  run,
  analytics,
  pricingMode,
  benchmarkCode,
  rebalanceFrequency,
  resolvedDomainId,
  resolvedMinWeight,
  onPickStock,
}: BacktestResultSummaryProps) {
  const [pushingEvent, setPushingEvent] = useState(false);
  const [pushedEventId, setPushedEventId] = useState<string | null>(null);

  const summary = run.summary ?? {};
  const costSummary = (summary.cost_summary ?? {}) as Record<string, unknown>;
  const weightResolution = (summary.weight_resolution ?? {}) as Record<string, unknown>;
  const constraintSummary = (summary.execution_constraint_summary ?? {}) as Record<string, unknown>;
  const limitEvents = (constraintSummary.limit_events ?? {}) as Record<string, unknown>;
  const suspensionInfo = (constraintSummary.suspension ?? {}) as Record<string, unknown>;

  const grossReturn = Number(summary.gross_return_pct);
  const netReturn = Number(summary.net_return_pct ?? summary.gross_return_pct);
  const bmReturnFromSummary = summary.benchmark_return_pct != null ? Number(summary.benchmark_return_pct) : null;
  const bmReturnFromAnalytics = analytics?.metrics?.benchmark?.benchmark_cumulative_return_pct?.value ?? null;
  const bmReturn = Number.isFinite(bmReturnFromSummary ?? NaN) ? bmReturnFromSummary : bmReturnFromAnalytics;

  const excessFromSummary = summary.excess_return_pct != null ? Number(summary.excess_return_pct) : null;
  const excessFromAnalytics = analytics?.metrics?.benchmark?.excess_return_pct?.value ?? null;
  const excessReturn = Number.isFinite(excessFromSummary ?? NaN)
    ? excessFromSummary
    : excessFromAnalytics ?? (bmReturn != null && Number.isFinite(netReturn) ? netReturn - bmReturn : null);

  const mddFromSummary = summary.max_drawdown_pct != null ? Number(summary.max_drawdown_pct) : null;
  const mddMetric = analytics?.metrics?.risk?.max_drawdown_pct;
  const mddFromAnalytics =
    mddMetric && typeof mddMetric === 'object' && 'value' in mddMetric ? mddMetric.value : null;
  const maxDrawdown = Number.isFinite(mddFromSummary ?? NaN) ? mddFromSummary : mddFromAnalytics;

  // Build normalized stock contributions (prefer summary.stock_contributions, fallback to run.positions)
  const contributions = useMemo<StockContributionItem[]>(() => {
    const rawList = summary.stock_contributions;
    if (Array.isArray(rawList) && rawList.length > 0) {
      return (rawList as StockContributionItem[]).map((item) => ({
        ...item,
        weight: Number(item.weight ?? 0),
        return_pct: Number(item.return_pct ?? 0),
        contribution_pct: Number(item.contribution_pct ?? 0),
      }));
    }
    return (run.positions ?? [])
      .map((p) => {
        const w = Number(p.weight ?? 0);
        const r = Number(p.return_pct ?? 0);
        const c = p.contribution_pct != null ? Number(p.contribution_pct) : Number((w * r).toFixed(4));
        return {
          stock_code: p.stock_code,
          canonical_name: p.canonical_name,
          weight: w,
          return_pct: r,
          contribution_pct: c,
          stock_max_drawdown_pct: p.stock_max_drawdown_pct ?? null,
          excess_vs_benchmark_pct: p.excess_vs_benchmark_pct ?? (bmReturn != null ? Number((r - bmReturn).toFixed(4)) : null),
          actual_entry_date: p.actual_entry_date,
          actual_exit_date: p.actual_exit_date,
          is_stale_mark: p.is_stale_mark,
        };
      })
      .sort((a, b) => b.contribution_pct - a.contribution_pct);
  }, [summary.stock_contributions, run.positions, bmReturn]);

  const positiveCount =
    summary.positive_stock_count != null
      ? Number(summary.positive_stock_count)
      : contributions.filter((c) => c.return_pct > 0).length;
  const totalCount =
    summary.total_stock_count != null ? Number(summary.total_stock_count) : contributions.length;
  const winRatePct = totalCount > 0 ? (positiveCount / totalCount) * 100 : null;

  const topContributor =
    (summary.top_contributor as StockContributionItem | undefined) ?? contributions[0] ?? null;
  const worstDetractor =
    (summary.worst_detractor as StockContributionItem | undefined) ??
    (contributions.length > 0 ? contributions[contributions.length - 1] : null);

  const effectiveWeightMode = String(summary.effective_weight_mode || summary.weight_mode || 'equal');
  const weightModeLabel = WEIGHT_MODE_LABELS[effectiveWeightMode] || '等权';
  const benchmarkPoints = useMemo(() => {
    const bmSeries = analytics?.series?.benchmark;
    if (Array.isArray(bmSeries) && bmSeries.length > 0) {
      return bmSeries.map((pt) => ({
        trade_date: pt.trade_date,
        benchmark_value: pt.benchmark_value,
      }));
    }
    const rawCurve = (analytics?.series as Record<string, unknown> | undefined)?.benchmark_curve;
    if (Array.isArray(rawCurve)) {
      return rawCurve as Array<{ trade_date: string; benchmark_value?: number | null; benchmark_nav?: number | null; close?: number | null }>;
    }
    return [];
  }, [analytics?.series]);

  async function handlePushToResearch() {
    if (pushingEvent) return;
    const symbols = (run.positions ?? [])
      .map((p) => String(p.stock_code || '').split('.')[0].trim())
      .filter(Boolean)
      .slice(0, 50);
    if (!symbols.length) {
      toast.info('当前检验结果没有可推送的成分标的');
      return;
    }
    setPushingEvent(true);
    try {
      const purityNote = resolvedMinWeight != null ? ` · 纯度≥${resolvedMinWeight}` : '';
      const title = resolvedDomainId
        ? `投资检验 · ${resolvedDomainId}${purityNote} (${run.entry_date})`
        : `主观组合检验 (${run.entry_date} · ${symbols.length}只)`;
      const res = await quickCreateResearchEvent({
        title,
        symbols,
        hypothesis_note: `来自投资检验 ${run.run_id}（区间 ${run.entry_date} ~ ${run.exit_date}，权重 ${weightModeLabel}，组合收益 ${numberValue(netReturn)}%）。`,
        source_surface: 'backtest',
        domain_id: resolvedDomainId ?? null,
        entry_date: run.entry_date,
        benchmark_symbol: String(summary.benchmark_code || benchmarkCode || '000300.XSHG'),
      });
      if (!res.ok || !res.data) throw new Error(res.error || '存入假设账本失败');
      const eid = res.data.event.research_event_id;
      setPushedEventId(eid);
      toast.success(
        res.data.already_exists
          ? `同日同组合假设已存在（${eid}），可在假设复盘查看`
          : `已存入假设账本（${eid}，0 LLM）`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '存入假设账本失败');
    } finally {
      setPushingEvent(false);
    }
  }

  return (
    <div className="space-y-4" data-panel="backtest-result-summary">
      {/* Compact Header Strip */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs"
        style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center gap-3 tabular" style={{ color: 'var(--fg-secondary)' }}>
          <strong style={{ color: 'var(--fg-primary)' }}>
            验算区间 {run.entry_date} → {run.exit_date}
          </strong>
          <span>{run.position_count} 只标的</span>
          <span>权重：{weightModeLabel}</span>
          <span>复权：{run.pricing_mode === 'raw' ? '原始价' : '后复权'}</span>
        </div>
        <div className="flex items-center gap-2">
          {pushedEventId && (
            <a
              href={`/?view=research&research_event_id=${encodeURIComponent(pushedEventId)}`}
              className="underline font-semibold"
              style={{ color: 'var(--accent)' }}
            >
              查看假设账本 →
            </a>
          )}
          <button
            type="button"
            className="quiet-button"
            data-action="push-backtest-to-research"
            disabled={pushingEvent}
            onClick={() => void handlePushToResearch()}
            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
          >
            <FilePlus2 size={14} />
            <span>{pushingEvent ? '写入中…' : '记入假设账本'}</span>
          </button>
        </div>
      </div>

      {/* Top 4 Core KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3" data-testid="scenario-kpi-grid">
        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            组合总收益 vs 基准超额
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{ color: toneColor(netReturn) }}
          >
            {Number.isFinite(netReturn) ? (
              <NumberTicker
                value={netReturn}
                decimals={2}
                prefix={netReturn > 0 ? '+' : ''}
                suffix="%"
              />
            ) : '—'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            超额 <strong style={{ color: toneColor(excessReturn) }}>{fmtSignedPct(excessReturn)}</strong>
            {bmReturn != null ? `（基准 ${fmtSignedPct(bmReturn)}）` : ''}
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            区间最大回撤
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{ color: maxDrawdown != null && maxDrawdown < 0 ? 'var(--down)' : 'var(--fg-primary)' }}
          >
            {maxDrawdown != null && Number.isFinite(maxDrawdown) ? `${maxDrawdown.toFixed(2)}%` : '—'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            终值 {numberValue(summary.final_portfolio_value, 4)}（初始 1.0000）
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            个股胜率
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{
              color:
                winRatePct != null
                  ? winRatePct >= 50
                    ? 'var(--up)'
                    : 'var(--down)'
                  : 'var(--fg-primary)',
            }}
          >
            {winRatePct != null ? `${winRatePct.toFixed(1)}%` : '—'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            上涨 {positiveCount} / {totalCount} 只 · {weightModeLabel}
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            最大功臣 vs 最大拖累
          </span>
          <div className="mt-1 space-y-0.5 text-xs tabular">
            <div className="flex items-center justify-between gap-2">
              <span className="truncate" style={{ color: 'var(--fg-primary)' }}>
                {topContributor
                  ? `${topContributor.canonical_name || topContributor.stock_code.split('.')[0]}`
                  : '—'}
              </span>
              <strong style={{ color: toneColor(topContributor?.contribution_pct) }}>
                {topContributor ? `${topContributor.contribution_pct > 0 ? '+' : ''}${topContributor.contribution_pct.toFixed(2)}pp` : '—'}
              </strong>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="truncate" style={{ color: 'var(--fg-secondary)' }}>
                {worstDetractor
                  ? `${worstDetractor.canonical_name || worstDetractor.stock_code.split('.')[0]}`
                  : '—'}
              </span>
              <strong style={{ color: toneColor(worstDetractor?.contribution_pct) }}>
                {worstDetractor ? `${worstDetractor.contribution_pct > 0 ? '+' : ''}${worstDetractor.contribution_pct.toFixed(2)}pp` : '—'}
              </strong>
            </div>
          </div>
        </MagicCard>
      </div>

      {/* Charts: Equity SVG Curve + Stock Contribution SVG Bar Chart */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-7 min-w-0">
          <Suspense
            fallback={
              <div className="surface-2-card rounded-2xl p-6 text-xs text-center" style={{ minHeight: 300, color: 'var(--fg-muted)' }}>
                正在渲染净值对比 SVG 曲线…
              </div>
            }
          >
            <ScenarioEquitySvgChart
              points={run.equity_curve ?? []}
              benchmarkPoints={benchmarkPoints}
              benchmarkLabel={String(summary.benchmark_code || benchmarkCode || '000300.XSHG')}
              pricingMode={String(summary.pricing_mode || pricingMode || 'hfq')}
              weightModeLabel={weightModeLabel}
            />
          </Suspense>
        </div>
        <div className="xl:col-span-5 min-w-0">
          <Suspense
            fallback={
              <div className="surface-2-card rounded-2xl p-6 text-xs text-center" style={{ minHeight: 300, color: 'var(--fg-muted)' }}>
                正在渲染单票收益贡献 SVG 柱图…
              </div>
            }
          >
            <StockContributionChart items={contributions} onPickStock={onPickStock} />
          </Suspense>
        </div>
      </div>

      {/* Per-Stock Contribution & Drawdown Table */}
      <div
        className="surface-2-card rounded-2xl overflow-hidden border"
        style={{ borderColor: 'var(--border-subtle)' }}
        data-testid="stock-contribution-table"
      >
        <div className="px-3.5 py-2.5 border-b flex items-center justify-between gap-2" style={{ borderColor: 'var(--border-subtle)' }}>
          <strong className="text-xs" style={{ color: 'var(--fg-primary)' }}>
            单票收益贡献与最大回撤明细（共 {contributions.length} 只）
          </strong>
          <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            点击股票名称直达 04 个股尽调 K 线
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse tabular">
            <thead>
              <tr
                className="text-left border-b"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
              >
                <th className="py-2 px-3">标的</th>
                <th className="py-2 px-2 text-right">初始权重</th>
                <th className="py-2 px-2 text-right">区间涨跌</th>
                <th className="py-2 px-2 text-right">收益贡献 (pp)</th>
                <th className="py-2 px-2 text-right">相对基准超额</th>
                <th className="py-2 px-2 text-right">单票最大回撤</th>
                <th className="py-2 px-3 text-right">估值状态</th>
              </tr>
            </thead>
            <tbody>
              {contributions.map((item) => {
                const code6 = item.stock_code.split('.')[0];
                return (
                  <tr
                    key={item.stock_code}
                    className="border-b last:border-b-0"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <td className="py-2 px-3">
                      <button
                        type="button"
                        onClick={() => onPickStock?.(code6)}
                        className="inline-flex items-center gap-1 font-semibold cursor-pointer hover:underline text-left"
                        style={{ color: 'var(--fg-primary)', background: 'transparent', border: 'none', padding: 0 }}
                        data-action={`open-stock-${code6}`}
                      >
                        <span>{item.canonical_name || code6}</span>
                        <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                          {code6}
                        </span>
                        <ArrowUpRight size={11} style={{ color: 'var(--accent)' }} />
                      </button>
                    </td>
                    <td className="py-2 px-2 text-right">{(item.weight * 100).toFixed(1)}%</td>
                    <td className="py-2 px-2 text-right font-semibold" style={{ color: toneColor(item.return_pct) }}>
                      {fmtSignedPct(item.return_pct)}
                    </td>
                    <td className="py-2 px-2 text-right font-bold" style={{ color: toneColor(item.contribution_pct) }}>
                      {item.contribution_pct > 0 ? '+' : ''}
                      {item.contribution_pct.toFixed(2)}pp
                    </td>
                    <td className="py-2 px-2 text-right" style={{ color: toneColor(item.excess_vs_benchmark_pct) }}>
                      {fmtSignedPct(item.excess_vs_benchmark_pct)}
                    </td>
                    <td className="py-2 px-2 text-right" style={{ color: item.stock_max_drawdown_pct != null ? 'var(--down)' : 'var(--fg-muted)' }}>
                      {item.stock_max_drawdown_pct != null ? `${item.stock_max_drawdown_pct.toFixed(2)}%` : '—'}
                    </td>
                    <td className="py-2 px-3 text-right">
                      <span
                        className="px-2 py-0.5 rounded-full text-[11px]"
                        style={{
                          background: item.is_stale_mark ? 'rgba(245,158,11,0.14)' : 'var(--surface-1)',
                          color: item.is_stale_mark ? 'var(--gold)' : 'var(--fg-muted)',
                        }}
                      >
                        {item.is_stale_mark ? '停牌沿用前收' : '正常收盘'}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Single Bottom Collapsed Details: Methodology & A-Share Matching Constraints */}
      <details
        className="surface-2-card rounded-xl px-3.5 py-2.5 text-xs"
        data-panel="scenario-methodology-details"
      >
        <summary
          className="cursor-pointer font-semibold inline-flex items-center gap-1.5"
          style={{ color: 'var(--fg-secondary)' }}
        >
          <Info size={14} style={{ color: 'var(--accent)' }} />
          <span>口径与 A 股涨跌停撮合说明</span>
        </summary>
        <div className="mt-3 space-y-2" style={{ color: 'var(--fg-secondary)' }}>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 tabular">
            <span>入场价：首个有效开盘价</span>
            <span>复权：{run.pricing_mode === 'raw' ? '原始价' : '后复权 (hfq)'}</span>
            <span>持仓方式：{String(summary.rebalance_frequency || rebalanceFrequency)}</span>
            <span>权重口径：{weightModeLabel}</span>
            <span>基准：{policyLabel(summary.benchmark_code, benchmarkCode)}</span>
            <span>
              成本：{run.cost_model === 'simple_bps_v1'
                ? `买 ${numberValue(costSummary.buy_cost_bps, 1)} / 卖 ${numberValue(costSummary.sell_cost_bps, 1)} / 滑点 ${numberValue(costSummary.slippage_bps, 1)} BPS`
                : '零费用'}
            </span>
            <span>记录编号：{run.run_id}</span>
          </div>
          {Boolean(weightResolution.fallback_to_equal) && (
            <p className="m-0" style={{ color: 'var(--gold)' }}>
              ADR-02 权重提示：部分标的在建仓日缺少有效流通市值（{String((weightResolution.missing_market_cap_symbols as string[] | undefined)?.join('、') || '—')}），已自动回退为等权且不填零。
            </p>
          )}
          <div className="flex flex-wrap items-center gap-4 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <span className="inline-flex items-center gap-1">
              <ShieldCheck size={13} style={{ color: 'var(--accent)' }} />
              A 股真实约束核查：{String(constraintSummary.status || 'not_checked')}
            </span>
            <span>涨停观测 {Number(limitEvents.real_limit_up_days ?? 0)} 股日</span>
            <span>跌停观测 {Number(limitEvents.real_limit_down_days ?? 0)} 股日</span>
            <span>停牌沿用前收 {Number(suspensionInfo.suspended_day_count ?? 0)} 股日</span>
            {Number.isFinite(grossReturn) && run.cost_model === 'simple_bps_v1' && (
              <span>毛收益 {fmtSignedPct(grossReturn)}</span>
            )}
          </div>
        </div>
      </details>
    </div>
  );
}
