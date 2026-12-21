import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  Archive,
  ChevronDown,
  Database,
  FlaskConical,
  Network,
  Sparkles,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react';
import { createPersonalBackup } from '../../api/client';
import { toast } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';
import type { ViewKey } from './navigation';

interface ToolsAndOpsMenuProps {
  onNavigateView: (view: ViewKey) => void;
}

export function ToolsAndOpsMenu({ onNavigateView }: ToolsAndOpsMenuProps) {
  const { reducedMotion, toggleReducedMotion, soundEnabled, toggleSound } = useTheme();
  const [open, setOpen] = useState(false);
  const [backingUp, setBackingUp] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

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

  function handleQuickBackup() {
    if (backingUp) return;
    setBackingUp(true);
    createPersonalBackup()
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '冷备失败');
        toast.success(`个人资产冷备已落盘：${res.data.archive_name}`, {
          description: `quick_check=${res.data.sqlite_quick_check} · 保留 ${res.data.retained_count}/${res.data.max_backups} 份（不含 .env）`,
        });
        window.dispatchEvent(new CustomEvent('serendipity:personal-backup-created'));
        setOpen(false);
      })
      .catch((err: Error) => toast.error(err.message))
      .finally(() => setBackingUp(false));
  }

  return (
    <div ref={wrapRef} className="relative" data-testid="tools-and-ops-menu">
      <motion.button
        type="button"
        className="terminal-icon-toggle terminal-kinetic-pill"
        data-active={String(open)}
        whileHover={reducedMotion ? undefined : { y: -1.5, scale: 1.02 }}
        whileTap={reducedMotion ? undefined : { scale: 0.97 }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          e.currentTarget.style.setProperty('--mx', `${e.clientX - rect.left}px`);
          e.currentTarget.style.setProperty('--my', `${e.clientY - rect.top}px`);
        }}
        onClick={() => setOpen((prev) => !prev)}
        data-testid="tools-and-ops-trigger"
        title="工具与运维（单 Agent 实验室 / 图谱工作台 / 系统管理 / 一键冷备）"
      >
        <span aria-hidden="true" className="terminal-pill-spot" />
        <Wrench size={14} className="terminal-pill-icon" />
        <span>工具与运维</span>
        <motion.span
          className="inline-flex"
          animate={{ rotate: open ? 180 : 0 }}
          transition={{ duration: reducedMotion ? 0.05 : 0.22 }}
        >
          <ChevronDown size={13} />
        </motion.span>
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={reducedMotion ? false : { opacity: 0, y: -6, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reducedMotion ? undefined : { opacity: 0, y: -6, scale: 0.97 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="absolute right-0 mt-2 w-64 rounded-2xl border p-2 shadow-2xl z-50 space-y-1"
            style={{
              background: 'var(--surface-1-solid)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
            }}
            data-testid="tools-and-ops-dropdown"
          >
          <a
            href="/?tool=research-lab"
            className="flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium hover:opacity-90"
            style={{ background: 'var(--surface-2)', color: 'var(--fg-primary)', textDecoration: 'none' }}
          >
            <FlaskConical size={14} style={{ color: 'var(--accent)' }} />
            <span>单 Agent 研究实验室</span>
          </a>
          <a
            href="/?tool=visual-workbench"
            className="flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium hover:opacity-90"
            style={{ background: 'var(--surface-2)', color: 'var(--fg-primary)', textDecoration: 'none' }}
          >
            <Network size={14} style={{ color: 'var(--up)' }} />
            <span>3D/2D 图谱全屏工作台</span>
          </a>
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onNavigateView('admin');
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-left cursor-pointer"
            style={{ background: 'var(--surface-2)', color: 'var(--fg-primary)' }}
          >
            <Database size={14} style={{ color: 'var(--fg-secondary)' }} />
            <span>系统管理与双库运维</span>
          </button>
          <button
            type="button"
            onClick={handleQuickBackup}
            disabled={backingUp}
            data-testid="tools-quick-backup-btn"
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-left cursor-pointer"
            style={{
              background: 'var(--surface-2)',
              color: 'var(--accent)',
              border: '1px solid var(--border-strong)',
            }}
          >
            <Archive size={14} />
            <span>{backingUp ? '正在生成冷备归档…' : '一键冷备个人资产 (0 LLM)'}</span>
          </button>

          <div className="my-1 border-t" style={{ borderColor: 'var(--border-subtle)' }} />

          <button
            type="button"
            onClick={() => {
              const next = !reducedMotion;
              toggleReducedMotion();
              toast.info(next ? '已开启「减弱动效」模式' : '已恢复标准动效');
            }}
            className="w-full flex items-center justify-between px-3 py-1.5 rounded-xl text-xs cursor-pointer"
            style={{ color: 'var(--fg-secondary)' }}
          >
            <span className="inline-flex items-center gap-2">
              <Sparkles size={13} />
              <span>减弱动效</span>
            </span>
            <span>{reducedMotion ? '开' : '关'}</span>
          </button>

          <button
            type="button"
            onClick={() => {
              const next = !soundEnabled;
              toggleSound();
              toast.info(next ? '交互提示音已开启' : '交互提示音已静音');
            }}
            className="w-full flex items-center justify-between px-3 py-1.5 rounded-xl text-xs cursor-pointer"
            style={{ color: 'var(--fg-secondary)' }}
          >
            <span className="inline-flex items-center gap-2">
              {soundEnabled ? <Volume2 size={13} /> : <VolumeX size={13} />}
              <span>交互音效</span>
            </span>
            <span>{soundEnabled ? '开' : '关'}</span>
          </button>
        </motion.div>
      )}
      </AnimatePresence>
    </div>
  );
}
