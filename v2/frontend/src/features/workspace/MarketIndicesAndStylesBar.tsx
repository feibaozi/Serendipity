import { useState } from 'react';
import { BarChart2, Layers } from 'lucide-react';
import type {
  BroadIndexPulseItem,
  MarketPulseData,
  QuantStylesPulse,
  ScissorSpreadItem,
  SparklinePoint,
} from '../../api/workspace';
import { FluidTabs, MagicCard } from '../../components/ui';

export interface MarketIndicesAndStylesBarProps {
  marketPulse: MarketPulseData | null;
  marketPulseLoading: boolean;
  marketPulseError: string | null;
  stylesPulse: QuantStylesPulse | null;
  stylesLoading: boolean;
  stylesError: string | null;
  showStyles?: boolean;
  compactAside?: boolean;
  onSelectIndex?: (indexCode: string) => void;
}

function fmtSignedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '--';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

function pctColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return 'var(--fg-muted)';
  if (value > 0) return 'var(--up)';
  if (value < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

function MiniSparklineSvg({ points, pct1d }: { points: SparklinePoint[]; pct1d: number | null }) {
  const valid = points
    .map((p) => p.close)
    .filter((v): v is number => v != null && Number.isFinite(v));

  if (valid.length < 2) {
    return (
      <svg viewBox="0 0 64 20" className="w-16 h-5 shrink-0" aria-hidden="true">
        <line x1="2" y1="10" x2="62" y2="10" stroke="var(--border-subtle)" strokeWidth="1.2" strokeDasharray="3 3" />
      </svg>
    );
  }

  const minVal = Math.min(...valid);
  const maxVal = Math.max(...valid);
  const span = maxVal - minVal || 1;
  const coords = valid
    .map((v, idx) => {
      const x = 2 + (idx / (valid.length - 1)) * 60;
      const y = 18 - ((v - minVal) / span) * 16;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  const stroke = pct1d == null ? 'var(--accent)' : pct1d >= 0 ? 'var(--up)' : 'var(--down)';

  return (
    <svg viewBox="0 0 64 20" className="w-16 h-5 shrink-0 overflow-visible" aria-hidden="true">
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={coords}
      />
    </svg>
  );
}

function ScissorPill({ item }: { item: ScissorSpreadItem }) {
  return (
    <div
      className="surface-2-card rounded-lg px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] tabular"
      title={item.label}
    >
      <span className="font-semibold" style={{ color: 'var(--fg-secondary)' }}>
        {item.left_name} - {item.right_name}
      </span>
      <span className="flex items-center gap-2">
        <span>
          <span style={{ color: 'var(--fg-muted)' }}>1D </span>
          <strong style={{ color: pctColor(item.diff_1d_pct) }}>{fmtSignedPct(item.diff_1d_pct)}</strong>
        </span>
        <span>
          <span style={{ color: 'var(--fg-muted)' }}>5D </span>
          <strong style={{ color: pctColor(item.diff_5d_pct) }}>{fmtSignedPct(item.diff_5d_pct)}</strong>
        </span>
      </span>
    </div>
  );
}

function StyleDivergingBarSvg({ value, maxAbs }: { value: number | null; maxAbs: number }) {
  const width = 180;
  const center = width / 2;
  const barW =
    value != null && Number.isFinite(value) && maxAbs > 0
      ? Math.min(center - 4, (Math.abs(value) / maxAbs) * (center - 6))
      : 0;
  const x = value != null && value >= 0 ? center : center - barW;
  const fill = value == null ? 'var(--border-subtle)' : value >= 0 ? 'var(--up)' : 'var(--down)';

  return (
    <svg
      viewBox={`0 0 ${width} 14`}
      className="w-full max-w-[180px] h-3.5 shrink-0"
      role="img"
      aria-label={value != null ? `多空分位收益 ${fmtSignedPct(value)}` : '风格数据缺失'}
    >
      <rect x="0" y="3" width={width} height="8" rx="4" fill="var(--surface-2-solid)" />
      <line x1={center} y1="1" x2={center} y2="13" stroke="var(--border-subtle)" strokeWidth="1" />
      {barW > 0 && <rect x={x} y="3" width={barW} height="8" rx="3" fill={fill} />}
    </svg>
  );
}

export function LiteBarraStylesCard({
  stylesPulse,
  stylesLoading,
  stylesError,
  className = '',
  compact = false,
}: {
  stylesPulse: QuantStylesPulse | null;
  stylesLoading: boolean;
  stylesError: string | null;
  className?: string;
  compact?: boolean;
}) {
  const [styleHorizon, setStyleHorizon] = useState<'1d' | '5d'>('1d');
  const styleItems = stylesPulse?.items ?? [];
  const styleValues = styleItems
    .map((item) => (styleHorizon === '1d' ? item.spread_1d_pct : item.spread_5d_pct))
    .filter((v): v is number => v != null && Number.isFinite(v));
  const maxAbsStyle = styleValues.length > 0 ? Math.max(0.5, ...styleValues.map((v) => Math.abs(v))) : 1.0;

  return (
    <MagicCard
      className={`${compact ? 'p-3 gap-2' : 'p-4 gap-3'} flex flex-col justify-between ${className}`}
      data-panel="lite-barra-styles-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Layers size={14} style={{ color: 'var(--accent)' }} />
          <h3 className={`${compact ? 'text-xs' : 'text-sm'} font-bold m-0`} style={{ color: 'var(--fg-primary)' }}>
            Lite-Barra 8 风格风口
          </h3>
        </div>
        <FluidTabs<'1d' | '5d'>
          size="sm"
          layoutId={compact ? 'workspace-style-horizon-aside' : 'workspace-style-horizon'}
          ariaLabel="风格周期切换"
          value={styleHorizon}
          onChange={setStyleHorizon}
          options={[
            { id: '1d', label: '当日' },
            { id: '5d', label: '近5日' },
          ]}
        />
      </div>

      {stylesError ? (
        <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
          风格因子读取降级：{stylesError}
        </p>
      ) : stylesPulse && stylesPulse.status !== 'unavailable' && styleItems.length > 0 ? (
        <div className={compact ? 'space-y-1' : 'space-y-1.5'}>
          {styleItems.map((st) => {
            const val = styleHorizon === '1d' ? st.spread_1d_pct : st.spread_5d_pct;
            return (
              <div
                key={st.factor_id}
                className={
                  compact
                    ? 'grid grid-cols-[54px_minmax(0,1fr)_50px] items-center gap-1.5 text-[11px]'
                    : 'grid grid-cols-[64px_1fr_56px] items-center gap-2 text-xs'
                }
                title={`${st.name} · Top20%-Bottom20% · 有效样本 ${st.sample_count} 股`}
              >
                <span className="font-semibold truncate" style={{ color: 'var(--fg-secondary)' }}>
                  {st.short_label}
                </span>
                <StyleDivergingBarSvg value={val} maxAbs={maxAbsStyle} />
                <span
                  className="text-right font-bold tabular text-[11px]"
                  style={{ color: pctColor(val) }}
                >
                  {fmtSignedPct(val)}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <div
          className="surface-2-card rounded-xl p-3 text-xs leading-relaxed"
          style={{ color: 'var(--fg-muted)' }}
        >
          {stylesLoading
            ? '正在读取量化湖 8 风格 Top-Bottom 分位强弱…'
            : '量化列式湖风格缓存暂未就绪（可在量化工作坊生成 PIT 与 8 风格缓存后自动显示）。'}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-[10.5px] tabular" style={{ color: 'var(--fg-muted)' }}>
        <span>Top20% - Bottom20% 等权分位差</span>
        <span>
          {stylesPulse?.as_of_trade_day ? `湖水位 ${stylesPulse.as_of_trade_day}` : '单向只读 · ADR-05/16'}
        </span>
      </div>
    </MagicCard>
  );
}

export function MarketIndicesAndStylesBar({
  marketPulse,
  marketPulseLoading,
  marketPulseError,
  stylesPulse,
  stylesLoading,
  stylesError,
  showStyles = true,
  compactAside = false,
  onSelectIndex,
}: MarketIndicesAndStylesBarProps) {
  const indices: BroadIndexPulseItem[] = marketPulse?.broad_indices ?? [];

  if (compactAside) {
    return (
      <section
        className="flex flex-col gap-3 h-full min-w-0"
        aria-label="核心宽基指数与 Lite-Barra 8 风格紧致侧栏"
        data-panel="market-indices-and-styles"
        data-layout-mode="compact-aside"
      >
        <MagicCard className="p-3 flex flex-col justify-between gap-2.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex items-center gap-1.5">
              <BarChart2 size={14} style={{ color: 'var(--accent)' }} />
              <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                核心宽基指数脉搏
              </h3>
            </div>
            <span className="text-[10.5px] tabular" style={{ color: 'var(--fg-muted)' }}>
              {marketPulse?.trade_date ? `${marketPulse.trade_date} · 10D` : marketPulseLoading ? '读取中…' : '暂无截面'}
            </span>
          </div>

          {marketPulseError ? (
            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
              宽基指数读取降级：{marketPulseError}
            </p>
          ) : indices.length > 0 ? (
            <div className="grid grid-cols-2 gap-1.5">
              {indices.map((idx) => (
                <div
                  key={idx.index_code}
                  role={onSelectIndex ? 'button' : undefined}
                  tabIndex={onSelectIndex ? 0 : undefined}
                  onClick={() => onSelectIndex?.(idx.index_code)}
                  onKeyDown={(e) => {
                    if (onSelectIndex && (e.key === 'Enter' || e.key === ' ')) {
                      e.preventDefault();
                      onSelectIndex(idx.index_code);
                    }
                  }}
                  className={`surface-2-card rounded-lg px-2 py-1.5 flex flex-col justify-between gap-0.5 min-w-0 ${onSelectIndex ? 'cursor-pointer hover:border-[var(--accent)] transition-colors' : ''}`}
                  title={`${idx.name} (${idx.index_code}) · 1D ${fmtSignedPct(idx.pct_1d)} · 5D ${fmtSignedPct(idx.pct_5d)}${onSelectIndex ? ' · 点击查看多周期K线与历史分时' : ''}`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-[11px] font-bold truncate" style={{ color: 'var(--fg-primary)' }}>
                      {idx.name}
                    </span>
                    <span
                      className="text-[11px] font-extrabold tabular shrink-0"
                      style={{ color: pctColor(idx.pct_1d) }}
                    >
                      {fmtSignedPct(idx.pct_1d)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-1 text-[10px] tabular">
                    <span style={{ color: 'var(--fg-secondary)' }}>
                      {idx.close != null ? idx.close.toFixed(1) : '--'}
                    </span>
                    <span style={{ color: 'var(--fg-muted)' }}>
                      5D <strong style={{ color: pctColor(idx.pct_5d) }}>{fmtSignedPct(idx.pct_5d, 1)}</strong>
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
              {marketPulseLoading ? '正在加载 QDC 核心宽基…' : '当前日期暂无 QDC 宽基数据（ADR-02 不补零）。'}
            </p>
          )}

          {marketPulse?.scissors && (
            <div className="grid grid-cols-1 gap-1.5">
              <ScissorPill item={marketPulse.scissors.large_vs_small} />
              <ScissorPill item={marketPulse.scissors.value_vs_star} />
            </div>
          )}
        </MagicCard>

        {showStyles && (
          <LiteBarraStylesCard
            stylesPulse={stylesPulse}
            stylesLoading={stylesLoading}
            stylesError={stylesError}
            compact={true}
            className="flex-1"
          />
        )}
      </section>
    );
  }

  return (
    <section
      className="grid grid-cols-1 lg:grid-cols-12 gap-4"
      aria-label="核心宽基指数脉搏"
      data-panel="market-indices-and-styles"
    >
      {/* Core Broad Indices + Scissor Spreads */}
      <MagicCard className={`p-4 ${showStyles ? 'lg:col-span-7' : 'lg:col-span-12'} flex flex-col justify-between gap-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BarChart2 size={15} style={{ color: 'var(--accent)' }} />
            <h3 className="text-sm font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
              9 大核心宽基指数脉搏
            </h3>
          </div>
          <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            {marketPulse?.trade_date ? `交易日 ${marketPulse.trade_date} · 近 10 日走势` : marketPulseLoading ? '读取 QDC 宽基…' : '暂无宽基截面'}
          </span>
        </div>

        {marketPulseError ? (
          <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
            宽基指数读取降级：{marketPulseError}
          </p>
        ) : indices.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {indices.map((idx) => (
              <div
                key={idx.index_code}
                role={onSelectIndex ? 'button' : undefined}
                tabIndex={onSelectIndex ? 0 : undefined}
                onClick={() => onSelectIndex?.(idx.index_code)}
                onKeyDown={(e) => {
                  if (onSelectIndex && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    onSelectIndex(idx.index_code);
                  }
                }}
                className={`surface-2-card rounded-xl px-2.5 py-2 flex flex-col justify-between gap-1 ${onSelectIndex ? 'cursor-pointer hover:border-[var(--accent)] transition-colors' : ''}`}
                title={`${idx.name} (${idx.index_code}) · 1D ${fmtSignedPct(idx.pct_1d)} · 5D ${fmtSignedPct(idx.pct_5d)}${onSelectIndex ? ' · 点击查看多周期K线与历史分时' : ''}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-xs font-bold truncate" style={{ color: 'var(--fg-primary)' }}>
                    {idx.name}
                  </span>
                  <span
                    className="text-xs font-extrabold tabular shrink-0"
                    style={{ color: pctColor(idx.pct_1d) }}
                  >
                    {fmtSignedPct(idx.pct_1d)}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-1.5">
                  <div className="text-[11px] tabular leading-tight">
                    <div style={{ color: 'var(--fg-secondary)' }}>
                      {idx.close != null ? idx.close.toFixed(2) : '--'}
                    </div>
                    <div style={{ color: 'var(--fg-muted)' }}>
                      5D <span style={{ color: pctColor(idx.pct_5d) }}>{fmtSignedPct(idx.pct_5d, 1)}</span>
                    </div>
                  </div>
                  <MiniSparklineSvg points={idx.sparkline_10d} pct1d={idx.pct_1d} />
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
            {marketPulseLoading ? '正在加载 QDC 9 大核心宽基…' : '当前日期暂无 QDC 宽基数据，遵循 ADR-02 不补零。'}
          </p>
        )}

        {marketPulse?.scissors && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <ScissorPill item={marketPulse.scissors.large_vs_small} />
            <ScissorPill item={marketPulse.scissors.value_vs_star} />
          </div>
        )}
      </MagicCard>

      {/* Right 5 cols: Lite-Barra 8 Style Factor Wind (only when showStyles=true) */}
      {showStyles && (
        <LiteBarraStylesCard
          stylesPulse={stylesPulse}
          stylesLoading={stylesLoading}
          stylesError={stylesError}
          className="lg:col-span-5"
        />
      )}
    </section>
  );
}
