import React, { useId, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronRight, Database, FlaskConical } from 'lucide-react';
import { cn } from './cn';

export interface GlassBoxLineage {
  datasets: string[];
  asOfDate?: string | null;
  availabilityNote?: string;
  limitations?: string[];
}

export interface GlassBoxExplainCardProps {
  title: string;
  defaultExpanded: boolean;
  summarySlot?: ReactNode;
  formula?: string;
  substitution?: string;
  breakdown?: ReactNode;
  lineage: GlassBoxLineage;
  toggleLabelCollapsed?: string;
  toggleLabelExpanded?: string;
  className?: string;
}

/**
 * Glass-Box Explain Card (Package E0 · Glass-Box Constitution).
 *
 * 4-layer transparent research disclosure:
 * - Layer 1: Optional always-visible facts / percentile summary (`summarySlot`)
 * - Layer 2: Composition breakdown chart or table (`breakdown`)
 * - Layer 3: Explicit math formula & substituted real-world numbers (`formula`, `substitution`)
 * - Layer 4: QDC data lineage, `asOfDate`, disclosure lag & limitations (`lineage`)
 *
 * Overview pages default to `defaultExpanded={false}` (clean first screen);
 * Deep research pages default to `defaultExpanded={true}` inside the muted
 * dual-theme `--glassbox-bg` / `--glassbox-border` / `--glassbox-fg` frame.
 */
export function GlassBoxExplainCard({
  title,
  defaultExpanded,
  summarySlot,
  formula,
  substitution,
  breakdown,
  lineage,
  toggleLabelCollapsed = '查看计算过程与拆解',
  toggleLabelExpanded = '收起计算过程与拆解',
  className,
}: GlassBoxExplainCardProps) {
  const [expanded, setExpanded] = useState<boolean>(defaultExpanded);
  const contentId = useId();

  return (
    <section
      className={cn('rounded-xl transition-colors motion-reduce:transition-none', className)}
      style={{
        background: 'var(--glassbox-bg)',
        border: '1px dashed var(--glassbox-border)',
        color: 'var(--glassbox-fg)',
      }}
      aria-label={`玻璃箱计算拆解：${title}`}
    >
      {summarySlot ? <div className="px-3.5 pt-3 pb-2">{summarySlot}</div> : null}

      <div className="flex items-center justify-between gap-2 px-3.5 py-2">
        <div className="flex min-w-0 items-center gap-1.5 text-xs font-medium" style={{ color: 'var(--glassbox-fg)' }}>
          <FlaskConical className="h-3.5 w-3.5 shrink-0 opacity-80" aria-hidden="true" />
          <span className="truncate">{title}</span>
          <span
            className="hidden sm:inline-block shrink-0 whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-normal"
            style={{
              background: 'var(--surface-2)',
              color: 'var(--glassbox-fg-muted)',
              border: '1px solid var(--glassbox-border)',
            }}
          >
            玻璃箱 · 0 黑箱打分
          </span>
        </div>

        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={contentId}
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-opacity hover:opacity-100 motion-reduce:transition-none"
          style={{
            background: 'var(--surface-1)',
            color: 'var(--glassbox-fg)',
            border: '1px solid var(--glassbox-border)',
            opacity: 0.9,
          }}
        >
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{expanded ? toggleLabelExpanded : toggleLabelCollapsed}</span>
        </button>
      </div>

      {expanded ? (
        <div
          id={contentId}
          className="space-y-3 px-3.5 pb-3.5 pt-2 text-xs"
          style={{ borderTop: '1px dashed var(--glassbox-border)', color: 'var(--glassbox-fg)' }}
        >
          {/* Layer 2: Composition Breakdown */}
          {breakdown ? <div className="space-y-2">{breakdown}</div> : null}

          {/* Layer 3: Formula & Real-Value Substitution */}
          {formula || substitution ? (
            <div
              className="rounded-lg p-2.5 space-y-1.5 font-mono text-[11px] leading-relaxed"
              style={{
                background: 'var(--surface-1)',
                border: '1px solid var(--glassbox-border)',
                color: 'var(--glassbox-fg)',
              }}
            >
              {formula ? (
                <div>
                  <span style={{ color: 'var(--glassbox-fg-muted)' }}>公式：</span>
                  <span>{formula}</span>
                </div>
              ) : null}
              {substitution ? (
                <div>
                  <span style={{ color: 'var(--glassbox-fg-muted)' }}>当日代入：</span>
                  <span style={{ color: 'var(--fg-primary)' }}>{substitution}</span>
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Layer 4: QDC Data Lineage & Disclosure Boundaries */}
          <div
            className="flex flex-wrap items-start gap-x-3 gap-y-1 pt-1 text-[11px] leading-relaxed"
            style={{ color: 'var(--glassbox-fg-muted)' }}
          >
            <span className="inline-flex items-center gap-1 font-medium">
              <Database className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>QDC 血缘：</span>
            </span>
            <span>{lineage.datasets.length > 0 ? lineage.datasets.join(' · ') : '本地只读 QDC'}</span>
            {lineage.asOfDate ? <span>| 基准日：{lineage.asOfDate}</span> : null}
            {lineage.availabilityNote ? <span>| 口径与滞后：{lineage.availabilityNote}</span> : null}
            {lineage.limitations && lineage.limitations.length > 0 ? (
              <div className="w-full mt-0.5 space-y-0.5">
                {lineage.limitations.map((item, idx) => (
                  <div key={idx}>• 边界提示：{item}</div>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
