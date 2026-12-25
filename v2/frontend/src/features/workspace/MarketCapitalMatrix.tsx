import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Coins,
  Globe2,
  Layers,
  Zap,
} from 'lucide-react';
import {
  fetchCockpitCapitalOverview,
  fetchCockpitEtfFlows,
  fetchCockpitLeaders,
  fetchMarketEtfPassiveLeaders,
  type CockpitCapitalLeadersData,
  type CockpitCapitalOverviewData,
  type CockpitEtfFlowsData,
  type MarketEtfPassiveLeadersData,
} from '../../api/workspace';
import { FluidTabs, MagicCard } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';

export interface MarketCapitalMatrixProps {
  tradeDate?: string;
  onPickStock?: (code: string) => void;
  onSelectEtfSymbol?: (symbol: string) => void;
}

type CapitalTab = 'mainflow' | 'margin' | 'hsgt' | 'etf' | 'auction' | 'breadth';

const ETF_CAT_LABELS: Record<string, string> = {
  all: '全部分类',
  broad: '宽基 ETF',
  sector: '行业 ETF',
  theme: '主题 ETF',
  cross_border: '跨境 ETF',
  bond_gold: '债券/黄金',
  other: '其他',
};

function fmtSignedYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e12) return `${sign}${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(0)}万`;
  return `${sign}${val.toFixed(0)}`;
}

function fmtPlainYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  if (abs >= 1e12) return `${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(val / 1e4).toFixed(0)}万`;
  return val.toFixed(0);
}

function fmtSignedPct(val: number | null | undefined, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}%`;
}

function SvgChartBox({
  option,
  height = 280,
  title,
}: {
  option: echarts.EChartsOption | null;
  height?: number;
  title?: string;
}) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const hostRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (!el) return;
    if (!chartRef.current || chartRef.current.isDisposed()) {
      chartRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = chartRef.current;
    if (option) {
      chart.setOption(
        createProEChartsOption(option, { isDark, enableZoom: true, showCrosshair: true }),
        { notMerge: true, lazyUpdate: false },
      );
    } else {
      chart.clear();
    }
    const resize = () => {
      if (!chart.isDisposed() && el.clientWidth > 0 && el.clientHeight > 0) {
        chart.resize();
      }
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(el);
    window.addEventListener('resize', resize, { passive: true });
    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', resize);
    };
  }, [option, isDark]);

  useEffect(() => {
    return () => {
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return (
    <ProChartFrame
      title={title}
      exportFilename="market_capital_matrix"
      getEChartsInstance={() => chartRef.current}
    >
      {({ isFullscreen }) => (
        <div
          ref={hostRef}
          className="w-full"
          style={{ height: isFullscreen ? Math.max(480, window.innerHeight - 150) : height }}
        />
      )}
    </ProChartFrame>
  );
}

export default function MarketCapitalMatrix({
  tradeDate,
  onPickStock,
  onSelectEtfSymbol,
}: MarketCapitalMatrixProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [activeTab, setActiveTab] = useState<CapitalTab>('mainflow');
  const [overview, setOverview] = useState<CockpitCapitalOverviewData | null>(null);
  const [etfCategory, setEtfCategory] = useState<string>('all');
  const [etfSort, setEtfSort] = useState<'inflow' | 'outflow' | 'amount' | 'premium'>('inflow');
  const [etfFlows, setEtfFlows] = useState<CockpitEtfFlowsData | null>(null);
  const [etfPassiveLeaders, setEtfPassiveLeaders] = useState<MarketEtfPassiveLeadersData | null>(null);
  const [leaders, setLeaders] = useState<CockpitCapitalLeadersData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchCockpitCapitalOverview({ tradeDate: tradeDate || undefined, limit: 60 })
      .then((res) => {
        if (active && res.data) setOverview(res.data);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate]);

  useEffect(() => {
    let active = true;
    fetchMarketEtfPassiveLeaders({
      tradeDate: tradeDate || undefined,
      limit: 20,
    })
      .then((res) => {
        if (active && res.data) setEtfPassiveLeaders(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [tradeDate]);

  useEffect(() => {
    if (activeTab !== 'etf') return;
    let active = true;
    fetchCockpitEtfFlows({
      tradeDate: tradeDate || undefined,
      category: etfCategory,
      sort: etfSort,
      limit: 25,
    })
      .then((res) => {
        if (active && res.data) setEtfFlows(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [activeTab, tradeDate, etfCategory, etfSort]);

  useEffect(() => {
    if (activeTab !== 'margin' && activeTab !== 'auction') return;
    let active = true;
    fetchCockpitLeaders({ tradeDate: tradeDate || undefined, limit: 15 })
      .then((res) => {
        if (active && res.data) setLeaders(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [activeTab, tradeDate]);

  const series = overview?.series ?? [];
  const upColor = isDark ? '#f87171' : '#dc2626';
  const downColor = isDark ? '#34d399' : '#059669';
  const textMuted = isDark ? '#94a3b8' : '#64748b';
  const gridLine = isDark ? 'rgba(148,163,184,0.12)' : 'rgba(15,23,42,0.08)';
  const tooltipBg = isDark ? 'rgba(15,23,42,0.95)' : 'rgba(255,255,255,0.97)';
  const tooltipText = isDark ? '#f8fafc' : '#0f172a';

  // 1. Mainflow tiered chart
  const mainflowOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!series.length) return null;
    const days = series.map((d) => d.trade_day);
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: gridLine,
        textStyle: { color: tooltipText, fontSize: 12 },
        valueFormatter: (v: unknown) => fmtSignedYuan(typeof v === 'number' ? v : null),
      },
      legend: { top: 0, textStyle: { color: textMuted, fontSize: 11 } },
      grid: { left: 66, right: 20, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { color: textMuted, fontSize: 10 }, axisLine: { lineStyle: { color: gridLine } } },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: gridLine } },
        axisLabel: { color: textMuted, fontSize: 10, formatter: (v: number) => fmtSignedYuan(v) },
      },
      series: [
        {
          name: '主力净流入',
          type: 'bar',
          data: series.map((d) => ({
            value: d.main_net_inflow,
            itemStyle: { color: (d.main_net_inflow ?? 0) >= 0 ? upColor : downColor },
          })),
        },
        {
          name: '超大单净流入',
          type: 'line',
          data: series.map((d) => d.mega_net_inflow),
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#f59e0b' },
        },
        {
          name: '大单净流入',
          type: 'line',
          data: series.map((d) => d.large_net_inflow),
          showSymbol: false,
          lineStyle: { width: 1.4, color: '#38bdf8' },
        },
      ],
    };
  }, [series, upColor, downColor, textMuted, gridLine, tooltipBg, tooltipText]);

  // 2. Margin balance & net buy chart
  const marginOption = useMemo<echarts.EChartsOption | null>(() => {
    const valid = series.filter((d) => d.margin_balance != null);
    if (!valid.length) return null;
    const days = valid.map((d) => d.trade_day);
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: gridLine,
        textStyle: { color: tooltipText, fontSize: 12 },
        valueFormatter: (v: unknown) => fmtSignedYuan(typeof v === 'number' ? v : null),
      },
      legend: { top: 0, textStyle: { color: textMuted, fontSize: 11 } },
      grid: { left: 68, right: 68, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { color: textMuted, fontSize: 10 }, axisLine: { lineStyle: { color: gridLine } } },
      yAxis: [
        {
          type: 'value',
          scale: true,
          splitLine: { lineStyle: { color: gridLine } },
          axisLabel: { color: textMuted, fontSize: 10, formatter: (v: number) => fmtPlainYuan(v) },
        },
        {
          type: 'value',
          splitLine: { show: false },
          axisLabel: { color: textMuted, fontSize: 10, formatter: (v: number) => fmtSignedYuan(v) },
        },
      ],
      series: [
        {
          name: '两融余额',
          type: 'line',
          yAxisIndex: 0,
          data: valid.map((d) => d.margin_balance),
          showSymbol: false,
          lineStyle: { width: 2, color: '#a855f7' },
        },
        {
          name: '融资单日净买入',
          type: 'bar',
          yAxisIndex: 1,
          data: valid.map((d) => ({
            value: d.margin_net_buy,
            itemStyle: { color: (d.margin_net_buy ?? 0) >= 0 ? upColor : downColor },
          })),
        },
      ],
    };
  }, [series, upColor, downColor, textMuted, gridLine, tooltipBg, tooltipText]);

  // 3. HSGT North / South chart (ADR-04 explicit metric label)
  const hsgtOption = useMemo<echarts.EChartsOption | null>(() => {
    const valid = series.filter((d) => d.north_value != null || d.south_net_buy_hkd != null);
    if (!valid.length) return null;
    const days = valid.map((d) => d.trade_day);
    const northMetric = overview?.latest_hsgt?.north_metric || 'turnover';
    const northLabel = northMetric === 'turnover' ? '北向成交额(元/口)' : '北向净买入';
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: gridLine,
        textStyle: { color: tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: textMuted, fontSize: 11 } },
      grid: { left: 66, right: 56, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { color: textMuted, fontSize: 10 }, axisLine: { lineStyle: { color: gridLine } } },
      yAxis: [
        {
          type: 'value',
          splitLine: { lineStyle: { color: gridLine } },
          axisLabel: { color: textMuted, fontSize: 10, formatter: (v: number) => fmtPlainYuan(v) },
        },
        {
          type: 'value',
          splitLine: { show: false },
          axisLabel: { color: textMuted, fontSize: 10 },
        },
      ],
      series: [
        {
          name: northLabel,
          type: 'line',
          yAxisIndex: 0,
          data: valid.map((d) => d.north_value),
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
        },
        {
          name: '南向资金(HKD)',
          type: 'bar',
          yAxisIndex: 1,
          data: valid.map((d) => ({
            value: d.south_net_buy_hkd,
            itemStyle: { color: (d.south_net_buy_hkd ?? 0) >= 0 ? upColor : downColor },
          })),
        },
      ],
    };
  }, [series, overview?.latest_hsgt?.north_metric, upColor, downColor, textMuted, gridLine, tooltipBg, tooltipText]);

  // 4. Chips & Technical Breadth chart
  const breadthOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!series.length) return null;
    const days = series.map((d) => d.trade_day);
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: gridLine,
        textStyle: { color: tooltipText, fontSize: 12 },
        valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)}%` : '--'),
      },
      legend: { top: 0, textStyle: { color: textMuted, fontSize: 11 } },
      grid: { left: 48, right: 20, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { color: textMuted, fontSize: 10 }, axisLine: { lineStyle: { color: gridLine } } },
      yAxis: {
        type: 'value',
        min: 0,
        max: 100,
        splitLine: { lineStyle: { color: gridLine } },
        axisLabel: { color: textMuted, fontSize: 10, formatter: (v: number) => `${v}%` },
      },
      series: [
        { name: '全市场筹码获利盘%', type: 'line', data: series.map((d) => d.avg_winner_rate), showSymbol: false, lineStyle: { width: 2, color: '#f59e0b' } },
        { name: '站上MA20个股占比%', type: 'line', data: series.map((d) => d.above_ma20_pct), showSymbol: false, lineStyle: { width: 1.8, color: '#10b981' } },
        { name: '站上MA60个股占比%', type: 'line', data: series.map((d) => d.above_ma60_pct), showSymbol: false, lineStyle: { width: 1.5, color: '#38bdf8' } },
        { name: '筹码冰点股(<10%)', type: 'line', data: series.map((d) => d.chips_low_pct), showSymbol: false, lineStyle: { width: 1.3, type: 'dashed', color: '#a855f7' } },
      ],
    };
  }, [series, textMuted, gridLine, tooltipBg, tooltipText]);

  const latest = overview?.latest;

  return (
    <section
      className="sp-bento-12 sp-bento-stretch capital-matrix-bento"
      data-panel="market-capital-matrix"
      data-testid="capital-matrix-bento"
      aria-label="大盘资金流向与 ETF 被动买盘 7:5 矩阵"
    >
      {/* Left 7 cols: 6-Channel Capital Flow & Margin / Breadth Trends */}
      <div className="sp-col-7 min-w-0 flex flex-col">
        <MagicCard className="p-4 space-y-4 h-full min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Coins size={16} style={{ color: 'var(--accent)' }} />
              <h3 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                大盘 6 路资金流向与底盘广度矩阵
              </h3>
              {overview?.trade_date && (
                <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
                  截至 {overview.trade_date} · 近 {series.length} 日
                </span>
              )}
            </div>
            <FluidTabs<CapitalTab>
              size="sm"
              layoutId="market-capital-matrix-tabs"
              ariaLabel="资金与底盘维度切换"
              value={activeTab}
              onChange={setActiveTab}
              options={[
                { id: 'mainflow', label: '主力分层', icon: <BarChart3 size={13} /> },
                { id: 'margin', label: '两融杠杆', icon: <Activity size={13} /> },
                { id: 'hsgt', label: '南北向', icon: <Globe2 size={13} /> },
                { id: 'etf', label: 'ETF申赎', icon: <Layers size={13} /> },
                { id: 'auction', label: '9:25竞价', icon: <Zap size={13} /> },
                { id: 'breadth', label: '筹码与广度', icon: <BarChart3 size={13} /> },
              ]}
            />
          </div>

          {loading && !overview && (
            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>正在加载 6 路资金矩阵…</p>
          )}

      {/* TAB 1: Mainflow Tiers */}
      {activeTab === 'mainflow' && (
        <div className="space-y-3">
          {latest && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs tabular">
              {[
                { label: '主力净流入(超大+大)', val: latest.main_net_inflow },
                { label: '超大单净流入', val: latest.mega_net_inflow },
                { label: '大单净流入', val: latest.large_net_inflow },
                { label: '中单净流入', val: latest.mid_net_inflow },
                { label: '小单(散户)净流入', val: latest.small_net_inflow },
              ].map((item) => (
                <div key={item.label} className="surface-2-card rounded-xl p-2.5">
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>{item.label}</div>
                  <div
                    className="text-sm font-extrabold mt-0.5"
                    style={{ color: (item.val ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                  >
                    {fmtSignedYuan(item.val)}
                  </div>
                </div>
              ))}
            </div>
          )}
          <SvgChartBox option={mainflowOption} height={270} />
        </div>
      )}

      {/* TAB 2: Margin Balance & Top Buy/Sell Leaders */}
      {activeTab === 'margin' && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs" style={{ color: 'var(--fg-muted)' }}>
            <span>
              两融披露日：<strong>{overview?.margin_trade_day || '--'}</strong> · 融资余额{' '}
              <strong style={{ color: 'var(--fg-primary)' }}>{fmtPlainYuan(overview?.latest_margin?.margin_balance)}</strong> · 单日净买{' '}
              <strong style={{ color: (overview?.latest_margin?.margin_net_buy ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>
                {fmtSignedYuan(overview?.latest_margin?.margin_net_buy)}
              </strong>
            </span>
            <span>点击标的直达个股深度尽调</span>
          </div>
          <SvgChartBox option={marginOption} height={240} />
          {leaders && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {[
                { title: `融资净买入 Top (${leaders.margin_trade_day || '--'})`, rows: leaders.margin_top_buy, isBuy: true },
                { title: `融资净偿还 Top (${leaders.margin_trade_day || '--'})`, rows: leaders.margin_top_sell, isBuy: false },
              ].map((col) => (
                <div key={col.title} className="surface-2-card rounded-xl p-3">
                  <div className="text-xs font-bold mb-2 flex items-center gap-1" style={{ color: col.isBuy ? 'var(--up)' : 'var(--down)' }}>
                    {col.isBuy ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
                    {col.title}
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs tabular border-collapse">
                      <thead>
                        <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                          <th className="text-left py-1">标的</th>
                          <th className="text-right py-1">融资净买</th>
                          <th className="text-right py-1">融资余额</th>
                        </tr>
                      </thead>
                      <tbody>
                        {col.rows.slice(0, 10).map((r) => (
                          <tr
                            key={r.code}
                            onClick={() => onPickStock?.(r.code)}
                            className="cursor-pointer hover:bg-[var(--surface-2-solid)]"
                            style={{ borderBottom: '1px solid var(--border-subtle)' }}
                          >
                            <td className="py-1 font-semibold">
                              {r.name} <span style={{ color: 'var(--fg-muted)' }}>{r.code}</span>
                            </td>
                            <td className="py-1 text-right font-bold" style={{ color: col.isBuy ? 'var(--up)' : 'var(--down)' }}>
                              {fmtSignedYuan(r.margin_net_buy)}
                            </td>
                            <td className="py-1 text-right" style={{ color: 'var(--fg-secondary)' }}>
                              {fmtPlainYuan(r.margin_balance)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: HSGT North/South (ADR-04 honest metric labeling) */}
      {activeTab === 'hsgt' && (
        <div className="space-y-3">
          <div className="rounded-xl px-3 py-2 text-xs border" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}>
            <strong>ADR-04 口径声明：</strong>2024 年 8 月起港交所停止披露北向每日净买入，改披露<strong>北向成交额</strong>（当前口径：
            <code>{overview?.latest_hsgt?.north_metric || '--'}</code> / <code>{overview?.latest_hsgt?.north_unit || '--'}</code>）；南向港股通继续提供净买入数据。
          </div>
          <SvgChartBox option={hsgtOption} height={260} />
        </div>
      )}

      {/* TAB 4: ETF Creation/Redemption Flows */}
      {activeTab === 'etf' && (
        <div className="space-y-3">
          {/* Category net flow summary cards */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
            {(overview?.etf_category_summary ?? []).slice(0, 5).map((cat) => (
              <button
                key={cat.category}
                type="button"
                onClick={() => setEtfCategory(etfCategory === cat.category ? 'all' : cat.category)}
                className="surface-2-card rounded-xl p-2.5 text-left cursor-pointer border"
                style={{
                  borderColor: etfCategory === cat.category ? 'var(--accent)' : 'var(--border-subtle)',
                }}
              >
                <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  {ETF_CAT_LABELS[cat.category] || cat.category} ({cat.etf_count})
                </div>
                <div
                  className="text-sm font-extrabold tabular mt-0.5"
                  style={{ color: (cat.net_flow_yuan ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                >
                  {fmtSignedYuan(cat.net_flow_yuan)}
                </div>
                <div className="text-[10px] tabular" style={{ color: 'var(--fg-muted)' }}>
                  成交 {fmtPlainYuan(cat.amount_yuan)}
                </div>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              {(['inflow', 'outflow', 'amount', 'premium'] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setEtfSort(s)}
                  className="px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer"
                  style={{
                    background: etfSort === s ? 'var(--accent-soft)' : 'transparent',
                    color: etfSort === s ? 'var(--accent)' : 'var(--fg-secondary)',
                    borderColor: etfSort === s ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  {s === 'inflow' ? '净申购 Top' : s === 'outflow' ? '净赎回 Top' : s === 'amount' ? '成交额 Top' : '折溢价异动'}
                </button>
              ))}
            </div>
            <span style={{ color: 'var(--fg-muted)' }}>
              份额估算日：{etfFlows?.trade_date || overview?.etf_flow_trade_day || '--'} · 点击任意 ETF 切入上方主图
            </span>
          </div>

          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-xs tabular border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 px-2">ETF 名称</th>
                  <th className="text-left py-1.5 px-2">分类</th>
                  <th className="text-right py-1.5 px-2">收盘</th>
                  <th className="text-right py-1.5 px-2">涨跌幅</th>
                  <th className="text-right py-1.5 px-2">估算净申赎</th>
                  <th className="text-right py-1.5 px-2">成交额</th>
                  <th className="text-right py-1.5 px-2">折溢价</th>
                </tr>
              </thead>
              <tbody>
                {(etfFlows?.items ?? []).slice(0, 18).map((row) => (
                  <tr
                    key={row.code}
                    onClick={() => onSelectEtfSymbol?.(row.symbol)}
                    className="cursor-pointer hover:bg-[var(--surface-2-solid)]"
                    style={{ borderBottom: '1px solid var(--border-subtle)' }}
                  >
                    <td className="py-1.5 px-2 font-semibold">
                      {row.name || row.code} <span style={{ color: 'var(--fg-muted)' }}>{row.code}</span>
                    </td>
                    <td className="py-1.5 px-2" style={{ color: 'var(--fg-muted)' }}>
                      {ETF_CAT_LABELS[row.category] || row.category}
                    </td>
                    <td className="py-1.5 px-2 text-right">{row.close?.toFixed(3) ?? '--'}</td>
                    <td className="py-1.5 px-2 text-right font-semibold" style={{ color: (row.pct_chg ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>
                      {fmtSignedPct(row.pct_chg)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-bold" style={{ color: (row.est_net_flow_yuan ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>
                      {fmtSignedYuan(row.est_net_flow_yuan)}
                    </td>
                    <td className="py-1.5 px-2 text-right">{fmtPlainYuan(row.amount_yuan)}</td>
                    <td className="py-1.5 px-2 text-right">{fmtSignedPct(row.premium_rate_pct, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 5: 9:25 Call Auction Radar */}
      {activeTab === 'auction' && (
        <div className="space-y-3">
          <div className="text-xs flex flex-wrap items-center justify-between gap-2" style={{ color: 'var(--fg-muted)' }}>
            <span>
              9:25 集合竞价日：<strong>{leaders?.auction_trade_day || '--'}</strong> · 全市场竞价总额{' '}
              <strong style={{ color: 'var(--fg-primary)' }}>{fmtPlainYuan(latest?.auction_total_amount)}</strong>（高开≥3%{' '}
              <strong style={{ color: 'var(--up)' }}>{latest?.auction_surge_count ?? '--'}</strong> 家 / 低开≤-3%{' '}
              <strong style={{ color: 'var(--down)' }}>{latest?.auction_plunge_count ?? '--'}</strong> 家）
            </span>
            <span>过滤竞价额 ≥ 500 万 · 点击标的直达个股尽调</span>
          </div>
          {leaders && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {[
                { title: '早盘竞价爆量抢筹 Top (高开 ≥ 2%)', rows: leaders.auction_surge, isUp: true },
                { title: '早盘竞价核按钮 / 放量低开 Top (低开 ≤ -2%)', rows: leaders.auction_plunge, isUp: false },
              ].map((col) => (
                <div key={col.title} className="surface-2-card rounded-xl p-3">
                  <div className="text-xs font-bold mb-2" style={{ color: col.isUp ? 'var(--up)' : 'var(--down)' }}>
                    {col.title}
                  </div>
                  <table className="w-full text-xs tabular border-collapse">
                    <thead>
                      <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                        <th className="text-left py-1">标的</th>
                        <th className="text-right py-1">竞价涨幅</th>
                        <th className="text-right py-1">竞价金额</th>
                      </tr>
                    </thead>
                    <tbody>
                      {col.rows.slice(0, 12).map((r) => (
                        <tr
                          key={r.code}
                          onClick={() => onPickStock?.(r.code)}
                          className="cursor-pointer hover:bg-[var(--surface-2-solid)]"
                          style={{ borderBottom: '1px solid var(--border-subtle)' }}
                        >
                          <td className="py-1 font-semibold">
                            {r.name} <span style={{ color: 'var(--fg-muted)' }}>{r.code}</span>
                          </td>
                          <td className="py-1 text-right font-bold" style={{ color: col.isUp ? 'var(--up)' : 'var(--down)' }}>
                            {fmtSignedPct(r.auction_change)}
                          </td>
                          <td className="py-1 text-right">{fmtPlainYuan(r.auction_amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 6: Chips Profit Distribution & Technical Breadth + Options IV */}
      {activeTab === 'breadth' && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs tabular">
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>平均筹码获利盘 ({overview?.chips_trade_day?.slice(5) || '--'})</div>
              <div className="text-sm font-extrabold mt-0.5">{overview?.latest_chips?.avg_winner_rate != null ? `${overview.latest_chips.avg_winner_rate.toFixed(1)}%` : '--'}</div>
            </div>
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>冰点股 / 派发股占比</div>
              <div className="text-sm font-extrabold mt-0.5">
                {overview?.latest_chips?.chips_low_pct != null ? `${overview.latest_chips.chips_low_pct.toFixed(1)}%` : '--'} /{' '}
                {overview?.latest_chips?.chips_high_pct != null ? `${overview.latest_chips.chips_high_pct.toFixed(1)}%` : '--'}
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>站上 MA20 / MA60</div>
              <div className="text-sm font-extrabold mt-0.5">
                {latest?.above_ma20_pct != null ? `${latest.above_ma20_pct.toFixed(1)}%` : '--'} /{' '}
                {latest?.above_ma60_pct != null ? `${latest.above_ma60_pct.toFixed(1)}%` : '--'}
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>MACD 金叉占比</div>
              <div className="text-sm font-extrabold mt-0.5">{latest?.macd_golden_pct != null ? `${latest.macd_golden_pct.toFixed(1)}%` : '--'}</div>
            </div>
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>KDJ 超卖 / 超买</div>
              <div className="text-sm font-extrabold mt-0.5">
                {latest?.kdj_oversold_pct != null ? `${latest.kdj_oversold_pct.toFixed(1)}%` : '--'} /{' '}
                {latest?.kdj_overbought_pct != null ? `${latest.kdj_overbought_pct.toFixed(1)}%` : '--'}
              </div>
            </div>
            <div className="surface-2-card rounded-xl p-2.5">
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>期权 IV (300/50/1000)</div>
              <div className="text-sm font-extrabold mt-0.5">
                {latest?.opt_atm_iv_300 != null ? `${latest.opt_atm_iv_300.toFixed(1)}` : '--'} /{' '}
                {latest?.opt_atm_iv_50 != null ? `${latest.opt_atm_iv_50.toFixed(1)}` : '--'} /{' '}
                {latest?.opt_atm_iv_1000 != null ? `${latest.opt_atm_iv_1000.toFixed(1)}` : '--'}%
              </div>
            </div>
          </div>
          <SvgChartBox option={breadthOption} height={270} />
        </div>
      )}
        </MagicCard>
      </div>

      {/* Right 5 cols: ETF Passive Penetration Top20 & SW Industry Flows (Always Visible) */}
      <div className="sp-col-5 min-w-0 flex flex-col">
        <MagicCard
          className="p-4 space-y-3 h-full min-w-0 flex flex-col"
          data-testid="capital-etf-passive-aside"
          aria-label="ETF 被动资金 Top 20 与申万行业流向"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <Layers size={15} style={{ color: 'var(--accent)' }} />
              <h3 className="text-sm font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                ETF 被动穿透 Top 20 & 行业流向
              </h3>
            </div>
            {etfPassiveLeaders?.trade_date && (
              <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                {etfPassiveLeaders.trade_date}
              </span>
            )}
          </div>

          {etfPassiveLeaders && etfPassiveLeaders.status === 'ready' ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-[11px] tabular">
                <span
                  className="px-2 py-0.5 rounded-md border"
                  style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
                >
                  宽基 <strong style={{ color: (etfPassiveLeaders.broad_total_yuan ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtSignedYuan(etfPassiveLeaders.broad_total_yuan)}</strong>
                </span>
                <span
                  className="px-2 py-0.5 rounded-md border"
                  style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
                >
                  行业主题 <strong style={{ color: (etfPassiveLeaders.sector_total_yuan ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtSignedYuan(etfPassiveLeaders.sector_total_yuan)}</strong>
                </span>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-secondary)' }}>
                  个股被动净流入 Top 20（点击直达个股尽调）
                </div>
                <div className="overflow-x-auto max-h-56 rounded-lg border" style={{ borderColor: 'var(--border-subtle)', background: 'var(--surface-2)' }}>
                  <table className="w-full text-[11px] tabular border-collapse">
                    <thead>
                      <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                        <th className="text-left py-1 px-2">标的</th>
                        <th className="text-left py-1 px-1.5">行业</th>
                        <th className="text-right py-1 px-1.5">穿透净流</th>
                        <th className="text-right py-1 px-2">占成交</th>
                      </tr>
                    </thead>
                    <tbody>
                      {etfPassiveLeaders.inflow_top20.slice(0, 20).map((item) => (
                        <tr
                          key={item.code6}
                          onClick={() => onPickStock?.(item.code6)}
                          className="cursor-pointer hover:bg-[var(--surface-1-solid)]"
                          style={{ borderBottom: '1px dashed var(--border-subtle)' }}
                        >
                          <td className="py-1 px-2 font-medium whitespace-nowrap">
                            {item.name} <span className="opacity-70">{item.code6}</span>
                          </td>
                          <td className="py-1 px-1.5 truncate max-w-[78px]" style={{ color: 'var(--fg-muted)' }}>
                            {item.industry}
                          </td>
                          <td className="py-1 px-1.5 text-right font-semibold whitespace-nowrap" style={{ color: 'var(--up)' }}>
                            {fmtSignedYuan(item.passive_flow_yuan)}
                          </td>
                          <td className="py-1 px-2 text-right whitespace-nowrap">
                            {item.passive_turnover_ratio_pct != null ? `${item.passive_turnover_ratio_pct.toFixed(1)}%` : '--'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-secondary)' }}>
                  申万行业被动流向汇总
                </div>
                <div className="overflow-x-auto max-h-48 rounded-lg border" style={{ borderColor: 'var(--border-subtle)', background: 'var(--surface-2)' }}>
                  <table className="w-full text-[11px] tabular border-collapse">
                    <thead>
                      <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                        <th className="text-left py-1 px-2">行业</th>
                        <th className="text-right py-1 px-1.5">股数</th>
                        <th className="text-right py-1 px-1.5">穿透净流</th>
                        <th className="text-right py-1 px-2">宽基/行业</th>
                      </tr>
                    </thead>
                    <tbody>
                      {etfPassiveLeaders.industry_summary.slice(0, 15).map((ind) => (
                        <tr key={ind.industry} style={{ borderBottom: '1px dashed var(--border-subtle)' }}>
                          <td className="py-1 px-2 font-medium whitespace-nowrap">{ind.industry}</td>
                          <td className="py-1 px-1.5 text-right">{ind.stock_count}</td>
                          <td
                            className="py-1 px-1.5 text-right font-semibold whitespace-nowrap"
                            style={{ color: ind.passive_flow_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}
                          >
                            {fmtSignedYuan(ind.passive_flow_yuan)}
                          </td>
                          <td className="py-1 px-2 text-right whitespace-nowrap" style={{ color: 'var(--fg-muted)' }}>
                            {fmtSignedYuan(ind.broad_etf_flow_yuan)} / {fmtSignedYuan(ind.sector_etf_flow_yuan)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            <div
              className="surface-2-card rounded-xl p-4 text-xs leading-relaxed"
              style={{ color: 'var(--fg-muted)' }}
            >
              正在读取或等待当日 ETF PCF 穿透被动买盘榜（遵循 ADR-02 无数据时不填 0）。
            </div>
          )}
        </MagicCard>
      </div>
    </section>
  );
}
