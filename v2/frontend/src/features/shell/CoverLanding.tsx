import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'motion/react';
import { ArrowRight, Moon, Sun } from 'lucide-react';
import CursorWave, { type CursorWaveColor, type CursorWaveHandle } from '@/components/cursor-wave';
import { useTheme } from '@/features/theme/ThemeProvider';

interface CoverLandingProps {
  onEnter: () => void;
}

const DARK_COLORS: CursorWaveColor[] = [
  '#06b6d4',
  '#22d3ee',
  '#34d399',
  '#60a5fa',
  '#818cf8',
  '#a78bfa',
  '#f472b6',
  { stops: ['#06b6d4', '#6366f1'] },
  { stops: ['#34d399', '#06b6d4'] },
  { stops: ['#6366f1', '#3b82f6'] },
  { stops: ['#8b5cf6', '#06b6d4'] },
  { stops: ['#34d399', '#3b82f6'] },
];

const LIGHT_COLORS: CursorWaveColor[] = [
  '#0891b2',
  '#0284c7',
  '#10b981',
  '#3b82f6',
  '#6366f1',
  '#8b5cf6',
  '#ec4899',
  { stops: ['#0891b2', '#4f46e5'] },
  { stops: ['#10b981', '#0284c7'] },
  { stops: ['#4f46e5', '#2563eb'] },
  { stops: ['#7c3aed', '#0891b2'] },
  { stops: ['#059669', '#2563eb'] },
];

const TITLE_LETTERS = 'SERENDIPITY'.split('');

export default function CoverLanding({ onEnter }: CoverLandingProps) {
  const { theme, toggleTheme, reducedMotion } = useTheme();
  const waveRef = useRef<CursorWaveHandle>(null);
  const [exiting, setExiting] = useState(false);

  const isLight = theme === 'light';
  const bgColor = isLight ? '#f4f8fb' : '#060a12';
  const colors = useMemo(() => (isLight ? LIGHT_COLORS : DARK_COLORS), [isLight]);

  // Welcome ripple radiating from the center once mounted
  useEffect(() => {
    if (reducedMotion) return undefined;
    const timer = window.setTimeout(() => {
      waveRef.current?.burst();
    }, 320);
    return () => window.clearTimeout(timer);
  }, [reducedMotion]);

  const handleEnter = useCallback(
    (event?: React.MouseEvent<HTMLButtonElement>) => {
      if (exiting) return;
      if (event) {
        event.stopPropagation();
        waveRef.current?.burst(event.clientX, event.clientY);
      } else {
        waveRef.current?.burst();
      }
      setExiting(true);
      window.setTimeout(() => {
        onEnter();
      }, reducedMotion ? 60 : 320);
    },
    [exiting, onEnter, reducedMotion],
  );

  // Keyboard shortcut: Enter enters the workbench cleanly
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Enter' && !event.metaKey && !event.ctrlKey && !event.altKey) {
        const active = document.activeElement;
        if (active && active.tagName === 'BUTTON') return;
        handleEnter();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleEnter]);

  return (
    <motion.div
      className="fixed inset-0 z-50 h-dvh w-screen overflow-hidden select-none"
      data-testid="serendipity-cover"
      initial={{ opacity: 1 }}
      animate={{ opacity: exiting ? 0 : 1, scale: exiting ? 1.02 : 1 }}
      transition={{ duration: reducedMotion ? 0.08 : 0.32, ease: [0.22, 1, 0.36, 1] }}
    >
      <CursorWave
        ref={waveRef}
        width="100%"
        height="100%"
        backgroundColor={bgColor}
        colors={colors}
        cellSize={42}
        influenceRadiusVmin={32}
        idleScale={reducedMotion ? 0.11 : 0.1}
        minPeakScale={reducedMotion ? 0.11 : 1.1}
        maxPeakScale={reducedMotion ? 0.11 : 2.8}
        burstSpeed={1350}
        burstThickness={190}
        opacity={isLight ? 0.82 : 0.92}
      >
        {/* Top-right subtle theme toggle */}
        <div className="pointer-events-auto absolute top-6 right-6 z-20">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              toggleTheme();
            }}
            aria-label={isLight ? '切换暗夜模式' : '切换浅色模式'}
            className={
              isLight
                ? 'inline-flex items-center gap-2 rounded-full border border-slate-900/10 bg-white/75 px-3.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm backdrop-blur-md transition hover:bg-white'
                : 'inline-flex items-center gap-2 rounded-full border border-white/15 bg-slate-900/60 px-3.5 py-1.5 text-xs font-medium text-slate-200 shadow-sm backdrop-blur-md transition hover:bg-slate-800/80'
            }
          >
            {isLight ? <Moon size={14} /> : <Sun size={14} />}
            <span>{isLight ? '暗夜' : '浅色'}</span>
          </button>
        </div>

        {/* Center stage: SERENDIPITY wordmark + floating glass bubble */}
        <div className="flex h-full w-full flex-col items-center justify-center px-6">
          {/* Soft ambient halo behind the wordmark */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute h-72 w-[min(42rem,90vw)] rounded-full blur-3xl"
            style={{
              background: isLight
                ? 'radial-gradient(ellipse at center, rgba(6,182,212,0.18) 0%, rgba(99,102,241,0.12) 45%, rgba(244,248,251,0) 75%)'
                : 'radial-gradient(ellipse at center, rgba(6,182,212,0.22) 0%, rgba(99,102,241,0.16) 45%, rgba(6,10,18,0) 75%)',
            }}
          />

          {/* Masked hero wordmark so CursorWave shapes gracefully frame it */}
          <div
            data-cursor-wave-mask
            className="relative flex flex-col items-center px-8 py-5 text-center"
          >
            <h1
              aria-label="SERENDIPITY"
              className="flex flex-wrap items-center justify-center font-extrabold tracking-[0.24em] uppercase"
              style={{
                fontSize: 'clamp(2.35rem, 7.2vw, 5.6rem)',
                lineHeight: 1.08,
                textShadow: isLight
                  ? '0 10px 30px rgba(14, 165, 233, 0.16)'
                  : '0 12px 40px rgba(34, 211, 238, 0.25)',
              }}
            >
              {TITLE_LETTERS.map((char, idx) => (
                <motion.span
                  key={`${char}-${idx}`}
                  initial={reducedMotion ? false : { opacity: 0, y: 18, scale: 0.92 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  transition={{
                    duration: 0.55,
                    delay: reducedMotion ? 0 : 0.08 + idx * 0.04,
                    ease: [0.22, 1, 0.36, 1],
                  }}
                  className="inline-block bg-clip-text text-transparent"
                  style={{
                    backgroundImage: isLight
                      ? 'linear-gradient(135deg, #0f172a 0%, #0e7490 36%, #2563eb 68%, #6d28d9 100%)'
                      : 'linear-gradient(135deg, #f8fafc 0%, #67e8f9 38%, #60a5fa 70%, #c4b5fd 100%)',
                  }}
                >
                  {char}
                </motion.span>
              ))}
            </h1>
          </div>

          {/* Floating interactive glass bubble */}
          <motion.div
            data-cursor-wave-mask
            className="pointer-events-auto relative mt-10"
            initial={reducedMotion ? false : { opacity: 0, y: 20, scale: 0.9 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.65, delay: reducedMotion ? 0 : 0.55, ease: [0.22, 1, 0.36, 1] }}
          >
            <motion.button
              type="button"
              data-testid="cover-enter-bubble"
              onClick={handleEnter}
              animate={
                reducedMotion
                  ? undefined
                  : {
                      y: [0, -7, 0],
                    }
              }
              transition={
                reducedMotion
                  ? undefined
                  : {
                      duration: 3.4,
                      repeat: Infinity,
                      ease: 'easeInOut',
                    }
              }
              whileHover={reducedMotion ? undefined : { scale: 1.07 }}
              whileTap={reducedMotion ? undefined : { scale: 0.96 }}
              className="group relative inline-flex cursor-pointer items-center gap-2.5 overflow-hidden rounded-full px-7 py-3.5 text-sm font-semibold tracking-wider transition-shadow focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              style={{
                color: isLight ? '#0f172a' : '#f8fafc',
                background: isLight
                  ? 'linear-gradient(135deg, rgba(255,255,255,0.88) 0%, rgba(224,242,254,0.78) 55%, rgba(237,233,254,0.84) 100%)'
                  : 'linear-gradient(135deg, rgba(15,23,42,0.72) 0%, rgba(14,116,144,0.34) 55%, rgba(79,70,229,0.38) 100%)',
                border: isLight
                  ? '1px solid rgba(14, 165, 233, 0.32)'
                  : '1px solid rgba(103, 232, 249, 0.38)',
                boxShadow: isLight
                  ? '0 14px 36px -10px rgba(14, 165, 233, 0.32), inset 0 1px 1px rgba(255,255,255,0.95)'
                  : '0 18px 44px -10px rgba(6, 182, 212, 0.42), inset 0 1px 1px rgba(255,255,255,0.28)',
                backdropFilter: 'blur(16px)',
                WebkitBackdropFilter: 'blur(16px)',
              }}
            >
              {/* Specular bubble highlight */}
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-4 top-0.5 h-2.5 rounded-full opacity-75"
                style={{
                  background: isLight
                    ? 'linear-gradient(180deg, rgba(255,255,255,0.95) 0%, rgba(255,255,255,0) 100%)'
                    : 'linear-gradient(180deg, rgba(255,255,255,0.36) 0%, rgba(255,255,255,0) 100%)',
                }}
              />
              {/* Pulsing geometric orb dot echoing CursorWave */}
              <span
                aria-hidden="true"
                className="h-2.5 w-2.5 rounded-full"
                style={{
                  background: 'linear-gradient(135deg, #22d3ee, #6366f1)',
                  boxShadow: '0 0 12px rgba(34, 211, 238, 0.75)',
                }}
              />
              <span className="relative z-10">进入工作台</span>
              <ArrowRight
                size={15}
                className="relative z-10 transition-transform duration-200 group-hover:translate-x-1"
              />
            </motion.button>
          </motion.div>
        </div>
      </CursorWave>
    </motion.div>
  );
}
