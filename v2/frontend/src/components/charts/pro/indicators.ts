/**
 * Pure Deterministic Technical Indicators Engine (SOP Wave 2 · Package V3).
 *
 * Supports configurable:
 * - MA (default 5/10/20/60, optional 120/250)
 * - BOLL (n=20, k=2)
 * - VWAP (bar-level amount/volume or cumulative)
 * - VOL-MA (5, 10)
 * - MACD (12, 26, 9)
 * - KDJ (9, 3, 3)
 * - RSI (6, 12, 24)
 */

export interface IndicatorBarInput {
  high: number;
  low: number;
  close: number;
  volume?: number | null;
  amount?: number | null;
  vwap?: number | null;
}

export interface BollResult {
  mid: Array<number | null>;
  up: Array<number | null>;
  dn: Array<number | null>;
}

export interface MacdResult {
  dif: Array<number | null>;
  dea: Array<number | null>;
  hist: Array<number | null>;
}

export interface KdjResult {
  k: Array<number | null>;
  d: Array<number | null>;
  j: Array<number | null>;
}

export function calcSma(values: readonly (number | null)[], period: number): Array<number | null> {
  const n = values.length;
  const out: Array<number | null> = new Array(n).fill(null);
  if (period <= 0 || n === 0) return out;
  let sum = 0;
  let validCount = 0;
  for (let i = 0; i < n; i++) {
    const v = values[i];
    if (v != null && Number.isFinite(v)) {
      sum += v;
      validCount += 1;
    }
    if (i >= period) {
      const old = values[i - period];
      if (old != null && Number.isFinite(old)) {
        sum -= old;
        validCount -= 1;
      }
    }
    if (i >= period - 1 && validCount === period) {
      out[i] = sum / period;
    }
  }
  return out;
}

export function calcMaSet(
  closes: readonly number[],
  periods: readonly number[] = [5, 10, 20, 60],
): Record<number, Array<number | null>> {
  const res: Record<number, Array<number | null>> = {};
  for (const p of periods) {
    if (Number.isFinite(p) && p >= 1) {
      res[p] = calcSma(closes, Math.floor(p));
    }
  }
  return res;
}

export function calcBoll(
  closes: readonly number[],
  period: number = 20,
  k: number = 2,
): BollResult {
  const n = closes.length;
  const mid = calcSma(closes, period);
  const up: Array<number | null> = new Array(n).fill(null);
  const dn: Array<number | null> = new Array(n).fill(null);

  for (let i = period - 1; i < n; i++) {
    const m = mid[i];
    if (m == null) continue;
    let sqSum = 0;
    for (let j = i - period + 1; j <= i; j++) {
      const diff = closes[j] - m;
      sqSum += diff * diff;
    }
    const std = Math.sqrt(sqSum / period);
    up[i] = m + k * std;
    dn[i] = m - k * std;
  }
  return { mid, up, dn };
}

export function calcVwap(bars: readonly IndicatorBarInput[]): Array<number | null> {
  return bars.map((b) => {
    if (b.vwap != null && Number.isFinite(b.vwap) && b.vwap > 0) return b.vwap;
    const vol = Number(b.volume ?? 0);
    const amt = Number(b.amount ?? 0);
    if (vol > 0 && amt > 0 && Number.isFinite(amt / vol)) {
      const ratio = amt / vol;
      // Guard against unit mismatch (e.g. index amount vs volume in lots)
      if (b.close > 0 && ratio > b.close * 0.25 && ratio < b.close * 4.0) {
        return ratio;
      }
    }
    return (b.high + b.low + b.close) / 3;
  });
}

export function calcVolMa(
  values: readonly (number | null)[],
  periods: readonly number[] = [5, 10],
): Record<number, Array<number | null>> {
  const res: Record<number, Array<number | null>> = {};
  for (const p of periods) {
    res[p] = calcSma(values, p);
  }
  return res;
}

export function calcMacd(
  closes: readonly number[],
  fast: number = 12,
  slow: number = 26,
  signal: number = 9,
): MacdResult {
  const n = closes.length;
  const dif: Array<number | null> = new Array(n).fill(null);
  const dea: Array<number | null> = new Array(n).fill(null);
  const hist: Array<number | null> = new Array(n).fill(null);
  if (n === 0) return { dif, dea, hist };

  const kFast = 2 / (fast + 1);
  const kSlow = 2 / (slow + 1);
  const kSig = 2 / (signal + 1);

  let emaFast = closes[0];
  let emaSlow = closes[0];
  let deaVal = 0;

  for (let i = 0; i < n; i++) {
    const c = closes[i];
    if (i > 0) {
      emaFast = c * kFast + emaFast * (1 - kFast);
      emaSlow = c * kSlow + emaSlow * (1 - kSlow);
    }
    const d = emaFast - emaSlow;
    deaVal = i === 0 ? d : d * kSig + deaVal * (1 - kSig);
    dif[i] = d;
    dea[i] = deaVal;
    hist[i] = (d - deaVal) * 2;
  }
  return { dif, dea, hist };
}

export function calcKdj(
  highs: readonly number[],
  lows: readonly number[],
  closes: readonly number[],
  nPeriod: number = 9,
  m1: number = 3,
  m2: number = 3,
): KdjResult {
  const n = closes.length;
  const kArr: Array<number | null> = new Array(n).fill(null);
  const dArr: Array<number | null> = new Array(n).fill(null);
  const jArr: Array<number | null> = new Array(n).fill(null);
  if (n === 0) return { k: kArr, d: dArr, j: jArr };

  let prevK = 50;
  let prevD = 50;

  for (let i = 0; i < n; i++) {
    const start = Math.max(0, i - nPeriod + 1);
    let hh = -Infinity;
    let ll = Infinity;
    for (let j = start; j <= i; j++) {
      if (highs[j] > hh) hh = highs[j];
      if (lows[j] < ll) ll = lows[j];
    }
    const rsv = hh === ll ? 50 : ((closes[i] - ll) / (hh - ll)) * 100;
    const k = ((m1 - 1) * prevK + rsv) / m1;
    const d = ((m2 - 1) * prevD + k) / m2;
    const j = 3 * k - 2 * d;
    kArr[i] = k;
    dArr[i] = d;
    jArr[i] = j;
    prevK = k;
    prevD = d;
  }
  return { k: kArr, d: dArr, j: jArr };
}

export function calcRsi(
  closes: readonly number[],
  periods: readonly number[] = [6, 12, 24],
): Record<number, Array<number | null>> {
  const n = closes.length;
  const out: Record<number, Array<number | null>> = {};

  for (const period of periods) {
    const arr: Array<number | null> = new Array(n).fill(null);
    if (n <= period || period <= 0) {
      out[period] = arr;
      continue;
    }
    let avgGain = 0;
    let avgLoss = 0;
    for (let i = 1; i <= period; i++) {
      const delta = closes[i] - closes[i - 1];
      if (delta >= 0) avgGain += delta;
      else avgLoss -= delta;
    }
    avgGain /= period;
    avgLoss /= period;
    arr[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);

    for (let i = period + 1; i < n; i++) {
      const delta = closes[i] - closes[i - 1];
      const gain = delta > 0 ? delta : 0;
      const loss = delta < 0 ? -delta : 0;
      avgGain = (avgGain * (period - 1) + gain) / period;
      avgLoss = (avgLoss * (period - 1) + loss) / period;
      arr[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    }
    out[period] = arr;
  }
  return out;
}
