import type { ChipDistributionResult } from '../../utils/chipDistribution';

export interface ChipProfileStripProps {
  distribution: ChipDistributionResult | null;
  priceToY: (price: number) => number | null;
  height: number;
  plotTop: number;
  plotBottom: number;
  isDark: boolean;
  width?: number;
}

export default function ChipProfileStrip({
  distribution,
  priceToY,
  height,
  plotTop,
  plotBottom,
  isDark,
  width = 148,
}: ChipProfileStripProps) {
  const padLeft = 6;
  const padRight = 8;
  const maxBarW = Math.max(40, width - padLeft - padRight);

  const profitFill = isDark ? 'rgba(251, 113, 133, 0.68)' : 'rgba(220, 38, 38, 0.62)';
  const lossFill = isDark ? 'rgba(56, 189, 248, 0.56)' : 'rgba(14, 116, 144, 0.50)';
  const pocFill = isDark ? '#fbbf24' : '#d97706';
  const avgColor = isDark ? '#f59e0b' : '#b45309';
  const closeColor = isDark ? 'rgba(241, 245, 249, 0.45)' : 'rgba(15, 23, 42, 0.35)';
  const labelMuted = isDark ? '#94a3b8' : '#64748b';
  const bg = isDark ? 'rgba(15, 23, 36, 0.92)' : '#fafcfd';
  const border = isDark ? 'rgba(148, 163, 184, 0.16)' : 'rgba(15, 23, 42, 0.10)';

  if (!distribution) {
    return (
      <div
        className="shrink-0 border-l flex items-center justify-center text-[11px] px-2 text-center select-none"
        style={{ width, height, background: bg, borderColor: border, color: labelMuted }}
        data-testid="kline-chip-profile"
      >
        筹码峰待数据
      </div>
    );
  }

  const mappedBins: Array<{
    price: number;
    y: number;
    barW: number;
    isProfit: boolean;
    isPoc: boolean;
    sharePct: number;
  }> = [];

  for (const bin of distribution.bins) {
    const y = priceToY(bin.price);
    if (y == null || !Number.isFinite(y) || y < plotTop || y > plotBottom) continue;
    const isPoc = Math.abs(bin.price - distribution.pocPrice) < 1e-6;
    mappedBins.push({
      price: bin.price,
      y,
      barW: Math.max(1.5, bin.ratio * maxBarW),
      isProfit: bin.isProfit,
      isPoc,
      sharePct: bin.share * 100,
    });
  }

  // Estimate bar thickness from adjacent visible bin Y spacing
  let barHeight = 3;
  if (mappedBins.length >= 2) {
    const dy = Math.abs(mappedBins[1].y - mappedBins[0].y);
    if (Number.isFinite(dy) && dy > 0.5) {
      barHeight = Math.max(1.6, Math.min(7, dy * 0.82));
    }
  }

  const avgY = priceToY(distribution.avgCost);
  const closeY = priceToY(distribution.closePrice);
  const showAvgY = avgY != null && Number.isFinite(avgY) && avgY >= plotTop && avgY <= plotBottom;
  const showCloseY = closeY != null && Number.isFinite(closeY) && closeY >= plotTop && closeY <= plotBottom;

  const summaryTop = Math.min(height - 96, Math.max(plotBottom + 4, height - 108));

  return (
    <div
      className="shrink-0 border-l relative select-none overflow-hidden"
      style={{ width, height, background: bg, borderColor: border }}
      data-testid="kline-chip-profile"
      aria-label="右侧移动筹码峰分布"
    >
      {/* Top micro header */}
      <div
        className="absolute top-1 left-2 right-2 flex items-center justify-between text-[10px] font-semibold pointer-events-none z-10"
        style={{ color: labelMuted }}
      >
        <span>筹码峰 CYQ</span>
        <span className="font-mono">{distribution.date.slice(5)}</span>
      </div>

      {/* Pixel-aligned SVG chip bars */}
      <svg
        width={width}
        height={Math.max(120, plotBottom + 8)}
        viewBox={`0 0 ${width} ${Math.max(120, plotBottom + 8)}`}
        className="block"
      >
        {mappedBins.map((b, idx) => (
          <rect
            key={idx}
            x={padLeft}
            y={b.y - barHeight / 2}
            width={b.barW}
            height={barHeight}
            rx={1}
            fill={b.isPoc ? pocFill : b.isProfit ? profitFill : lossFill}
          >
            <title>
              {`价位 ${b.price.toFixed(2)} · 筹码占比 ${b.sharePct.toFixed(2)}% (${b.isProfit ? '获利盘' : '套牢盘'})`}
            </title>
          </rect>
        ))}

        {/* Current close divider */}
        {showCloseY && closeY != null && (
          <line
            x1={0}
            y1={closeY}
            x2={width}
            y2={closeY}
            stroke={closeColor}
            strokeWidth={1}
            strokeDasharray="2 2"
          />
        )}

        {/* Average cost line */}
        {showAvgY && avgY != null && (
          <g>
            <line
              x1={0}
              y1={avgY}
              x2={width}
              y2={avgY}
              stroke={avgColor}
              strokeWidth={1.4}
              strokeDasharray="4 2"
            />
            <text
              x={width - 4}
              y={Math.max(plotTop + 10, avgY - 3)}
              textAnchor="end"
              fontSize="9.5"
              fontWeight="700"
              fill={avgColor}
            >
              均 {distribution.avgCost.toFixed(2)}
            </text>
          </g>
        )}
      </svg>

      {/* Compact bottom metrics aligned with volume/sub-pane area */}
      <div
        className="absolute left-0 right-0 bottom-0 px-2 py-1.5 border-t text-[10.5px] font-mono leading-tight space-y-1"
        style={{
          top: summaryTop,
          borderColor: border,
          background: isDark ? 'rgba(15, 23, 36, 0.96)' : 'rgba(248, 250, 252, 0.96)',
        }}
      >
        <div className="flex items-center justify-between">
          <span style={{ color: labelMuted }}>获利比例</span>
          <strong style={{ color: distribution.profitRatioPct >= 50 ? 'var(--up)' : 'var(--down)' }}>
            {distribution.profitRatioPct.toFixed(1)}%
          </strong>
        </div>
        <div className="flex items-center justify-between">
          <span style={{ color: labelMuted }}>平均成本</span>
          <strong style={{ color: avgColor }}>{distribution.avgCost.toFixed(2)}</strong>
        </div>
        <div className="flex items-center justify-between">
          <span style={{ color: labelMuted }}>筹码主峰</span>
          <strong style={{ color: 'var(--fg-primary)' }}>{distribution.pocPrice.toFixed(2)}</strong>
        </div>
        <div className="flex items-center justify-between">
          <span style={{ color: labelMuted }}>90%集中</span>
          <strong style={{ color: 'var(--fg-primary)' }}>{distribution.concentration90Pct.toFixed(1)}%</strong>
        </div>
        <div className="flex items-center justify-between text-[9.5px] pt-0.5" style={{ color: labelMuted }}>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[2px] inline-block" style={{ background: profitFill }} />
            获利
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[2px] inline-block" style={{ background: lossFill }} />
            套牢
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[2px] inline-block" style={{ background: pocFill }} />
            主峰
          </span>
        </div>
      </div>
    </div>
  );
}
