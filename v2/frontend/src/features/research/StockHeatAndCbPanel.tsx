import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Activity, Flame } from 'lucide-react';
import {
  fetchStockHeatAndCb,
  type StockHeatAndCbData,
} from '../../api/stocks';
import { GlassBoxExplainCard, MagicCard } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';

export interface StockHeatAndCbPanelProps {
  symbol: string;
  tradeDate?: string;
}

export default function StockHeatAndCbPanel({ symbol, tradeDate }: StockHeatAndCbPanelProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [data, setData] = useState<StockHeatAndCbData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const chartRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockHeatAndCb(symbol, tradeDate || undefined)
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载东财热词与可转债联动失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载东财热词与可转债联动失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol, tradeDate]);

  useEffect(() => {
    if (loading) return;
    const el = chartRef.current;
    const cb = data?.cb_linkage;
    if (!el || !cb || !cb.has_cb || cb.series.length === 0) {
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
    const stockColor = isDark ? '#38bdf8' : '#0284c7';
    const cbColor = isDark ? '#fbbf24' : '#d97706';

    chart.setOption({
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: isDark ? 'rgba(15,23,36,0.95)' : 'rgba(255,255,255,0.96)',
        borderColor: isDark ? 'rgba(148,163,184,0.28)' : 'rgba(15,23,42,0.16)',
        textStyle: { color: isDark ? '#f1f5f9' : '#0f172a', fontSize: 11 },
      },
      legend: {
        top: 0,
        right: 4,
        textStyle: { color: textColor, fontSize: 11 },
      },
      grid: { left: 46, right: 16, top: 26, bottom: 24 },
      xAxis: {
        type: 'category',
        data: cb.series.map((s) => s.time),
        axisLabel: { color: textColor, fontSize: 10 },
        axisLine: { lineStyle: { color: splitColor } },
      },
      yAxis: {
        type: 'value',
        name: '分时涨跌(%)',
        nameTextStyle: { color: textColor, fontSize: 10 },
        axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
        splitLine: { lineStyle: { color: splitColor } },
        scale: true,
      },
      series: [
        {
          name: `正股 (${data?.code6})`,
          type: 'line',
          data: cb.series.map((s) => s.stock_pct),
          showSymbol: false,
          lineStyle: { width: 2, color: stockColor },
          itemStyle: { color: stockColor },
        },
        {
          name: `${cb.cb_name || cb.cb_symbol} (T+0转债)`,
          type: 'line',
          data: cb.series.map((s) => s.cb_pct),
          showSymbol: false,
          lineStyle: { width: 2, color: cbColor },
          itemStyle: { color: cbColor },
        },
      ],
    }, true);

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
  }, [data, loading, isDark]);

  useEffect(() => {
    return () => {
      chartInstRef.current?.dispose();
      chartInstRef.current = null;
    };
  }, []);

  if (loading || error || !data) {
    return null;
  }

  const hasKeywords = data.keywords.items.length > 0;
  const cb = data.cb_linkage;
  if (!hasKeywords && !cb.has_cb) {
    return null;
  }

  return (
    <MagicCard className="p-4 space-y-3" data-testid="stock-heat-and-cb-panel">
      {/* Stock Logic Keyword Pills */}
      {hasKeywords ? (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
              <Flame className="h-3.5 w-3.5" style={{ color: 'var(--up)' }} />
              <span>东财市场逻辑热词（{data.keywords.latest_date}）</span>
            </div>
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              覆盖始于 {data.keywords.coverage_start_date || '2026-06-29'}
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {data.keywords.items.map((kw) => (
              <span
                key={`${kw.concept_code}-${kw.concept_name}`}
                className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] border"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
              >
                <span>{kw.concept_name}</span>
                <span className="tabular-nums opacity-70" style={{ color: 'var(--accent)' }}>
                  {kw.heat}
                </span>
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {/* Convertible Bond 1m T+0 Lead-Lag */}
      {cb.has_cb ? (
        <div className="space-y-2.5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
              <Activity className="h-3.5 w-3.5" style={{ color: 'var(--gold)' }} />
              <span>
                正股 vs 可转债 1m 分时 T+0 抢跑联动 · {cb.cb_name} ({cb.cb_symbol})
              </span>
            </div>
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              基准日 {cb.trade_date}（上海时区 UTC+8 对齐 {cb.bar_count ?? 0} 分钟）
            </span>
          </div>

          <div ref={chartRef} className="w-full" style={{ height: 210 }} />

          <GlassBoxExplainCard
            title="正股 / 可转债分钟级领先滞后相关系数拆解"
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
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                {cb.lead_lag.map((item) => (
                  <div
                    key={item.lag_minutes}
                    className="rounded-lg p-2"
                    style={{
                      background: 'var(--surface-1)',
                      border: '1px solid var(--glassbox-border)',
                    }}
                  >
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      {item.label}
                    </div>
                    <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                      {item.correlation != null ? item.correlation.toFixed(3) : 'NULL'}
                    </div>
                    <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>
                      样本 {item.sample_bars} 根
                    </div>
                  </div>
                ))}
              </div>
            }
          />
        </div>
      ) : null}
    </MagicCard>
  );
}
