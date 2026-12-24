export interface ChipBarInput {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  vwap?: number | null;
}

export interface ChipBin {
  price: number;
  low: number;
  high: number;
  share: number;
  ratio: number;
  isProfit: boolean;
}

export interface ChipDistributionResult {
  date: string;
  closePrice: number;
  minPrice: number;
  maxPrice: number;
  bins: ChipBin[];
  avgCost: number;
  pocPrice: number;
  profitRatioPct: number;
  cost5Pct: number;
  cost95Pct: number;
  concentration90Pct: number;
  windowBars: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

function quantilePrice(bins: ChipBin[], q: number): number {
  let acc = 0;
  for (const bin of bins) {
    acc += bin.share;
    if (acc >= q) return bin.price;
  }
  return bins[bins.length - 1]?.price ?? 0;
}

/**
 * Compute A-share moving chip distribution (CYQ / Volume-by-Price) up to `targetIndex`.
 * Uses a volume-scaled turnover decay + intraday triangular distribution centered on VWAP/OHLC4.
 */
export function computeChipDistribution(
  bars: ChipBarInput[],
  targetIndex?: number,
  options?: { bins?: number; lookback?: number },
): ChipDistributionResult | null {
  if (!bars.length) return null;
  const endIdx = clamp(targetIndex ?? bars.length - 1, 0, bars.length - 1);
  const lookback = Math.max(20, options?.lookback ?? 160);
  const startIdx = Math.max(0, endIdx - lookback + 1);
  const slice = bars.slice(startIdx, endIdx + 1);
  if (slice.length < 2) return null;

  let minPrice = Infinity;
  let maxPrice = -Infinity;
  const positiveVols: number[] = [];

  for (const b of slice) {
    if (Number.isFinite(b.low) && b.low > 0 && b.low < minPrice) minPrice = b.low;
    if (Number.isFinite(b.high) && b.high > 0 && b.high > maxPrice) maxPrice = b.high;
    if (Number.isFinite(b.volume) && b.volume > 0) positiveVols.push(b.volume);
  }

  if (!Number.isFinite(minPrice) || !Number.isFinite(maxPrice) || maxPrice <= minPrice || positiveVols.length === 0) {
    return null;
  }

  positiveVols.sort((a, b) => a - b);
  const medianVol = positiveVols[Math.floor(positiveVols.length / 2)] || 1;

  const binCount = clamp(options?.bins ?? 68, 24, 120);
  const step = (maxPrice - minPrice) / binCount;
  const weights = new Float64Array(binCount);
  const dayWeights = new Float64Array(binCount);

  for (let i = 0; i < slice.length; i++) {
    const b = slice[i];
    const lo = Math.min(b.low, b.high);
    const hi = Math.max(b.low, b.high);
    const vol = Math.max(0, b.volume);
    if (vol <= 0 || !Number.isFinite(lo) || !Number.isFinite(hi)) continue;

    // Approximate effective turnover decay from relative volume
    const relVol = vol / medianVol;
    const turnover = clamp(0.018 * relVol, 0.004, 0.16);
    const keep = 1 - turnover;
    for (let k = 0; k < binCount; k++) {
      weights[k] *= keep;
    }

    const anchorRaw =
      b.vwap != null && Number.isFinite(b.vwap) && b.vwap >= lo && b.vwap <= hi
        ? b.vwap
        : (b.open + b.high + b.low + b.close) / 4;
    const anchor = clamp(anchorRaw, lo, hi);

    const startBin = clamp(Math.floor((lo - minPrice) / step), 0, binCount - 1);
    const endBin = clamp(Math.floor((hi - minPrice) / step), 0, binCount - 1);

    let daySum = 0;
    if (startBin === endBin) {
      dayWeights[startBin] = 1;
      daySum = 1;
    } else {
      const leftSpan = Math.max(anchor - lo, step * 0.5);
      const rightSpan = Math.max(hi - anchor, step * 0.5);
      for (let k = startBin; k <= endBin; k++) {
        const center = minPrice + (k + 0.5) * step;
        const tri =
          center <= anchor
            ? clamp(1 - (anchor - center) / leftSpan, 0.15, 1)
            : clamp(1 - (center - anchor) / rightSpan, 0.15, 1);
        dayWeights[k] = tri;
        daySum += tri;
      }
    }

    if (daySum > 0) {
      const scale = turnover / daySum;
      for (let k = startBin; k <= endBin; k++) {
        weights[k] += dayWeights[k] * scale;
      }
    }
  }

  let totalWeight = 0;
  let maxWeight = 0;
  for (let k = 0; k < binCount; k++) {
    totalWeight += weights[k];
    if (weights[k] > maxWeight) maxWeight = weights[k];
  }
  if (totalWeight <= 0 || maxWeight <= 0) return null;

  const targetBar = slice[slice.length - 1];
  const closePrice = targetBar.close;

  const bins: ChipBin[] = [];
  let avgCost = 0;
  let profitShare = 0;
  let pocPrice = closePrice;
  let pocShare = -1;

  for (let k = 0; k < binCount; k++) {
    const low = minPrice + k * step;
    const high = low + step;
    const price = low + step * 0.5;
    const share = weights[k] / totalWeight;
    const ratio = weights[k] / maxWeight;
    const isProfit = price <= closePrice;
    avgCost += price * share;
    if (isProfit) profitShare += share;
    if (share > pocShare) {
      pocShare = share;
      pocPrice = price;
    }
    bins.push({ price, low, high, share, ratio, isProfit });
  }

  const cost5Pct = quantilePrice(bins, 0.05);
  const cost95Pct = quantilePrice(bins, 0.95);
  const denom = cost95Pct + cost5Pct;
  const concentration90Pct = denom > 0 ? ((cost95Pct - cost5Pct) / denom) * 100 : 0;

  return {
    date: targetBar.date,
    closePrice,
    minPrice,
    maxPrice,
    bins,
    avgCost,
    pocPrice,
    profitRatioPct: clamp(profitShare * 100, 0, 100),
    cost5Pct,
    cost95Pct,
    concentration90Pct: Math.max(0, concentration90Pct),
    windowBars: slice.length,
  };
}
