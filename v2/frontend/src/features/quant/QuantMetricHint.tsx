import React, { useState } from 'react';
import { HelpCircle } from 'lucide-react';
import type { MetricBenchmarkEval, MetricHealthLevel } from './quantVerdictEngine';

const LEVEL_STYLES: Record<
  MetricHealthLevel,
  { dot: string; text: string; bg: string; border: string; label: string }
> = {
  good: {
    dot: '#10b981',
    text: 'var(--down, #10b981)',
    bg: 'rgba(16, 185, 129, 0.12)',
    border: 'rgba(16, 185, 129, 0.32)',
    label: '达标',
  },
  warn: {
    dot: '#f59e0b',
    text: 'var(--gold, #f59e0b)',
    bg: 'rgba(245, 158, 11, 0.12)',
    border: 'rgba(245, 158, 11, 0.34)',
    label: '观察',
  },
  bad: {
    dot: '#ef4444',
    text: 'var(--up, #ef4444)',
    bg: 'rgba(239, 68, 68, 0.12)',
    border: 'rgba(239, 68, 68, 0.34)',
    label: '警报',
  },
  neutral: {
    dot: '#94a3b8',
    text: 'var(--fg-muted, #94a3b8)',
    bg: 'rgba(148, 163, 184, 0.10)',
    border: 'rgba(148, 163, 184, 0.26)',
    label: '缺失',
  },
};

export interface MetricBenchmarkBadgeProps {
  metric?: MetricBenchmarkEval | null;
  compact?: boolean;
  prefix?: string;
}

/**
 * Inline KPI benchmark indicator: status dot + concise reference range + hover/focus plain-language tooltip.
 */
export function MetricBenchmarkBadge({ metric, compact = false, prefix }: MetricBenchmarkBadgeProps) {
  const [open, setOpen] = useState(false);
  if (!metric) return null;
  const st = LEVEL_STYLES[metric.level];
  const displayStatus =
    metric.level === 'neutral' && metric.formattedValue !== '缺失/待计算' ? '参考' : st.label;
  const shortRef = metric.referenceRange.split('·')[0]?.trim() || metric.referenceRange;

  return (
    <div
      className="relative inline-flex items-center gap-1.5 mt-1 max-w-full"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      data-testid={`quant-metric-badge-${metric.key}`}
      data-level={metric.level}
    >
      <span
        tabIndex={0}
        role="note"
        aria-label={`${metric.label}：${displayStatus}，参考 ${metric.referenceRange}。${metric.plainHint}`}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        className="inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium leading-tight cursor-help outline-none focus:ring-1"
        style={{
          background: st.bg,
          border: `1px solid ${st.border}`,
          color: st.text,
        }}
      >
        <span
          className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
          style={{ background: st.dot }}
        />
        <span className="shrink-0 font-semibold">
          {prefix ? `${prefix} ${displayStatus}` : displayStatus}
        </span>
        {!compact && (
          <span className="truncate max-w-[140px]" style={{ color: 'var(--fg-secondary)' }}>
            · {shortRef}
          </span>
        )}
      </span>

      {open && (
        <div
          role="tooltip"
          className="absolute left-0 bottom-full mb-1.5 z-50 w-64 rounded-lg border p-2.5 text-[11px] leading-relaxed shadow-xl pointer-events-none"
          style={{
            background: 'var(--bg-elevated, var(--surface-2, #0f172a))',
            borderColor: 'var(--border-strong, rgba(148,163,184,0.35))',
            color: 'var(--fg-primary)',
          }}
        >
          <div className="font-semibold flex items-center justify-between gap-2 mb-1">
            <span>{metric.label}</span>
            <span className="font-mono text-[10.5px]" style={{ color: st.text }}>
              {metric.formattedValue}
            </span>
          </div>
          <div className="text-[10.5px] mb-1" style={{ color: 'var(--fg-secondary)' }}>
            {metric.plainHint}
          </div>
          <div
            className="text-[10px] pt-1 border-t font-mono"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
          >
            参考区间：{metric.referenceRange}
          </div>
          {metric.reason && (
            <div className="text-[10px] mt-1" style={{ color: st.text }}>
              判定说明：{metric.reason}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export interface ParamHelpTipProps {
  label?: string;
  hint: string;
  recommended?: string;
}

/**
 * Lightweight `?` hover/focus tooltip for quant strategy & backtest form parameters (zero deps, dual-theme).
 */
export function ParamHelpTip({ label, hint, recommended }: ParamHelpTipProps) {
  const [open, setOpen] = useState(false);

  return (
    <span
      className="relative inline-flex items-center align-middle ml-1"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        aria-label={label ? `${label} 参数说明` : '参数说明'}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={(e) => {
          e.preventDefault();
          setOpen((v) => !v);
        }}
        className="inline-flex items-center justify-center rounded-full p-0.5 cursor-help border-0 bg-transparent outline-none focus:ring-1"
        style={{ color: 'var(--fg-muted)' }}
      >
        <HelpCircle size={12} />
      </button>
      {open && (
        <span
          role="tooltip"
          className="absolute left-1/2 -translate-x-1/2 bottom-full mb-1.5 z-50 w-60 rounded-lg border p-2.5 text-[11px] font-normal leading-relaxed shadow-xl text-left pointer-events-none"
          style={{
            background: 'var(--bg-elevated, var(--surface-2, #0f172a))',
            borderColor: 'var(--border-strong, rgba(148,163,184,0.35))',
            color: 'var(--fg-primary)',
          }}
        >
          {label && <span className="block font-semibold mb-0.5">{label}</span>}
          <span className="block" style={{ color: 'var(--fg-secondary)' }}>
            {hint}
          </span>
          {recommended && (
            <span
              className="block mt-1 pt-1 border-t text-[10px] font-mono"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--accent)' }}
            >
              常用推荐：{recommended}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
