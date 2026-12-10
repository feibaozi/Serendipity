import { ShieldAlert, ShieldCheck } from 'lucide-react';
import type { ScoreProtocolV2 } from '../../api/client';
import { NumberTicker, TiltCard3D } from '../ui';

interface StockRadarCardProps {
  symbol: string;
  stockName: string;
  factScore?: ScoreProtocolV2 | null;
  qdcDomains: Record<string, Record<string, unknown>> | null;
}

interface RadarDimension {
  key: string;
  label: string;
  score: number | null;
  status: string;
  missing: boolean;
}

function numOrNull(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function formatCny(value: unknown): string {
  const n = numOrNull(value);
  if (n == null) return '-';
  const abs = Math.abs(n);
  if (abs >= 1e8) return `${n >= 0 ? '+' : ''}${(n / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${n >= 0 ? '+' : ''}${(n / 1e4).toFixed(1)} 万`;
  return `${n.toFixed(0)} 元`;
}

function riskStatusToScore(riskDomain: Record<string, unknown> | null): { score: number | null; status: string } {
  if (!riskDomain || riskDomain.status === 'missing') {
    return { score: null, status: 'missing' };
  }
  const rs = String(riskDomain.risk_status ?? '');
  if (rs === 'normal') return { score: 92, status: 'normal' };
  if (rs === 'warning') return { score: 56, status: 'warning' };
  if (rs === 'restricted') return { score: 18, status: 'restricted' };
  return { score: null, status: 'missing' };
}

export function StockRadarCard({
  symbol,
  stockName,
  factScore,
  qdcDomains,
}: StockRadarCardProps) {
  const dPrice = qdcDomains?.price_liquidity ?? null;
  const dVal = qdcDomains?.valuation ?? null;
  const dFlow = qdcDomains?.mainflow ?? null;
  const dFin = qdcDomains?.financial_current ?? null;
  const dRisk = qdcDomains?.trading_risk ?? null;

  const riskMapped = riskStatusToScore(dRisk);

  const dims: RadarDimension[] = [
    {
      key: 'price_liquidity',
      label: '量价流动性',
      score: numOrNull(dPrice?.score),
      status: String(dPrice?.status ?? 'missing'),
      missing: numOrNull(dPrice?.score) === null,
    },
    {
      key: 'valuation',
      label: '估值水位',
      score: numOrNull(dVal?.score),
      status: String(dVal?.status ?? 'missing'),
      missing: numOrNull(dVal?.score) === null,
    },
    {
      key: 'mainflow',
      label: '主力资金',
      score: numOrNull(dFlow?.score),
      status: String(dFlow?.status ?? 'missing'),
      missing: numOrNull(dFlow?.score) === null,
    },
    {
      key: 'financial_current',
      label: '财务质量',
      score: numOrNull(dFin?.score),
      status: String(dFin?.status ?? 'missing'),
      missing: numOrNull(dFin?.score) === null,
    },
    {
      key: 'trading_risk',
      label: '交易风险态',
      score: riskMapped.score,
      status: riskMapped.status,
      missing: riskMapped.score === null,
    },
  ];

  const missingDims = dims.filter((d) => d.missing);
  const totalScore = numOrNull(factScore?.total_score);
  const rating = factScore?.rating || '-';
  const qualityStatus = factScore?.quality_status || 'unknown';

  // Build 5-axis radar SVG geometry
  const cx = 120;
  const cy = 104;
  const R = 68;
  const pointAt = (idx: number, radius: number): [number, number] => {
    const angle = -Math.PI / 2 + idx * ((Math.PI * 2) / 5);
    return [cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius];
  };

  // For polygon vertices, missing dims sit near inner core (12% radius) with dashed warning dot (ADR-02 transparent, never fake 0!)
  const polyPoints = dims
    .map((d, i) => {
      const r = d.missing ? R * 0.14 : R * (Math.max(0, Math.min(100, d.score ?? 0)) / 100);
      return pointAt(i, r).map((v) => v.toFixed(1)).join(',');
    })
    .join(' ');

  const peTtm = numOrNull(dVal?.pe_ttm);
  const pb = numOrNull(dVal?.pb);
  const roe = numOrNull(dFin?.weighted_roe_pct);
  const ret60 = numOrNull(dPrice?.return_60d_hfq_pct);
  const mainFlow = numOrNull(dFlow?.main_net_amount);

  return (
    <div className="lg:col-span-4 h-full">
      <TiltCard3D className="p-5 h-full flex flex-col justify-between gap-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <span
              className="inline-block text-[11px] font-mono px-2 py-0.5 rounded-md"
              style={{ background: 'var(--surface-2)', color: 'var(--fg-muted)' }}
            >
              {factScore?.score_version || 'stock_fact_rule_v3'} · {factScore?.time_mode || 'current_revision'}
            </span>
            <h3 className="text-base font-black m-0 mt-1.5 truncate" style={{ color: 'var(--fg-primary)' }}>
              {symbol} · {stockName || '个股评价'}
            </h3>
          </div>
          <div className="text-right shrink-0">
            <div className="text-2xl font-black tabular" style={{ color: 'var(--accent)' }}>
              <NumberTicker value={totalScore} decimals={2} placeholder="--" />
            </div>
            <span
              className="inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-md"
              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {qualityStatus === 'passed' ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
              评级 {rating} · {qualityStatus}
            </span>
          </div>
        </div>

        {/* Dynamic 5-Dimension Radar SVG */}
        <div className="flex justify-center my-0.5">
          <svg
            viewBox="0 0 240 206"
            className="w-60 h-48 overflow-visible"
            role="img"
            aria-label="个股五维事实雷达图"
          >
            {[0.33, 0.66, 1].map((f) => (
              <polygon
                key={f}
                points={dims.map((_, i) => pointAt(i, R * f).map((v) => v.toFixed(1)).join(',')).join(' ')}
                fill="none"
                stroke="var(--border-subtle)"
                strokeWidth="1"
              />
            ))}
            {dims.map((d, i) => {
              const [ax, ay] = pointAt(i, R);
              const [lx, ly] = pointAt(i, R + 21);
              return (
                <g key={d.key}>
                  <line x1={cx} y1={cy} x2={ax} y2={ay} stroke="var(--border-subtle)" />
                  <text
                    x={lx}
                    y={ly}
                    textAnchor="middle"
                    fontSize="10.5"
                    fontWeight="700"
                    fill={d.missing ? 'var(--gold)' : 'var(--fg-secondary)'}
                  >
                    {d.label}
                  </text>
                  <text
                    x={lx}
                    y={ly + 12}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
                    fill={d.missing ? 'var(--gold)' : 'var(--fg-muted)'}
                  >
                    {d.missing ? 'missing' : d.score?.toFixed(1)}
                  </text>
                </g>
              );
            })}
            <polygon
              points={polyPoints}
              fill="var(--accent-soft)"
              stroke="var(--accent)"
              strokeWidth="2"
            />
            {dims.map((d, i) => {
              const r = d.missing ? R * 0.14 : R * (Math.max(0, Math.min(100, d.score ?? 0)) / 100);
              const [px, py] = pointAt(i, r);
              return (
                <circle
                  key={`${d.key}-pt`}
                  cx={px}
                  cy={py}
                  r={d.missing ? 4 : 3.5}
                  fill={d.missing ? 'var(--gold)' : 'var(--accent)'}
                  stroke="var(--surface-1-solid)"
                  strokeWidth="1.5"
                />
              );
            })}
          </svg>
        </div>

        {/* ADR-02 Missing / Renormalized Disclosure */}
        {(missingDims.length > 0 || factScore?.weights_renormalized) && (
          <div
            className="rounded-lg px-2.5 py-1.5 text-[11px] leading-snug"
            style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
          >
            ADR-02 局部缺失透明披露：
            {missingDims.length > 0
              ? `${missingDims.map((d) => d.label).join('、')} 标为 missing（不填 0）`
              : '部分指标缺失'}
            {factScore?.weights_renormalized
              ? ` · 权重已重归一化（${factScore.available_dimension_count ?? '-'}/${factScore.total_dimension_count ?? 4} 维）`
              : ''}
          </div>
        )}

        {/* 4 Key QDC Fact Tiles */}
        <div className="grid grid-cols-2 gap-2 text-xs tabular">
          <div className="surface-2-card rounded-lg p-2">
            <div style={{ color: 'var(--fg-muted)' }}>PE_TTM / PB</div>
            <strong className="mt-0.5 block font-mono">
              {peTtm != null ? peTtm.toFixed(2) : '-'} / {pb != null ? pb.toFixed(2) : '-'}
            </strong>
          </div>
          <div className="surface-2-card rounded-lg p-2">
            <div style={{ color: 'var(--fg-muted)' }}>加权 ROE</div>
            <strong
              className="mt-0.5 block font-mono"
              style={{ color: roe != null && roe > 0 ? 'var(--up)' : 'var(--fg-primary)' }}
            >
              {roe != null ? `${roe.toFixed(2)}%` : 'missing'}
            </strong>
          </div>
          <div className="surface-2-card rounded-lg p-2">
            <div style={{ color: 'var(--fg-muted)' }}>60 日后复权</div>
            <strong
              className="mt-0.5 block font-mono"
              style={{
                color:
                  ret60 == null
                    ? 'var(--fg-muted)'
                    : ret60 >= 0
                      ? 'var(--up)'
                      : 'var(--down)',
              }}
            >
              {ret60 != null ? `${ret60 >= 0 ? '+' : ''}${ret60.toFixed(2)}%` : '-'}
            </strong>
          </div>
          <div className="surface-2-card rounded-lg p-2">
            <div style={{ color: 'var(--fg-muted)' }}>主力净流入</div>
            <strong
              className="mt-0.5 block font-mono"
              style={{
                color:
                  mainFlow == null
                    ? 'var(--fg-muted)'
                    : mainFlow >= 0
                      ? 'var(--up)'
                      : 'var(--down)',
              }}
            >
              {formatCny(mainFlow)}
            </strong>
          </div>
        </div>

        <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          估值/主力/财务标注 <code>current_revision</code> · 文本影响不改量化总分
        </div>
      </TiltCard3D>
    </div>
  );
}
