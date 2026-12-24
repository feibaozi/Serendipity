import { useEffect, useRef, useState } from 'react';
import { Info } from 'lucide-react';

export interface DataAuditBadgeProps {
  label?: string;
  source: string;
  timeMode?: string;
  missingPolicy?: string;
  notes?: string[];
  testId?: string;
}

/**
 * Quiet top-right audit popover that preserves 100% of ADR-01/ADR-02 data lineage
 * and honesty contracts without cluttering primary analyst card titles with
 * engineering jargon.
 */
export function DataAuditBadge({
  label = '口径',
  source,
  timeMode,
  missingPolicy,
  notes = [],
  testId = 'data-audit-badge',
}: DataAuditBadgeProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    const onDocClick = (ev: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative inline-flex items-center shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        data-testid={testId}
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium cursor-pointer transition-colors motion-reduce:transition-none"
        style={{
          background: open ? 'var(--accent-soft)' : 'var(--surface-2)',
          borderColor: open ? 'var(--accent)' : 'var(--border-subtle)',
          color: open ? 'var(--accent)' : 'var(--fg-muted)',
        }}
        title="查看数据来源、时间口径与缺失说明"
      >
        <Info size={11} />
        <span>{label}</span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="数据口径与审计说明"
          data-testid="data-audit-popover"
          className="absolute right-0 top-full mt-1.5 z-50 w-72 sm:w-80 rounded-xl border p-3 text-xs shadow-xl space-y-1.5 text-left"
          style={{
            background: 'var(--surface-1)',
            borderColor: 'var(--border-strong)',
            color: 'var(--fg-primary)',
          }}
        >
          <div className="font-bold text-[11px] flex items-center justify-between" style={{ color: 'var(--accent)' }}>
            <span>数据口径与透明审计</span>
            <span className="font-mono text-[10px]" style={{ color: 'var(--fg-muted)' }}>0 LLM · 只读</span>
          </div>
          <div className="text-[11px] leading-relaxed">
            <span style={{ color: 'var(--fg-muted)' }}>数据源：</span>
            <span>{source}</span>
          </div>
          {timeMode && (
            <div className="text-[11px] leading-relaxed">
              <span style={{ color: 'var(--fg-muted)' }}>时间口径（ADR-01）：</span>
              <span>{timeMode}</span>
            </div>
          )}
          {missingPolicy && (
            <div className="text-[11px] leading-relaxed">
              <span style={{ color: 'var(--fg-muted)' }}>缺失处理（ADR-02）：</span>
              <span>{missingPolicy}</span>
            </div>
          )}
          {notes.length > 0 && (
            <ul className="m-0 pl-4 space-y-0.5 text-[11px] leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
              {notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
