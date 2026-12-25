import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { AlertTriangle, Building2, ShieldAlert, Users } from 'lucide-react';
import {
  fetchStockChipInstIntel,
  type StockChipInstIntelData,
} from '../../api/stocks';
import { GlassBoxExplainCard, MagicCard } from '../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';
import { useTheme } from '../theme/ThemeProvider';

export interface StockChipAndInstPanelProps {
  symbol: string;
  asOfDate?: string;
}

function fmtNum(val: number | null | undefined, suffix = '', digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${val.toFixed(digits)}${suffix}`;
}

function HolderCountStepChart({
  periods,
  isDark,
}: {
  periods: StockChipInstIntelData['holder_num']['periods'];
  isDark: boolean;
}) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const instRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (!el || periods.length === 0) return;

    if (instRef.current && (instRef.current.isDisposed() || instRef.current.getDom() !== el)) {
      instRef.current.dispose();
      instRef.current = null;
    }
    if (!instRef.current) {
      instRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = instRef.current;
    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitColor = isDark ? 'rgba(148,163,184,0.14)' : 'rgba(15,23,42,0.08)';
    const lineColor = isDark ? '#38bdf8' : '#0284c7';

    chart.setOption(
      createProEChartsOption(
        {
          grid: { left: 52, right: 16, top: 18, bottom: 26 },
          xAxis: {
            type: 'category',
            data: periods.map((p) => p.report_date),
            axisLabel: { color: textColor, fontSize: 10 },
            axisLine: { lineStyle: { color: splitColor } },
          },
          yAxis: {
            type: 'value',
            axisLabel: {
              color: textColor,
              fontSize: 10,
              formatter: (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(1)}万` : String(v)),
            },
            splitLine: { lineStyle: { color: splitColor } },
            scale: true,
          },
          series: [
            {
              name: '股东户数',
              type: 'line',
              step: 'end',
              data: periods.map((p) => p.holder_count),
              lineStyle: { width: 2, color: lineColor },
              itemStyle: { color: lineColor },
              areaStyle: {
                color: isDark ? 'rgba(56,189,248,0.10)' : 'rgba(2,132,199,0.08)',
              },
            },
          ],
        },
        { isDark, showCrosshair: true },
      ),
      true,
    );

    const onResize = () => {
      if (!chart.isDisposed() && el.clientWidth > 0 && el.clientHeight > 0) {
        chart.resize();
      }
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;
    ro?.observe(el);
    window.addEventListener('resize', onResize, { passive: true });
    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', onResize);
    };
  }, [periods, isDark]);

  useEffect(() => {
    return () => {
      instRef.current?.dispose();
      instRef.current = null;
    };
  }, []);

  return (
    <ProChartFrame
      title="股东户数趋势"
      exportFilename="stock_holder_count"
      getEChartsInstance={() => instRef.current}
    >
      {({ isFullscreen }) => (
        <div
          ref={hostRef}
          className="w-full"
          style={{ height: isFullscreen ? Math.max(420, window.innerHeight - 160) : 155 }}
        />
      )}
    </ProChartFrame>
  );
}

export default function StockChipAndInstPanel({ symbol, asOfDate }: StockChipAndInstPanelProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [data, setData] = useState<StockChipInstIntelData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockChipInstIntel(symbol, asOfDate || undefined)
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载筹码供给与机构暗线失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载筹码供给与机构暗线失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol, asOfDate]);

  if (loading) {
    return (
      <MagicCard className="p-4">
        <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在按 PIT 口径读取筹码供给（解禁/大宗/股东户数）与机构暗线（调研/金股/季报底仓）…
        </div>
      </MagicCard>
    );
  }

  if (error || !data) {
    return (
      <MagicCard className="p-4">
        <div className="text-xs" style={{ color: 'var(--up)' }}>
          {error || '暂无法加载筹码供给与机构暗线数据'}
        </div>
      </MagicCard>
    );
  }

  const uSum = data.unlocks.summary;
  const bSum = data.block_trades.summary;
  const sSum = data.surveys.summary;
  const br = data.broker_recommend;
  const qh = data.quarterly_holdings;

  return (
    <MagicCard className="p-4 space-y-3" data-testid="stock-chip-inst-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4" style={{ color: 'var(--accent)' }} />
          <div>
            <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              筹码供给排雷 × 机构暗线共振（{data.symbol}）
            </h3>
            <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
              严格 PIT 公告日过滤（基准日 {data.as_of_date}）· 零黑箱打分 · 深度研究页默认展开
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span
            className="rounded px-2 py-0.5 border"
            style={{
              background: uSum.ratio_30d_pct >= 3 ? 'var(--up-bg)' : 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: uSum.ratio_30d_pct >= 3 ? 'var(--up)' : 'var(--fg-secondary)',
            }}
          >
            30日解禁 {fmtNum(uSum.ratio_30d_pct, '%')}
          </span>
          <span
            className="rounded px-2 py-0.5 border"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-secondary)',
            }}
          >
            近30日调研 {sSum.recent_30d_count} 家次
            {sSum.surv_surge_ratio != null ? ` (${sSum.surv_surge_ratio}x)` : ''}
          </span>
          <span
            className="rounded px-2 py-0.5 border"
            style={{
              background: br.current_month_broker_count >= 2 ? 'var(--accent-soft)' : 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: br.current_month_broker_count >= 2 ? 'var(--accent)' : 'var(--fg-secondary)',
            }}
          >
            {br.target_month} 金股：{br.crowding_label} ({br.current_month_broker_count} 家)
          </span>
        </div>
      </div>

      {/* Deep Research Page: defaultExpanded={true} inside muted --glassbox-bg frame */}
      <GlassBoxExplainCard
        title="筹码供给与机构暗线 · 双栏玻璃箱全量拆解"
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
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
            {/* Left Column: Chip Supply (Unlocks + Block Trades + Equity Events) */}
            <div className="space-y-3">
              {/* Future Unlock Calendar Strip & Itemized Schedule */}
              <div
                className="rounded-lg p-3 space-y-2"
                style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
              >
                <div className="flex items-center justify-between text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
                  <span>未来解禁日历（30D / 90D / 180D）</span>
                  <span className="tabular-nums text-[11px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    {fmtNum(uSum.ratio_30d_pct, '%')} / {fmtNum(uSum.ratio_90d_pct, '%')} / {fmtNum(uSum.ratio_180d_pct, '%')}
                  </span>
                </div>

                {data.unlocks.items.length === 0 ? (
                  <div className="text-[11px] py-2" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    截至 {data.as_of_date} 无已公告的未来限售解禁排期。
                  </div>
                ) : (
                  <div className="overflow-x-auto max-h-44">
                    <table className="w-full text-[11px] border-collapse">
                      <thead>
                        <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                          <th className="text-left py-1 pr-2 font-normal">解禁日</th>
                          <th className="text-left py-1 pr-2 font-normal">股东名</th>
                          <th className="text-left py-1 pr-2 font-normal">限售类型</th>
                          <th className="text-right py-1 font-normal">占比</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.unlocks.items.slice(0, 12).map((item, idx) => (
                          <tr key={idx} style={{ borderBottom: '1px dashed var(--glassbox-border)' }}>
                            <td className="py-1 pr-2 tabular-nums whitespace-nowrap">{item.float_date}</td>
                            <td className="py-1 pr-2 max-w-[140px] truncate" title={item.holder_name}>{item.holder_name}</td>
                            <td className="py-1 pr-2 whitespace-nowrap">{item.share_type}</td>
                            <td className="py-1 text-right tabular-nums">{fmtNum(item.float_ratio_pct, '%')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Recent Block Trades */}
              <div
                className="rounded-lg p-3 space-y-2"
                style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
              >
                <div className="flex items-center justify-between text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
                  <span>近 30 日大宗交易明细</span>
                  <span className="tabular-nums text-[11px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    {bSum.trade_count} 笔 · {fmtNum(bSum.total_amount_wan, '万', 1)} · 折价 {fmtNum(bSum.weighted_discount_rate_pct, '%')}
                  </span>
                </div>
                {data.block_trades.items.length === 0 ? (
                  <div className="text-[11px] py-2" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    近 30 个自然日无大宗交易记录。
                  </div>
                ) : (
                  <div className="overflow-x-auto max-h-40">
                    <table className="w-full text-[11px] border-collapse">
                      <thead>
                        <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                          <th className="text-left py-1 pr-2 font-normal">交易日</th>
                          <th className="text-right py-1 pr-2 font-normal">成交价</th>
                          <th className="text-right py-1 pr-2 font-normal">折价率</th>
                          <th className="text-right py-1 font-normal">成交额(万)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.block_trades.items.slice(0, 10).map((item, idx) => (
                          <tr key={idx} style={{ borderBottom: '1px dashed var(--glassbox-border)' }}>
                            <td className="py-1 pr-2 tabular-nums">{item.trade_date}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtNum(item.trade_price, '', 2)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtNum(item.discount_rate_pct, '%')}</td>
                            <td className="py-1 text-right tabular-nums">{fmtNum(item.amount_wan, '', 1)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            {/* Right Column: Institutional Dark-Line (Surveys + Broker Picks + Holder Step Chart) */}
            <div className="space-y-3">
              {/* Institutional Surveys & Broker Picks */}
              <div
                className="rounded-lg p-3 space-y-2"
                style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
              >
                <div className="flex items-center justify-between text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
                  <span className="inline-flex items-center gap-1">
                    <Building2 className="h-3.5 w-3.5" />
                    <span>机构调研名单与券商金股</span>
                  </span>
                  <span className="text-[11px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    月均 {sSum.past_12m_monthly_avg} · 连续入选 {br.consecutive_months} 月
                  </span>
                </div>

                {br.current_month_brokers.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1 text-[11px]">
                    <span style={{ color: 'var(--glassbox-fg-muted)' }}>{br.target_month} 推荐券商：</span>
                    {br.current_month_brokers.map((b) => (
                      <span
                        key={b}
                        className="rounded px-1.5 py-0.5"
                        style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                      >
                        {b}
                      </span>
                    ))}
                  </div>
                ) : null}

                {data.surveys.items.length === 0 ? (
                  <div className="text-[11px] py-1" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    近 12 个月无公开机构调研记录。
                  </div>
                ) : (
                  <div className="overflow-x-auto max-h-36">
                    <table className="w-full text-[11px] border-collapse">
                      <thead>
                        <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                          <th className="text-left py-1 pr-2 font-normal">调研日</th>
                          <th className="text-left py-1 pr-2 font-normal">机构名称</th>
                          <th className="text-left py-1 font-normal">类型</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.surveys.items.slice(0, 12).map((item, idx) => (
                          <tr key={idx} style={{ borderBottom: '1px dashed var(--glassbox-border)' }}>
                            <td className="py-1 pr-2 tabular-nums whitespace-nowrap">{item.surv_date}</td>
                            <td className="py-1 pr-2 max-w-[160px] truncate" title={item.rece_org}>{item.rece_org}</td>
                            <td className="py-1 whitespace-nowrap">{item.org_type}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Shareholder Count Step Chart (ECharts SVG) */}
              <div
                className="rounded-lg p-3 space-y-1.5"
                style={{ background: 'var(--surface-1)', border: '1px solid var(--glassbox-border)' }}
              >
                <div className="flex items-center justify-between text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
                  <span className="inline-flex items-center gap-1">
                    <Users className="h-3.5 w-3.5" />
                    <span>股东户数阶梯趋势（PIT 公告日过滤）</span>
                  </span>
                  <span className="text-[11px] tabular-nums" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    最新环比 {fmtNum(data.holder_num.latest_change_ratio_pct, '%')} · 连降 {data.holder_num.consecutive_decrease_periods} 期
                  </span>
                </div>
                {data.holder_num.periods.length === 0 ? (
                  <div className="text-[11px] py-2" style={{ color: 'var(--glassbox-fg-muted)' }}>
                    暂无已公告的股东户数记录。
                  </div>
                ) : (
                  <HolderCountStepChart periods={data.holder_num.periods} isDark={isDark} />
                )}
              </div>

              {/* Quarterly Holdings Lag Notice */}
              <div
                className="rounded-lg px-2.5 py-2 text-[11px] flex items-start gap-1.5"
                style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <div>
                  <div>{qh.quarterly_lag_notice}</div>
                  {qh.fund_summary ? (
                    <div className="mt-0.5 opacity-90">
                      最近季报基金汇总（{qh.fund_summary.report_period}）：持股基金 {qh.fund_summary.fund_holder_count ?? '--'} 只 · 变动 {qh.fund_summary.share_change} ({fmtNum(qh.fund_summary.share_change_ratio_pct, '%')})
                    </div>
                  ) : null}
                  {qh.free_top10_meta.report_period ? (
                    <div className="opacity-90">
                      前十大流通股东报告期：{qh.free_top10_meta.report_period}（公告日 {qh.free_top10_meta.announce_date || '--'}，共 {qh.free_top10.length} 席）
                    </div>
                  ) : null}
                </div>
              </div>
            </div>
          </div>
        }
      />
    </MagicCard>
  );
}
