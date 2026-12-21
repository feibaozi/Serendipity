import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowRight, CheckCircle2, Circle, RefreshCw } from 'lucide-react';
import { fetchDailyRitualStatus, type DailyRitualStatusData } from '../../api/client';
import { useTheme } from '../theme/ThemeProvider';
import type { ViewKey } from './navigation';

interface DailyRitualGuideProps {
  onNavigateView: (view: ViewKey) => void;
}

const STORAGE_PREFIX = 'serendipity_os_ritual_checks_';

function readManualChecks(day: string): Record<string, boolean> {
  try {
    const raw = window.localStorage.getItem(`${STORAGE_PREFIX}${day}`);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, boolean>) : {};
  } catch {
    return {};
  }
}

function writeManualChecks(day: string, map: Record<string, boolean>): void {
  try {
    window.localStorage.setItem(`${STORAGE_PREFIX}${day}`, JSON.stringify(map));
  } catch {
    // ignore storage quota errors
  }
}

export function DailyRitualGuide({ onNavigateView }: DailyRitualGuideProps) {
  const { reducedMotion } = useTheme();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<DailyRitualStatusData | null>(null);
  const [loading, setLoading] = useState(false);
  const [manualChecks, setManualChecks] = useState<Record<string, boolean>>({});
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const loadStatus = () => {
    setLoading(true);
    fetchDailyRitualStatus()
      .then((res) => {
        if (res.ok && res.data) {
          setData(res.data);
          setManualChecks(readManualChecks(res.data.trade_date));
        }
      })
      .catch(() => {
        // fail silently in header capsule
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadStatus();
  }, []);

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  const steps = data?.steps ?? [];
  const doneCount = steps.filter((s) => s.completed || Boolean(manualChecks[s.id])).length;
  const totalCount = data?.total_steps ?? 4;

  function toggleManual(stepId: string) {
    if (!data?.trade_date) return;
    const next = { ...manualChecks, [stepId]: !manualChecks[stepId] };
    setManualChecks(next);
    writeManualChecks(data.trade_date, next);
  }

  const progressRatio = totalCount > 0 ? Math.min(1, doneCount / totalCount) : 0;
  const ringR = 6.5;
  const ringC = 2 * Math.PI * ringR;
  const allDone = doneCount === totalCount && totalCount > 0;

  return (
    <div ref={wrapRef} className="relative" data-testid="daily-ritual-guide">
      <motion.button
        type="button"
        className="terminal-icon-toggle terminal-kinetic-pill"
        data-active={String(open || allDone)}
        whileHover={reducedMotion ? undefined : { y: -1.5, scale: 1.02 }}
        whileTap={reducedMotion ? undefined : { scale: 0.97 }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          e.currentTarget.style.setProperty('--mx', `${e.clientX - rect.left}px`);
          e.currentTarget.style.setProperty('--my', `${e.clientY - rect.top}px`);
        }}
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) loadStatus();
        }}
        title="盘后 4 步固定动线打卡（只读水位自动点亮 · 0 LLM）"
        data-testid="daily-ritual-trigger"
      >
        <span aria-hidden="true" className="terminal-pill-spot" />
        <svg width="16" height="16" viewBox="0 0 18 18" className="terminal-ritual-ring" aria-hidden="true">
          <circle cx="9" cy="9" r={ringR} fill="none" stroke="currentColor" strokeOpacity="0.22" strokeWidth="2.2" />
          <motion.circle
            cx="9"
            cy="9"
            r={ringR}
            fill="none"
            stroke={allDone ? '#10b981' : 'var(--accent)'}
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeDasharray={ringC}
            initial={false}
            animate={{ strokeDashoffset: ringC * (1 - progressRatio) }}
            transition={{ duration: reducedMotion ? 0.05 : 0.45, ease: [0.22, 1, 0.36, 1] }}
            transform="rotate(-90 9 9)"
          />
        </svg>
        <span>盘后动线</span>
        <span className="terminal-ritual-badge">
          {doneCount}/{totalCount}
        </span>
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={reducedMotion ? false : { opacity: 0, y: -6, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reducedMotion ? undefined : { opacity: 0, y: -6, scale: 0.97 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl border p-3 shadow-2xl z-50"
            style={{
              background: 'var(--surface-1-solid)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
            }}
            data-testid="daily-ritual-popover"
          >
          <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
            <div>
              <div className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                盘后 4 步固定投研动线
              </div>
              <div className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                锚定日 {data?.trade_date || '—'} · 自动水位 + 本地打卡
              </div>
            </div>
            <button
              type="button"
              onClick={loadStatus}
              disabled={loading}
              className="p-1.5 rounded-lg border cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
              title="刷新实时水位"
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>

          <div className="space-y-2">
            {steps.map((step) => {
              const isChecked = step.completed || Boolean(manualChecks[step.id]);
              return (
                <div
                  key={step.id}
                  className="rounded-xl p-2.5 border flex items-start justify-between gap-2"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: isChecked ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                >
                  <button
                    type="button"
                    onClick={() => toggleManual(step.id)}
                    className="mt-0.5 shrink-0 cursor-pointer"
                    title={isChecked ? '点击切换手动打卡' : '标记为已完成'}
                    style={{ color: isChecked ? 'var(--accent)' : 'var(--fg-muted)' }}
                  >
                    {isChecked ? <CheckCircle2 size={16} /> : <Circle size={16} />}
                  </button>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-semibold flex items-center gap-1.5">
                      <span>
                        Step {step.step} · {step.title}
                      </span>
                      {step.completed && (
                        <span
                          className="text-[10px] px-1.5 py-0.2 rounded-full"
                          style={{ background: 'var(--surface-1-solid)', color: 'var(--accent)' }}
                        >
                          水位已达
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] mt-0.5 leading-snug" style={{ color: 'var(--fg-muted)' }}>
                      {step.summary}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      onNavigateView(step.target_view as ViewKey);
                    }}
                    className="shrink-0 inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-medium cursor-pointer"
                    style={{
                      background: 'var(--surface-1-solid)',
                      color: 'var(--fg-primary)',
                      border: '1px solid var(--border-subtle)',
                    }}
                  >
                    <span>直达</span>
                    <ArrowRight size={11} />
                  </button>
                </div>
              );
            })}
          </div>
        </motion.div>
      )}
      </AnimatePresence>
    </div>
  );
}
