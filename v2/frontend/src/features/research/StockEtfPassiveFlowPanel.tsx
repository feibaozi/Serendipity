import React, { useEffect, useState } from 'react';
import { Layers3 } from 'lucide-react';
import {
  fetchStockEtfPassiveFlow,
  type StockEtfPassiveFlowData,
} from '../../api/stocks';
import { GlassBoxExplainCard, MagicCard } from '../../components/ui';

export interface StockEtfPassiveFlowPanelProps {
  symbol: string;
  tradeDate?: string;
}

function fmtSignedYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(1)}万`;
  return `${sign}${val.toFixed(0)}元`;
}

export default function StockEtfPassiveFlowPanel({ symbol, tradeDate }: StockEtfPassiveFlowPanelProps) {
  const [data, setData] = useState<StockEtfPassiveFlowData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockEtfPassiveFlow(symbol, tradeDate || undefined)
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载 ETF 被动资金穿透失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载 ETF 被动资金穿透失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol, tradeDate]);

  if (loading) {
    return (
      <MagicCard className="p-4">
        <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在穿透全市场 ETF 每日 PCF 申赎清单计算被动资金流…
        </div>
      </MagicCard>
    );
  }

  if (error || !data) {
    return (
      <MagicCard className="p-4">
        <div className="text-xs" style={{ color: 'var(--up)' }}>
          {error || '暂无法加载 ETF 被动资金穿透数据'}
        </div>
      </MagicCard>
    );
  }

  const s = data.summary;

  return (
    <MagicCard className="p-4 space-y-3" data-testid="stock-etf-passive-flow-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Layers3 className="h-4 w-4" style={{ color: 'var(--accent)' }} />
          <div>
            <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              ETF 每日 PCF 穿透被动资金流（{data.symbol}）
            </h3>
            <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
              份额披露日：{data.trade_date || '--'} · 剔除拆分日与必须现金替代（flag=2）
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span
            className="rounded px-2 py-0.5 border font-semibold tabular-nums"
            style={{
              background: s.total_passive_flow_yuan >= 0 ? 'var(--up-bg)' : 'var(--down-bg)',
              borderColor: 'var(--border-subtle)',
              color: s.total_passive_flow_yuan >= 0 ? 'var(--up)' : 'var(--down)',
            }}
          >
            合计 {fmtSignedYuan(s.total_passive_flow_yuan)}
          </span>
          <span
            className="rounded px-2 py-0.5 border tabular-nums"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
          >
            宽基 {fmtSignedYuan(s.broad_etf_flow_yuan)}
          </span>
          <span
            className="rounded px-2 py-0.5 border tabular-nums"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
          >
            行业主题 {fmtSignedYuan(s.sector_etf_flow_yuan)}
          </span>
          {s.passive_turnover_ratio_pct != null ? (
            <span
              className="rounded px-2 py-0.5 border tabular-nums"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
            >
              占成交额 {s.passive_turnover_ratio_pct.toFixed(2)}%
            </span>
          ) : null}
        </div>
      </div>

      {data.status !== 'ready' || data.top_etfs.length === 0 ? (
        <div className="text-xs py-2" style={{ color: 'var(--fg-muted)' }}>
          当日无发生份额变动的关联 ETF 成分穿透记录（可能不在当日申赎 ETF 篮子内或关联 ETF 份额无增减）。
        </div>
      ) : (
        <GlassBoxExplainCard
          title={`逐只 ETF 穿透算式拆解（Top ${data.top_etfs.length} / 共 ${s.contributing_etf_count} 只）`}
          defaultExpanded={true}
          formula={data.glassbox?.formula}
          substitution={data.glassbox?.substitution}
          lineage={{
            datasets: data.glassbox?.lineage.datasets ?? ['cn_etf_pcf', 'imai_etf', 'cn_etf_adj', 'cn_daily_full'],
            asOfDate: data.glassbox?.lineage.as_of_date ?? data.trade_date,
            availabilityNote: data.glassbox?.lineage.availability_note,
            limitations: data.glassbox?.lineage.limitations,
          }}
          breakdown={
            <div className="overflow-x-auto max-h-60">
              <table className="w-full text-[11px] border-collapse">
                <thead>
                  <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                    <th className="text-left py-1 pr-2 font-normal">ETF</th>
                    <th className="text-left py-1 pr-2 font-normal">分桶</th>
                    <th className="text-right py-1 pr-2 font-normal">ΔCU</th>
                    <th className="text-right py-1 pr-2 font-normal">每CU股数</th>
                    <th className="text-right py-1 pr-2 font-normal">估算股数</th>
                    <th className="text-right py-1 pr-2 font-normal">穿透净流</th>
                    <th className="text-center py-1 font-normal">替代口径</th>
                  </tr>
                </thead>
                <tbody>
                  {data.top_etfs.map((item) => (
                    <tr key={item.etf_code} style={{ borderBottom: '1px dashed var(--glassbox-border)' }}>
                      <td className="py-1 pr-2 whitespace-nowrap">
                        <span className="font-medium" style={{ color: 'var(--fg-primary)' }}>{item.name}</span>{' '}
                        <span className="font-mono opacity-75">{item.etf_code}</span>
                      </td>
                      <td className="py-1 pr-2 whitespace-nowrap">
                        {item.category === 'broad' ? '宽基' : '行业/主题'}
                      </td>
                      <td className="py-1 pr-2 text-right tabular-nums">
                        {item.delta_cu != null ? `${item.delta_cu > 0 ? '+' : ''}${item.delta_cu.toFixed(1)}` : '--'}
                      </td>
                      <td className="py-1 pr-2 text-right tabular-nums">
                        {item.qty_per_cu != null ? item.qty_per_cu.toFixed(0) : '--'}
                      </td>
                      <td className="py-1 pr-2 text-right tabular-nums">
                        {item.delta_stock_shares != null ? `${item.delta_stock_shares > 0 ? '+' : ''}${Math.round(item.delta_stock_shares).toLocaleString()}` : '--'}
                      </td>
                      <td
                        className="py-1 pr-2 text-right tabular-nums font-semibold"
                        style={{ color: (item.est_flow_yuan ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                      >
                        {fmtSignedYuan(item.est_flow_yuan)}
                      </td>
                      <td className="py-1 text-center">
                        {item.substitution_flag === '0' ? '禁止替代' : '允许替代'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />
      )}
    </MagicCard>
  );
}
