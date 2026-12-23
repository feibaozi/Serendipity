import React, { useEffect, useState } from 'react';
import { Building2, Radar, ShieldAlert, Sparkles } from 'lucide-react';
import {
  fetchMarketChipInstRadars,
  type MarketChipInstRadarsData,
} from '../../api/workspace';
import { FluidTabs } from '../ui';

type RadarTabKey = 'broker' | 'survey' | 'unlock';

export interface ChipInstRadarStripProps {
  tradeDate?: string;
  onPickStock?: (code: string) => void;
}

export default function ChipInstRadarStrip({ tradeDate, onPickStock }: ChipInstRadarStripProps) {
  const handleStockLinkClick = (e: React.MouseEvent<HTMLAnchorElement>, code: string) => {
    if (!onPickStock) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    onPickStock(code);
  };
  const [tab, setTab] = useState<RadarTabKey>('broker');
  const [data, setData] = useState<MarketChipInstRadarsData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchMarketChipInstRadars({ tradeDate: tradeDate || undefined, limit: 30 })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载机构暗线与解禁排雷雷达失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载机构暗线与解禁排雷雷达失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate]);

  return (
    <section
      className="rounded-xl p-4 space-y-3 border"
      style={{
        background: 'var(--surface-1)',
        borderColor: 'var(--border-subtle)',
      }}
      aria-label="筹码排雷与机构暗线三榜单雷达"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Radar className="h-4 w-4" style={{ color: 'var(--accent)' }} />
          <div>
            <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
              全市场筹码排雷 × 机构暗线共振雷达（PIT 只读直查）
            </strong>
            <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              点击股票代码直达个股尽调 · 基准日 {data?.as_of_date || tradeDate || '--'}
              {data?.broker_effective_month ? ` · 金股月份 ${data.broker_effective_month}` : ''}
            </div>
          </div>
        </div>

        <FluidTabs<RadarTabKey>
          layoutId="chip-inst-radar-tabs"
          value={tab}
          onChange={setTab}
          options={[
            {
              id: 'broker',
              label: `金股新晋共识 (${data?.broker_new_consensus.length ?? 0})`,
              icon: <Sparkles size={13} />,
            },
            {
              id: 'survey',
              label: `近30日调研飙升 (${data?.survey_surge.length ?? 0})`,
              icon: <Building2 size={13} />,
            },
            {
              id: 'unlock',
              label: `未来30日高比例解禁 (${data?.unlock_warning_30d.length ?? 0})`,
              icon: <ShieldAlert size={13} />,
            },
          ]}
        />
      </div>

      {loading ? (
        <div className="py-5 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在直查全市场金股共识、机构调研与未来 30 日解禁排期…
        </div>
      ) : error ? (
        <div className="text-xs px-3 py-2 rounded" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
          {error}
        </div>
      ) : !data ? null : (
        <div className="overflow-x-auto max-h-72">
          {tab === 'broker' ? (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 pr-3 font-medium">代码</th>
                  <th className="text-left py-1.5 pr-3 font-medium">名称</th>
                  <th className="text-right py-1.5 pr-3 font-medium">推荐券商数</th>
                  <th className="text-left py-1.5 pr-3 font-medium">状态</th>
                  <th className="text-left py-1.5 font-medium">推荐券商清单</th>
                </tr>
              </thead>
              <tbody>
                {data.broker_new_consensus.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-4 text-center" style={{ color: 'var(--fg-muted)' }}>
                      暂无当月多券商推荐共识记录
                    </td>
                  </tr>
                ) : (
                  data.broker_new_consensus.map((item) => (
                    <tr key={item.symbol} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td className="py-1.5 pr-3 font-mono">
                        <a
                          href={`?view=stock&symbol=${encodeURIComponent(item.code6)}`}
                          onClick={(e) => handleStockLinkClick(e, item.code6)}
                          style={{ color: 'var(--accent)', textDecoration: 'none' }}
                        >
                          {item.code6}
                        </a>
                      </td>
                      <td className="py-1.5 pr-3 font-medium">{item.name}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{item.broker_count} 家</td>
                      <td className="py-1.5 pr-3">
                        <span
                          className="rounded px-1.5 py-0.5 text-[10px]"
                          style={{
                            background: item.is_new_consensus ? 'var(--accent-soft)' : 'var(--surface-2)',
                            color: item.is_new_consensus ? 'var(--accent)' : 'var(--fg-muted)',
                          }}
                        >
                          {item.is_new_consensus ? '新晋共识' : `上月 ${item.prev_month_broker_count} 家`}
                        </span>
                      </td>
                      <td className="py-1.5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        {item.brokers.slice(0, 6).join('、')}
                        {item.brokers.length > 6 ? ` 等${item.brokers.length}家` : ''}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          ) : tab === 'survey' ? (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 pr-3 font-medium">代码</th>
                  <th className="text-left py-1.5 pr-3 font-medium">名称</th>
                  <th className="text-right py-1.5 pr-3 font-medium">近30日家次</th>
                  <th className="text-right py-1.5 pr-3 font-medium">近12月月均</th>
                  <th className="text-right py-1.5 pr-3 font-medium">飙升倍数</th>
                  <th className="text-right py-1.5 font-medium">最近调研日</th>
                </tr>
              </thead>
              <tbody>
                {data.survey_surge.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-4 text-center" style={{ color: 'var(--fg-muted)' }}>
                      暂无近 30 日调研飙升记录
                    </td>
                  </tr>
                ) : (
                  data.survey_surge.map((item) => (
                    <tr key={item.symbol} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td className="py-1.5 pr-3 font-mono">
                        <a
                          href={`?view=stock&symbol=${encodeURIComponent(item.code6)}`}
                          onClick={(e) => handleStockLinkClick(e, item.code6)}
                          style={{ color: 'var(--accent)', textDecoration: 'none' }}
                        >
                          {item.code6}
                        </a>
                      </td>
                      <td className="py-1.5 pr-3 font-medium">{item.name}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{item.recent_30d_count}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{item.past_12m_monthly_avg.toFixed(1)}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums font-medium" style={{ color: 'var(--accent)' }}>
                        {item.surv_surge_ratio != null ? `${item.surv_surge_ratio.toFixed(1)}x` : '--'}
                      </td>
                      <td className="py-1.5 text-right tabular-nums" style={{ color: 'var(--fg-muted)' }}>
                        {item.latest_surv_date}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 pr-3 font-medium">代码</th>
                  <th className="text-left py-1.5 pr-3 font-medium">最近解禁日</th>
                  <th className="text-right py-1.5 pr-3 font-medium">倒计时</th>
                  <th className="text-right py-1.5 pr-3 font-medium">30日解禁占比</th>
                  <th className="text-left py-1.5 font-medium">限售类型</th>
                </tr>
              </thead>
              <tbody>
                {data.unlock_warning_30d.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-4 text-center" style={{ color: 'var(--fg-muted)' }}>
                      未来 30 日无高比例（≥3%）解禁预警标的
                    </td>
                  </tr>
                ) : (
                  data.unlock_warning_30d.map((item) => (
                    <tr key={item.symbol} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td className="py-1.5 pr-3 font-mono">
                        <a
                          href={`?view=stock&symbol=${encodeURIComponent(item.code6)}`}
                          onClick={(e) => handleStockLinkClick(e, item.code6)}
                          style={{ color: 'var(--up)', textDecoration: 'none' }}
                        >
                          {item.code6}
                        </a>
                      </td>
                      <td className="py-1.5 pr-3 tabular-nums">{item.next_float_date}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{item.days_to_float} 天</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums font-semibold" style={{ color: 'var(--up)' }}>
                        {item.total_float_ratio_30d_pct != null ? `${item.total_float_ratio_30d_pct.toFixed(2)}%` : '--'}
                      </td>
                      <td className="py-1.5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        {item.share_types.join(' / ')}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
