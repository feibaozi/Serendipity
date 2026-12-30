import React, { useEffect } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import type { Lang } from '@/data/siteData';

export interface LightboxItem {
  id: string;
  src: string;
  zoneCode: string;
  title: Record<Lang, string>;
  caption: Record<Lang, string>;
}

interface ScreenshotLightboxProps {
  items: LightboxItem[];
  activeIndex: number | null;
  lang: Lang;
  onClose: () => void;
  onChangeIndex: (next: number) => void;
}

export function ScreenshotLightbox({
  items,
  activeIndex,
  lang,
  onClose,
  onChangeIndex,
}: ScreenshotLightboxProps) {
  const isOpen = activeIndex !== null && items[activeIndex] !== undefined;
  const current = isOpen ? items[activeIndex] : null;

  useEffect(() => {
    if (!isOpen || activeIndex === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
      if (e.key === 'ArrowRight') onChangeIndex((activeIndex + 1) % items.length);
      if (e.key === 'ArrowLeft') onChangeIndex((activeIndex - 1 + items.length) % items.length);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, activeIndex, items.length, onClose, onChangeIndex]);

  return (
    <AnimatePresence>
      {isOpen && current && activeIndex !== null && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-8"
          style={{ background: 'rgba(7, 11, 18, 0.84)', backdropFilter: 'blur(12px)' }}
          onClick={onClose}
          role="dialog"
          aria-modal="true"
          aria-label={current.title[lang]}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 12 }}
            transition={{ type: 'spring', stiffness: 320, damping: 28 }}
            className="relative flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border shadow-2xl"
            style={{
              background: 'var(--bg-paper)',
              borderColor: 'var(--border-strong)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header bar */}
            <div
              className="flex items-center justify-between gap-4 border-b px-5 py-3.5"
              style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}
            >
              <div className="flex min-w-0 items-center gap-3">
                <span
                  className="font-mono-tech shrink-0 rounded-md px-2 py-0.5 text-xs font-bold"
                  style={{ background: 'var(--ink-badge)', color: 'var(--ink-badge-fg)' }}
                >
                  {current.zoneCode}
                </span>
                <span className="truncate text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                  {current.title[lang]}
                </span>
                <span className="font-mono-tech hidden text-xs sm:inline" style={{ color: 'var(--fg-muted)' }}>
                  {activeIndex + 1} / {items.length}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => onChangeIndex((activeIndex - 1 + items.length) % items.length)}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border transition hover:opacity-80"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
                  aria-label="Previous screenshot"
                >
                  <ChevronLeft size={16} />
                </button>
                <button
                  type="button"
                  onClick={() => onChangeIndex((activeIndex + 1) % items.length)}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border transition hover:opacity-80"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
                  aria-label="Next screenshot"
                >
                  <ChevronRight size={16} />
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border transition hover:opacity-80"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
                  aria-label="Close lightbox"
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            {/* Image stage */}
            <div className="overflow-auto bg-[#f1f5f9] p-3 sm:p-5">
              <img
                src={current.src}
                alt={current.title[lang]}
                className="mx-auto max-h-[68vh] w-auto rounded-lg border border-slate-200 object-contain shadow-md"
              />
            </div>

            {/* Caption */}
            <div
              className="border-t px-5 py-3 text-xs leading-relaxed sm:text-sm"
              style={{ borderColor: 'var(--border-hairline)', color: 'var(--fg-secondary)' }}
            >
              {current.caption[lang]}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
