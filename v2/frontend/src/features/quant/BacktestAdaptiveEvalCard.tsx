import React from 'react';
import { Award, Compass, GitMerge, Layers, ShieldAlert, TrendingUp } from 'lucide-react';
import type {
  QuantBacktestKpis,
  QuantEraSliceMetrics,
  QuantHistoricalRegimeScore,
} from '../../api/quant';

interface BacktestAdaptiveEvalCardProps {
  kpis: QuantBacktestKpis;
  onSelectRegime?: (regimeId: string) => void;
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function fmtSignedPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${v > 0 ? '+' : ''}${(v * 100).toFixed(digits)}%`;
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return v.toFixed(digits);
}

function fmtSignedNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${v > 0 ? '+' : ''}${v.toFixed(digits)}`;
}

function retColor(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'var(--fg-muted)';
  if (v > 0.0001) return '#ef4444';
  if (v < -0.0001) return '#10b981';
  return 'var(--fg-secondary)';
}

const GRADE_STYLE: Record<
  QuantHistoricalRegimeScore['grade'],
  { label: string; bg: string; color: string; border: string }
> = {
  excel: {
    label: '🏆 优异',
    bg: 'rgba(16, 185, 129, 0.14)',
    color: '#10b981',
    border: 'rgba(16, 185, 129, 0.35)',
  },
  pass: {
    label: '✓ 过关',
    bg: 'rgba(59, 130, 246, 0.12)',
    color: '#3b82f6',
    border: 'rgba(59, 130, 246, 0.30)',
  },
  weak: {
    label: '△ 偏弱',
    bg: 'rgba(245, 158, 11, 0.14)',
    color: '#d97706',
    border: 'rgba(245, 158, 11, 0.32)',
  },
  fail: {
    label: '✕ 雷区',
    bg: 'rgba(239, 68, 68, 0.14)',
    color: '#ef4444',
    border: 'rgba(239, 68, 68, 0.32)',
  },
};

function EraMiniRow({
  label,
  era,
  fallback,
}: {
  label: string;
  era?: QuantEraSliceMetrics | null;
  fallback?: {
    trading_days: number;
    annual_return: number | null;
    sharpe: number | null;
    sharpe_delta: number | null;
    max_drawdown: number | null;
    drawdown_ratio: number | null;
    positive_year_ratio: number | null;
  };
}) {
  const row = era
    ? {
        trading_days: era.trading_days,
        annual_return: era.annual_return,
        sharpe: era.sharpe,
        sharpe_delta: era.sharpe_delta,
        max_drawdown: era.max_drawdown,
        drawdown_ratio: era.drawdown_ratio,
        positive_year_ratio: era.positive_year_ratio,
      }
    : fallback;

  if (!row) {
    return (
      <tr>
        <td style={{ fontWeight: 600 }}>{label}</td>
        <td colSpan={5} style={{ color: 'var(--fg-muted)', textAlign: 'center' }}>
          区间未覆盖
        </td>
      </tr>
    );
  }
  return (
    <tr>
      <td style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
        {label}
        <span style={{ fontSize: 10.5, color: 'var(--fg-muted)', marginLeft: 4 }}>
          ({row.trading_days}d)
        </span>
      </td>
      <td className="tabular-nums" style={{ color: retColor(row.annual_return), fontWeight: 600 }}>
        {fmtSignedPct(row.annual_return, 1)}
      </td>
      <td className="tabular-nums">
        {fmtNum(row.sharpe, 2)}
        {row.sharpe_delta !== null && (
          <span style={{ fontSize: 10.5, color: row.sharpe_delta >= 0.35 ? '#10b981' : 'var(--fg-muted)', marginLeft: 3 }}>
            ({fmtSignedNum(row.sharpe_delta, 2)})
          </span>
        )}
      </td>
      <td className="tabular-nums" style={{ color: '#10b981' }}>
        {fmtPct(row.max_drawdown, 1)}
      </td>
      <td className="tabular-nums">
        {row.drawdown_ratio !== null ? `${row.drawdown_ratio.toFixed(2)}×` : '—'}
      </td>
      <td className="tabular-nums">{fmtPct(row.positive_year_ratio, 0)}</td>
    </tr>
  );
}

export const BacktestAdaptiveEvalCard: React.FC<BacktestAdaptiveEvalCardProps> = ({
  kpis,
  onSelectRegime,
}) => {
  const bc = kpis.benchmark_comparison;
  const es = kpis.era_slices;
  const hrs = kpis.historical_regime_scores ?? [];
  const sp = kpis.scenario_portrait;
  const pc = kpis.portfolio_complementarity;

  if (!bc && !es && hrs.length === 0 && !sp && !pc) {
    return null;
  }

  const mainScores = hrs.filter((r) => r.kind === 'main_cycle');
  const stressScores = hrs.filter((r) => r.kind === 'stress_window' || r.kind === 'custom');

  return (
    <div
      className="quant-section-card sp-col-12"
      data-testid="quant-bt-adaptive-eval-card"
      style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
    >
      <div className="quant-card-header" style={{ marginBottom: 0 }}>
        <div className="quant-card-title" style={{ fontSize: 13.5 }}>
          <Compass size={15} />
          <span>自适应客观评价（同期基准 · 双窗制度切片 · 历史剧本通关单 · 组合互补雷达）</span>
        </div>
        <div className="flex flex-wrap items-center gap-2" style={{ fontSize: 11.5 }}>
          {sp && (
            <span
              className="quant-badge quant-badge-ok"
              data-testid="quant-adaptive-suggested-role"
            >
              推荐定位：{sp.suggested_role_label}
            </span>
          )}
          {sp?.regime_summary && (
            <span className="quant-badge" data-testid="quant-adaptive-regime-summary">
              剧本通关：🏆{sp.regime_summary.excel} · ✓{sp.regime_summary.pass} · △{sp.regime_summary.weak} · ✕{sp.regime_summary.fail}
            </span>
          )}
          <span className="quant-badge">0-LLM 客观玻璃箱</span>
        </div>
      </div>

      {/* 3-Column Compact Glassbox Grid */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: 12,
        }}
      >
        {/* Column 1: Relative Benchmark & Dual-Era Slices */}
        <div
          className="rounded-lg border p-3"
          style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-subtle, rgba(148,163,184,0.04))' }}
          data-testid="quant-adaptive-era-panel"
        >
          <div className="flex items-center justify-between mb-2">
            <span className="flex items-center gap-1.5 text-xs font-semibold">
              <TrendingUp size={13} />
              <span>① 同期基准对照与双窗制度切片</span>
            </span>
            {bc?.has_real_benchmark && (
              <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
                基准 {bc.benchmark_code}：夏普 {fmtNum(bc.benchmark_sharpe, 2)} · 回撤 {fmtPct(bc.benchmark_max_drawdown, 1)}
              </span>
            )}
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="quant-table" style={{ fontSize: 11.5 }}>
              <thead>
                <tr>
                  <th>评估窗口</th>
                  <th>年化</th>
                  <th>夏普(Δ)</th>
                  <th>回撤</th>
                  <th>回撤比</th>
                  <th>正年比</th>
                </tr>
              </thead>
              <tbody>
                <EraMiniRow
                  label="全周期"
                  fallback={{
                    trading_days: kpis.trading_days,
                    annual_return: kpis.annual_return,
                    sharpe: kpis.sharpe_annual,
                    sharpe_delta: bc?.sharpe_delta ?? null,
                    max_drawdown: kpis.max_drawdown,
                    drawdown_ratio: bc?.drawdown_ratio ?? null,
                    positive_year_ratio: bc?.positive_year_ratio ?? null,
                  }}
                />
                <EraMiniRow label="2019+ 现代窗" era={es?.modern_era_2019_plus} />
                <EraMiniRow label="2024+ 国九条" era={es?.guojiutiao_era_2024_plus} />
              </tbody>
            </table>
          </div>

          {es?.full_period_stress && (
            <div
              className="mt-2 rounded-md border px-2.5 py-1.5 text-[11px]"
              style={{
                borderColor: es.full_period_stress.has_severe_full_drawdown
                  ? 'rgba(245, 158, 11, 0.45)'
                  : 'var(--border-subtle)',
                background: es.full_period_stress.has_severe_full_drawdown
                  ? 'rgba(245, 158, 11, 0.08)'
                  : 'transparent',
                color: 'var(--fg-secondary)',
              }}
              data-testid="quant-adaptive-full-stress-box"
            >
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span>
                  <ShieldAlert size={11} className="inline mr-1" />
                  <strong>全周期压力透明：</strong>最大回撤{' '}
                  <strong style={{ color: es.full_period_stress.has_severe_full_drawdown ? '#d97706' : 'var(--fg-primary)' }}>
                    {fmtPct(es.full_period_stress.full_max_drawdown, 1)}
                  </strong>
                </span>
                {es.full_period_stress.pre_2019_max_drawdown !== null && (
                  <span>2019前最大回撤 {fmtPct(es.full_period_stress.pre_2019_max_drawdown, 1)}</span>
                )}
                {es.full_period_stress.worst_year && (
                  <span>
                    最痛年份 {es.full_period_stress.worst_year.year} ({fmtSignedPct(es.full_period_stress.worst_year.strategy_return, 1)})
                  </span>
                )}
                {es.full_period_stress.worst_regime && (
                  <span>
                    最痛剧本 {es.full_period_stress.worst_regime.short_label} ({fmtPct(es.full_period_stress.worst_regime.max_drawdown, 1)})
                  </span>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Column 2: Historical Regime Clearance Sheet */}
        <div
          className="rounded-lg border p-3"
          style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-subtle, rgba(148,163,184,0.04))' }}
          data-testid="quant-adaptive-regime-sheet"
        >
          <div className="flex items-center justify-between mb-2">
            <span className="flex items-center gap-1.5 text-xs font-semibold">
              <Layers size={13} />
              <span>② A 股历史剧本通关成绩单（点击切反向选将）</span>
            </span>
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
              {mainScores.length} 主周期 · {stressScores.length} 压力/自定义
            </span>
          </div>

          {hrs.length === 0 ? (
            <div className="text-xs py-4 text-center" style={{ color: 'var(--fg-muted)' }}>
              当前回测区间与历史剧本重叠不足，暂无剧本通关数据
            </div>
          ) : (
            <div style={{ maxHeight: 245, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 5 }}>
              {hrs.map((r) => {
                const gs = GRADE_STYLE[r.grade] ?? GRADE_STYLE.weak;
                return (
                  <button
                    key={r.regime_id}
                    type="button"
                    onClick={() => onSelectRegime?.(r.regime_id)}
                    className="flex items-center justify-between gap-2 rounded-md border px-2 py-1 text-left transition-colors"
                    style={{
                      borderColor: gs.border,
                      background: 'var(--bg-card, transparent)',
                      fontSize: 11.5,
                      cursor: onSelectRegime ? 'pointer' : 'default',
                    }}
                    title={`点击查看「${r.name}」全库策略反向选将排行榜`}
                    data-testid={`quant-regime-score-row-${r.regime_id}`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span
                          className="rounded px-1.5 py-0.5 text-[10px] font-bold"
                          style={{ background: gs.bg, color: gs.color }}
                        >
                          {gs.label}
                        </span>
                        <span className="truncate font-medium" style={{ color: 'var(--fg-primary)' }}>
                          {r.short_label}
                        </span>
                        {r.kind === 'stress_window' && (
                          <span className="text-[10px]" style={{ color: '#d97706' }}>
                            [压力窗]
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2.5 tabular-nums shrink-0 text-[11px]">
                      <span style={{ color: retColor(r.strategy_return), fontWeight: 600 }}>
                        {fmtSignedPct(r.strategy_return, 1)}
                      </span>
                      <span style={{ color: 'var(--fg-muted)' }}>
                        超额 {fmtSignedPct(r.excess_return, 1)}
                      </span>
                      <span style={{ color: 'var(--fg-secondary)' }}>
                        {r.drawdown_ratio !== null ? `${r.drawdown_ratio.toFixed(2)}×` : fmtPct(r.max_drawdown, 1)}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Column 3: Scenario Portrait & Curated Portfolio Complementarity Radar */}
        <div
          className="rounded-lg border p-3 flex flex-col gap-2.5"
          style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-subtle, rgba(148,163,184,0.04))' }}
          data-testid="quant-adaptive-portrait-comp-panel"
        >
          {/* Scenario Portrait */}
          <div>
            <div className="flex items-center gap-1.5 text-xs font-semibold mb-1.5">
              <Award size={13} />
              <span>③ 场景说明书与剧本通关徽章</span>
            </div>
            {sp && (
              <div className="space-y-1.5 text-[11.5px]">
                {sp.proven_regime_badges.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {sp.proven_regime_badges.slice(0, 6).map((b) => (
                      <span
                        key={b.regime_id}
                        className="rounded-full px-2 py-0.5 text-[10.5px] font-semibold"
                        style={{ background: 'rgba(16,185,129,0.14)', color: '#10b981' }}
                      >
                        {b.label}
                      </span>
                    ))}
                  </div>
                )}
                {sp.fail_regime_badges.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {sp.fail_regime_badges.slice(0, 4).map((b) => (
                      <span
                        key={b.regime_id}
                        className="rounded-full px-2 py-0.5 text-[10.5px] font-semibold"
                        style={{ background: 'rgba(239,68,68,0.12)', color: '#ef4444' }}
                      >
                        {b.label}
                      </span>
                    ))}
                  </div>
                )}
                {(sp.best_regimes.length > 0 || sp.weak_regimes.length > 0) && (
                  <div className="text-[11px]" style={{ color: 'var(--fg-secondary)' }}>
                    {sp.best_regimes.length > 0 && (
                      <span className="mr-2">温度计主场：{sp.best_regimes.join(' / ')}</span>
                    )}
                    {sp.weak_regimes.length > 0 && (
                      <span>偏弱：{sp.weak_regimes.join(' / ')}</span>
                    )}
                  </div>
                )}
                {sp.era_divergence_note && (
                  <div
                    className="rounded border px-2 py-1 text-[11px]"
                    style={{
                      borderColor: 'rgba(245,158,11,0.38)',
                      background: 'rgba(245,158,11,0.08)',
                      color: 'var(--fg-primary)',
                    }}
                    data-testid="quant-adaptive-era-divergence-note"
                  >
                    {sp.era_divergence_note}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Curated Portfolio Complementarity Radar */}
          <div className="pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <div className="flex items-center justify-between text-xs font-semibold mb-1.5">
              <span className="flex items-center gap-1.5">
                <GitMerge size={13} />
                <span>精选组合互补雷达（20% 混仓）</span>
              </span>
              {pc && (
                <span
                  className="quant-badge"
                  data-testid="quant-adaptive-comp-verdict"
                  style={{
                    fontSize: 10.5,
                    color:
                      pc.verdict === 'flagship_self'
                        ? 'var(--accent)'
                        : pc.verdict === 'high_diversifier'
                          ? '#10b981'
                          : pc.verdict === 'redundant_overlap'
                            ? '#d97706'
                            : 'var(--fg-secondary)',
                  }}
                >
                  {pc.verdict_label}
                </span>
              )}
            </div>
            {!pc || pc.peers.length === 0 ? (
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                暂无其他已标记「精选/模拟盘」策略可供合舱对比
              </div>
            ) : (
              <div className="space-y-1.5 text-[11px]">
                <div className="flex flex-wrap gap-3 tabular-nums" style={{ color: 'var(--fg-secondary)' }}>
                  <span>
                    最高相关：<strong>{fmtNum(pc.max_correlation, 2)}</strong>
                  </span>
                  <span>
                    ΔSharpe：
                    <strong style={{ color: (pc.marginal_sharpe_delta ?? 0) > 0 ? '#10b981' : '#ef4444' }}>
                      {fmtSignedNum(pc.marginal_sharpe_delta, 3)}
                    </strong>
                  </span>
                  <span>
                    ΔMaxDD：
                    <strong style={{ color: (pc.marginal_dd_delta ?? 0) < 0 ? '#10b981' : '#ef4444' }}>
                      {fmtSignedPct(pc.marginal_dd_delta, 2)}
                    </strong>
                  </span>
                </div>
                <div className="space-y-1">
                  {pc.peers.slice(0, 4).map((peer) => (
                    <div
                      key={peer.strategy_id}
                      className="flex items-center justify-between text-[11px] rounded px-1.5 py-0.5"
                      style={{ background: 'var(--bg-card, rgba(148,163,184,0.06))' }}
                    >
                      <span className="truncate max-w-[140px]" title={peer.strategy_name}>
                        {peer.strategy_name}
                      </span>
                      <span className="tabular-nums shrink-0" style={{ color: 'var(--fg-muted)' }}>
                        ρ={fmtNum(peer.correlation, 2)} · ΔS={fmtSignedNum(peer.marginal_sharpe_delta, 3)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
