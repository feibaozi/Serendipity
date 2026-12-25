import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Flame } from 'lucide-react';
import {
  fetchMarketHeatCrowding,
  type MarketHeatCrowdingData,
} from '../../api/workspace';
import { GlassBoxExplainCard, MagicCard } from '../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';
import { useTheme } from '../theme/ThemeProvider';

export interface HeatCrowdingQuadrantCardProps {
  tradeDate?: string;
  onPickStock?: (code: string) => void;
}

export default function HeatCrowdingQuadrantCard({
  tradeDate,
  onPickStock,
}: HeatCrowdingQuadrantCardProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [data, setData] = useState<MarketHeatCrowdingData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const chartRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchMarketHeatCrowding({ tradeDate: tradeDate || undefined, limit: 100 })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载人气拥挤度四象限失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载人气拥挤度四象限失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate]);

  const validPoints =
    data?.status === 'ready'
      ? data.points.filter((p) => p.main_net_inflow_ratio != null && p.winner_rate != null)
      : [];

  useEffect(() => {
    if (loading) return;
    const el = chartRef.current;
    if (!el || !data || data.status !== 'ready' || validPoints.length === 0) {
      if (chartInstRef.current) {
        chartInstRef.current.dispose();
        chartInstRef.current = null;
      }
      return;
    }

    if (chartInstRef.current && chartInstRef.current.getDom() !== el) {
      chartInstRef.current.dispose();
      chartInstRef.current = null;
    }
    if (!chartInstRef.current) {
      chartInstRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = chartInstRef.current;

    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitColor = isDark ? 'rgba(148,163,184,0.14)' : 'rgba(15,23,42,0.08)';

    const seriesData = validPoints.map((p) => ({
      name: p.name,
      value: [
        p.main_net_inflow_ratio as number,
        p.winner_rate as number,
        p.current_rank ?? 100,
        p.code6,
        p.pct_chg ?? 0,
        p.top_keywords.join(' / '),
      ],
      itemStyle: {
        color:
          (p.main_net_inflow_ratio ?? 0) >= 0
            ? isDark
              ? 'rgba(251,113,133,0.78)'
              : 'rgba(220,38,38,0.72)'
            : isDark
              ? 'rgba(52,211,153,0.75)'
              : 'rgba(21,128,61,0.70)',
      },
    }));

    chart.setOption(
      createProEChartsOption(
        {
          tooltip: {
            trigger: 'item',
            formatter: (params: unknown) => {
              const p = params as { name?: string; value?: [number, number, number, string, number, string] };
              const v = p.value;
              if (!v) return '';
              return [
                `<strong>${p.name || ''} (${v[3]})</strong> · 人气 #${v[2]}`,
                `主力净占比：${v[0] > 0 ? '+' : ''}${v[0].toFixed(2)}% · 获利盘：${v[1].toFixed(1)}%`,
                `当日涨跌：${v[4] > 0 ? '+' : ''}${v[4].toFixed(2)}%`,
                v[5] ? `热词：${v[5]}` : '',
              ]
                .filter(Boolean)
                .join('<br/>');
            },
          },
          grid: { left: 48, right: 24, top: 34, bottom: 38 },
          xAxis: {
            type: 'value',
            name: '主力净流入占比 (%)',
            nameLocation: 'middle',
            nameGap: 24,
            nameTextStyle: { color: textColor, fontSize: 10 },
            axisLabel: { color: textColor, fontSize: 10 },
            splitLine: { lineStyle: { color: splitColor } },
          },
          yAxis: {
            type: 'value',
            name: '筹码获利盘 (%)',
            nameGap: 14,
            min: 0,
            max: 100,
            nameTextStyle: { color: textColor, fontSize: 10 },
            axisLabel: { color: textColor, fontSize: 10 },
            splitLine: { lineStyle: { color: splitColor } },
          },
          series: [
            {
              type: 'scatter',
              data: seriesData,
              symbolSize: (val: number[]) => {
                const rank = val[2] || 100;
                return Math.max(7, Math.min(20, 22 - Math.sqrt(rank) * 1.4));
              },
              markLine: {
                silent: true,
                symbol: 'none',
                lineStyle: { type: 'dashed', color: textColor, opacity: 0.45 },
                data: [{ xAxis: 0 }, { yAxis: 50 }],
              },
            },
          ],
        },
        { isDark, showCrosshair: true },
      ),
      true,
    );

    chart.off('click');
    chart.on('click', (params: unknown) => {
      const p = params as { value?: [number, number, number, string] };
      const code6 = p.value?.[3];
      if (code6 && onPickStock) {
        onPickStock(code6);
      }
    });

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
  }, [data, loading, isDark, onPickStock, validPoints.length]);

  useEffect(() => {
    return () => {
      chartInstRef.current?.dispose();
      chartInstRef.current = null;
    };
  }, []);

  return (
    <MagicCard className="p-4 space-y-3 h-full min-w-0" data-testid="heat-crowding-quadrant-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Flame className="h-4 w-4" style={{ color: 'var(--up)' }} />
          <div>
            <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              人气拥挤度四象限（主力净占比 × 筹码获利盘）& 东财概念热度 Top 15
            </h3>
            <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
              客观三维坐标（零黑箱情绪分 · SVG 散点 · 点击气泡直达个股）
              {data?.trade_date ? ` · 观测日 ${data.trade_date}` : ''}
              {data?.chips_trade_date && data.chips_trade_date !== data.trade_date
                ? ` · 筹码日 ${data.chips_trade_date}`
                : ''}
              {data?.coverage_start_date ? ` · 历史覆盖始于 ${data.coverage_start_date}` : ''}
            </p>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="py-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在读取东财人气飙升榜与主力/获利盘四象限坐标…
        </div>
      ) : error ? (
        <div className="text-xs px-3 py-2 rounded" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
          {error}
        </div>
      ) : !data || data.status !== 'ready' ? (
        <div className="text-xs py-4 text-center" style={{ color: 'var(--fg-muted)' }}>
          所选日期暂无东财人气热度数据（历史覆盖始于 {data?.coverage_start_date || '2026-06-29'}）。
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 2xl:grid-cols-12 gap-3">
            <div className="2xl:col-span-7 min-w-0">
              {validPoints.length > 0 ? (
                <ProChartFrame
                  title="人气拥挤度四象限"
                  exportFilename="heat_crowding_quadrant"
                  getEChartsInstance={() => chartInstRef.current}
                >
                  {({ isFullscreen }) => (
                    <div
                      ref={chartRef}
                      className="w-full"
                      style={{ height: isFullscreen ? Math.max(500, window.innerHeight - 150) : 280 }}
                    />
                  )}
                </ProChartFrame>
              ) : (
                <div
                  className="w-full flex items-center justify-center rounded-lg border text-xs"
                  style={{ height: 280, background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
                >
                  当前日期同时具备主力净占比与筹码获利盘坐标的标的为 0 只（遵循 ADR-02 不补零）。
                </div>
              )}
            </div>

            <div
              className="2xl:col-span-5 min-w-0 rounded-lg p-2.5 border overflow-y-auto max-h-[280px]"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="text-xs font-semibold mb-2" style={{ color: 'var(--fg-primary)' }}>
                当日东财概念热度 Top 15（{data.concept_trade_date || '--'}）
              </div>
              <table className="w-full text-[11px] border-collapse">
                <thead>
                  <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                    <th className="text-left py-1 pr-1 font-normal">#</th>
                    <th className="text-left py-1 pr-2 font-normal">概念</th>
                    <th className="text-right py-1 pr-2 font-normal">涨跌</th>
                    <th className="text-left py-1 font-normal">领涨股</th>
                  </tr>
                </thead>
                <tbody>
                  {data.concept_top15.map((c, idx) => (
                    <tr key={`${c.sector_code}-${idx}`} style={{ borderBottom: '1px dashed var(--border-subtle)' }}>
                      <td className="py-1 pr-1 tabular-nums opacity-70">{c.rank ?? idx + 1}</td>
                      <td className="py-1 pr-2 font-medium truncate max-w-[110px]" title={c.sector_name}>
                        {c.sector_name}
                      </td>
                      <td
                        className="py-1 pr-2 text-right tabular-nums font-semibold"
                        style={{ color: (c.pct_chg ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                      >
                        {c.pct_chg != null ? `${c.pct_chg > 0 ? '+' : ''}${c.pct_chg.toFixed(2)}%` : '--'}
                      </td>
                      <td className="py-1 truncate max-w-[76px]" style={{ color: 'var(--fg-muted)' }}>
                        {c.leading_stock}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {data.glassbox ? (
            <GlassBoxExplainCard
              title="人气拥挤度四象限 · 坐标口径与覆盖边界说明"
              defaultExpanded={false}
              formula={data.glassbox.formula}
              substitution={data.glassbox.substitution}
              lineage={{
                datasets: data.glassbox.lineage.datasets,
                asOfDate: data.glassbox.lineage.as_of_date,
                availabilityNote: data.glassbox.lineage.availability_note,
                limitations: data.glassbox.lineage.limitations,
              }}
            />
          ) : null}
        </>
      )}
    </MagicCard>
  );
}
