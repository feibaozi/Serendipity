import { useEffect, useState } from 'react';
import { Flame, TrendingUp } from 'lucide-react';
import { fetchCockpitMacroSeries, type CockpitMacroDay } from '../../api/workspace';
import { MagicCard } from '../../components/ui';

export interface MarketSentimentViewProps {
  tradeDate?: string;
}

export default function MarketSentimentView({ tradeDate }: MarketSentimentViewProps) {
  const [items, setItems] = useState<CockpitMacroDay[]>([]);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchCockpitMacroSeries({ endDate: tradeDate || undefined, limit: 30 })
      .then((res) => {
        if (active && res.data) setItems(res.data.items);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate]);

  const latest = items.length ? items[items.length - 1] : null;

  return (
    <div className="space-y-4" data-panel="market-sentiment-view">
      <MagicCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Flame size={16} style={{ color: 'var(--up)' }} />
            <h3 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
              打板情绪周期快照 {latest ? `· ${latest.trade_day}` : ''}
            </h3>
          </div>
          <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            第 1 期底座数据已联通 · 连板天梯瀑布与龙虎榜席位透视将于第 3 期完整展开
          </span>
        </div>

        {loading && !latest ? (
          <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>正在读取打板情绪底座…</p>
        ) : latest ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>收盘涨停 / 跌停</div>
              <div className="text-base font-extrabold tabular mt-0.5">
                <span style={{ color: 'var(--up)' }}>{latest.limit_up_count ?? '--'}</span>
                <span className="mx-1" style={{ color: 'var(--fg-muted)' }}>/</span>
                <span style={{ color: 'var(--down)' }}>{latest.limit_down_count ?? '--'}</span>
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>炸板家数 / 炸板率</div>
              <div className="text-base font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                {latest.broken_board_count ?? '--'} ({latest.broken_board_rate != null ? `${latest.broken_board_rate.toFixed(1)}%` : '--'})
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>最高连板空间</div>
              <div className="text-base font-extrabold tabular mt-0.5" style={{ color: 'var(--up)' }}>
                {latest.max_streak != null ? `${latest.max_streak} 连板` : '--'}
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>2连板及以上家数</div>
              <div className="text-base font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                {latest.streak_2_plus_count ?? '--'} 家
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>昨涨停今日均溢价</div>
              <div
                className="text-base font-extrabold tabular mt-0.5"
                style={{ color: (latest.prev_limit_up_avg_pct ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
              >
                {latest.prev_limit_up_avg_pct != null
                  ? `${latest.prev_limit_up_avg_pct > 0 ? '+' : ''}${latest.prev_limit_up_avg_pct.toFixed(2)}%`
                  : '--'}
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>1进2 / 2进3 晋级率</div>
              <div className="text-base font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                {latest.promotion_1_to_2_rate != null ? `${latest.promotion_1_to_2_rate.toFixed(0)}%` : '--'}
                {' / '}
                {latest.promotion_2_to_3_rate != null ? `${latest.promotion_2_to_3_rate.toFixed(0)}%` : '--'}
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
            尚未生成 market_cockpit.sqlite 情绪预聚合数据，请在系统管理执行一次「盘后一键更新」。
          </p>
        )}
      </MagicCard>

      {items.length > 0 && (
        <MagicCard className="p-4 space-y-2">
          <div className="flex items-center gap-2">
            <TrendingUp size={15} style={{ color: 'var(--accent)' }} />
            <h4 className="text-sm font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
              近 {items.length} 日情绪温度记录
            </h4>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 px-2">交易日</th>
                  <th className="text-right py-1.5 px-2">涨停</th>
                  <th className="text-right py-1.5 px-2">跌停</th>
                  <th className="text-right py-1.5 px-2">炸板率</th>
                  <th className="text-right py-1.5 px-2">最高连板</th>
                  <th className="text-right py-1.5 px-2">昨涨停溢价</th>
                  <th className="text-right py-1.5 px-2">全市场获利盘</th>
                </tr>
              </thead>
              <tbody>
                {[...items].reverse().slice(0, 12).map((row) => (
                  <tr key={row.trade_day} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td className="py-1.5 px-2 font-semibold">{row.trade_day}</td>
                    <td className="py-1.5 px-2 text-right font-bold" style={{ color: 'var(--up)' }}>{row.limit_up_count ?? '--'}</td>
                    <td className="py-1.5 px-2 text-right font-bold" style={{ color: 'var(--down)' }}>{row.limit_down_count ?? '--'}</td>
                    <td className="py-1.5 px-2 text-right">{row.broken_board_rate != null ? `${row.broken_board_rate.toFixed(1)}%` : '--'}</td>
                    <td className="py-1.5 px-2 text-right font-bold">{row.max_streak != null ? `${row.max_streak}板` : '--'}</td>
                    <td
                      className="py-1.5 px-2 text-right font-semibold"
                      style={{ color: (row.prev_limit_up_avg_pct ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                    >
                      {row.prev_limit_up_avg_pct != null
                        ? `${row.prev_limit_up_avg_pct > 0 ? '+' : ''}${row.prev_limit_up_avg_pct.toFixed(2)}%`
                        : '--'}
                    </td>
                    <td className="py-1.5 px-2 text-right">{row.avg_winner_rate != null ? `${row.avg_winner_rate.toFixed(1)}%` : '--'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </MagicCard>
      )}
    </div>
  );
}
