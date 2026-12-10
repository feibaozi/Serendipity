import { ShieldAlert, ShieldCheck } from 'lucide-react';
import type { DailyBriefMarketEnvironment, MarketEnvironmentSnapshot } from '../../api/client';
import { useTheme } from '../../features/theme/ThemeProvider';
import { MagicCard, NumberTicker } from '../ui';

interface SentimentGaugeCardProps {
  environment: DailyBriefMarketEnvironment | null | undefined;
  tradeDate: string;
  matchedEnvHistory?: MarketEnvironmentSnapshot | null;
  loading?: boolean;
}

const ARC_LENGTH = 276.5;

function regimeTone(score: number | null | undefined): { bg: string; color: string } {
  if (score == null || !Number.isFinite(score)) {
    return { bg: 'var(--surface-2)', color: 'var(--fg-muted)' };
  }
  if (score >= 70) return { bg: 'var(--up-bg)', color: 'var(--up)' };
  if (score >= 45) return { bg: 'var(--gold-bg)', color: 'var(--gold)' };
  return { bg: 'var(--down-bg)', color: 'var(--down)' };
}

export function SentimentGaugeCard({
  environment,
  tradeDate,
  matchedEnvHistory,
  loading,
}: SentimentGaugeCardProps) {
  const { reducedMotion } = useTheme();
  const hasData = environment != null && Number.isFinite(Number(environment.total_score));
  const score = hasData ? Math.max(0, Math.min(100, Number(environment.total_score))) : null;
  const ratio = score != null ? score / 100 : 0;
  const dashOffset = ARC_LENGTH * (1 - ratio);
  const needleDeg = score != null ? -90 + ratio * 180 : -90;
  const tone = regimeTone(score);

  const indexReturnRaw = (
    matchedEnvHistory?.features as
      | { index_trend?: { index_return?: number | null } }
      | undefined
  )?.index_trend?.index_return;
  const indexReturn =
    typeof indexReturnRaw === 'number' && Number.isFinite(indexReturnRaw)
      ? indexReturnRaw
      : null;

  const confidence =
    environment?.confidence != null && Number.isFinite(Number(environment.confidence))
      ? Number(environment.confidence)
      : null;

  return (
    <MagicCard className="p-5 flex flex-col justify-between gap-3 lg:col-span-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
            市场情绪温度计 · QDC 原生
          </div>
          <div className="text-sm font-bold mt-0.5" style={{ color: 'var(--fg-primary)' }}>
            市场环境综合得分
          </div>
        </div>
        <span
          className="inline-flex items-center gap-1 text-xs font-bold px-2.5 py-1 rounded-full shrink-0"
          style={{ background: tone.bg, color: tone.color }}
        >
          {hasData ? <ShieldCheck size={13} /> : <ShieldAlert size={13} />}
          {hasData ? environment?.regime_label || '已计算' : '截面缺失'}
        </span>
      </div>

      <div className="flex flex-col items-center my-1">
        <svg viewBox="0 0 220 128" className="w-56 h-32 overflow-visible" role="img" aria-label="市场情绪温度计仪表盘">
          <defs>
            <linearGradient id="serendipity-gauge-grad" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#10b981" />
              <stop offset="50%" stopColor="#f59e0b" />
              <stop offset="100%" stopColor="#f43f5e" />
            </linearGradient>
          </defs>
          <path
            d="M 22 110 A 88 88 0 0 1 198 110"
            fill="none"
            stroke="var(--border-subtle)"
            strokeWidth="14"
            strokeLinecap="round"
          />
          <path
            d="M 22 110 A 88 88 0 0 1 198 110"
            fill="none"
            stroke="url(#serendipity-gauge-grad)"
            strokeWidth="14"
            strokeLinecap="round"
            strokeDasharray={ARC_LENGTH}
            strokeDashoffset={dashOffset}
            opacity={hasData ? 1 : 0.25}
            style={{
              transition: reducedMotion
                ? 'none'
                : 'stroke-dashoffset 0.78s var(--ease-spring), opacity 0.3s ease',
            }}
          />
          <g
            transform={`rotate(${needleDeg.toFixed(1)} 110 110)`}
            style={{
              transition: reducedMotion ? 'none' : 'transform 0.85s var(--ease-snap)',
            }}
          >
            <line
              x1="110"
              y1="110"
              x2="110"
              y2="36"
              stroke={hasData ? 'var(--fg-primary)' : 'var(--fg-muted)'}
              strokeWidth="3"
              strokeLinecap="round"
            />
            <circle
              cx="110"
              cy="110"
              r="6"
              fill="var(--accent)"
              stroke="var(--surface-1-solid)"
              strokeWidth="2"
            />
          </g>
          <text
            x="20"
            y="125"
            fontSize="10"
            fill="var(--fg-muted)"
            textAnchor="start"
            className="tabular"
          >
            0
          </text>
          <text
            x="110"
            y="16"
            fontSize="10"
            fill="var(--fg-muted)"
            textAnchor="middle"
            className="tabular"
          >
            50
          </text>
          <text
            x="200"
            y="125"
            fontSize="10"
            fill="var(--fg-muted)"
            textAnchor="end"
            className="tabular"
          >
            100
          </text>
        </svg>

        <div className="flex items-baseline gap-1 -mt-2">
          <NumberTicker
            value={score}
            decimals={2}
            placeholder="--"
            className="text-3xl font-black tracking-tight"
          />
          <span className="text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
            / 100
          </span>
        </div>
      </div>

      {hasData ? (
        <div
          className="surface-2-card rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs tabular"
          style={{ color: 'var(--fg-muted)' }}
        >
          <span>
            {indexReturn !== null ? (
              <>
                沪深300{' '}
                <strong style={{ color: indexReturn >= 0 ? 'var(--up)' : 'var(--down)' }}>
                  {indexReturn >= 0 ? '+' : ''}
                  {indexReturn.toFixed(2)}%
                </strong>
              </>
            ) : (
              <>质量 {environment?.quality_status === 'passed' ? '完整' : environment?.quality_status}</>
            )}
          </span>
          <span>
            置信度{' '}
            <strong style={{ color: 'var(--fg-primary)' }}>
              {confidence != null ? `${confidence.toFixed(1)}%` : '-'}
            </strong>
          </span>
          <span style={{ color: 'var(--accent)' }}>{loading ? '同步中…' : '0 外部请求'}</span>
        </div>
      ) : (
        <div
          className="surface-2-card rounded-xl px-3 py-2 text-xs leading-relaxed"
          style={{ color: 'var(--fg-muted)' }}
          role="status"
        >
          日期 <strong className="tabular">{tradeDate || '-'}</strong> 缺少 QDC 市场环境截面，遵循 ADR-02 局部降级展示，不补造评分。
        </div>
      )}
    </MagicCard>
  );
}
