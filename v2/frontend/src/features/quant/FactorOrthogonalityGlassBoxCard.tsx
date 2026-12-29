import React, { useCallback, useEffect, useState } from 'react';
import { ArrowUpRight, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  runQuantFactorOrthogonalityCheck,
  type QuantFactorExtremeSample,
  type QuantFactorOrthogonalityResponse,
} from '../../api/quant';
import { GlassBoxExplainCard, toast } from '../../components/ui';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import type { MetricBenchmarkEval } from './quantVerdictEngine';
import { useRequestGuard } from './useLatestAsync';

export interface FactorOrthogonalityGlassBoxCardProps {
  factorId: string;
  evalRunId: string;
  primaryHorizon: number;
  startDate?: string;
  endDate?: string;
  extremeSamples?: QuantFactorExtremeSample[];
  onOpenTerminal1m?: (symbol: string, tradeDate: string) => void;
  onResultChange?: (res: QuantFactorOrthogonalityResponse | null) => void;
  retentionMetric?: MetricBenchmarkEval | null;
  r2Metric?: MetricBenchmarkEval | null;
  /** Optional precomputed result from one-click diagnostic to skip duplicate network fetch */
  precomputedResult?: QuantFactorOrthogonalityResponse | null;
}

function fmtNum(v: number | null | undefined, digits = 4): string {
  return v != null && Number.isFinite(v) ? v.toFixed(digits) : 'NULL';
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  return v != null && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : 'NULL';
}

export default function FactorOrthogonalityGlassBoxCard({
  factorId,
  evalRunId,
  primaryHorizon,
  startDate,
  endDate,
  extremeSamples = [],
  onOpenTerminal1m,
  onResultChange,
  retentionMetric,
  r2Metric,
  precomputedResult,
}: FactorOrthogonalityGlassBoxCardProps) {
  const [data, setData] = useState<QuantFactorOrthogonalityResponse | null>(precomputedResult ?? null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const checkGuard = useRequestGuard();

  const runCheck = useCallback(async () => {
    if (!factorId) return;
    const token = checkGuard.nextToken();
    setLoading(true);
    setError(null);
    onResultChange?.(null);
    try {
      const res = await runQuantFactorOrthogonalityCheck({
        factor_id: factorId,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        primary_horizon: primaryHorizon,
        max_sample_days: 40,
        top_k: 5,
        orthogonalize_top_n: 3,
      });
      if (!checkGuard.isCurrent(token)) return;
      setData(res);
      onResultChange?.(res);
    } catch (err: unknown) {
      if (!checkGuard.isCurrent(token)) return;
      const msg = err instanceof Error ? err.message : '183 维正交照妖镜计算失败';
      setError(msg);
      onResultChange?.(null);
      toast.error(msg);
    } finally {
      if (checkGuard.isCurrent(token)) setLoading(false);
    }
  }, [factorId, startDate, endDate, primaryHorizon, onResultChange, checkGuard]);

  useEffect(() => {
    if (precomputedResult !== undefined) {
      checkGuard.invalidate();
      setData(precomputedResult);
      setError(null);
      setLoading(false);
      onResultChange?.(precomputedResult);
      return;
    }
    if (!factorId || !evalRunId) return;
    void runCheck();
  }, [factorId, evalRunId, precomputedResult, runCheck, onResultChange, checkGuard]);

  const topSamples = extremeSamples.filter((s) => s.side === 'top');
  const botSamples = extremeSamples.filter((s) => s.side === 'bottom');
  const before = data?.ic_comparison?.before;
  const after = data?.ic_comparison?.after;
  const retention = data?.ic_comparison?.ic_retention_ratio;

  return (
    <section
      className="sp-bento-12 sp-bento-stretch"
      data-testid="quant-orthogonality-mirror-card"
    >
      <div
        className={`quant-card space-y-3 ${extremeSamples.length > 0 ? 'sp-col-7' : 'sp-col-12'}`}
        data-testid="quant-orthogonality-glassbox-col"
      >
        <div className="quant-card-header">
          <div className="quant-card-title">
            <ShieldCheck size={15} />
            <span>183 维传统因子防换皮正交照妖镜（`cn_factor_daily` · 0 LLM）</span>
          </div>
          <button
            type="button"
            className="quant-btn"
            disabled={loading || !factorId}
            onClick={() => void runCheck()}
            data-testid="quant-run-orthogonality-btn"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? '正交扫描中…' : '重跑 183 维扫描'}</span>
          </button>
        </div>

        {loading && !data ? (
          <div className="py-5 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在通过 DuckDB 只读扫描 cn_factor_daily 183 维指标并执行 Top 3 截面 OLS 正交剥离…
          </div>
        ) : error ? (
          <div className="rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
            {error}
          </div>
        ) : data && data.status === 'ready' && data.glassbox ? (
          <GlassBoxExplainCard
            title={`${data.factor_id} · 183 维 Spearman Top 5 相关性 & Top 3 OLS 正交残差对照（${data.sample_days} 抽样日）`}
            defaultExpanded={true}
            formula={data.glassbox.formula}
            substitution={data.glassbox.substitution}
            lineage={{
              datasets: data.glassbox.lineage.datasets,
              asOfDate: data.glassbox.lineage.as_of_date,
              availabilityNote: data.glassbox.lineage.availability_note,
              limitations: data.glassbox.lineage.limitations,
            }}
            breakdown={
              <div className="space-y-3">
                {/* Before vs After OLS Comparison Cards */}
                <div className="grid grid-cols-2 xl:grid-cols-4 gap-2">
                  <div
                    className="rounded-lg p-2.5"
                    style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
                  >
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      剥离前 RankIC (T+{data.primary_horizon})
                    </div>
                    <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                      {fmtNum(before?.rank_ic_mean, 4)}
                    </div>
                    <div className="text-[10px] tabular-nums" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      ICIR {fmtNum(before?.rank_icir, 3)} · 胜率 {fmtPct(before?.rank_ic_win_rate)}
                    </div>
                  </div>

                  <div
                    className="rounded-lg p-2.5"
                    style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
                  >
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      Top 3 OLS 正交残差 RankIC
                    </div>
                    <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>
                      {fmtNum(after?.rank_ic_mean, 4)}
                    </div>
                    <div className="text-[10px] tabular-nums" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      ICIR {fmtNum(after?.rank_icir, 3)} · 胜率 {fmtPct(after?.rank_ic_win_rate)}
                    </div>
                  </div>

                  <div
                    className="rounded-lg p-2.5"
                    style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
                  >
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      RankIC 残差留存比
                    </div>
                    <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                      {fmtPct(retention, 1)}
                    </div>
                    <div className="text-[10px] tabular-nums" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      ICIR 留存 {fmtPct(data.ic_comparison?.icir_retention_ratio, 1)}
                    </div>
                    <MetricBenchmarkBadge metric={retentionMetric} compact />
                  </div>

                  <div
                    className="rounded-lg p-2.5"
                    style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
                  >
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      Top 3 传统因子截面解释 R²
                    </div>
                    <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                      {fmtPct(data.mean_ols_r2, 1)}
                    </div>
                    <div className="text-[10px] tabular-nums" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      扫描 {data.candidate_dim_count}/{data.total_qdc_columns} 维 · {data.elapsed_seconds}s
                    </div>
                    <MetricBenchmarkBadge metric={r2Metric} compact />
                  </div>
                </div>

                {/* Top 5 Traditional Correlated Factors Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px] border-collapse tabular-nums">
                    <thead>
                      <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                        <th className="text-left py-1 pr-2 font-normal">Top 5 相似传统因子</th>
                        <th className="text-left py-1 pr-2 font-normal">类别</th>
                        <th className="text-right py-1 pr-2 font-normal">日均 Spearman ρ</th>
                        <th className="text-right py-1 pr-2 font-normal">|ρ|</th>
                        <th className="text-right py-1 pr-2 font-normal">有效日 / 日均重合股</th>
                        <th className="text-center py-1 font-normal">OLS 剥离</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.top_correlated.map((item, idx) => (
                        <tr
                          key={item.column}
                          style={{ borderBottom: '1px dashed var(--glassbox-border)' }}
                        >
                          <td className="py-1 pr-2 font-medium" style={{ color: 'var(--fg-primary)' }}>
                            <span className="font-mono">{item.column}</span>{' '}
                            <span style={{ color: 'var(--glassbox-fg-muted)' }}>· {item.label}</span>
                          </td>
                          <td className="py-1 pr-2" style={{ color: 'var(--glassbox-fg-muted)' }}>
                            {item.category}
                          </td>
                          <td
                            className="py-1 pr-2 text-right font-semibold"
                            style={{
                              color: item.mean_spearman_corr >= 0 ? 'var(--up)' : 'var(--down)',
                            }}
                          >
                            {item.mean_spearman_corr > 0 ? '+' : ''}
                            {item.mean_spearman_corr.toFixed(4)}
                          </td>
                          <td className="py-1 pr-2 text-right">{item.abs_spearman_corr.toFixed(4)}</td>
                          <td className="py-1 pr-2 text-right" style={{ color: 'var(--glassbox-fg-muted)' }}>
                            {item.valid_days} 日 / {item.avg_overlap_stocks} 只
                          </td>
                          <td className="py-1 text-center">
                            {idx < 3 ? (
                              <span
                                className="rounded px-1.5 py-0.5 text-[10px]"
                                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                              >
                                已正交
                              </span>
                            ) : (
                              <span className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                                参照
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            }
          />
        ) : data ? (
          <div className="py-3 text-xs" style={{ color: 'var(--fg-muted)' }}>
            183 维正交扫描暂不可用：{data.reason || data.status}（遵循 ADR-02 不补零）。
          </div>
        ) : null}
      </div>

      {/* Extreme Samples List -> One-Click Jump to Market Terminal 1m Intraday Replay */}
      {extremeSamples.length > 0 ? (
        <div className="quant-card space-y-2.5 sp-col-5" data-testid="quant-extreme-samples-card">
          <div className="quant-card-header" style={{ marginBottom: 4 }}>
            <div className="quant-card-title" style={{ fontSize: 13.5 }}>
              <ArrowUpRight size={15} />
              <span>
                多空极值样本榜（{extremeSamples[0].trade_day} · 点直达 1m 分时）
              </span>
            </div>
          </div>
          <div className="flex flex-col gap-2.5">
            {[
              { title: '因子值 Top 10（多头极值组）', rows: topSamples, tone: 'var(--up)' },
              { title: '因子值 Bottom 10（空头极值组）', rows: botSamples, tone: 'var(--down)' },
            ].map((group) => (
              <div
                key={group.title}
                className="rounded-lg p-2.5 border overflow-x-auto overflow-y-auto"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-subtle)',
                  maxHeight: 224,
                }}
              >
                <div className="text-xs font-semibold mb-1.5" style={{ color: group.tone }}>
                  {group.title}
                </div>
                <table className="w-full text-[11px] border-collapse tabular-nums">
                  <thead>
                    <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                      <th className="text-left py-1 pr-2 font-normal whitespace-nowrap">标的</th>
                      <th className="text-left py-1 pr-2 font-normal whitespace-nowrap">行业</th>
                      <th className="text-right py-1 pr-2 font-normal whitespace-nowrap">标准值</th>
                      <th className="text-right py-1 font-normal whitespace-nowrap">1m</th>
                    </tr>
                  </thead>
                  <tbody>
                    {group.rows.map((s) => (
                      <tr
                        key={`${s.side}-${s.instrument_id}`}
                        onClick={() => onOpenTerminal1m?.(s.instrument_id, s.trade_day)}
                        className="cursor-pointer hover:bg-[var(--surface-1-solid)]"
                        style={{ borderBottom: '1px dashed var(--border-subtle)' }}
                        data-testid={`quant-extreme-sample-${s.side}-${s.code6}`}
                      >
                        <td className="py-1 pr-2 font-medium whitespace-nowrap" style={{ color: 'var(--fg-primary)' }}>
                          {s.name} <span className="font-mono opacity-70">{s.code6}</span>
                        </td>
                        <td className="py-1 pr-2 whitespace-nowrap" style={{ color: 'var(--fg-muted)' }}>
                          {s.sw_l1_name || '--'}
                        </td>
                        <td className="py-1 pr-2 text-right font-mono whitespace-nowrap" style={{ color: group.tone }}>
                          {fmtNum(s.factor_value, 3)}
                        </td>
                        <td className="py-1 text-right whitespace-nowrap">
                          <span
                            className="inline-flex items-center gap-0.5 text-[10px]"
                            style={{ color: 'var(--accent)' }}
                          >
                            <span>1m</span>
                            <ArrowUpRight size={11} />
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}
