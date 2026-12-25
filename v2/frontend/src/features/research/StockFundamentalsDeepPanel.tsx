import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { BarChart3, Layers, TrendingUp } from 'lucide-react';
import {
  fetchStockFundamentalsDeep,
  type AnomalySignalTag,
  type KlineEventAnchor,
  type StockFundamentalsDeepData,
  type ValuationMetricBand,
} from '../../api/stocks';
import { useTheme } from '../theme/ThemeProvider';
import { DataAuditBadge, FluidTabs, MagicCard } from '../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';

export interface StockFundamentalsDeepPanelProps {
  symbol: string;
  asOfDate?: string;
  onAnchorsLoaded?: (anchors: KlineEventAnchor[]) => void;
  onSignalsLoaded?: (signals: AnomalySignalTag[], valuationSummary: string) => void;
}

type ValuationMetricKey = 'pe_ttm' | 'pb' | 'ps_ttm';
type YearsWindow = '3' | '5';
type FinancialChartMode = 'growth' | 'quality';

const METRIC_LABELS: Record<ValuationMetricKey, string> = {
  pe_ttm: 'PE-TTM',
  pb: 'PB',
  ps_ttm: 'PS-TTM',
};

function fmtNum(val: number | null | undefined, digits = 2, suffix = ''): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val.toFixed(digits)}${suffix}`;
}

function fmtYuanShort(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  if (abs >= 1e8) return `${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(val / 1e4).toFixed(1)}万`;
  return val.toFixed(0);
}

function zoneStyle(zone: string): { bg: string; color: string } {
  if (zone === 'undervalued' || zone === 'low') {
    return { bg: 'rgba(16, 185, 129, 0.14)', color: 'var(--down)' };
  }
  if (zone === 'high' || zone === 'overvalued') {
    return { bg: 'rgba(244, 63, 94, 0.14)', color: 'var(--up)' };
  }
  return { bg: 'var(--accent-soft)', color: 'var(--accent)' };
}

export default function StockFundamentalsDeepPanel({
  symbol,
  asOfDate,
  onAnchorsLoaded,
  onSignalsLoaded,
}: StockFundamentalsDeepPanelProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [years, setYears] = useState<YearsWindow>('5');
  const [metric, setMetric] = useState<ValuationMetricKey>('pe_ttm');
  const [finMode, setFinMode] = useState<FinancialChartMode>('growth');
  const [data, setData] = useState<StockFundamentalsDeepData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const valChartHostRef = useRef<HTMLDivElement | null>(null);
  const valChartRef = useRef<echarts.ECharts | null>(null);
  const finChartHostRef = useRef<HTMLDivElement | null>(null);
  const finChartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!symbol) return undefined;
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockFundamentalsDeep(symbol, {
      years: Number(years),
      quarters: 12,
      asOfDate: asOfDate || undefined,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setError(res.error || '加载深度基本面与估值分位失败');
          setData(null);
          return;
        }
        setData(res.data);
        if (onAnchorsLoaded) {
          const combined: KlineEventAnchor[] = [
            ...(res.data.kline_anchors?.earnings ?? []),
            ...(res.data.kline_anchors?.unlocks ?? []),
          ];
          onAnchorsLoaded(combined);
        }
        if (onSignalsLoaded) {
          onSignalsLoaded(res.data.anomaly_signals ?? [], res.data.valuation?.summary_text ?? '');
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载深度基本面失败');
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol, years, asOfDate, onAnchorsLoaded, onSignalsLoaded]);

  const activeBand: ValuationMetricBand | null = useMemo(() => {
    if (!data?.valuation?.bands) return null;
    return data.valuation.bands[metric] ?? null;
  }, [data, metric]);

  // Valuation Band ECharts (SVGRenderer + ResizeObserver)
  useEffect(() => {
    const host = valChartHostRef.current;
    if (!host || !data?.valuation?.series?.length) {
      valChartRef.current?.dispose();
      valChartRef.current = null;
      return undefined;
    }

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    valChartRef.current = chart;

    const series = data.valuation.series;
    const dates = series.map((s) => s.trade_day);
    const values = series.map((s) => {
      const v = s[metric];
      return v != null && v > 0 ? v : null;
    });

    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.10)' : 'rgba(15, 23, 42, 0.07)';
    const lineColor = isDark ? '#38bdf8' : '#0284c7';
    const areaTop = isDark ? 'rgba(56, 189, 248, 0.22)' : 'rgba(2, 132, 199, 0.16)';
    const areaBottom = isDark ? 'rgba(56, 189, 248, 0.01)' : 'rgba(2, 132, 199, 0.01)';

    const markLineData: Array<{ yAxis: number; name: string; lineStyle: { color: string; type: 'dashed' }; label: { formatter: string; color: string } }> = [];
    if (activeBand?.p80 != null) {
      markLineData.push({
        yAxis: activeBand.p80,
        name: '80%分位',
        lineStyle: { color: '#f43f5e', type: 'dashed' },
        label: { formatter: `80%: ${activeBand.p80.toFixed(1)}x`, color: '#f43f5e' },
      });
    }
    if (activeBand?.p50 != null) {
      markLineData.push({
        yAxis: activeBand.p50,
        name: '50%中位',
        lineStyle: { color: '#f59e0b', type: 'dashed' },
        label: { formatter: `50%: ${activeBand.p50.toFixed(1)}x`, color: '#f59e0b' },
      });
    }
    if (activeBand?.p20 != null) {
      markLineData.push({
        yAxis: activeBand.p20,
        name: '20%分位',
        lineStyle: { color: '#10b981', type: 'dashed' },
        label: { formatter: `20%: ${activeBand.p20.toFixed(1)}x`, color: '#10b981' },
      });
    }

    chart.setOption(
      createProEChartsOption(
        {
          grid: { left: 46, right: 64, top: 20, bottom: 42 },
          xAxis: {
            type: 'category',
            data: dates,
            axisLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10 },
          },
          yAxis: {
            type: 'value',
            scale: true,
            splitLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10, formatter: '{value}x' },
          },
          series: [
            {
              name: METRIC_LABELS[metric],
              type: 'line',
              data: values,
              showSymbol: false,
              connectNulls: false,
              lineStyle: { color: lineColor, width: 2 },
              areaStyle: {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: areaTop },
                  { offset: 1, color: areaBottom },
                ]),
              },
              markLine: {
                silent: true,
                symbol: ['none', 'none'],
                data: markLineData,
              },
            },
          ],
        },
        { isDark, enableZoom: true, showCrosshair: true },
      ),
      true,
    );

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0) chart.resize();
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      valChartRef.current = null;
    };
  }, [data, metric, activeBand, isDark]);

  // Financial Trends ECharts (SVGRenderer + ResizeObserver)
  useEffect(() => {
    const host = finChartHostRef.current;
    const periods = data?.financial_trends?.periods ?? [];
    if (!host || !periods.length) {
      finChartRef.current?.dispose();
      finChartRef.current = null;
      return undefined;
    }

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    finChartRef.current = chart;

    const labels = periods.map((p) => p.period_label);
    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.10)' : 'rgba(15, 23, 42, 0.07)';

    if (finMode === 'growth') {
      const qRevYi = periods.map((p) =>
        p.q_revenue != null ? Number((p.q_revenue / 1e8).toFixed(2)) : null,
      );
      const revYoy = periods.map((p) => p.q_revenue_yoy_pct ?? p.cum_revenue_yoy_pct);
      const npYoy = periods.map(
        (p) => p.q_deducted_netprofit_yoy_pct ?? p.cum_deducted_netprofit_yoy_pct,
      );

      chart.setOption({
        animation: false,
        tooltip: {
          trigger: 'axis',
          backgroundColor: isDark ? 'rgba(15, 23, 36, 0.94)' : 'rgba(255, 255, 255, 0.96)',
          borderColor: isDark ? 'rgba(148,163,184,0.25)' : 'rgba(15,23,42,0.12)',
          textStyle: { color: isDark ? '#e2e8f0' : '#0f172a', fontSize: 11 },
        },
        legend: {
          top: 0,
          textStyle: { color: textColor, fontSize: 10 },
          itemWidth: 12,
          itemHeight: 8,
        },
        grid: { left: 48, right: 48, top: 30, bottom: 26 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLine: { lineStyle: { color: gridColor } },
          axisLabel: { color: textColor, fontSize: 10 },
        },
        yAxis: [
          {
            type: 'value',
            name: '亿元',
            nameTextStyle: { color: textColor, fontSize: 10 },
            splitLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10 },
          },
          {
            type: 'value',
            name: '同比%',
            nameTextStyle: { color: textColor, fontSize: 10 },
            splitLine: { show: false },
            axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
          },
        ],
        series: [
          {
            name: '单季营收(亿)',
            type: 'bar',
            barMaxWidth: 18,
            data: qRevYi,
            itemStyle: { color: isDark ? 'rgba(56, 189, 248, 0.45)' : 'rgba(2, 132, 199, 0.38)', borderRadius: [3, 3, 0, 0] },
          },
          {
            name: '营收同比%',
            type: 'line',
            yAxisIndex: 1,
            data: revYoy,
            symbolSize: 5,
            lineStyle: { color: '#f59e0b', width: 2 },
            itemStyle: { color: '#f59e0b' },
          },
          {
            name: '扣非净利同比%',
            type: 'line',
            yAxisIndex: 1,
            data: npYoy,
            symbolSize: 5,
            lineStyle: { color: '#f43f5e', width: 2 },
            itemStyle: { color: '#f43f5e' },
          },
        ],
      });
    } else {
      const gm = periods.map((p) => p.gross_margin_pct);
      const nm = periods.map((p) => p.net_margin_pct);
      const roe = periods.map((p) => p.roe_pct);
      const ocfRatio = periods.map((p) => p.ocf_to_netprofit);

      chart.setOption({
        animation: false,
        tooltip: {
          trigger: 'axis',
          backgroundColor: isDark ? 'rgba(15, 23, 36, 0.94)' : 'rgba(255, 255, 255, 0.96)',
          borderColor: isDark ? 'rgba(148,163,184,0.25)' : 'rgba(15,23,42,0.12)',
          textStyle: { color: isDark ? '#e2e8f0' : '#0f172a', fontSize: 11 },
        },
        legend: {
          top: 0,
          textStyle: { color: textColor, fontSize: 10 },
          itemWidth: 12,
          itemHeight: 8,
        },
        grid: { left: 46, right: 44, top: 30, bottom: 26 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLine: { lineStyle: { color: gridColor } },
          axisLabel: { color: textColor, fontSize: 10 },
        },
        yAxis: [
          {
            type: 'value',
            name: '%',
            nameTextStyle: { color: textColor, fontSize: 10 },
            splitLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10 },
          },
          {
            type: 'value',
            name: 'OCF/净利',
            nameTextStyle: { color: textColor, fontSize: 10 },
            splitLine: { show: false },
            axisLabel: { color: textColor, fontSize: 10, formatter: '{value}x' },
          },
        ],
        series: [
          {
            name: '毛利率%',
            type: 'line',
            data: gm,
            symbolSize: 5,
            lineStyle: { color: '#38bdf8', width: 2 },
            itemStyle: { color: '#38bdf8' },
          },
          {
            name: '净利率%',
            type: 'line',
            data: nm,
            symbolSize: 5,
            lineStyle: { color: '#10b981', width: 2 },
            itemStyle: { color: '#10b981' },
          },
          {
            name: 'ROE%',
            type: 'line',
            data: roe,
            symbolSize: 5,
            lineStyle: { color: '#a855f7', width: 2 },
            itemStyle: { color: '#a855f7' },
          },
          {
            name: '现金流/净利',
            type: 'bar',
            yAxisIndex: 1,
            barMaxWidth: 14,
            data: ocfRatio,
            itemStyle: { color: isDark ? 'rgba(245, 158, 11, 0.42)' : 'rgba(217, 119, 6, 0.35)', borderRadius: [3, 3, 0, 0] },
          },
        ],
      });
    }

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0) chart.resize();
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      finChartRef.current = null;
    };
  }, [data, finMode, isDark]);

  const latestPeriod = useMemo(() => {
    const list = data?.financial_trends?.periods ?? [];
    return list.length ? list[list.length - 1] : null;
  }, [data]);

  const badgeTone = zoneStyle(activeBand?.zone ?? 'unavailable');

  return (
    <section
      className="sp-bento-12"
      data-testid="stock-fundamentals-deep-bento"
      aria-label="个股估值分位带与多季财务趋势"
    >
      {/* Left 6 cols: Valuation Percentile Band */}
      <div className="sp-col-6 min-w-0">
        <MagicCard className="p-4 flex flex-col gap-3 h-full min-w-0" data-panel="stock-valuation-band">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <TrendingUp size={16} style={{ color: 'var(--accent)' }} />
              <h3 className="text-sm font-extrabold m-0 truncate" style={{ color: 'var(--fg-primary)' }}>
                历史估值分位带（{years}Y）
              </h3>
              {activeBand && (
                <span
                  className="text-[11px] font-bold px-2 py-0.5 rounded-full shrink-0"
                  style={{ background: badgeTone.bg, color: badgeTone.color }}
                >
                  {activeBand.zone_label}
                  {activeBand.current_percentile != null ? ` · ${activeBand.current_percentile.toFixed(0)}%` : ''}
                </span>
              )}
              <DataAuditBadge
                source="qdc_market.sqlite + QDC cn_valuation_1d / cn_financial_indicator / cn_revenue_segment"
                timeMode="历史估值按交易日对齐；财报严格遵循 notice_date 披露口径（ADR-01）"
                missingPolicy="负值与极值 PE 剔除分位计算，缺项保持 null 不补零（ADR-02）"
              />
            </div>

            <div className="flex items-center gap-1.5">
              <FluidTabs<ValuationMetricKey>
                size="sm"
                layoutId={`val-metric-${symbol}`}
                ariaLabel="估值指标切换"
                value={metric}
                onChange={setMetric}
                options={[
                  { id: 'pe_ttm', label: 'PE-TTM' },
                  { id: 'pb', label: 'PB' },
                  { id: 'ps_ttm', label: 'PS-TTM' },
                ]}
              />
              <FluidTabs<YearsWindow>
                size="sm"
                layoutId={`val-years-${symbol}`}
                ariaLabel="估值历史窗口切换"
                value={years}
                onChange={setYears}
                options={[
                  { id: '3', label: '3Y' },
                  { id: '5', label: '5Y' },
                ]}
              />
            </div>
          </div>

          {/* One-line Valuation Watermark Summary */}
          <div
            className="surface-2-card rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs tabular"
            style={{ color: 'var(--fg-secondary)' }}
          >
            <strong style={{ color: 'var(--fg-primary)' }}>
              {loading ? '正在计算历史估值分位带…' : data?.valuation?.summary_text || '暂无历史估值数据'}
            </strong>
            {data?.valuation?.point_count ? (
              <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                {data.valuation.start_date} ~ {data.valuation.end_date}（{data.valuation.point_count} 日）
              </span>
            ) : null}
          </div>

          {error ? (
            <div className="text-xs px-3 py-2 rounded-lg" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--up)' }}>
              {error}
            </div>
          ) : (
            <ProChartFrame
              title={`${METRIC_LABELS[metric]} 历史分位带 (${years}Y)`}
              exportFilename={`${symbol}_valuation_${metric}`}
              getEChartsInstance={() => valChartRef.current}
            >
              {({ isFullscreen }) => (
                <div
                  ref={valChartHostRef}
                  className="w-full"
                  style={{ height: isFullscreen ? Math.max(480, window.innerHeight - 150) : 255 }}
                  data-testid="valuation-band-svg-chart"
                />
              )}
            </ProChartFrame>
          )}

          {/* Percentile & Implied Price Band KPI Strip */}
          {activeBand && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs tabular">
              <div className="surface-2-card rounded-lg px-2.5 py-2">
                <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>当前 {METRIC_LABELS[metric]}</div>
                <strong className="text-sm font-mono block mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                  {fmtNum(activeBand.current, 2, 'x')}
                </strong>
              </div>
              <div className="surface-2-card rounded-lg px-2.5 py-2">
                <div className="text-[11px]" style={{ color: '#10b981' }}>20% 偏低分位</div>
                <strong className="text-sm font-mono block mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                  {fmtNum(activeBand.p20, 2, 'x')}
                </strong>
                <span className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  隐含价 {fmtNum(activeBand.price_band.p20, 2)}
                </span>
              </div>
              <div className="surface-2-card rounded-lg px-2.5 py-2">
                <div className="text-[11px]" style={{ color: '#f59e0b' }}>50% 历史中位</div>
                <strong className="text-sm font-mono block mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                  {fmtNum(activeBand.p50, 2, 'x')}
                </strong>
                <span className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  隐含价 {fmtNum(activeBand.price_band.p50, 2)}
                </span>
              </div>
              <div className="surface-2-card rounded-lg px-2.5 py-2">
                <div className="text-[11px]" style={{ color: '#f43f5e' }}>80% 偏高分位</div>
                <strong className="text-sm font-mono block mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                  {fmtNum(activeBand.p80, 2, 'x')}
                </strong>
                <span className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  隐含价 {fmtNum(activeBand.price_band.p80, 2)}
                </span>
              </div>
            </div>
          )}
        </MagicCard>
      </div>

      {/* Right 6 cols: 8-12Q Financial Trends + Earnings Quality + Revenue Structure */}
      <div className="sp-col-6 min-w-0">
        <MagicCard className="p-4 flex flex-col gap-3 h-full min-w-0" data-panel="stock-financial-trends">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <BarChart3 size={16} style={{ color: 'var(--accent)' }} />
              <h3 className="text-sm font-extrabold m-0 truncate" style={{ color: 'var(--fg-primary)' }}>
                近 {data?.financial_trends?.count || 12} 季财务趋势与主营结构
              </h3>
              {latestPeriod?.notice_date && (
                <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  最新披露 {latestPeriod.notice_date}
                </span>
              )}
            </div>

            <FluidTabs<FinancialChartMode>
              size="sm"
              layoutId={`fin-mode-${symbol}`}
              ariaLabel="财务趋势视图切换"
              value={finMode}
              onChange={setFinMode}
              options={[
                { id: 'growth', label: '营收与净利增速' },
                { id: 'quality', label: '盈利质量与现金流' },
              ]}
            />
          </div>

          {/* Latest Quarter Earnings Quality KPI Strip */}
          {latestPeriod && (
            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 text-xs tabular">
              <div className="surface-2-card rounded-lg px-2 py-1.5">
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>毛利率</div>
                <strong className="font-mono" style={{ color: 'var(--fg-primary)' }}>{fmtNum(latestPeriod.gross_margin_pct, 1, '%')}</strong>
              </div>
              <div className="surface-2-card rounded-lg px-2 py-1.5">
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>净利率</div>
                <strong className="font-mono" style={{ color: 'var(--fg-primary)' }}>{fmtNum(latestPeriod.net_margin_pct, 1, '%')}</strong>
              </div>
              <div className="surface-2-card rounded-lg px-2 py-1.5">
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>加权ROE</div>
                <strong className="font-mono" style={{ color: 'var(--fg-primary)' }}>{fmtNum(latestPeriod.roe_pct, 1, '%')}</strong>
              </div>
              <div className="surface-2-card rounded-lg px-2 py-1.5">
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>现金流/净利</div>
                <strong className="font-mono" style={{ color: (latestPeriod.ocf_to_netprofit ?? 0) >= 1 ? 'var(--down)' : 'var(--fg-primary)' }}>
                  {fmtNum(latestPeriod.ocf_to_netprofit, 2, 'x')}
                </strong>
              </div>
              <div className="surface-2-card rounded-lg px-2 py-1.5">
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>资产负债率</div>
                <strong className="font-mono" style={{ color: 'var(--fg-primary)' }}>{fmtNum(latestPeriod.debt_to_assets_pct, 1, '%')}</strong>
              </div>
            </div>
          )}

          {data?.financial_trends?.available ? (
            <ProChartFrame
              title={finMode === 'growth' ? '单季营收与净利增速' : '盈利质量与现金流'}
              exportFilename={`${symbol}_financial_${finMode}`}
              getEChartsInstance={() => finChartRef.current}
            >
              {({ isFullscreen }) => (
                <div
                  ref={finChartHostRef}
                  className="w-full"
                  style={{ height: isFullscreen ? Math.max(460, window.innerHeight - 150) : 210 }}
                  data-testid="financial-trends-svg-chart"
                />
              )}
            </ProChartFrame>
          ) : (
            <div className="h-[196px] flex items-center justify-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              {loading ? '正在零拷贝读取多季财报指标…' : '暂无多季财务指标数据'}
            </div>
          )}

          {/* Revenue Structure Top 6 Horizontal Bars */}
          <div className="pt-2 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }} data-testid="revenue-structure-bars">
            <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--fg-primary)' }}>
                <Layers size={12} style={{ color: 'var(--accent)' }} />
                主营收入结构 Top 6
                {data?.revenue_structure?.category_type ? `（${data.revenue_structure.category_type}）` : ''}
              </span>
              <span className="font-mono">{data?.revenue_structure?.report_date || '—'}</span>
            </div>

            {data?.revenue_structure?.available && data.revenue_structure.items.length > 0 ? (
              <div className="space-y-1.5">
                {data.revenue_structure.items.map((seg) => {
                  const pct = Math.max(0, Math.min(100, seg.revenue_ratio_pct ?? 0));
                  return (
                    <div key={`${seg.category_type}-${seg.name}`} className="text-[11px] space-y-0.5">
                      <div className="flex items-center justify-between gap-2 tabular">
                        <span className="truncate font-medium" style={{ color: 'var(--fg-primary)' }}>{seg.name}</span>
                        <span className="shrink-0 font-mono" style={{ color: 'var(--fg-muted)' }}>
                          <strong style={{ color: 'var(--fg-primary)' }}>{fmtNum(seg.revenue_ratio_pct, 1, '%')}</strong>
                          {seg.operating_revenue != null ? ` · ${fmtYuanShort(seg.operating_revenue)}` : ''}
                          {seg.gross_margin_pct != null ? ` · 毛利 ${seg.gross_margin_pct.toFixed(1)}%` : ''}
                        </span>
                      </div>
                      <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--surface-2)' }}>
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${pct}%`,
                            background: 'linear-gradient(90deg, var(--accent), #38bdf8)',
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                暂无最新报告期主营业务构成拆分数据（ADR-02 如实降级）。
              </div>
            )}
          </div>
        </MagicCard>
      </div>
    </section>
  );
}
