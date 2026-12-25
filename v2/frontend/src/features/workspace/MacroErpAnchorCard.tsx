import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Activity, Globe2, Landmark } from 'lucide-react';
import {
  fetchCockpitMacroErp,
  type CockpitMacroErpData,
} from '../../api/workspace';
import { GlassBoxExplainCard, MagicCard } from '../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';
import { useTheme } from '../theme/ThemeProvider';

export interface MacroErpAnchorCardProps {
  tradeDate?: string;
}

function fmtVal(val: number | null | undefined, suffix = '', digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${val.toFixed(digits)}${suffix}`;
}

export default function MacroErpAnchorCard({ tradeDate }: MacroErpAnchorCardProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [data, setData] = useState<CockpitMacroErpData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [windowDays, setWindowDays] = useState<number>(250);

  const chartRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchCockpitMacroErp({ tradeDate: tradeDate || undefined, limit: windowDays })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setData(res.data);
        } else {
          setError(res.error || '加载宏观股债锚失败');
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载宏观股债锚失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate, windowDays]);

  useEffect(() => {
    const el = chartRef.current;
    if (loading || !el || !data || data.status !== 'ready' || data.series.length === 0) return;

    if (instanceRef.current && (instanceRef.current.isDisposed() || instanceRef.current.getDom() !== el)) {
      instanceRef.current.dispose();
      instanceRef.current = null;
    }
    if (!instanceRef.current) {
      instanceRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = instanceRef.current;

    const dates = data.series.map((r) => r.trade_day);
    const erpVals = data.series.map((r) => r.erp_pct);
    const cn10yVals = data.series.map((r) => r.cn_10y_yield);
    const bands = data.percentile_bands;

    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitColor = isDark ? 'rgba(148,163,184,0.12)' : 'rgba(15,23,42,0.08)';
    const erpColor = isDark ? '#2dd4bf' : '#0f766e';
    const bondColor = isDark ? '#fbbf24' : '#b45309';

    const markLines: Array<{ yAxis: number; name: string; lineStyle: { color: string; type: 'dashed' } }> = [];
    if (bands.p80 != null) {
      markLines.push({ yAxis: bands.p80, name: `80%分位 ${bands.p80.toFixed(2)}%`, lineStyle: { color: isDark ? '#34d399' : '#15803d', type: 'dashed' } });
    }
    if (bands.p50 != null) {
      markLines.push({ yAxis: bands.p50, name: `50%中位 ${bands.p50.toFixed(2)}%`, lineStyle: { color: textColor, type: 'dashed' } });
    }
    if (bands.p20 != null) {
      markLines.push({ yAxis: bands.p20, name: `20%分位 ${bands.p20.toFixed(2)}%`, lineStyle: { color: isDark ? '#fb7185' : '#dc2626', type: 'dashed' } });
    }

    chart.setOption(
      createProEChartsOption(
        {
          legend: {
            top: 0,
            left: 'center',
            textStyle: { color: textColor, fontSize: 11 },
            itemWidth: 12,
            itemHeight: 8,
          },
          grid: { left: 48, right: 56, top: 34, bottom: 42 },
          xAxis: {
            type: 'category',
            data: dates,
            axisLabel: { color: textColor, fontSize: 10 },
            axisLine: { lineStyle: { color: splitColor } },
          },
          yAxis: [
            {
              type: 'value',
              name: 'ERP(%)',
              nameTextStyle: { color: textColor, fontSize: 10 },
              axisLabel: { color: textColor, fontSize: 10 },
              splitLine: { lineStyle: { color: splitColor } },
              scale: true,
            },
            {
              type: 'value',
              name: '10Y国债(%)',
              nameTextStyle: { color: bondColor, fontSize: 10 },
              axisLabel: { color: bondColor, fontSize: 10 },
              splitLine: { show: false },
              scale: true,
            },
          ],
          series: [
            {
              name: '沪深300 ERP(%)',
              type: 'line',
              yAxisIndex: 0,
              data: erpVals,
              showSymbol: false,
              lineStyle: { width: 2, color: erpColor },
              itemStyle: { color: erpColor },
              areaStyle: {
                color: isDark ? 'rgba(45,212,191,0.10)' : 'rgba(15,118,110,0.08)',
              },
              markLine: markLines.length > 0 ? { symbol: 'none', silent: true, label: { position: 'insideEndTop', fontSize: 9, color: textColor, formatter: '{b}' }, data: markLines } : undefined,
            },
            {
              name: '中债10Y(%)',
              type: 'line',
              yAxisIndex: 1,
              data: cn10yVals,
              showSymbol: false,
              lineStyle: { width: 1.5, color: bondColor, type: 'dotted' },
              itemStyle: { color: bondColor },
            },
          ],
        },
        { isDark, enableZoom: true, showCrosshair: true },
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
  }, [data, isDark, loading]);

  useEffect(() => {
    return () => {
      instanceRef.current?.dispose();
      instanceRef.current = null;
    };
  }, []);

  const latest = data?.latest ?? null;
  const gb = data?.glassbox ?? null;

  return (
    <MagicCard className="p-4 space-y-3" data-testid="macro-erp-anchor-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Landmark className="h-4 w-4" style={{ color: 'var(--accent)' }} />
          <div>
            <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              宏观股债定价锚 · ERP × 利率 / 通胀 / 政策共振
            </h3>
            <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
              客观估值与跨市场利差观测（零黑箱打分 · SVG 渲染）
              {latest?.trade_day ? ` · 截至 ${latest.trade_day}` : ''}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 text-[11px]">
          {[120, 250, 750].map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setWindowDays(w)}
              className="rounded px-2 py-0.5 border transition-colors motion-reduce:transition-none"
              style={{
                background: windowDays === w ? 'var(--accent-soft)' : 'var(--surface-2)',
                borderColor: windowDays === w ? 'var(--border-strong)' : 'var(--border-subtle)',
                color: windowDays === w ? 'var(--accent)' : 'var(--fg-muted)',
              }}
            >
              {w === 120 ? '半年' : w === 250 ? '1年' : '3年'}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="py-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在读取宏观股债 ERP 面板…
        </div>
      ) : error ? (
        <div className="rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
          {error}
        </div>
      ) : !data || data.status !== 'ready' || !latest ? (
        <div className="rounded-lg px-3 py-4 text-xs" style={{ background: 'var(--surface-2)', color: 'var(--fg-muted)' }}>
          尚未同步 `market_macro_erp_panel` 派生表（可在系统管理页执行盘后增量同步后自动呈现）。
        </div>
      ) : (
        <>
          {/* Layer 1: Key Facts & Percentile Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>沪深300 ERP</div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>
                {fmtVal(latest.erp_pct, '%')}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                10Y分位 {fmtVal(latest.erp_pct_rank_10y, '%', 1)} · 5Y {fmtVal(latest.erp_pct_rank_5y, '%', 1)}
              </div>
            </div>

            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>股息 - 10Y国债</div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                {fmtVal(latest.div_spread_pct, '%')}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                DV {fmtVal(latest.hs300_dv_ttm, '%')} / PE {fmtVal(latest.hs300_pe_ttm, 'x')}
              </div>
            </div>

            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>中债10Y / 期限利差</div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                {fmtVal(latest.cn_10y_yield, '%')}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                10Y-1Y {fmtVal(latest.cn_term_spread_bp, 'bp', 0)} · AAA {fmtVal(latest.cn_credit_spread_bp, 'bp', 0)}
              </div>
            </div>

            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>中美10Y利差</div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                {fmtVal(latest.cn_us_10y_spread_bp, 'bp', 0)}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                美债10Y {fmtVal(latest.us_10y_yield, '%')} · 离岸 {fmtVal(latest.usdcnh_close, '', 4)}
              </div>
            </div>

            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>美债10Y TIPS / 盈亏平衡</div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                {fmtVal(latest.us_10y_real_yield, '%')}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                通胀预期 {fmtVal(latest.us_breakeven_10y, '%')}
              </div>
            </div>

            <div className="rounded-lg p-2.5 border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
              <div className="text-[10px] flex items-center gap-1" style={{ color: 'var(--fg-muted)' }}>
                <Activity className="h-3 w-3" />
                <span>政策气候 20D均值</span>
              </div>
              <div className="text-base font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                {fmtVal(latest.policy_total_20d_ma, '条/日', 1)}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                货币 {fmtVal(latest.monetary_cnt_20d_ma, '', 1)} · 监管 {fmtVal(latest.regulation_cnt_20d_ma, '', 1)}
              </div>
            </div>
          </div>

          {/* ECharts SVG ERP Curve + 10Y Percentile Bands */}
          <ProChartFrame
            title="沪深300 ERP × 中债10Y 历史分位带"
            exportFilename="macro_erp_anchor"
            getEChartsInstance={() => instanceRef.current}
            testId="macro-erp-pro-frame"
          >
            {({ isFullscreen }) => (
              <div
                ref={chartRef}
                className="w-full"
                style={{ height: isFullscreen ? Math.max(500, window.innerHeight - 150) : 240 }}
              />
            )}
          </ProChartFrame>

          {/* Overview Page: GlassBox defaultExpanded={false} */}
          {gb ? (
            <GlassBoxExplainCard
              title="宏观股债锚 · 当日算式代入与四维利差拆解"
              defaultExpanded={false}
              formula={gb.formula}
              substitution={gb.substitution}
              breakdown={
                <div className="space-y-2">
                  <div className="flex items-center gap-1.5 text-[11px] font-medium">
                    <Globe2 className="h-3.5 w-3.5" />
                    <span>四维跨市场利差明细（估值口径：{gb.lineage.pe_source_label}）</span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                    {gb.spreads.map((sp) => (
                      <div
                        key={sp.key}
                        className="rounded-lg p-2"
                        style={{
                          background: 'var(--surface-1)',
                          border: '1px solid var(--glassbox-border)',
                        }}
                      >
                        <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>{sp.label}</div>
                        <div className="text-sm font-semibold tabular-nums" style={{ color: 'var(--fg-primary)' }}>
                          {fmtVal(sp.value, sp.unit, sp.unit === 'bp' ? 1 : 2)}
                        </div>
                        <div className="text-[10px]" style={{ color: 'var(--glassbox-fg-muted)' }}>{sp.components}</div>
                      </div>
                    ))}
                  </div>
                </div>
              }
              lineage={{
                datasets: gb.lineage.datasets,
                asOfDate: gb.lineage.as_of_date,
                availabilityNote: gb.lineage.availability_note,
                limitations: gb.lineage.limitations,
              }}
            />
          ) : null}
        </>
      )}
    </MagicCard>
  );
}
