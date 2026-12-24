import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Columns3, Plus, RefreshCw, X } from 'lucide-react';
import {
  fetchStockCompare,
  type StockCompareData,
} from '../../api/stocks';
import { useTheme } from '../theme/ThemeProvider';
import { FluidTabs, MagicCard, toast } from '../../components/ui';

export interface StockCompareWorkbenchProps {
  initialSymbols?: string[];
  onPickStock?: (code6: string) => void;
}

type WindowChoice = '20' | '60' | '120' | '250';
type AdjustChoice = 'hfq' | 'raw';

const SERIES_COLORS = ['#38bdf8', '#f43f5e', '#f59e0b', '#10b981'];
const DEFAULT_COMPARE_SYMBOLS = ['600519', '000858', '002304'];

function readCompareSymbolsFromUrl(): string[] {
  if (typeof window === 'undefined') return [];
  const raw = new URLSearchParams(window.location.search).get('compare') || '';
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter((s) => /\d{6}/.test(s))
    .map((s) => s.match(/(\d{6})/)![1])
    .slice(0, 4);
}

function fmtNum(v: number | null | undefined, digits = 2, suffix = '', signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  return `${sign}${v.toFixed(digits)}${suffix}`;
}

function fmtYi(v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${sign}${(v / 1e8).toFixed(1)}亿`;
  if (abs >= 1e4) return `${sign}${(v / 1e4).toFixed(0)}万`;
  return `${sign}${v.toFixed(0)}`;
}

export default function StockCompareWorkbench({
  initialSymbols,
  onPickStock,
}: StockCompareWorkbenchProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [symbols, setSymbols] = useState<string[]>(() => {
    const fromUrl = readCompareSymbolsFromUrl();
    if (fromUrl.length >= 2) return fromUrl;
    if (initialSymbols && initialSymbols.length >= 2) return initialSymbols.slice(0, 4);
    return DEFAULT_COMPARE_SYMBOLS;
  });
  const [addInput, setAddInput] = useState('');
  const [windowDays, setWindowDays] = useState<WindowChoice>('60');
  const [showExcess, setShowExcess] = useState<boolean>(false);
  const [adjust, setAdjust] = useState<AdjustChoice>('hfq');
  const [data, setData] = useState<StockCompareData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const lineHostRef = useRef<HTMLDivElement | null>(null);
  const radarHostRef = useRef<HTMLDivElement | null>(null);

  const symbolsKey = symbols.join(',');

  useEffect(() => {
    if (symbols.length < 2) return undefined;
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockCompare({
      symbols,
      window_days: Number(windowDays) as 20 | 60 | 120 | 250,
      benchmark: '000300.XSHG',
      adjust,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setError(res.error || '加载多股对比数据失败');
          setData(null);
          return;
        }
        setData(res.data);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载多股对比失败');
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbolsKey, windowDays, adjust]);

  function handleAddSymbol(ev: React.FormEvent) {
    ev.preventDefault();
    const m = addInput.trim().match(/(\d{6})/);
    if (!m) {
      toast.info('请输入有效的 6 位 A 股代码（如 600519）');
      return;
    }
    const code6 = m[1];
    if (symbols.includes(code6)) {
      toast.info(`${code6} 已在对比列表中`);
      return;
    }
    if (symbols.length >= 4) {
      toast.info('同屏对比最多支持 4 只标的，请先移除一只');
      return;
    }
    setSymbols((prev) => [...prev, code6]);
    setAddInput('');
  }

  function handleRemoveSymbol(code6: string) {
    if (symbols.length <= 2) {
      toast.info('多股对比至少保留 2 只标的');
      return;
    }
    setSymbols((prev) => prev.filter((c) => c !== code6));
  }

  // Normalized NAV / Excess Return Multi-Line ECharts (SVGRenderer + ResizeObserver)
  useEffect(() => {
    const host = lineHostRef.current;
    if (!host || !data || !data.dates.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.10)' : 'rgba(15, 23, 42, 0.07)';

    const series: echarts.SeriesOption[] = data.stocks.map((s, idx) => ({
      name: `${s.name} (${s.code6})`,
      type: 'line',
      data: showExcess ? s.excess_series : s.nav_series,
      showSymbol: false,
      smooth: false,
      lineStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length], width: 2.2 },
      itemStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length] },
    }));

    if (!showExcess && data.benchmark_nav.length > 0) {
      series.push({
        name: '沪深300 (基准)',
        type: 'line',
        data: data.benchmark_nav,
        showSymbol: false,
        lineStyle: { color: '#94a3b8', width: 1.5, type: 'dashed' },
        itemStyle: { color: '#94a3b8' },
      });
    }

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
        textStyle: { color: textColor, fontSize: 11 },
      },
      grid: { left: 52, right: 24, top: 34, bottom: 26 },
      xAxis: {
        type: 'category',
        data: data.dates,
        axisLine: { lineStyle: { color: gridColor } },
        axisLabel: { color: textColor, fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: gridColor } },
        axisLabel: {
          color: textColor,
          fontSize: 10,
          formatter: showExcess ? '{value}%' : '{value}',
        },
      },
      series,
    });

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
    };
  }, [data, showExcess, isDark]);

  // 6D Radar Overlay ECharts (SVGRenderer + ResizeObserver)
  useEffect(() => {
    const host = radarHostRef.current;
    if (!host || !data || !data.stocks.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitLineColor = isDark ? 'rgba(148, 163, 184, 0.16)' : 'rgba(15, 23, 42, 0.10)';

    chart.setOption({
      animation: false,
      tooltip: {
        trigger: 'item',
        backgroundColor: isDark ? 'rgba(15, 23, 36, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        borderColor: isDark ? 'rgba(148,163,184,0.25)' : 'rgba(15,23,42,0.12)',
        textStyle: { color: isDark ? '#e2e8f0' : '#0f172a', fontSize: 11 },
      },
      legend: {
        bottom: 0,
        textStyle: { color: textColor, fontSize: 10 },
      },
      radar: {
        radius: '62%',
        center: ['50%', '46%'],
        indicator: [
          { name: '估值便宜度', max: 100 },
          { name: '成长性', max: 100 },
          { name: '盈利质量', max: 100 },
          { name: '动量趋势', max: 100 },
          { name: '资金强度', max: 100 },
          { name: '筹码获利盘', max: 100 },
        ],
        axisName: { color: textColor, fontSize: 10 },
        splitArea: { show: false },
        splitLine: { lineStyle: { color: splitLineColor } },
        axisLine: { lineStyle: { color: splitLineColor } },
      },
      series: [
        {
          type: 'radar',
          data: data.stocks.map((s, idx) => ({
            name: s.name,
            value: [
              s.radar.valuation_cheapness,
              s.radar.growth,
              s.radar.profitability,
              s.radar.momentum,
              s.radar.capital_flow,
              s.radar.chip_profit,
            ],
            lineStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length], width: 2 },
            itemStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length] },
            areaStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length], opacity: 0.12 },
          })),
        },
      ],
    });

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
    };
  }, [data, isDark]);

  const metricRows = useMemo(
    () => [
      { label: '区间涨跌幅', get: (s: StockCompareData['stocks'][number]) => fmtNum(s.risk.period_return_pct, 2, '%', true) },
      { label: '相对沪深300超额', get: (s: StockCompareData['stocks'][number]) => fmtNum(s.risk.excess_return_pct, 2, '%', true) },
      { label: '区间最大回撤', get: (s: StockCompareData['stocks'][number]) => fmtNum(s.risk.max_drawdown_pct, 2, '%') },
      { label: '年化波动率 / 粗估夏普', get: (s: StockCompareData['stocks'][number]) => `${fmtNum(s.risk.annualized_volatility_pct, 1, '%')} / ${fmtNum(s.risk.sharpe_rough, 2)}` },
      { label: '总市值', get: (s: StockCompareData['stocks'][number]) => fmtYi(s.metrics.market_cap_yuan) },
      { label: 'PE-TTM (3Y分位)', get: (s: StockCompareData['stocks'][number]) => `${fmtNum(s.metrics.pe_ttm, 1, 'x')} (${fmtNum(s.metrics.pe_3y_percentile, 0, '%')})` },
      { label: 'PB / PS-TTM', get: (s: StockCompareData['stocks'][number]) => `${fmtNum(s.metrics.pb, 2, 'x')} / ${fmtNum(s.metrics.ps_ttm, 2, 'x')}` },
      { label: '营收同比 / 归母净利同比', get: (s: StockCompareData['stocks'][number]) => `${fmtNum(s.metrics.revenue_yoy_pct, 1, '%', true)} / ${fmtNum(s.metrics.netprofit_yoy_pct, 1, '%', true)}` },
      { label: '毛利率 / 净利率 / ROE', get: (s: StockCompareData['stocks'][number]) => `${fmtNum(s.metrics.gross_margin_pct, 1, '%')} / ${fmtNum(s.metrics.net_margin_pct, 1, '%')} / ${fmtNum(s.metrics.roe_pct, 1, '%')}` },
      { label: '资产负债率', get: (s: StockCompareData['stocks'][number]) => fmtNum(s.metrics.debt_to_assets_pct, 1, '%') },
      { label: '近5日主力净流入', get: (s: StockCompareData['stocks'][number]) => fmtYi(s.metrics.main_net_5d_yuan, true) },
    ],
    [],
  );

  return (
    <section className="space-y-4" data-testid="stock-compare-workbench">
      {/* Top Capsule & Controls Bar */}
      <MagicCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Columns3 size={17} style={{ color: 'var(--accent)' }} />
            <h2 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
              多股同屏对比工作台
            </h2>
            {loading && <RefreshCw size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <FluidTabs<WindowChoice>
              size="sm"
              layoutId="compare-window-tabs"
              ariaLabel="对比时间窗口"
              value={windowDays}
              onChange={setWindowDays}
              options={[
                { id: '20', label: '20D' },
                { id: '60', label: '60D' },
                { id: '120', label: '120D' },
                { id: '250', label: '250D' },
              ]}
            />
            <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer select-none px-2 py-1 rounded-lg border" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}>
              <input
                type="checkbox"
                checked={showExcess}
                onChange={(e) => setShowExcess(e.target.checked)}
                data-testid="compare-excess-toggle"
              />
              <span>显示相对沪深300超额</span>
            </label>
            <FluidTabs<AdjustChoice>
              size="sm"
              layoutId="compare-adjust-tabs"
              ariaLabel="复权方式"
              value={adjust}
              onChange={setAdjust}
              options={[
                { id: 'hfq', label: '后复权' },
                { id: 'raw', label: '不复权' },
              ]}
            />
          </div>
        </div>

        {/* Stock Capsules + Quick Add */}
        <div className="flex flex-wrap items-center gap-2">
          {symbols.map((code6, idx) => {
            const matched = data?.stocks.find((s) => s.code6 === code6);
            return (
              <span
                key={code6}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
              >
                <span
                  className="w-2.5 h-2.5 rounded-full inline-block"
                  style={{ background: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                />
                <span>{matched?.name || code6}</span>
                <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>{code6}</span>
                <button
                  type="button"
                  aria-label={`移除 ${code6}`}
                  onClick={() => handleRemoveSymbol(code6)}
                  className="bg-transparent border-0 p-0 cursor-pointer inline-flex items-center"
                  style={{ color: 'var(--fg-muted)' }}
                >
                  <X size={12} />
                </button>
              </span>
            );
          })}

          {symbols.length < 4 && (
            <form onSubmit={handleAddSymbol} className="inline-flex items-center gap-1">
              <input
                type="text"
                value={addInput}
                onChange={(e) => setAddInput(e.target.value)}
                placeholder="输入6位代码添加…"
                maxLength={12}
                className="text-xs px-2.5 py-1 rounded-lg border w-36"
                style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
              <button type="submit" className="quiet-button px-2 py-1 text-xs inline-flex items-center gap-1">
                <Plus size={12} />
                <span>添加</span>
              </button>
            </form>
          )}
        </div>
      </MagicCard>

      {error && (
        <div className="p-3 rounded-xl border text-xs" style={{ borderColor: 'rgba(239,68,68,0.35)', background: 'rgba(239,68,68,0.08)', color: 'var(--up)' }}>
          {error}
        </div>
      )}

      {/* Upper 8:4 Bento — Left Normalized NAV/Excess Line Chart, Right 6D Radar */}
      <section className="sp-bento-12" aria-label="多股走势与六维雷达对比">
        <div className="sp-col-8 min-w-0">
          <MagicCard className="p-4 flex flex-col gap-2 h-full min-w-0">
            <div className="flex items-center justify-between text-xs">
              <strong style={{ color: 'var(--fg-primary)' }}>
                {showExcess ? '相对沪深300超额收益曲线 (%)' : '归一化相对净值走势（起点 = 100）'}
              </strong>
              <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                {data?.dates?.length ? `${data.dates[0]} ~ ${data.dates[data.dates.length - 1]}（${data.dates.length} 日）` : '—'}
              </span>
            </div>
            <div
              ref={lineHostRef}
              className="w-full"
              style={{ height: 320 }}
              data-testid="compare-nav-svg-chart"
            />
          </MagicCard>
        </div>

        <div className="sp-col-4 min-w-0">
          <MagicCard className="p-4 flex flex-col gap-2 h-full min-w-0">
            <div className="flex items-center justify-between text-xs">
              <strong style={{ color: 'var(--fg-primary)' }}>6 维基本面/资金/筹码叠图雷达</strong>
              <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>0–100 标准化</span>
            </div>
            <div
              ref={radarHostRef}
              className="w-full"
              style={{ height: 320 }}
              data-testid="compare-radar-svg-chart"
            />
          </MagicCard>
        </div>
      </section>

      {/* Chip Status Comparison Strip */}
      {data && data.stocks.length > 0 && (
        <MagicCard className="p-4 space-y-2.5" data-testid="compare-chip-strip">
          <div className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
            移动筹码状态横向对比（CYQ 获利盘 / 均价偏离 / 90% 集中度）
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs tabular">
            {data.stocks.map((s, idx) => (
              <div
                key={s.code6}
                className="surface-2-card rounded-xl p-3 space-y-2 border"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-bold" style={{ color: 'var(--fg-primary)' }}>
                    <span className="w-2 h-2 rounded-full" style={{ background: SERIES_COLORS[idx % SERIES_COLORS.length] }} />
                    {s.name}
                  </span>
                  <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>{s.code6}</span>
                </div>
                <div className="space-y-1">
                  <div className="flex justify-between text-[11px]">
                    <span style={{ color: 'var(--fg-muted)' }}>获利比例</span>
                    <strong className="font-mono">{fmtNum(s.chip.winner_rate_pct, 1, '%')}</strong>
                  </div>
                  <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--surface-1)' }}>
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${Math.max(0, Math.min(100, s.chip.winner_rate_pct ?? 0))}%`,
                        background: SERIES_COLORS[idx % SERIES_COLORS.length],
                      }}
                    />
                  </div>
                </div>
                <div className="flex justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  <span>成本偏离 <strong>{fmtNum(s.chip.avg_cost_deviation_pct, 1, '%', true)}</strong></span>
                  <span>90%集中度 <strong>{fmtNum(s.chip.concentration_90_pct, 1, '%')}</strong></span>
                </div>
              </div>
            ))}
          </div>
        </MagicCard>
      )}

      {/* Side-by-Side Valuation / Financial / Capital Comparison Table */}
      {data && data.stocks.length > 0 && (
        <MagicCard className="p-4 space-y-2.5" data-testid="compare-metrics-table">
          <div className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
            核心风险 / 估值 / 财务 / 资金并排对比表
          </div>
          <div className="overflow-auto rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
            <table className="w-full border-collapse text-xs tabular">
              <thead>
                <tr style={{ background: 'var(--surface-2-solid)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="px-3 py-2 text-left font-bold">指标维度</th>
                  {data.stocks.map((s, idx) => (
                    <th key={s.code6} className="px-3 py-2 text-right font-bold">
                      <button
                        type="button"
                        className="inline-flex items-center gap-1.5 bg-transparent border-0 p-0 cursor-pointer hover:underline text-inherit font-bold"
                        onClick={() => {
                          if (onPickStock) onPickStock(s.code6);
                          else window.location.assign(`/?view=stock&symbol=${encodeURIComponent(s.code6)}`);
                        }}
                      >
                        <span className="w-2 h-2 rounded-full" style={{ background: SERIES_COLORS[idx % SERIES_COLORS.length] }} />
                        <span>{s.name} ({s.code6})</span>
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {metricRows.map((row) => (
                  <tr key={row.label} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td className="px-3 py-2 font-medium" style={{ color: 'var(--fg-muted)' }}>{row.label}</td>
                    {data.stocks.map((s) => (
                      <td key={`${row.label}-${s.code6}`} className="px-3 py-2 text-right font-mono" style={{ color: 'var(--fg-primary)' }}>
                        {row.get(s)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </MagicCard>
      )}
    </section>
  );
}
