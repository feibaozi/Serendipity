import { ArrowUpRight, Clock, Database } from 'lucide-react';
import type {
  DailyBriefMarketBreadth,
  DailyResearchBrief,
  MarketEnvironmentSnapshot,
} from '../../api/client';
import { MagicCard, NumberTicker } from '../ui';

interface TurnoverWatermarkCardProps {
  brief: DailyResearchBrief;
  breadth: DailyBriefMarketBreadth | null | undefined;
  envHistory: MarketEnvironmentSnapshot[];
  matchedEnvHistory?: MarketEnvironmentSnapshot | null;
  onOpenDiscovery?: () => void;
  onOpenAdmin?: () => void;
}

interface SparkPoint {
  date: string;
  value: number;
}

function buildSparklinePoints(
  recentSeries: DailyResearchBrief['market']['recent_breadth_series'],
  envHistory: MarketEnvironmentSnapshot[],
): { points: SparkPoint[]; metricLabel: string; deltaPct: number | null } {
  if (recentSeries && recentSeries.length >= 2) {
    const qdcPoints: SparkPoint[] = [];
    for (const row of recentSeries) {
      const raw = Number(row.amount);
      if (row.trade_date && Number.isFinite(raw) && raw > 0) {
        const isYuan = !row.amount_unit || row.amount_unit === 'CNY' || row.amount_unit === 'yuan';
        qdcPoints.push({ date: row.trade_date, value: isYuan ? raw / 1e8 : raw });
      }
    }
    if (qdcPoints.length >= 2) {
      const last = qdcPoints[qdcPoints.length - 1].value;
      const prev = qdcPoints[qdcPoints.length - 2].value;
      const deltaPct = prev > 0 ? ((last - prev) / prev) * 100 : null;
      return {
        points: qdcPoints.slice(-14),
        metricLabel: `近 ${Math.min(14, qdcPoints.length)} 日成交额趋势`,
        deltaPct,
      };
    }
  }

  const sorted = [...envHistory]
    .filter((item) => Boolean(item.trade_date))
    .sort((a, b) => a.trade_date.localeCompare(b.trade_date));

  const amountPoints: SparkPoint[] = [];
  for (const item of sorted) {
    const raw = (item.features as { liquidity?: { amount?: number | null } } | undefined)
      ?.liquidity?.amount;
    if (typeof raw === 'number' && Number.isFinite(raw) && raw > 0) {
      amountPoints.push({ date: item.trade_date, value: raw / 1e8 });
    }
  }
  if (amountPoints.length >= 2) {
    const last = amountPoints[amountPoints.length - 1].value;
    const prev = amountPoints[amountPoints.length - 2].value;
    return {
      points: amountPoints.slice(-14),
      metricLabel: '近段成交额走势（亿元）',
      deltaPct: prev > 0 ? ((last - prev) / prev) * 100 : null,
    };
  }

  const scorePoints: SparkPoint[] = [];
  for (const item of sorted) {
    if (item.total_score != null && Number.isFinite(Number(item.total_score))) {
      scorePoints.push({ date: item.trade_date, value: Number(item.total_score) });
    }
  }
  if (scorePoints.length >= 2) {
    return { points: scorePoints.slice(-14), metricLabel: '近段环境分走势', deltaPct: null };
  }

  return {
    points: [],
    metricLabel: '暂无足够连续序列',
    deltaPct: null,
  };
}

function MiniSparkline({
  points,
  activeDate,
}: {
  points: SparkPoint[];
  activeDate: string;
}) {
  if (points.length < 2) return null;
  const width = 200;
  const height = 42;
  const padX = 4;
  const padY = 5;
  const minV = Math.min(...points.map((p) => p.value));
  const maxV = Math.max(...points.map((p) => p.value));
  const span = maxV - minV || 1;

  const coords = points.map((pt, idx) => {
    const x = padX + (idx / (points.length - 1)) * (width - padX * 2);
    const y = padY + (1 - (pt.value - minV) / span) * (height - padY * 2);
    return { x, y, pt };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${height} L ${coords[0].x.toFixed(1)} ${height} Z`;
  const activeCoord = coords.find((c) => c.pt.date === activeDate) ?? coords[coords.length - 1];

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-11 block overflow-visible"
      role="img"
      aria-label="近段趋势迷你折线图"
    >
      <defs>
        <linearGradient id="serendipity-spark-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.28" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.01" />
        </linearGradient>
      </defs>
      <path d={areaPath} fill="url(#serendipity-spark-fill)" />
      <path
        d={linePath}
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {activeCoord && (
        <circle
          cx={activeCoord.x}
          cy={activeCoord.y}
          r="3.5"
          fill="var(--accent)"
          stroke="var(--surface-1-solid)"
          strokeWidth="1.5"
        />
      )}
    </svg>
  );
}

export function TurnoverWatermarkCard({
  brief,
  breadth,
  envHistory,
  matchedEnvHistory,
  onOpenDiscovery,
  onOpenAdmin,
}: TurnoverWatermarkCardProps) {
  const rawAmount = breadth?.amount != null && Number.isFinite(Number(breadth.amount))
    ? Number(breadth.amount)
    : null;
  const amountUnit = breadth?.amount_unit || 'CNY';
  const isYuan = amountUnit === 'CNY' || amountUnit === 'yuan';

  const displayAmount = rawAmount != null ? (isYuan ? rawAmount / 1e8 : rawAmount) : null;
  const displaySuffix = isYuan ? ' 亿元' : ` ${amountUnit}`;

  const liquidityPctRaw = (
    matchedEnvHistory?.features as
      | { liquidity?: { percentile?: number | null } }
      | undefined
  )?.liquidity?.percentile;
  const liquidityPct =
    typeof liquidityPctRaw === 'number' && Number.isFinite(liquidityPctRaw)
      ? liquidityPctRaw
      : null;

  const { points, metricLabel, deltaPct } = buildSparklinePoints(
    brief.market.recent_breadth_series,
    envHistory,
  );
  const wm = brief.market.qdc_watermarks;
  const domainWmEntries = wm
    ? [
        { key: 'stock_daily', label: '日线', info: wm.stock_daily },
        { key: 'board_industry', label: '板块', info: wm.board_industry },
        { key: 'limit_status', label: '涨跌停', info: wm.limit_status },
        { key: 'index_daily', label: '指数', info: wm.index_daily },
      ].filter((item) => Boolean(item.info))
    : [];

  return (
    <div className="lg:col-span-3 grid grid-cols-1 gap-4">
      {/* Yuan Turnover + Sparkline Card */}
      <MagicCard className="p-4 flex flex-col justify-between gap-2">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span style={{ color: 'var(--fg-muted)' }}>两市成交额（元口径）</span>
          <div className="flex items-center gap-1.5">
            {deltaPct != null && Number.isFinite(deltaPct) && (
              <span
                className="font-bold tabular"
                style={{ color: deltaPct >= 0 ? 'var(--up)' : 'var(--down)' }}
              >
                {deltaPct >= 0 ? '+' : ''}
                {deltaPct.toFixed(1)}%
              </span>
            )}
            <span
              className="px-2 py-0.5 rounded-full font-mono text-[11px] font-bold"
              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {amountUnit}
            </span>
          </div>
        </div>

        <div className="text-2xl font-black tabular" style={{ color: 'var(--fg-primary)' }}>
          <NumberTicker
            value={displayAmount}
            decimals={2}
            suffix={displayAmount != null ? displaySuffix : ''}
            placeholder="-"
          />
        </div>

        <MiniSparkline points={points} activeDate={brief.trade_date} />

        <div className="flex items-center justify-between text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
          <span>{metricLabel}</span>
          {liquidityPct != null && (
            <span>
              流动性分位 <strong style={{ color: 'var(--accent)' }}>{liquidityPct.toFixed(1)}%</strong>
            </span>
          )}
        </div>
      </MagicCard>

      {/* Three-Time & QDC Watermark Health Capsule Card */}
      <MagicCard className="p-4 flex flex-col justify-between gap-2.5">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--fg-muted)' }}>
            <Clock size={13} />
            三时间与 QDC 水位
          </span>
          <span
            className="px-2 py-0.5 rounded-full font-bold text-[11px]"
            style={{
              background: wm ? 'var(--down-bg)' : 'var(--gold-bg)',
              color: wm ? 'var(--down)' : 'var(--gold)',
            }}
          >
            {wm ? `${domainWmEntries.length} 核心域就绪` : '水位待同步'}
          </span>
        </div>

        <div className="grid gap-1 text-xs tabular" style={{ color: 'var(--fg-secondary)' }}>
          <div className="flex items-center justify-between gap-2">
            <span style={{ color: 'var(--fg-muted)' }}>事实所属日</span>
            <strong className="font-mono">{brief.trade_date || '-'}</strong>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span style={{ color: 'var(--fg-muted)' }}>文本观察截止</span>
            <strong className="font-mono">{brief.text_observation_cutoff?.slice(0, 16) || '-'}</strong>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span style={{ color: 'var(--fg-muted)' }}>平台更新</span>
            <strong className="font-mono">
              {wm?.stock_daily?.platform_updated_at?.slice(0, 16).replace('T', ' ') || '-'}
            </strong>
          </div>
        </div>

        {domainWmEntries.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {domainWmEntries.slice(0, 2).map((entry) => (
              <span
                key={entry.key}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-mono tabular"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-muted)',
                }}
              >
                <Database size={11} style={{ color: 'var(--accent)' }} />
                {entry.label} {entry.info?.source_max_day || '-'}
              </span>
            ))}
          </div>
        )}

        <div className="flex items-center gap-2 pt-1">
          {onOpenDiscovery && (
            <button
              type="button"
              onClick={onOpenDiscovery}
              className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold"
            >
              <span>东财板块</span>
              <ArrowUpRight size={13} />
            </button>
          )}
          {onOpenAdmin && (
            <button
              type="button"
              onClick={onOpenAdmin}
              className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold"
            >
              <span>9 域水位</span>
              <ArrowUpRight size={13} />
            </button>
          )}
        </div>
      </MagicCard>
    </div>
  );
}
