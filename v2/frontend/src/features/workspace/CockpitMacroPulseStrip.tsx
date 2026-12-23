import { useEffect, useState } from 'react';
import { Activity, Coins, Flame, Layers } from 'lucide-react';
import { fetchCockpitCapitalOverview, type CockpitCapitalOverviewData } from '../../api/workspace';

export interface CockpitMacroPulseStripProps {
  tradeDate?: string;
  onOpenTerminal: () => void;
  onOpenSentiment: () => void;
}

function fmtSignedYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e12) return `${sign}${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(1)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(0)}万`;
  return `${sign}${val.toFixed(0)}`;
}

function fmtPlainYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  if (abs >= 1e12) return `${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${(val / 1e8).toFixed(1)}亿`;
  return val.toFixed(0);
}

export function CockpitMacroPulseStrip({
  tradeDate,
  onOpenTerminal,
  onOpenSentiment,
}: CockpitMacroPulseStripProps) {
  const [data, setData] = useState<CockpitCapitalOverviewData | null>(null);

  useEffect(() => {
    let active = true;
    fetchCockpitCapitalOverview({ tradeDate: tradeDate || undefined, limit: 10 })
      .then((res) => {
        if (active && res.data?.ready) setData(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [tradeDate]);

  if (!data?.latest) return null;
  const latest = data.latest;
  const margin = data.latest_margin;
  const chips = data.latest_chips;

  return (
    <section
      className="grid grid-cols-2 lg:grid-cols-4 gap-2.5"
      aria-label="盘面总控底盘四徽标"
      data-panel="cockpit-macro-pulse-strip"
    >
      <button
        type="button"
        onClick={onOpenTerminal}
        className="surface-2-card rounded-xl px-3 py-2.5 text-left cursor-pointer border hover:border-[var(--accent)] transition-colors"
      >
        <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          <span className="inline-flex items-center gap-1"><Coins size={12} />主力净流入</span>
          <span className="tabular">{latest.trade_day.slice(5)}</span>
        </div>
        <div
          className="text-sm font-extrabold tabular mt-1"
          style={{ color: (latest.main_net_inflow ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
        >
          {fmtSignedYuan(latest.main_net_inflow)}
        </div>
        <div className="text-[11px] tabular" style={{ color: 'var(--fg-secondary)' }}>
          超大单 {fmtSignedYuan(latest.mega_net_inflow)}
        </div>
      </button>

      <button
        type="button"
        onClick={onOpenTerminal}
        className="surface-2-card rounded-xl px-3 py-2.5 text-left cursor-pointer border hover:border-[var(--accent)] transition-colors"
      >
        <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          <span className="inline-flex items-center gap-1"><Activity size={12} />两融余额</span>
          <span className="tabular">{data.margin_trade_day?.slice(5) || '--'}</span>
        </div>
        <div className="text-sm font-extrabold tabular mt-1" style={{ color: 'var(--fg-primary)' }}>
          {fmtPlainYuan(margin?.margin_balance)}
        </div>
        <div
          className="text-[11px] tabular"
          style={{ color: (margin?.margin_net_buy ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
        >
          融资净买 {fmtSignedYuan(margin?.margin_net_buy)}
        </div>
      </button>

      <button
        type="button"
        onClick={onOpenTerminal}
        className="surface-2-card rounded-xl px-3 py-2.5 text-left cursor-pointer border hover:border-[var(--accent)] transition-colors"
      >
        <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          <span className="inline-flex items-center gap-1"><Layers size={12} />筹码获利盘 / MA20</span>
          <span className="tabular">{data.chips_trade_day?.slice(5) || '--'}</span>
        </div>
        <div className="text-sm font-extrabold tabular mt-1" style={{ color: 'var(--fg-primary)' }}>
          {chips?.avg_winner_rate != null ? `${chips.avg_winner_rate.toFixed(1)}%` : '--'}
        </div>
        <div className="text-[11px] tabular" style={{ color: 'var(--fg-secondary)' }}>
          站上MA20 {latest.above_ma20_pct != null ? `${latest.above_ma20_pct.toFixed(1)}%` : '--'}
        </div>
      </button>

      <button
        type="button"
        onClick={onOpenSentiment}
        className="surface-2-card rounded-xl px-3 py-2.5 text-left cursor-pointer border hover:border-[var(--accent)] transition-colors"
      >
        <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          <span className="inline-flex items-center gap-1"><Flame size={12} />打板高度 / 炸板率</span>
          <span className="tabular">{latest.trade_day.slice(5)}</span>
        </div>
        <div className="text-sm font-extrabold tabular mt-1" style={{ color: 'var(--up)' }}>
          {latest.max_streak != null ? `${latest.max_streak} 连板` : '--'} · 涨停 {latest.limit_up_count ?? '--'}
        </div>
        <div className="text-[11px] tabular" style={{ color: 'var(--fg-secondary)' }}>
          炸板率 {latest.broken_board_rate != null ? `${latest.broken_board_rate.toFixed(1)}%` : '--'} · 跌停 {latest.limit_down_count ?? '--'}
        </div>
      </button>
    </section>
  );
}
