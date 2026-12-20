import { lazy, Suspense, useState } from 'react';
import { AlertTriangle, FilePlus2 } from 'lucide-react';
import {
  quickCreateResearchEvent,
  type BacktestAnalytics,
  type BacktestIndustryAttribution,
  type BacktestIndustryCurve,
  type BacktestRebalanceFrequency,
  type BacktestRun,
} from '../../api/client';
import { MagicCard, NumberTicker, toast } from '../ui';
import { ReturnsCalendar } from './ReturnsCalendar';
import { numberValue, policyLabel, summaryNumber } from './BacktestTypes';

const BacktestEquityChart = lazy(() => import('./BacktestEquityChart'));
const BacktestAnalyticsPanel = lazy(() =>
  import('../BacktestAnalyticsPanel').then((module) => ({ default: module.BacktestAnalyticsPanel })),
);
const BacktestIndustryAttributionPanel = lazy(() =>
  import('../BacktestIndustryAttributionPanel').then((module) => ({
    default: module.BacktestIndustryAttributionPanel,
  })),
);
const BacktestIndustryCurvePanel = lazy(() =>
  import('../BacktestIndustryCurvePanel').then((module) => ({ default: module.BacktestIndustryCurvePanel })),
);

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
}

export function BacktestResultSummary({
  run,
  analytics,
  analyticsLoading,
  analyticsError,
  industryAttribution,
  industryAttributionLoading,
  industryAttributionError,
  onRefreshIndustryAttribution,
  industryCurve,
  industryCurveLoading,
  industryCurveError,
  onRefreshIndustryCurve,
  pricingMode,
  onPricingModeSelect,
  benchmarkCode,
  rebalanceFrequency,
  loading,
  section,
  resolvedDomainId,
  resolvedMinWeight,
}: BacktestResultSummaryProps) {
  const [pushingEvent, setPushingEvent] = useState(false);
  const [pushedEventId, setPushedEventId] = useState<string | null>(null);

  const summary = run.summary;
  const costSummary = (summary?.cost_summary ?? {}) as Record<string, unknown>;
  const grossReturn = summary?.gross_return_pct;
  const netReturn = summary?.net_return_pct ?? grossReturn;

  async function handlePushToResearch() {
    if (pushingEvent) return;
    const symbols = (run.positions ?? [])
      .map((p) => String(p.stock_code || '').trim())
      .filter(Boolean)
      .slice(0, 50);
    if (!symbols.length) {
      toast.info('当前回测结果没有可推送的成分标的');
      return;
    }
    setPushingEvent(true);
    try {
      const purityNote = resolvedMinWeight != null ? ` · 纯度≥${resolvedMinWeight}` : '';
      const title = resolvedDomainId
        ? `题材快检 · ${resolvedDomainId}${purityNote} (${run.entry_date})`
        : `题材快检组合 (${run.entry_date} · ${symbols.length}只)`;
      const res = await quickCreateResearchEvent({
        title,
        symbols,
        hypothesis_note: `来自题材快检回测 ${run.run_id}（区间 ${run.entry_date} ~ ${run.exit_date}，口径 ${run.pricing_mode ?? pricingMode}，调仓 ${String(summary?.rebalance_frequency || rebalanceFrequency)}，组合收益 ${numberValue(netReturn)}%）。`,
        source_surface: 'backtest',
        domain_id: resolvedDomainId ?? null,
        entry_date: run.entry_date,
        benchmark_symbol: String(summary?.benchmark_code || benchmarkCode || '000300.XSHG'),
      });
      if (!res.ok || !res.data) {
        throw new Error(res.error || '推送研究事件失败');
      }
      const eid = res.data.event.research_event_id;
      setPushedEventId(eid);
      toast.success(
        res.data.already_exists
          ? `同批回测事件已存在（${eid}），可直接前往研究跟踪结算`
          : `已一键推送至研究跟踪（${eid}，0 LLM）`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '推送研究事件失败');
    } finally {
      setPushingEvent(false);
    }
  }

  return (
    <div className="space-y-4" data-panel="backtest-result-summary">
      {section !== 'attribution' && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
          <div className="flex flex-wrap items-center gap-3 tabular" style={{ color: 'var(--fg-secondary)' }}>
            <strong style={{ color: 'var(--fg-primary)' }}>回测结果 {run.run_id}</strong>
            <span>区间 {run.entry_date} → {run.exit_date}</span>
            <span>标的 {run.position_count} 只</span>
            <span>口径 {run.pricing_mode ?? pricingMode}</span>
          </div>
          <div className="flex items-center gap-2">
            {pushedEventId && (
              <a
                href={`/?view=research&research_event_id=${encodeURIComponent(pushedEventId)}`}
                className="underline font-semibold"
                style={{ color: 'var(--accent)' }}
              >
                查看研究事件 →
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
              <span>{pushingEvent ? '推送中…' : '一键推送为研究事件'}</span>
            </button>
          </div>
        </div>
      )}

      {section !== 'attribution' && (
        <div className="backtest-result-grid">
          <MagicCard className="rounded-2xl p-3.5">
            <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
              {run.cost_model === 'simple_bps_v1' ? '组合净收益' : '组合毛收益'}
            </span>
            <strong
              className="text-xl font-bold block mt-1 tabular"
              style={{
                color:
                  Number(netReturn) > 0
                    ? 'var(--up)'
                    : Number(netReturn) < 0
                      ? 'var(--down)'
                      : 'var(--fg-primary)',
              }}
            >
              {Number.isFinite(Number(netReturn)) ? (
                <NumberTicker
                  value={Number(netReturn)}
                  decimals={2}
                  prefix={Number(netReturn) > 0 ? '+' : ''}
                  suffix="%"
                />
              ) : '-'}
            </strong>
            <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              {run.cost_model === 'simple_bps_v1' ? `毛收益 ${numberValue(grossReturn)}%` : `${run.entry_date} ~ ${run.exit_date}`}
            </small>
          </MagicCard>
          <MagicCard className="rounded-2xl p-3.5">
            <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>最终净值</span>
            <strong className="text-xl font-bold block mt-1 tabular" style={{ color: 'var(--fg-primary)' }}>
              {Number.isFinite(Number(summary?.final_portfolio_value)) ? (
                <NumberTicker value={Number(summary?.final_portfolio_value)} decimals={4} />
              ) : summaryNumber(summary, 'final_portfolio_value', 4)}
            </strong>
            <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>初始资金 = 1.0000</small>
          </MagicCard>
          <MagicCard className="rounded-2xl p-3.5">
            <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>可执行成员</span>
            <strong className="text-xl font-bold block mt-1 tabular" style={{ color: 'var(--fg-primary)' }}>
              <NumberTicker value={run.position_count} decimals={0} />
            </strong>
            <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>等权固定目标权重</small>
          </MagicCard>
          <MagicCard className="rounded-2xl p-3.5">
            <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>停牌沿用前收</span>
            <strong className="text-xl font-bold block mt-1 tabular" style={{ color: Number(summary?.stale_mark_position_count) > 0 ? 'var(--gold)' : 'var(--fg-primary)' }}>
              {summaryNumber(summary, 'stale_mark_position_count', 0)}
            </strong>
            <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>相关日期质量为 partial</small>
          </MagicCard>
        </div>
      )}

      {section !== 'attribution' && (
        <>
          <Suspense fallback={<div className="magic-card rounded-2xl p-6 text-xs text-center" style={{ minHeight: 320, color: 'var(--fg-muted)' }}>正在加载 lightweight-charts 三合一交互净值图…</div>}>
            <BacktestEquityChart
              points={run.equity_curve ?? []}
              benchmarkPoints={(analytics?.series as Record<string, unknown> | undefined)?.benchmark_curve as Array<{ trade_date: string; benchmark_value?: number | null; benchmark_nav?: number | null; close?: number | null }> | undefined}
              benchmarkLabel={String(summary?.benchmark_code || benchmarkCode || '000300.XSHG')}
              pricingMode={String(summary?.pricing_mode || pricingMode || 'hfq')}
              rebalanceFrequency={String(summary?.rebalance_frequency || rebalanceFrequency || 'buy_and_hold')}
            />
          </Suspense>
          {Boolean((summary as Record<string, unknown> | undefined)?.rebalance_summary) && (() => {
            const rb = (summary as Record<string, unknown>).rebalance_summary as Record<string, unknown>;
            return (
              <div className="surface-2-card rounded-xl px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-4 tabular" data-panel="backtest-rebalance-summary">
                <strong>定期再平衡摘要（{String(rb.rebalance_frequency)}）</strong>
                <span>调仓次数 {Number(rb.rebalance_date_count ?? 0)}</span>
                <span>累计换手 {((Number(rb.total_turnover ?? 0)) * 100).toFixed(2)}%</span>
                <span>受阻订单 {Number(rb.blocked_order_count ?? 0)} 笔</span>
                <span style={{ color: 'var(--fg-muted)' }}>0 未来数据 · 真实涨跌停/停牌拦截</span>
              </div>
            );
          })()}
          <ReturnsCalendar
            run={run}
            analytics={analytics}
            activePricingMode={pricingMode}
            onPricingModeSelect={onPricingModeSelect}
            switchingPricingMode={loading}
          />
        </>
      )}

      {section !== 'attribution' && analytics && (
        <Suspense fallback={<p className="muted">正在加载量化分析图表…</p>}>
          <BacktestAnalyticsPanel analytics={analytics} />
        </Suspense>
      )}
      {section === 'attribution' && (
        <Suspense fallback={null}>
          <BacktestIndustryAttributionPanel
            attribution={industryAttribution}
            loading={industryAttributionLoading}
            error={industryAttributionError}
            onRefresh={onRefreshIndustryAttribution}
          />
        </Suspense>
      )}
      {section === 'attribution' && (
        <Suspense fallback={null}>
          <BacktestIndustryCurvePanel
            curve={industryCurve}
            loading={industryCurveLoading}
            error={industryCurveError}
            onRefresh={onRefreshIndustryCurve}
          />
        </Suspense>
      )}
      {section !== 'attribution' && !analytics && analyticsLoading && <p className="muted">正在加载量化分析指标…</p>}
      {section !== 'attribution' && !analytics && analyticsError && (
        <p className="quality-coverage-note"><AlertTriangle size={14} />分析层暂不可用，已保留交互净值图：{analyticsError}</p>
      )}
      {section !== 'attribution' && (
        <details className="backtest-readiness-details" open={run.execution_constraint_model === 'a_share_fact_check_v2'}>
          <summary>查看执行口径与质量说明</summary>
          <div className="backtest-policy-grid">
            <span>入场：{policyLabel(run.entry_policy, 'first_valid_open')}</span>
            <span>权重：{policyLabel(run.weight_policy, 'equal_weight_fixed_target')}</span>
            <span>价格：{policyLabel(run.pricing_mode, 'hfq')}</span>
            <span>基准：{policyLabel((summary as Record<string, unknown> | undefined)?.benchmark_code ?? (run.provenance as Record<string, unknown> | undefined)?.benchmark_code, '000300.XSHG')}</span>
            <span>成本：{policyLabel(run.cost_model, 'zero')}</span>
            {run.cost_model === 'simple_bps_v1' && <span>参数：买 {numberValue(costSummary.buy_cost_bps, 1)} / 卖 {numberValue(costSummary.sell_cost_bps, 1)} / 滑点 {numberValue(costSummary.slippage_bps, 1)} BPS</span>}
            <span>执行约束：{policyLabel(run.execution_constraint_model, 'valuation_only')}</span>
            <span>结果 ID：{run.run_id}</span>
          </div>
        </details>
      )}
      {section !== 'attribution' && (
        <div className="backtest-top-positions">
          <strong>收益靠前持仓</strong>
          {run.positions.slice(0, 5).map((position) => (
            <div key={position.stock_code}>
              <span>{position.stock_code} {position.canonical_name || ''}</span>
              <em>{numberValue(position.return_pct)}%</em>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
