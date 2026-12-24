import { ArrowUpRight, Cpu, TrendingUp } from 'lucide-react';
import type { QuantPaperPortfoliosPulse } from '../../api/workspace';
import { MagicCard } from '../../components/ui';

export interface QuantPaperPulseCardProps {
  data: QuantPaperPortfoliosPulse | null;
  loading: boolean;
  error: string | null;
  onOpenQuant: () => void;
}

function fmtSignedPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--';
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function pctColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return 'var(--fg-muted)';
  if (value > 0) return 'var(--up)';
  if (value < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

export function QuantPaperPulseCard({
  data,
  loading,
  error,
  onOpenQuant,
}: QuantPaperPulseCardProps) {
  const items = data?.items ?? [];

  return (
    <MagicCard
      className="p-4 h-full min-w-0 flex flex-col justify-between gap-3"
      aria-label="量化盘后模拟盘快览"
      data-panel="quant-paper-pulse-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Cpu size={15} style={{ color: 'var(--accent)' }} />
          <h3 className="text-sm font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
            量化盘后模拟盘快览
          </h3>
          {data && (
            <span
              className="text-[11px] font-bold px-2 py-0.5 rounded-full tabular"
              style={{
                background: data.pending_eod_count > 0 ? 'var(--gold-bg)' : 'var(--surface-2)',
                color: data.pending_eod_count > 0 ? 'var(--gold)' : 'var(--fg-secondary)',
              }}
            >
              {data.active_count} 活跃
              {data.pending_eod_count > 0 ? ` · ${data.pending_eod_count} 待记账` : ''}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onOpenQuant}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold cursor-pointer"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--accent)',
          }}
        >
          <span>进入量化工作坊</span>
          <ArrowUpRight size={12} />
        </button>
      </div>

      {error ? (
        <div className="surface-2-card rounded-xl p-3 text-xs" style={{ color: 'var(--fg-muted)' }}>
          模拟盘状态读取降级：{error}
        </div>
      ) : items.length > 0 ? (
        <div className="space-y-2 max-h-[340px] overflow-y-auto pr-0.5">
          {items.map((port) => (
            <button
              key={port.portfolio_id}
              type="button"
              onClick={onOpenQuant}
              className="w-full text-left surface-2-card rounded-xl px-3 py-2.5 space-y-1.5 transition hover:border-accent cursor-pointer"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <strong className="text-xs font-bold block truncate" style={{ color: 'var(--fg-primary)' }}>
                    {port.name}
                  </strong>
                  <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                    {port.universe_id} · 基准 {port.benchmark_code} · 持仓 {port.holding_count} 只
                  </span>
                </div>
                <span
                  className="text-[10px] font-bold px-2 py-0.5 rounded-full shrink-0"
                  style={{
                    background: port.pending_eod ? 'var(--gold-bg)' : 'var(--down-bg)',
                    color: port.pending_eod ? 'var(--gold)' : 'var(--down)',
                  }}
                >
                  {port.pending_eod ? '待推进 EOD' : `已记账 ${port.latest_trade_day || ''}`}
                </span>
              </div>

              <div className="grid grid-cols-4 gap-2 text-[11px] tabular pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                <div>
                  <span className="block" style={{ color: 'var(--fg-muted)' }}>净值</span>
                  <strong style={{ color: 'var(--fg-primary)' }}>{port.latest_nav.toFixed(4)}</strong>
                </div>
                <div>
                  <span className="block" style={{ color: 'var(--fg-muted)' }}>当日收益</span>
                  <strong style={{ color: pctColor(port.daily_return_pct) }}>{fmtSignedPct(port.daily_return_pct)}</strong>
                </div>
                <div>
                  <span className="block" style={{ color: 'var(--fg-muted)' }}>当日超额</span>
                  <strong style={{ color: pctColor(port.daily_excess_pct) }}>{fmtSignedPct(port.daily_excess_pct)}</strong>
                </div>
                <div>
                  <span className="block" style={{ color: 'var(--fg-muted)' }}>最大回撤</span>
                  <strong style={{ color: 'var(--down)' }}>{fmtSignedPct(port.max_drawdown_pct)}</strong>
                </div>
              </div>

              <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                <span>次日建议调仓单：<strong className="tabular" style={{ color: 'var(--fg-primary)' }}>{port.pending_orders_count} 笔</strong></span>
                <span>累计收益 <strong className="tabular" style={{ color: pctColor(port.cum_return_pct) }}>{fmtSignedPct(port.cum_return_pct)}</strong></span>
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div
          className="surface-2-card rounded-xl p-4 flex flex-col items-start gap-2 text-xs leading-relaxed"
          style={{ color: 'var(--fg-muted)' }}
        >
          <div className="flex items-center gap-1.5 font-semibold" style={{ color: 'var(--fg-primary)' }}>
            <TrendingUp size={14} style={{ color: 'var(--accent)' }} />
            <span>{loading ? '正在读取活跃量化模拟盘…' : '暂无活跃盘后模拟盘'}</span>
          </div>
          {!loading && (
            <>
              <p className="m-0">
                可在「量化工作坊 → Tab 6 盘后模拟盘」将验证通过的策略部署为手工盘后模拟盘，工作台将自动单向只读聚合其净值、超额与待推进记账状态（零自动下单）。
              </p>
              <button
                type="button"
                onClick={onOpenQuant}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer"
                style={{
                  background: 'var(--accent-soft)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--accent)',
                }}
              >
                前往量化工作坊部署
                <ArrowUpRight size={13} />
              </button>
            </>
          )}
        </div>
      )}

      <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
        ADR-16 单向只读联调 · 仅手工盘后推进记账 · 零自动券商下单
      </div>
    </MagicCard>
  );
}
