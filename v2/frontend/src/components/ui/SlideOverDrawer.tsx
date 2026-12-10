import { useEffect, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'motion/react';
import { X } from 'lucide-react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export interface SlideOverDrawerProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  headerExtra?: ReactNode;
  widthClassName?: string;
  ariaLabel?: string;
  children: ReactNode;
}

export function SlideOverDrawer({
  open,
  onClose,
  title,
  subtitle,
  headerExtra,
  widthClassName = 'w-full max-w-[680px]',
  ariaLabel,
  children,
}: SlideOverDrawerProps) {
  const { reducedMotion } = useTheme();

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, onClose]);

  const content = (
    <AnimatePresence>
      {open && (
        <div
          className="fixed inset-0 z-[90] flex justify-end"
          role="dialog"
          aria-modal="true"
          aria-label={ariaLabel || (typeof title === 'string' ? title : '抽屉面板')}
          data-panel="slide-over-drawer"
        >
          <motion.div
            key="drawer-backdrop"
            className="fixed inset-0"
            style={{ background: 'rgba(2, 6, 23, 0.56)', backdropFilter: 'blur(4px)' }}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: reducedMotion ? 0 : 0.2 }}
            onClick={onClose}
            aria-hidden="true"
          />
          <motion.aside
            key="drawer-panel"
            className={cn(
              'relative z-10 h-full flex flex-col border-l shadow-2xl',
              widthClassName,
            )}
            style={{
              background: 'var(--surface-1-solid)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
              backdropFilter: 'blur(18px)',
            }}
            initial={reducedMotion ? { opacity: 0 } : { x: '100%' }}
            animate={reducedMotion ? { opacity: 1 } : { x: 0 }}
            exit={reducedMotion ? { opacity: 0 } : { x: '100%' }}
            transition={
              reducedMotion
                ? { duration: 0.05 }
                : { type: 'spring', stiffness: 360, damping: 36, mass: 0.9 }
            }
          >
            <header
              className="flex items-start justify-between gap-3 px-5 py-4 border-b shrink-0"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <div className="min-w-0">
                <h2 className="text-base font-bold m-0 leading-snug" style={{ color: 'var(--fg-primary)' }}>
                  {title}
                </h2>
                {subtitle && (
                  <p className="text-xs mt-1 mb-0" style={{ color: 'var(--fg-muted)' }}>
                    {subtitle}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {headerExtra}
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="关闭抽屉"
                  title="关闭 (Esc)"
                  className="inline-flex items-center justify-center w-8 h-8 rounded-lg border transition cursor-pointer"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-secondary)',
                  }}
                >
                  <X size={16} />
                </button>
              </div>
            </header>
            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
              {children}
            </div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );

  if (typeof document === 'undefined') return content;
  return createPortal(content, document.body);
}
