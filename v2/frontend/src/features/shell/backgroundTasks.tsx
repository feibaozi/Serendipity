import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { toast } from '../../components/ui/ToastProvider';
import type { SectionKey, ViewKey } from './navigation';

export const BG_TASKS_STORAGE_KEY = 'serendipity.bg.tasks.v1';
const BG_TASKS_MAX_ITEMS = 30;

export type BackgroundTaskStatus = 'running' | 'succeeded' | 'failed';

export type BackgroundTaskKind =
  | 'scheduler_pipeline'
  | 'qdc_eod_update'
  | 'qdc_platform_sync'
  | 'domain_init'
  | 'domain_chat'
  | 'news_navigate'
  | 'news_retry'
  | 'quant_job'
  | 'personal_backup'
  | 'backtest_run'
  | 'generic';

export interface BackgroundTaskItem {
  id: string;
  kind: BackgroundTaskKind;
  title: string;
  status: BackgroundTaskStatus;
  progressPct?: number;
  stageText?: string;
  startedAt: number;
  finishedAt?: number;
  targetView: ViewKey;
  targetSection?: SectionKey;
  targetDomainId?: string;
  targetSymbol?: string;
  backendRunId?: string;
  error?: string;
}

export type RegisterBackgroundTaskInput = Omit<BackgroundTaskItem, 'status' | 'startedAt'> & {
  status?: BackgroundTaskStatus;
  startedAt?: number;
};

export interface BackgroundTasksContextValue {
  tasks: BackgroundTaskItem[];
  runningCount: number;
  registerTask: (task: RegisterBackgroundTaskInput) => string;
  updateTask: (id: string, patch: Partial<Omit<BackgroundTaskItem, 'id'>>) => void;
  completeTask: (id: string, patch?: Partial<Pick<BackgroundTaskItem, 'title' | 'stageText' | 'progressPct'>>) => void;
  failTask: (id: string, error: string, patch?: Partial<Pick<BackgroundTaskItem, 'title' | 'stageText'>>) => void;
  dismissTask: (id: string) => void;
  clearFinished: () => void;
  navigateToTask: (task: BackgroundTaskItem) => void;
  syncActiveLocation: (
    view: ViewKey,
    section: SectionKey,
    onNavigate?: (task: BackgroundTaskItem) => void,
  ) => void;
}

const noop = () => undefined;

const defaultContextValue: BackgroundTasksContextValue = {
  tasks: [],
  runningCount: 0,
  registerTask: (task) => task.id,
  updateTask: noop,
  completeTask: noop,
  failTask: noop,
  dismissTask: noop,
  clearFinished: noop,
  navigateToTask: noop,
  syncActiveLocation: noop,
};

const BackgroundTasksContext = createContext<BackgroundTasksContextValue>(defaultContextValue);

export function useBackgroundTasks(): BackgroundTasksContextValue {
  return useContext(BackgroundTasksContext);
}

function loadStoredTasks(): BackgroundTaskItem[] {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return [];
    const raw = window.sessionStorage.getItem(BG_TASKS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item): item is BackgroundTaskItem => {
        if (!item || typeof item !== 'object') return false;
        const rec = item as Record<string, unknown>;
        return (
          typeof rec.id === 'string' &&
          typeof rec.title === 'string' &&
          typeof rec.targetView === 'string' &&
          (rec.status === 'running' || rec.status === 'succeeded' || rec.status === 'failed')
        );
      })
      .slice(0, BG_TASKS_MAX_ITEMS);
  } catch {
    return [];
  }
}

function saveStoredTasks(tasks: BackgroundTaskItem[]): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    window.sessionStorage.setItem(BG_TASKS_STORAGE_KEY, JSON.stringify(tasks.slice(0, BG_TASKS_MAX_ITEMS)));
  } catch {
    // Ignore storage quota errors
  }
}

export interface BackgroundTasksProviderProps {
  currentView?: ViewKey;
  currentSection?: SectionKey;
  onNavigateToTask?: (task: BackgroundTaskItem) => void;
  children: React.ReactNode;
}

export function BackgroundTasksProvider({
  currentView,
  currentSection,
  onNavigateToTask,
  children,
}: BackgroundTasksProviderProps) {
  const [tasks, setTasks] = useState<BackgroundTaskItem[]>(loadStoredTasks);
  const tasksRef = useRef<BackgroundTaskItem[]>(tasks);
  const currentViewRef = useRef<ViewKey | undefined>(currentView);
  const currentSectionRef = useRef<SectionKey | undefined>(currentSection);
  const navigateRef = useRef<((task: BackgroundTaskItem) => void) | undefined>(onNavigateToTask);
  const notifiedTerminalRef = useRef<Set<string>>(new Set());

  const commitTasks = useCallback((updater: (prev: BackgroundTaskItem[]) => BackgroundTaskItem[]) => {
    const next = updater(tasksRef.current);
    tasksRef.current = next;
    setTasks(next);
    return next;
  }, []);

  useEffect(() => {
    currentViewRef.current = currentView;
    currentSectionRef.current = currentSection;
  }, [currentView, currentSection]);

  useEffect(() => {
    navigateRef.current = onNavigateToTask;
  }, [onNavigateToTask]);

  useEffect(() => {
    saveStoredTasks(tasks);
  }, [tasks]);

  const navigateToTask = useCallback((task: BackgroundTaskItem) => {
    navigateRef.current?.(task);
  }, []);

  const syncActiveLocation = useCallback(
    (view: ViewKey, section: SectionKey, onNavigate?: (task: BackgroundTaskItem) => void) => {
      currentViewRef.current = view;
      currentSectionRef.current = section;
      if (onNavigate) {
        navigateRef.current = onNavigate;
      }
    },
    [],
  );

  const notifyIfAway = useCallback(
    (task: BackgroundTaskItem) => {
      if (task.status === 'running') return;
      const key = `${task.id}:${task.status}:${task.finishedAt ?? ''}`;
      if (notifiedTerminalRef.current.has(key)) return;
      notifiedTerminalRef.current.add(key);

      const curView = currentViewRef.current;
      const curSection = currentSectionRef.current;
      const isSameView = curView === task.targetView;
      const isSameSection = !task.targetSection || !curSection || curSection === task.targetSection;
      if (isSameView && isSameSection) {
        return;
      }

      const action = navigateRef.current
        ? {
            label: '查看结果',
            onClick: () => navigateRef.current?.(task),
          }
        : undefined;

      if (task.status === 'succeeded') {
        toast.success(`后台任务完成：${task.title}`, {
          description: task.stageText || '可点击右侧按钮直达任务页面查看结果',
          action,
          duration: 6000,
        });
      } else {
        toast.error(`后台任务失败：${task.title}`, {
          description: task.error || task.stageText || '请前往任务页面查看详情',
          action,
          duration: 8000,
        });
      }
    },
    [],
  );

  const registerTask = useCallback(
    (input: RegisterBackgroundTaskInput): string => {
      const nextItem: BackgroundTaskItem = {
        ...input,
        status: input.status ?? 'running',
        startedAt: input.startedAt ?? Date.now(),
      };
      commitTasks((prev) => {
        const filtered = prev.filter((item) => item.id !== nextItem.id);
        return [nextItem, ...filtered].slice(0, BG_TASKS_MAX_ITEMS);
      });
      return nextItem.id;
    },
    [commitTasks],
  );

  const updateTask = useCallback(
    (id: string, patch: Partial<Omit<BackgroundTaskItem, 'id'>>) => {
      let transitioned: BackgroundTaskItem | null = null;
      commitTasks((prev) =>
        prev.map((item) => {
          if (item.id !== id) return item;
          const next: BackgroundTaskItem = { ...item, ...patch };
          if (item.status === 'running' && next.status !== 'running') {
            next.finishedAt = next.finishedAt ?? Date.now();
            transitioned = next;
          }
          return next;
        }),
      );
      if (transitioned) {
        notifyIfAway(transitioned);
      }
    },
    [commitTasks, notifyIfAway],
  );

  const completeTask = useCallback(
    (id: string, patch?: Partial<Pick<BackgroundTaskItem, 'title' | 'stageText' | 'progressPct'>>) => {
      let completed: BackgroundTaskItem | null = null;
      commitTasks((prev) =>
        prev.map((item) => {
          if (item.id !== id) return item;
          const next: BackgroundTaskItem = {
            ...item,
            ...patch,
            status: 'succeeded',
            progressPct: patch?.progressPct ?? 100,
            finishedAt: Date.now(),
          };
          if (item.status === 'running') {
            completed = next;
          }
          return next;
        }),
      );
      if (completed) {
        notifyIfAway(completed);
      }
    },
    [commitTasks, notifyIfAway],
  );

  const failTask = useCallback(
    (id: string, error: string, patch?: Partial<Pick<BackgroundTaskItem, 'title' | 'stageText'>>) => {
      let failed: BackgroundTaskItem | null = null;
      commitTasks((prev) =>
        prev.map((item) => {
          if (item.id !== id) return item;
          const next: BackgroundTaskItem = {
            ...item,
            ...patch,
            status: 'failed',
            error,
            finishedAt: Date.now(),
          };
          if (item.status === 'running') {
            failed = next;
          }
          return next;
        }),
      );
      if (failed) {
        notifyIfAway(failed);
      }
    },
    [commitTasks, notifyIfAway],
  );

  const dismissTask = useCallback(
    (id: string) => {
      commitTasks((prev) => prev.filter((item) => item.id !== id));
    },
    [commitTasks],
  );

  const clearFinished = useCallback(() => {
    commitTasks((prev) => prev.filter((item) => item.status === 'running'));
  }, [commitTasks]);

  const runningCount = useMemo(() => tasks.filter((item) => item.status === 'running').length, [tasks]);

  const value = useMemo<BackgroundTasksContextValue>(
    () => ({
      tasks,
      runningCount,
      registerTask,
      updateTask,
      completeTask,
      failTask,
      dismissTask,
      clearFinished,
      navigateToTask,
      syncActiveLocation,
    }),
    [tasks, runningCount, registerTask, updateTask, completeTask, failTask, dismissTask, clearFinished, navigateToTask, syncActiveLocation],
  );

  return <BackgroundTasksContext.Provider value={value}>{children}</BackgroundTasksContext.Provider>;
}
