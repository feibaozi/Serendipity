/**
 * Pro Chart Formatters & Lossless Price Adjustment (SOP Wave 2 · Package V3).
 *
 * - Asset-aware price precision: ETF / convertible bond -> 3 decimals, Stock / Index -> 2 decimals.
 * - Tabular-nums friendly compact currency, signed percentage, capital flow, and hands formatters.
 * - Lossless QFQ / HFQ / RAW adjustment engine guaranteeing latest QFQ bar == real market close.
 */

export type AssetKind = 'stock' | 'index' | 'etf' | 'cb' | 'auto' | string;
export type PriceAdjustMode = 'qfq' | 'hfq' | 'raw';

export interface AdjustableBarInput {
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  raw_close?: number | null;
  hfq_factor?: number | null;
  vwap?: number | null;
}

const ETF_PREFIX_RE = /^(?:51|52|56|58|15|16)\d{4}$/;
const CB_PREFIX_RE = /^(?:11|12)\d{4}$/;

/**
 * Determine display decimal precision for a financial instrument.
 * ETF & convertible bonds use 3 decimal places; stocks & indices use 2.
 */
export function getAssetPricePrecision(
  assetType?: AssetKind | null,
  symbol?: string | null,
): 2 | 3 {
  const kind = String(assetType ?? '').toLowerCase().trim();
  if (kind === 'etf' || kind === 'cb' || kind === 'bond' || kind === 'fund') {
    return 3;
  }
  if (kind === 'stock' || kind === 'index') {
    return 2;
  }
  const code6 = String(symbol ?? '').replace(/\D/g, '').slice(0, 6);
  if (code6.length === 6 && (ETF_PREFIX_RE.test(code6) || CB_PREFIX_RE.test(code6))) {
    return 3;
  }
  return 2;
}

export function fmtPrice(value: number | null | undefined, precision: number = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return value.toFixed(precision);
}

export function fmtSignedPct(value: number | null | undefined, digits: number = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

export function fmtAmountCompact(yuan: number | null | undefined): string {
  if (yuan == null || !Number.isFinite(yuan)) return '—';
  const abs = Math.abs(yuan);
  const sign = yuan < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}${(abs / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(1)}万`;
  return `${sign}${abs.toFixed(0)}元`;
}

export function fmtSignedFlow(yuan: number | null | undefined): string {
  if (yuan == null || !Number.isFinite(yuan)) return '—';
  const abs = Math.abs(yuan);
  const sign = yuan > 0 ? '+' : yuan < 0 ? '-' : '';
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)}万`;
  return `${sign}${abs.toFixed(0)}`;
}

export function fmtVolumeHands(shares: number | null | undefined): string {
  if (shares == null || !Number.isFinite(shares) || shares < 0) return '—';
  const hands = shares / 100;
  if (hands >= 1e8) return `${(hands / 1e8).toFixed(2)}亿手`;
  if (hands >= 1e4) return `${(hands / 1e4).toFixed(1)}万手`;
  return `${hands.toFixed(0)}手`;
}

export function fmtTurnoverPct(pct: number | null | undefined): string {
  if (pct == null || !Number.isFinite(pct)) return '—';
  return `${pct.toFixed(2)}%`;
}

/**
 * Lossless price adjustment conversion across qfq / hfq / raw.
 *
 * @param bars Input bars sorted ascending by time.
 * @param targetMode Desired output adjustment mode ('qfq' | 'hfq' | 'raw').
 * @param sourceMode Adjustment mode of the input OHLC values (default 'raw').
 */
export function applyPriceAdjustment<T extends AdjustableBarInput>(
  bars: readonly T[],
  targetMode: PriceAdjustMode,
  sourceMode: PriceAdjustMode = 'raw',
): Array<T & { open: number; high: number; low: number; close: number; hfq_factor: number; raw_close: number }> {
  if (!bars.length) return [];

  const factors: number[] = bars.map((b) => {
    const f = Number(b.hfq_factor);
    return Number.isFinite(f) && f > 0 ? f : 1.0;
  });
  const latestFactor = factors[factors.length - 1] || 1.0;

  return bars.map((b, idx) => {
    const hf = factors[idx];
    const openIn = Number(b.open ?? b.close ?? 0);
    const highIn = Number(b.high ?? openIn);
    const lowIn = Number(b.low ?? openIn);
    const closeIn = Number(b.close ?? openIn);

    // Compute source multiplier relative to raw price
    let srcMult = 1.0;
    if (sourceMode === 'hfq') {
      srcMult = hf;
    } else if (sourceMode === 'qfq') {
      srcMult = hf / latestFactor;
    } else if (
      b.raw_close != null &&
      Number.isFinite(Number(b.raw_close)) &&
      Number(b.raw_close) > 0 &&
      closeIn > 0
    ) {
      // If caller passed pre-adjusted bars with raw_close attached, recover exact ratio
      srcMult = closeIn / Number(b.raw_close);
    }

    const safeSrcMult = Number.isFinite(srcMult) && srcMult > 0 ? srcMult : 1.0;

    let dstMult = 1.0;
    if (targetMode === 'hfq') {
      dstMult = hf;
    } else if (targetMode === 'qfq') {
      dstMult = hf / latestFactor;
    }

    const ratio = dstMult / safeSrcMult;
    const rawClose =
      b.raw_close != null && Number.isFinite(Number(b.raw_close)) && Number(b.raw_close) > 0
        ? Number(b.raw_close)
        : closeIn / safeSrcMult;

    return {
      ...b,
      open: Number((openIn * ratio).toFixed(4)),
      high: Number((highIn * ratio).toFixed(4)),
      low: Number((lowIn * ratio).toFixed(4)),
      close: Number((closeIn * ratio).toFixed(4)),
      vwap: b.vwap != null && Number.isFinite(b.vwap) ? Number((b.vwap * ratio).toFixed(4)) : b.vwap,
      hfq_factor: hf,
      raw_close: Number(rawClose.toFixed(4)),
    };
  });
}
