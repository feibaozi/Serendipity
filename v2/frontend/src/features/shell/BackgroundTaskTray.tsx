import { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowUpRight,
  CheckCircle2,
  Loader2,
  Trash2,
  X,
} from 'lucide-react';
import { useTheme } from '../theme/ThemeProvider';
import { useBackgroundTasks, type BackgroundTaskItem } from './backgroundTasks';
import { viewLabels } from './navigation';

function formatElapsed(startedAt: number, finishedAt?: number, nowMs?: number): string {
  const end = finishedAt ?? nowMs ?? Date.now();
  const sec = Math.max(0, Math.floor((end - startedAt) / 1000));
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}

export function BackgroundTaskTray() {
  const { tasks, runningCount, dismissTask, clearFinished, navigateToTask } = useBackgroundTasks();
  const { reducedMotion } = useTheme();
  const [open, setOpen] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const rootRef = useRef<HTMLDivElement | null>(null);

  // Tick elapsed time every 1s only while popover is open and at least one task is running
  useEffect(() => {
    if (!open || runningCount === 0) return undefined;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [open, runningCount]);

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

  if (tasks.length === 0) {
    return null;
  }

  const primaryRunning = tasks.find((t) => t.status === 'running') ?? null;
  const failedCount = tasks.filter((t) => t.status === 'failed').length;
  const finishedCount = tasks.length - runningCount;

  const handleJump = (task: BackgroundTaskItem) => {
    setOpen(false);
    navigateToTask(task);
  };

  return (
    <div ref={rootRef} className="relative shrink-0" data-testid="bg-task-tray">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        data-testid="bg-task-tray-trigger"
        aria-expanded={open}
        aria-label={runningCount > 0 ? `后台任务运行中：${runningCount} 项` : `后台任务记录：${tasks.length} 项`}
        title="查看全站后台任务与执行进度"
        className="inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer"
        style={{
          background:
            runningCount > 0
              ? 'var(--accent-soft, rgba(13, 148, 136, 0.14))'
              : failedCount > 0
                ? 'rgba(239, 68, 68, 0.12)'
                : 'var(--surface-2)',
          borderColor:
            runningCount > 0
              ? 'var(--accent)'
              : failedCount > 0
                ? 'rgba(239, 68, 68, 0.4)'
                : 'var(--border-subtle)',
          color: 'var(--fg-primary)',
        }}
      >
        {runningCount > 0 ? (
          <>
            <span
              className={`inline-block h-2 w-2 rounded-full ${reducedMotion ? '' : 'animate-pulse'}`}
              style={{ background: 'var(--accent)' }}
              aria-hidden="true"
            />
            <span className="max-w-[140px] truncate">
              {primaryRunning?.title || '后台任务'}
              {typeof primaryRunning?.progressPct === 'number' ? ` ${primaryRunning.progressPct}%` : ''}
            </span>
            <span
              className="rounded-md px-1.5 py-0.5 text-[10px] font-bold tabular-nums"
              style={{ background: 'var(--accent)', color: '#ffffff' }}
            >
              {runningCount}
            </span>
          </>
        ) : failedCount > 0 ? (
          <>
            <AlertCircle size={13} style={{ color: '#ef4444' }} />
            <span>任务异常 ({failedCount})</span>
          </>
        ) : (
          <>
            <CheckCircle2 size={13} style={{ color: 'var(--down)' }} />
            <span>后台任务 ({tasks.length})</span>
          </>
        )}
      </button>

      {open && (
        <div
          data-testid="bg-task-tray-popover"
          role="dialog"
          aria-label="后台任务中心"
          className="absolute right-0 top-full z-50 mt-2 w-88 max-w-[92vw] max-h-96 overflow-y-auto rounded-2xl border p-2.5 shadow-xl"
          style={{
            background: 'var(--surface-1-solid)',
            borderColor: 'var(--border-strong)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          <div
            className="flex items-center justify-between gap-2 pb-2 mb-2 border-b"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
              <Activity size={14} style={{ color: 'var(--accent)' }} />
              <span>后台任务中心</span>
              <span className="text-[11px] font-normal" style={{ color: 'var(--fg-muted)' }}>
                运行中 {runningCount} · 共 {tasks.length}
              </span>
            </div>
            {finishedCount > 0 && (
              <button
                type="button"
                onClick={clearFinished}
                data-testid="bg-task-clear-finished"
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] cursor-pointer hover:opacity-85"
                style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
              >
                <Trash2 size={11} />
                <span>清空已完成</span>
              </button>
            )}
          </div>

          <div className="space-y-2">
            {tasks.map((task) => {
              const isRunning = task.status === 'running';
              const isFailed = task.status === 'failed';
              return (
                <div
                  key={task.id}
                  data-testid={`bg-task-item-${task.id}`}
                  data-task-status={task.status}
                  className="rounded-xl border p-2.5 space-y-1.5"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: isFailed
                      ? 'rgba(239, 68, 68, 0.35)'
                      : isRunning
                        ? 'var(--accent)'
                        : 'var(--border-subtle)',
                  }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {isRunning ? (
                        <Loader2
                          size={13}
                          className={`shrink-0 ${reducedMotion ? '' : 'animate-spin'}`}
                          style={{ color: 'var(--accent)' }}
                        />
                      ) : isFailed ? (
                        <AlertCircle size={13} className="shrink-0" style={{ color: '#ef4444' }} />
                      ) : (
                        <CheckCircle2 size={13} className="shrink-0" style={{ color: 'var(--down)' }} />
                      )}
                      <span className="text-xs font-semibold truncate" style={{ color: 'var(--fg-primary)' }}>
                        {task.title}
                      </span>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => handleJump(task)}
                        data-testid={`bg-task-jump-${task.id}`}
                        className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[11px] font-medium cursor-pointer hover:opacity-85"
                        style={{ background: 'var(--surface-1)', color: 'var(--accent)' }}
                        title="直达任务归属页面"
                      >
                        <span>查看</span>
                        <ArrowUpRight size={11} />
                      </button>
                      {!isRunning && (
                        <button
                          type="button"
                          onClick={() => dismissTask(task.id)}
                          aria-label={`移除任务 ${task.title}`}
                          className="inline-flex h-5 w-5 items-center justify-center rounded-md cursor-pointer hover:opacity-80"
                          style={{ color: 'var(--fg-muted)' }}
                        >
                          <X size={12} />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    <span className="truncate">
                      {viewLabels[task.targetView] || task.targetView}
                      {task.stageText ? ` · ${task.stageText}` : ''}
                    </span>
                    <span className="shrink-0 tabular-nums">
                      {formatElapsed(task.startedAt, task.finishedAt, nowMs)}
                    </span>
                  </div>

                  {typeof task.progressPct === 'number' && (
                    <div
                      className="h-1.5 w-full overflow-hidden rounded-full"
                      style={{ background: 'var(--surface-1)' }}
                    >
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${Math.max(4, Math.min(100, task.progressPct))}%`,
                          background: isFailed ? '#ef4444' : isRunning ? 'var(--accent)' : 'var(--down)',
                        }}
                      />
                    </div>
                  )}

                  {task.error && (
                    <p className="text-[11px] m-0 break-words" style={{ color: '#ef4444' }}>
                      {task.error}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
