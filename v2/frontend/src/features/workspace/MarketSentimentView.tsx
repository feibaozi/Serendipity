import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  Building2,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Flame,
  Plus,
  Search,
  Sparkles,
  TrendingUp,
  Users,
} from 'lucide-react';
import {
  fetchCockpitEtfFlows,
  fetchCockpitLhb,
  fetchCockpitMacroSeries,
  fetchCockpitSentimentLadder,
  fetchCockpitStatus,
  type CockpitEtfFlowsData,
  type CockpitLadderItem,
  type CockpitLhbOverviewData,
  type CockpitMacroSeriesData,
  type CockpitSentimentLadderData,
  type CockpitStatusData,
} from '../../api/workspace';
import { FluidTabs, MagicCard, toast } from '../../components/ui';
import { copyTextToClipboard } from '../../utils/obsidianCard';
import { useTheme } from '../theme/ThemeProvider';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';

const HeatCrowdingQuadrantCard = lazy(() => import('./HeatCrowdingQuadrantCard'));

export interface MarketSentimentViewProps {
  tradeDate?: string;
  onSelectTradeDate?: (nextDate: string) => void;
  onPickStock?: (code: string) => void;
  onAddWatchlist?: (code: string, name: string) => void;
}

type BrokenPoolTab = 'broken' | 'limit_down';
type LhbTab = 'institution' | 'branches' | 'stocks';

function fmtSignedYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(0)}万`;
  return `${sign}${val.toFixed(0)}`;
}

function fmtPlainYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  if (abs >= 1e8) return `${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(val / 1e4).toFixed(0)}万`;
  return val.toFixed(0);
}

function fmtSignedPct(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

export default function MarketSentimentView({
  tradeDate,
  onSelectTradeDate,
  onPickStock,
  onAddWatchlist,
}: MarketSentimentViewProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [replayDate, setReplayDate] = useState<string>(tradeDate || '');
  const [statusData, setStatusData] = useState<CockpitStatusData | null>(null);
  const [sentimentData, setSentimentData] = useState<CockpitSentimentLadderData | null>(null);
  const [lhbData, setLhbData] = useState<CockpitLhbOverviewData | null>(null);
  const [macroCrossData, setMacroCrossData] = useState<CockpitMacroSeriesData | null>(null);
  const [etfCrossData, setEtfCrossData] = useState<CockpitEtfFlowsData | null>(null);

  const [brokenPoolTab, setBrokenPoolTab] = useState<BrokenPoolTab>('broken');
  const [selectedSector, setSelectedSector] = useState<string>('');
  const [lhbTab, setLhbTab] = useState<LhbTab>('institution');
  const [branchQuery, setBranchQuery] = useState<string>('');
  const [expandedLhbCode, setExpandedLhbCode] = useState<string | null>(null);
  const [copiedCard, setCopiedCard] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);

  const chartRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (tradeDate) setReplayDate(tradeDate);
  }, [tradeDate]);

  useEffect(() => {
    let active = true;
    fetchCockpitStatus()
      .then((res) => {
        if (!active || !res.data) return;
        setStatusData(res.data);
        if (!replayDate && res.data.latest_trade_day) {
          setReplayDate(res.data.latest_trade_day);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchCockpitSentimentLadder({ tradeDate: replayDate || undefined, limit: 45 })
      .then((res) => {
        if (active && res.data) setSentimentData(res.data);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    fetchCockpitMacroSeries({ endDate: replayDate || undefined, limit: 5 })
      .then((res) => {
        if (active && res.data) setMacroCrossData(res.data);
      })
      .catch(() => {});
    fetchCockpitEtfFlows({ tradeDate: replayDate || undefined, category: 'broad', limit: 15 })
      .then((res) => {
        if (active && res.data) setEtfCrossData(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [replayDate]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      fetchCockpitLhb({
        tradeDate: replayDate || undefined,
        limit: 30,
        branchQ: branchQuery || undefined,
      })
        .then((res) => {
          if (res.data) setLhbData(res.data);
        })
        .catch(() => {});
    }, 180);
    return () => window.clearTimeout(timer);
  }, [replayDate, branchQuery]);

  const recentDates = statusData?.recent_dates ?? [];
  const activeIdx = recentDates.indexOf(replayDate);
  const canPrev = activeIdx >= 0 && activeIdx + 1 < recentDates.length;
  const canNext = activeIdx > 0;

  const stepDate = (delta: -1 | 1) => {
    if (delta === -1 && canPrev) {
      const next = recentDates[activeIdx + 1];
      setReplayDate(next);
      onSelectTradeDate?.(next);
    } else if (delta === 1 && canNext) {
      const next = recentDates[activeIdx - 1];
      setReplayDate(next);
      onSelectTradeDate?.(next);
    }
  };

  // Dual-axis sentiment cycle SVG chart (click any bar to replay that day!)
  const chartOption = useMemo<echarts.EChartsOption | null>(() => {
    const series = sentimentData?.series ?? [];
    if (!series.length) return null;
    const upColor = isDark ? '#f87171' : '#dc2626';
    const downColor = isDark ? '#34d399' : '#059669';
    const textMuted = isDark ? '#94a3b8' : '#64748b';
    const gridLine = isDark ? 'rgba(148,163,184,0.12)' : 'rgba(15,23,42,0.08)';
    const tooltipBg = isDark ? 'rgba(15,23,42,0.95)' : 'rgba(255,255,255,0.97)';
    const tooltipText = isDark ? '#f8fafc' : '#0f172a';
    const days = series.map((d) => d.trade_day);

    return createProEChartsOption(
      {
        legend: { top: 0, textStyle: { color: textMuted, fontSize: 11 } },
        grid: { left: 48, right: 50, top: 32, bottom: 42 },
        xAxis: {
          type: 'category',
          data: days,
          axisLabel: { color: textMuted, fontSize: 10 },
          axisLine: { lineStyle: { color: gridLine } },
        },
        yAxis: [
          {
            type: 'value',
            name: '家数',
            nameTextStyle: { color: textMuted, fontSize: 10 },
            splitLine: { lineStyle: { color: gridLine } },
            axisLabel: { color: textMuted, fontSize: 10 },
          },
          {
            type: 'value',
            name: '% / 板',
            nameTextStyle: { color: textMuted, fontSize: 10 },
            splitLine: { show: false },
            axisLabel: { color: textMuted, fontSize: 10 },
          },
        ],
        series: [
          {
            name: '涨停家数',
            type: 'bar',
            data: series.map((d) => d.limit_up_count),
            itemStyle: { color: upColor, opacity: 0.78 },
          },
          {
            name: '炸板家数',
            type: 'bar',
            data: series.map((d) => d.broken_board_count),
            itemStyle: { color: '#f59e0b', opacity: 0.65 },
          },
          {
            name: '跌停家数',
            type: 'bar',
            data: series.map((d) => d.limit_down_count),
            itemStyle: { color: downColor, opacity: 0.75 },
          },
          {
            name: '炸板率(%)',
            type: 'line',
            yAxisIndex: 1,
            data: series.map((d) => d.broken_board_rate),
            showSymbol: false,
            lineStyle: { width: 1.6, color: '#a855f7' },
          },
          {
            name: '最高连板',
            type: 'line',
            yAxisIndex: 1,
            data: series.map((d) => d.max_streak),
            showSymbol: false,
            lineStyle: { width: 2, color: '#38bdf8' },
          },
        ],
      },
      { isDark, enableZoom: true, showCrosshair: true },
    );
  }, [sentimentData, isDark]);

  useEffect(() => {
    const el = chartRef.current;
    if (!el) return;
    if (!chartInstRef.current) {
      chartInstRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = chartInstRef.current;
    if (chartOption) {
      chart.setOption(chartOption, { notMerge: true, lazyUpdate: false });
    } else {
      chart.clear();
    }
    chart.off('click');
    chart.on('click', (params: { name?: string }) => {
      if (params.name && /^\d{4}-\d{2}-\d{2}$/.test(params.name)) {
        setReplayDate(params.name);
        onSelectTradeDate?.(params.name);
      }
    });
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
  }, [chartOption, onSelectTradeDate]);

  useEffect(() => {
    return () => {
      chartInstRef.current?.dispose();
      chartInstRef.current = null;
    };
  }, []);

  const handleCopyObsidianSentimentCard = async () => {
    const latest = sentimentData?.latest;
    const td = sentimentData?.trade_date || replayDate || '--';
    const topLadder = (sentimentData?.ladder_groups ?? [])
      .slice(0, 4)
      .map(
        (g) =>
          `- **${g.label} (${g.count})**：${g.items
            .slice(0, 6)
            .map((x) => `${x.name}(${x.code6}${x.sector ? `·${x.sector}` : ''})`)
            .join('、')}`,
      )
      .join('\n');
    const topInst = (lhbData?.institution_stocks ?? [])
      .slice(0, 5)
      .map((x) => `- ${x.name}(${x.code6})：机构净额 ${fmtSignedYuan(x.net_yuan)}`)
      .join('\n');
    const md = [
      `---`,
      `type: market_sentiment_review`,
      `trade_date: ${td}`,
      `source: Serendipity Market Cockpit (ADR-10 clipboard-only)`,
      `---`,
      `# 短线情绪、连板天梯与龙虎榜复盘 (${td})`,
      ``,
      `## 情绪周期指标`,
      `- 收盘涨停 / 跌停：${latest?.limit_up_count ?? '--'} / ${latest?.limit_down_count ?? '--'}`,
      `- 炸板数 / 炸板率：${latest?.broken_board_count ?? '--'} (${latest?.broken_board_rate != null ? `${latest.broken_board_rate.toFixed(1)}%` : '--'})`,
      `- 最高连板：${latest?.max_streak ?? '--'} 连板 · 2连板+：${latest?.streak_2_plus_count ?? '--'} 家`,
      `- 昨涨停今日均溢价：${fmtSignedPct(latest?.prev_limit_up_avg_pct)} · 1进2/2进3晋级率：${latest?.promotion_1_to_2_rate ?? '--'}% / ${latest?.promotion_2_to_3_rate ?? '--'}%`,
      ``,
      `## 连板天梯摘要`,
      topLadder || '- 暂无连板记录',
      ``,
      `## 龙虎榜机构动向 (${lhbData?.trade_date || td})`,
      topInst || '- 暂无机构席位记录',
    ].join('\n');

    const ok = await copyTextToClipboard(md);
    if (ok) {
      setCopiedCard(true);
      toast.success('已复制情绪与龙虎榜复盘卡（Obsidian Markdown）', {
        description: '纯前端剪贴板复制 · 零自动写盘（ADR-10）',
      });
      window.setTimeout(() => setCopiedCard(false), 2000);
    }
  };

  const latest = sentimentData?.latest;
  const filteredGroups = useMemo(() => {
    const groups = sentimentData?.ladder_groups ?? [];
    if (!selectedSector) return groups;
    return groups
      .map((g) => ({
        ...g,
        items: g.items.filter(
          (x) => (x.sector || x.reason || '').includes(selectedSector),
        ),
      }))
      .filter((g) => g.items.length > 0);
  }, [sentimentData, selectedSector]);

  const renderStockChip = (item: CockpitLadderItem) => (
    <div
      key={item.symbol}
      className="surface-2-card rounded-xl px-2.5 py-2 flex flex-col justify-between gap-1 border hover:border-[var(--accent)] transition-colors"
      style={{ borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex items-center justify-between gap-1">
        <button
          type="button"
          onClick={() => onPickStock?.(item.code6)}
          className="text-xs font-bold truncate cursor-pointer bg-transparent border-0 p-0 text-left"
          style={{ color: 'var(--fg-primary)' }}
          title={`查看 ${item.name} (${item.code6}) 深度尽调`}
        >
          {item.name}
          <span className="ml-1 font-normal text-[10px]" style={{ color: 'var(--fg-muted)' }}>
            {item.code6}
          </span>
        </button>
        {onAddWatchlist && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onAddWatchlist(item.code6, item.name);
            }}
            className="p-0.5 rounded hover:bg-[var(--accent-soft)] cursor-pointer border-0 bg-transparent"
            title="加入个人自选池"
            style={{ color: 'var(--accent)' }}
          >
            <Plus size={12} />
          </button>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
        <span>首封 {item.first_limit_time?.slice(0, 5) || '--'}</span>
        <span>封单 {fmtPlainYuan(item.limit_order_yuan)}</span>
      </div>
      <div className="flex items-center justify-between gap-1 text-[10px]">
        <span className="truncate" style={{ color: 'var(--accent)' }}>
          {item.sector || item.reason || item.theme || '其他题材'}
        </span>
        {item.open_times != null && item.open_times > 0 && (
          <span className="shrink-0 tabular" style={{ color: 'var(--gold)' }}>
            开{item.open_times}次
          </span>
        )}
      </div>
    </div>
  );

  return (
    <div className="space-y-4" data-panel="market-sentiment-view">
      {/* Wave 3 · R5 Differentiation #2: Cross-perspective macro winner-rate & broad ETF support strip */}
      {(() => {
        const latestMacro = macroCrossData?.latest_day ?? null;
        const winRate = latestMacro?.avg_winner_rate ?? null;
        const winLabel =
          winRate == null
            ? '—'
            : winRate < 25
              ? `${winRate.toFixed(1)}%（冰点区）`
              : winRate > 75
                ? `${winRate.toFixed(1)}%（过热区）`
                : `${winRate.toFixed(1)}%（中性）`;
        const etfItems = etfCrossData?.items ?? [];
        const broadNet = etfItems.length > 0
          ? etfItems.reduce((acc, it) => acc + (it.est_net_flow_yuan ?? 0), 0)
          : null;
        return (
          <div
            className="rounded-xl border px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs tabular"
            style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
            data-testid="sentiment-cross-hint"
          >
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-bold" style={{ color: 'var(--accent)' }}>跨视角温度印证</span>
              <span style={{ color: 'var(--fg-secondary)' }}>
                全市场平均获利盘：<strong style={{ color: winRate != null && winRate < 25 ? 'var(--down)' : winRate != null && winRate > 75 ? 'var(--up)' : 'var(--fg-primary)' }}>{winLabel}</strong>
              </span>
              <span style={{ color: 'var(--fg-secondary)' }}>
                宽基 ETF 单日净流：<strong style={{ color: broadNet == null ? 'var(--fg-muted)' : broadNet >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtSignedYuan(broadNet)}</strong>
              </span>
            </div>
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              短线连板情绪 × 机构资金水位交叉参考
            </span>
          </div>
        );
      })()}

      {/* Top Replay Date Bar + Obsidian Export */}
      <MagicCard className="p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="inline-flex items-center gap-1.5 text-xs font-bold px-2.5 py-1 rounded-lg"
            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
          >
            <Calendar size={13} />
            情绪与龙虎榜复盘日
          </span>
          <button type="button" className="quiet-button px-2 py-1 text-xs" disabled={!canPrev} onClick={() => stepDate(-1)}>
            <ChevronLeft size={14} />
          </button>
          <input
            type="date"
            aria-label="情绪复盘交易日"
            value={replayDate}
            onChange={(e) => {
              const next = e.target.value;
              setReplayDate(next);
              if (next) onSelectTradeDate?.(next);
            }}
            className="px-2.5 py-1 rounded-lg border text-xs font-semibold tabular"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
          />
          <button type="button" className="quiet-button px-2 py-1 text-xs" disabled={!canNext} onClick={() => stepDate(1)}>
            <ChevronRight size={14} />
          </button>
        </div>

        <button
          type="button"
          onClick={() => void handleCopyObsidianSentimentCard()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold cursor-pointer"
          style={{ background: 'var(--surface-2)', borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
        >
          {copiedCard ? <Check size={14} style={{ color: 'var(--down)' }} /> : <Copy size={14} style={{ color: 'var(--accent)' }} />}
          <span>{copiedCard ? '已复制复盘卡' : '复制情绪与龙虎榜复盘卡 (Obsidian)'}</span>
        </button>
      </MagicCard>

      {/* L2 Upper Zone 7:5 Bento: Left 7 cols HeatCrowdingQuadrantCard, Right 5 cols Sentiment KPIs & Cycle Chart */}
      <section
        className="sp-bento-12 sp-bento-stretch sentiment-upper-bento"
        data-testid="sentiment-upper-bento"
        aria-label="人气拥挤度四象限与情绪周期温度计"
      >
        <div className="sp-col-7 min-w-0 flex flex-col">
          <Suspense
            fallback={
              <div className="surface-2-card rounded-xl p-4 text-xs h-full" style={{ color: 'var(--fg-muted)', minHeight: 320 }}>
                正在按需加载人气拥挤度四象限与概念热度 Top 15…
              </div>
            }
          >
            <HeatCrowdingQuadrantCard
              tradeDate={replayDate || undefined}
              onPickStock={onPickStock}
            />
          </Suspense>
        </div>

        <div className="sp-col-5 min-w-0 flex flex-col">
          <MagicCard className="p-4 space-y-3 h-full min-w-0 flex flex-col justify-between" data-panel="sentiment-cycle-card">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Flame size={16} style={{ color: 'var(--up)' }} />
                  <h3 className="text-sm font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                    打板情绪周期温度计 {latest ? `· ${latest.trade_day}` : ''}
                  </h3>
                </div>
                <span className="text-[10.5px] flex items-center gap-1" style={{ color: 'var(--fg-muted)' }}>
                  <Sparkles size={11} style={{ color: 'var(--accent)' }} />
                  点击日期柱回放当日
                </span>
              </div>

              {loading && !latest ? (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>正在加载打板情绪周期…</p>
              ) : latest ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>收盘涨停 / 跌停</div>
                    <div className="text-sm font-extrabold tabular mt-0.5">
                      <span style={{ color: 'var(--up)' }}>{latest.limit_up_count ?? '--'}</span>
                      <span className="mx-1" style={{ color: 'var(--fg-muted)' }}>/</span>
                      <span style={{ color: 'var(--down)' }}>{latest.limit_down_count ?? '--'}</span>
                    </div>
                  </div>
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>炸板 / 炸板率</div>
                    <div className="text-sm font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                      {latest.broken_board_count ?? '--'} ({latest.broken_board_rate != null ? `${latest.broken_board_rate.toFixed(1)}%` : '--'})
                    </div>
                  </div>
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>最高连板高度</div>
                    <div className="text-sm font-extrabold tabular mt-0.5" style={{ color: 'var(--up)' }}>
                      {latest.max_streak != null ? `${latest.max_streak} 连板` : '--'}
                    </div>
                  </div>
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>2连板及以上</div>
                    <div className="text-sm font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                      {latest.streak_2_plus_count ?? '--'} 家
                    </div>
                  </div>
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>昨涨停今日溢价</div>
                    <div
                      className="text-sm font-extrabold tabular mt-0.5"
                      style={{ color: (latest.prev_limit_up_avg_pct ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                    >
                      {fmtSignedPct(latest.prev_limit_up_avg_pct)}
                    </div>
                  </div>
                  <div className="surface-2-card rounded-xl p-2">
                    <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>1进2 / 2进3 晋级</div>
                    <div className="text-sm font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                      {latest.promotion_1_to_2_rate != null ? `${latest.promotion_1_to_2_rate.toFixed(0)}%` : '--'}
                      {' / '}
                      {latest.promotion_2_to_3_rate != null ? `${latest.promotion_2_to_3_rate.toFixed(0)}%` : '--'}
                    </div>
                  </div>
                </div>
              ) : null}
            </div>

            <ProChartFrame
              title="打板情绪周期时序"
              exportFilename="market_sentiment_cycle"
              getEChartsInstance={() => chartInstRef.current}
            >
              {({ isFullscreen }) => (
                <div
                  ref={chartRef}
                  className="w-full min-w-0"
                  style={{ height: isFullscreen ? Math.max(480, window.innerHeight - 150) : 255 }}
                />
              )}
            </ProChartFrame>
          </MagicCard>
        </div>
      </section>

      {/* L2 Lower Zone 6:6 Bento: Left 6 cols Limit-Up Streak Ladder, Right 6 cols Broken & Limit-Down Pools */}
      <section
        className="sp-bento-12 sp-bento-stretch sentiment-lower-bento"
        data-testid="sentiment-lower-bento"
        aria-label="连板天梯与炸板跌停结构对照"
      >
        <div className="sp-col-6 min-w-0 flex flex-col">
          <MagicCard className="p-4 space-y-3 h-full min-w-0" data-panel="limit-ladder-waterfall">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <TrendingUp size={16} style={{ color: 'var(--up)' }} />
                <h3 className="text-sm font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                  连板天梯瀑布（{sentimentData?.ladder_trade_day || '--'} · {(sentimentData?.ladder_groups ?? []).reduce((a, g) => a + g.count, 0)} 家）
                </h3>
              </div>
            </div>

            {/* Hot Sector Filter Pills */}
            {(sentimentData?.sector_counts?.length ?? 0) > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span style={{ color: 'var(--fg-muted)' }}>涨停主线风口：</span>
                <button
                  type="button"
                  onClick={() => setSelectedSector('')}
                  className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                  style={{
                    background: !selectedSector ? 'var(--accent-soft)' : 'transparent',
                    color: !selectedSector ? 'var(--accent)' : 'var(--fg-secondary)',
                    borderColor: !selectedSector ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  全部
                </button>
                {(sentimentData?.sector_counts ?? []).map((sc) => (
                  <button
                    key={sc.sector}
                    type="button"
                    onClick={() => setSelectedSector(selectedSector === sc.sector ? '' : sc.sector)}
                    className="px-2 py-0.5 rounded-md border text-[11px] font-medium cursor-pointer"
                    style={{
                      background: selectedSector === sc.sector ? 'var(--accent-soft)' : 'transparent',
                      color: selectedSector === sc.sector ? 'var(--accent)' : 'var(--fg-secondary)',
                      borderColor: selectedSector === sc.sector ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                  >
                    {sc.sector} ({sc.count})
                  </button>
                ))}
              </div>
            )}

            <div className="space-y-3 max-h-[460px] overflow-y-auto pr-1">
              {filteredGroups.length === 0 ? (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>当前日期无匹配涨停连板记录。</p>
              ) : (
                filteredGroups.map((group) => (
                  <div key={group.streak} className="space-y-1.5">
                    <div className="flex items-center gap-2">
                      <span
                        className="px-2 py-0.5 rounded-md text-xs font-extrabold tabular"
                        style={{
                          background: group.streak >= 3 ? 'rgba(239,68,68,0.16)' : 'var(--surface-2)',
                          color: group.streak >= 3 ? 'var(--up)' : 'var(--fg-primary)',
                        }}
                      >
                        {group.label} · {group.items.length} 家
                      </span>
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                      {group.items.slice(0, group.streak === 1 ? 30 : 20).map(renderStockChip)}
                    </div>
                  </div>
                ))
              )}
            </div>
          </MagicCard>
        </div>

        <div className="sp-col-6 min-w-0 flex flex-col">
          <MagicCard className="p-4 space-y-3 h-full min-w-0" data-panel="broken-and-down-pools">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Flame size={16} style={{ color: 'var(--gold)' }} />
                <h3 className="text-sm font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                  炸板与跌停结构明细
                </h3>
              </div>
              <FluidTabs<BrokenPoolTab>
                size="sm"
                layoutId="sentiment-pool-tabs"
                ariaLabel="炸板与跌停池切换"
                value={brokenPoolTab}
                onChange={setBrokenPoolTab}
                options={[
                  { id: 'broken', label: `炸板池 (${sentimentData?.broken_pool?.length ?? 0})` },
                  { id: 'limit_down', label: `跌停池 (${sentimentData?.limit_down_pool?.length ?? 0})` },
                ]}
              />
            </div>

            <div className="max-h-[460px] overflow-y-auto pr-1">
              {brokenPoolTab === 'broken' ? (
                (sentimentData?.broken_pool?.length ?? 0) > 0 ? (
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {(sentimentData?.broken_pool ?? []).map(renderStockChip)}
                  </div>
                ) : (
                  <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>当前日期无炸板记录。</p>
                )
              ) : (sentimentData?.limit_down_pool?.length ?? 0) > 0 ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {(sentimentData?.limit_down_pool ?? []).map(renderStockChip)}
                </div>
              ) : (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>当前日期无跌停记录。</p>
              )}
            </div>
          </MagicCard>
        </div>
      </section>

      {/* Section 3: LHB Institution & Hot Brokerage Tracker (12-col Wide Table Preserved) */}
      <MagicCard className="p-4 space-y-3" data-panel="lhb-tracker-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Building2 size={16} style={{ color: 'var(--accent)' }} />
            <h3 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
              龙虎榜机构与游资席位透视（{lhbData?.trade_date || '--'} · 共 {lhbData?.total_stocks ?? 0} 股）
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <FluidTabs<LhbTab>
              size="sm"
              layoutId="lhb-sub-tabs"
              ariaLabel="龙虎榜维度切换"
              value={lhbTab}
              onChange={setLhbTab}
              options={[
                { id: 'institution', label: '机构席位榜', icon: <Building2 size={13} /> },
                { id: 'branches', label: '活跃营业部', icon: <Users size={13} /> },
                { id: 'stocks', label: '个股席位明细' },
              ]}
            />
          </div>
        </div>

        {lhbTab === 'institution' && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 px-2">标的</th>
                  <th className="text-right py-1.5 px-2">机构席位数</th>
                  <th className="text-right py-1.5 px-2">机构买入</th>
                  <th className="text-right py-1.5 px-2">机构卖出</th>
                  <th className="text-right py-1.5 px-2">机构净额</th>
                  <th className="text-left py-1.5 px-2">上榜原因</th>
                </tr>
              </thead>
              <tbody>
                {(lhbData?.institution_stocks ?? []).map((row) => (
                  <tr
                    key={row.code6}
                    onClick={() => onPickStock?.(row.code6)}
                    className="cursor-pointer hover:bg-[var(--surface-2-solid)]"
                    style={{ borderBottom: '1px solid var(--border-subtle)' }}
                  >
                    <td className="py-1.5 px-2 font-semibold">
                      {row.name} <span style={{ color: 'var(--fg-muted)' }}>{row.code6}</span>
                    </td>
                    <td className="py-1.5 px-2 text-right">{row.seat_count}</td>
                    <td className="py-1.5 px-2 text-right" style={{ color: 'var(--up)' }}>{fmtPlainYuan(row.buy_yuan)}</td>
                    <td className="py-1.5 px-2 text-right" style={{ color: 'var(--down)' }}>{fmtPlainYuan(row.sell_yuan)}</td>
                    <td className="py-1.5 px-2 text-right font-bold" style={{ color: row.net_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}>
                      {fmtSignedYuan(row.net_yuan)}
                    </td>
                    <td className="py-1.5 px-2 truncate max-w-[260px]" style={{ color: 'var(--fg-muted)' }}>{row.lhb_type || '--'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {lhbTab === 'branches' && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular border-collapse">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 px-2">营业部名称</th>
                  <th className="text-right py-1.5 px-2">上榜股数</th>
                  <th className="text-right py-1.5 px-2">买入总额</th>
                  <th className="text-right py-1.5 px-2">卖出总额</th>
                  <th className="text-right py-1.5 px-2">净额</th>
                  <th className="text-left py-1.5 px-2">主要操作标的</th>
                </tr>
              </thead>
              <tbody>
                {(lhbData?.hot_branches ?? []).map((b) => (
                  <tr
                    key={b.branch_name}
                    onClick={() => {
                      setBranchQuery(b.branch_name.slice(0, 10));
                      setLhbTab('stocks');
                    }}
                    className="cursor-pointer hover:bg-[var(--surface-2-solid)]"
                    style={{ borderBottom: '1px solid var(--border-subtle)' }}
                  >
                    <td className="py-1.5 px-2 font-semibold max-w-[280px] truncate" title={b.branch_name}>
                      {b.branch_name}
                    </td>
                    <td className="py-1.5 px-2 text-right">{b.stock_count}</td>
                    <td className="py-1.5 px-2 text-right" style={{ color: 'var(--up)' }}>{fmtPlainYuan(b.buy_yuan)}</td>
                    <td className="py-1.5 px-2 text-right" style={{ color: 'var(--down)' }}>{fmtPlainYuan(b.sell_yuan)}</td>
                    <td className="py-1.5 px-2 text-right font-bold" style={{ color: b.net_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}>
                      {fmtSignedYuan(b.net_yuan)}
                    </td>
                    <td className="py-1.5 px-2 truncate max-w-[240px]" style={{ color: 'var(--fg-secondary)' }}>
                      {b.stock_names.join('、')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {lhbTab === 'stocks' && (
          <div className="space-y-2.5">
            <div className="relative max-w-xs">
              <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" style={{ color: 'var(--fg-muted)' }} />
              <input
                type="text"
                value={branchQuery}
                onChange={(e) => setBranchQuery(e.target.value)}
                placeholder="筛选标的或营业部关键词…"
                className="pl-7 pr-3 py-1 rounded-lg border text-xs w-full"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
              />
            </div>

            <div className="space-y-1.5">
              {(lhbData?.stock_list ?? []).map((st) => {
                const expanded = expandedLhbCode === st.code6;
                return (
                  <div key={st.code6} className="surface-2-card rounded-xl p-2.5 border" style={{ borderColor: 'var(--border-subtle)' }}>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => onPickStock?.(st.code6)}
                          className="font-bold cursor-pointer bg-transparent border-0 p-0"
                          style={{ color: 'var(--fg-primary)' }}
                        >
                          {st.name} <span style={{ color: 'var(--fg-muted)' }}>{st.code6}</span>
                        </button>
                        <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>{st.lhb_type || ''}</span>
                      </div>
                      <div className="flex items-center gap-3 tabular">
                        <span>
                          总净额{' '}
                          <strong style={{ color: st.net_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}>
                            {fmtSignedYuan(st.net_yuan)}
                          </strong>
                        </span>
                        {st.inst_net_yuan !== 0 && (
                          <span>
                            机构{' '}
                            <strong style={{ color: st.inst_net_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}>
                              {fmtSignedYuan(st.inst_net_yuan)}
                            </strong>
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => setExpandedLhbCode(expanded ? null : st.code6)}
                          className="quiet-button px-2 py-0.5 text-[11px] inline-flex items-center gap-1"
                        >
                          {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                          {expanded ? '收起席位' : `展开 ${st.seats.length} 席位`}
                        </button>
                      </div>
                    </div>

                    {expanded && (
                      <div className="mt-2 pt-2 border-t text-[11px] tabular space-y-1" style={{ borderColor: 'var(--border-subtle)' }}>
                        {st.seats.map((seat, i) => (
                          <div key={`${seat.branch_name}-${i}`} className="flex flex-wrap items-center justify-between gap-2">
                            <span className="truncate max-w-[360px]" style={{ color: seat.is_institution ? 'var(--accent)' : 'var(--fg-secondary)' }}>
                              [{seat.direction || '席位'}] {seat.branch_name}
                            </span>
                            <span>
                              买 {fmtPlainYuan(seat.buy_amount_yuan)} / 卖 {fmtPlainYuan(seat.sell_amount_yuan)} · 净{' '}
                              <strong style={{ color: seat.net_amount_yuan >= 0 ? 'var(--up)' : 'var(--down)' }}>
                                {fmtSignedYuan(seat.net_amount_yuan)}
                              </strong>
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </MagicCard>
    </div>
  );
}
