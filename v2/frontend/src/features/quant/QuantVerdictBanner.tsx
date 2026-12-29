import React, { useState, type ReactNode } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Info,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import type { MetricHealthLevel, OverallVerdictLevel, QuantVerdictReport } from './quantVerdictEngine';

export interface QuantVerdictBannerProps {
  report: QuantVerdictReport;
  /** Optional right-side pipeline CTA buttons (e.g. add to Factor Cart / jump to Tab 5 / deploy paper) */
  actions?: ReactNode;
  testId?: string;
}

const OVERALL_THEME: Record<
  OverallVerdictLevel,
  { border: string; bg: string; badgeBg: string; badgeColor: string; Icon: typeof CheckCircle2 }
> = {
  usable: {
    border: 'rgba(16, 185, 129, 0.42)',
    bg: 'rgba(16, 185, 129, 0.08)',
    badgeBg: 'rgba(16, 185, 129, 0.18)',
    badgeColor: '#10b981',
    Icon: CheckCircle2,
  },
  caution: {
    border: 'rgba(245, 158, 11, 0.44)',
    bg: 'rgba(245, 158, 11, 0.08)',
    badgeBg: 'rgba(245, 158, 11, 0.20)',
    badgeColor: '#d97706',
    Icon: AlertTriangle,
  },
  reject: {
    border: 'rgba(239, 68, 68, 0.44)',
    bg: 'rgba(239, 68, 68, 0.08)',
    badgeBg: 'rgba(239, 68, 68, 0.18)',
    badgeColor: '#ef4444',
    Icon: XCircle,
  },
  insufficient: {
    border: 'rgba(148, 163, 184, 0.35)',
    bg: 'rgba(148, 163, 184, 0.07)',
    badgeBg: 'rgba(148, 163, 184, 0.18)',
    badgeColor: 'var(--fg-secondary)',
    Icon: Info,
  },
};

const ROW_STATUS_META: Record<MetricHealthLevel, { label: string; color: string }> = {
  good: { label: '🟢 达标', color: '#10b981' },
  warn: { label: '🟡 观察', color: '#d97706' },
  bad: { label: '🔴 警报', color: '#ef4444' },
  neutral: { label: '⚪ 缺失', color: 'var(--fg-muted)' },
};

export default function QuantVerdictBanner({
  report,
  actions,
  testId,
}: QuantVerdictBannerProps) {
  const [expanded, setExpanded] = useState(false);
  const theme = OVERALL_THEME[report.level];
  const StatusIcon = theme.Icon;
  const metricList = Object.values(report.metrics ?? {});

  return (
    <section
      className="rounded-xl border p-3.5 space-y-2.5"
      style={{
        borderColor: theme.border,
        background: theme.bg,
        color: 'var(--fg-primary)',
      }}
      data-testid={testId ?? `quant-verdict-banner-${report.scope}`}
      data-verdict-level={report.level}
    >
      {/* Pinned Mandatory Full-Period Risk Banner (Satellite track with >30% full DD) */}
      {report.fullPeriodRiskBanner && (
        <div
          className="rounded-lg border px-3 py-2 text-xs font-medium"
          style={{
            borderColor: 'rgba(245, 158, 11, 0.55)',
            background: 'rgba(245, 158, 11, 0.14)',
            color: '#d97706',
          }}
          data-testid="quant-verdict-full-period-risk-banner"
        >
          {report.fullPeriodRiskBanner}
        </div>
      )}

      {/* Top Row: Status Badge + Headline + Actions + Expand Toggle */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-bold"
              style={{ background: theme.badgeBg, color: theme.badgeColor }}
              data-testid={`quant-verdict-badge-${report.scope}`}
            >
              <StatusIcon size={13} />
              <span>{report.badgeText}</span>
            </span>
            {report.sampleCappedByAdr19 && (
              <span
                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold border"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.45)',
                  background: 'rgba(245, 158, 11, 0.14)',
                  color: '#d97706',
                }}
              >
                <ShieldAlert size={11} />
                <span>ADR-19 短样本封顶</span>
              </span>
            )}
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              0-LLM 确定性体检 · 非投资建议
            </span>
          </div>

          <div className="text-sm font-semibold leading-snug" style={{ color: 'var(--fg-primary)' }}>
            {report.headline}
          </div>
          <div className="text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
            <strong>下一步建议：</strong>
            {report.actionAdvice}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {actions}
          <button
            type="button"
            className="quant-btn"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
            data-testid={`quant-verdict-expand-${report.scope}`}
          >
            {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            <span>{expanded ? '收起规则依据' : '展开规则依据'}</span>
          </button>
        </div>
      </div>

      {/* Compact inline pills summary of top highlights & warnings */}
      {(report.highlights.length > 0 || report.warnings.length > 0) && !expanded && (
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
          {report.highlights.slice(0, 2).map((h, idx) => (
            <span
              key={`h-${idx}`}
              className="rounded-md px-2 py-0.5 border"
              style={{
                borderColor: 'rgba(16, 185, 129, 0.30)',
                background: 'rgba(16, 185, 129, 0.08)',
                color: 'var(--fg-primary)',
              }}
            >
              ✓ {h}
            </span>
          ))}
          {report.warnings.slice(0, 2).map((w, idx) => (
            <span
              key={`w-${idx}`}
              className="rounded-md px-2 py-0.5 border"
              style={{
                borderColor: 'rgba(245, 158, 11, 0.34)',
                background: 'rgba(245, 158, 11, 0.09)',
                color: 'var(--fg-primary)',
              }}
            >
              ! {w}
            </span>
          ))}
        </div>
      )}

      {/* Expandable GlassBox Evidence & 3-Tier Reference Table */}
      {expanded && (
        <div
          className="rounded-lg border p-3 space-y-3 text-xs"
          style={{
            background: 'var(--glassbox-bg, var(--bg-surface, rgba(148,163,184,0.06)))',
            borderColor: 'var(--glassbox-border, var(--border-subtle))',
            color: 'var(--glassbox-fg, var(--fg-primary))',
          }}
          data-testid={`quant-verdict-glassbox-${report.scope}`}
        >
          {(report.highlights.length > 0 || report.warnings.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {report.highlights.length > 0 && (
                <div className="space-y-1">
                  <div className="font-semibold text-[11.5px]" style={{ color: '#10b981' }}>
                    达标亮点（{report.highlights.length}）
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[11.5px]" style={{ color: 'var(--fg-secondary)' }}>
                    {report.highlights.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              {report.warnings.length > 0 && (
                <div className="space-y-1">
                  <div className="font-semibold text-[11.5px]" style={{ color: '#d97706' }}>
                    风险与注意事项（{report.warnings.length}）
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[11.5px]" style={{ color: 'var(--fg-secondary)' }}>
                    {report.warnings.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {metricList.length > 0 && (
            <div className="overflow-x-auto">
              <table className="quant-table w-full text-[11.5px]">
                <thead>
                  <tr>
                    <th>检验指标</th>
                    <th>实测值</th>
                    <th>状态</th>
                    <th>A 股三档参考阈值</th>
                    <th>白话释义</th>
                  </tr>
                </thead>
                <tbody>
                  {metricList.map((m) => {
                    const rm = ROW_STATUS_META[m.level];
                    const rowLabel =
                      m.level === 'neutral' && m.formattedValue !== '缺失/待计算'
                        ? '⚪ 参考'
                        : rm.label;
                    return (
                      <tr key={m.key}>
                        <td className="font-semibold whitespace-nowrap">{m.label}</td>
                        <td className="font-mono whitespace-nowrap">{m.formattedValue}</td>
                        <td className="whitespace-nowrap font-semibold" style={{ color: rm.color }}>
                          {rowLabel}
                        </td>
                        <td className="font-mono text-[11px]" style={{ color: 'var(--fg-secondary)' }}>
                          {m.referenceRange}
                        </td>
                        <td style={{ color: 'var(--fg-secondary)' }}>
                          {m.plainHint}
                          {m.reason ? `（${m.reason}）` : ''}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div
            className="text-[11px] pt-2 border-t flex flex-wrap items-center justify-between gap-2"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
          >
            <span>判定口径：纯前端 0-LLM 确定性三档阈值（ADR-02 缺失不填 0 · ADR-19 &lt;250 日最高封顶观察）</span>
            <span>仅供参考研究，不构成任何投资建议</span>
          </div>
        </div>
      )}
    </section>
  );
}
