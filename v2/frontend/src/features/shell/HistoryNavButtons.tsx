import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronDown, Clock } from 'lucide-react';
import type { NavHistoryEntry } from './navigationHistory';

export interface HistoryNavButtonsProps {
  entries: NavHistoryEntry[];
  cursor: number;
  canGoBack: boolean;
  canGoForward: boolean;
  prevEntry: NavHistoryEntry | null;
  nextEntry: NavHistoryEntry | null;
  onBack: () => void;
  onForward: () => void;
  onJumpTo: (index: number) => void;
}

function formatEntryTime(timestamp: number): string {
  try {
    const d = new Date(timestamp);
    return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  } catch {
    return '';
  }
}

export function HistoryNavButtons({
  entries,
  cursor,
  canGoBack,
  canGoForward,
  prevEntry,
  nextEntry,
  onBack,
  onForward,
  onJumpTo,
}: HistoryNavButtonsProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    const handleOutside = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    window.addEventListener('mousedown', handleOutside);
    window.addEventListener('keydown', handleEsc);
    return () => {
      window.removeEventListener('mousedown', handleOutside);
      window.removeEventListener('keydown', handleEsc);
    };
  }, [open]);

  // Display most recent 20 entries in reverse chronological order (newest on top)
  const displayRows = entries
    .map((entry, index) => ({ entry, index }))
    .slice(-20)
    .reverse();

  return (
    <div
      ref={rootRef}
      className="relative inline-flex items-center rounded-xl border p-0.5 shrink-0"
      style={{
        background: 'var(--surface-2)',
        borderColor: 'var(--border-subtle)',
      }}
      data-testid="nav-history-controls"
      role="group"
      aria-label="页面导航历史"
    >
      <button
        type="button"
        onClick={onBack}
        disabled={!canGoBack}
        data-testid="nav-history-back"
        aria-label={prevEntry ? `后退至 ${prevEntry.label}` : '后退（无历史记录）'}
        title={prevEntry ? `后退：${prevEntry.label} (Alt+←)` : '暂无上一页 (Alt+←)'}
        className="inline-flex h-7 w-7 items-center justify-center rounded-lg transition-colors cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed hover:bg-[var(--surface-1)]"
        style={{ color: 'var(--fg-primary)' }}
      >
        <ArrowLeft size={14} />
      </button>

      <button
        type="button"
        onClick={onForward}
        disabled={!canGoForward}
        data-testid="nav-history-forward"
        aria-label={nextEntry ? `前进至 ${nextEntry.label}` : '前进（无后续记录）'}
        title={nextEntry ? `前进：${nextEntry.label} (Alt+→)` : '暂无下一页 (Alt+→)'}
        className="inline-flex h-7 w-7 items-center justify-center rounded-lg transition-colors cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed hover:bg-[var(--surface-1)]"
        style={{ color: 'var(--fg-primary)' }}
      >
        <ArrowRight size={14} />
      </button>

      <div
        className="mx-0.5 h-4 w-px"
        style={{ background: 'var(--border-subtle)' }}
        aria-hidden="true"
      />

      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        disabled={entries.length === 0}
        data-testid="nav-history-dropdown-trigger"
        aria-label="展开最近浏览历史"
        aria-expanded={open}
        title={`最近浏览历史（共 ${entries.length} 条）`}
        className="inline-flex h-7 items-center gap-1 rounded-lg px-1.5 text-xs font-medium transition-colors cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed hover:bg-[var(--surface-1)]"
        style={{ color: 'var(--fg-secondary)' }}
      >
        <ChevronDown size={13} />
      </button>

      {open && (
        <div
          data-testid="nav-history-dropdown"
          role="menu"
          aria-label="最近浏览历史列表"
          className="absolute left-0 top-full z-50 mt-2 w-72 max-h-80 overflow-y-auto rounded-xl border p-1.5 shadow-xl"
          style={{
            background: 'var(--surface-1-solid)',
            borderColor: 'var(--border-strong)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          <div
            className="flex items-center justify-between px-2.5 py-1.5 text-[11px] font-semibold border-b mb-1"
            style={{ color: 'var(--fg-muted)', borderColor: 'var(--border-subtle)' }}
          >
            <span className="inline-flex items-center gap-1.5">
              <Clock size={12} />
              导航历史栈（{cursor + 1} / {entries.length}）
            </span>
            <span>Alt+← / →</span>
          </div>

          <div className="space-y-0.5">
            {displayRows.map(({ entry, index }) => {
              const isCurrent = index === cursor;
              return (
                <button
                  key={`${entry.id}-${index}`}
                  type="button"
                  role="menuitem"
                  data-testid={`nav-history-item-${index}`}
                  data-active={isCurrent ? 'true' : 'false'}
                  onClick={() => {
                    setOpen(false);
                    onJumpTo(index);
                  }}
                  className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors cursor-pointer"
                  style={{
                    background: isCurrent ? 'var(--accent-soft, rgba(13, 148, 136, 0.14))' : 'transparent',
                    color: isCurrent ? 'var(--fg-primary)' : 'var(--fg-secondary)',
                    fontWeight: isCurrent ? 600 : 400,
                  }}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <span
                      className="h-1.5 w-1.5 rounded-full shrink-0"
                      style={{
                        background: isCurrent ? 'var(--accent)' : 'var(--border-strong)',
                      }}
                    />
                    <span className="truncate">{entry.label}</span>
                  </span>
                  <span
                    className="shrink-0 text-[10px] tabular-nums"
                    style={{ color: 'var(--fg-muted)' }}
                  >
                    {isCurrent ? '当前' : formatEntryTime(entry.timestamp)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
