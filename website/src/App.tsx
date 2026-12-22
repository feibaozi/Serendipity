import React, { useEffect, useMemo, useState } from 'react';
import CursorWave, { type CursorWaveColor } from '@/components/cursor-wave';
import type { Lang, Theme } from '@/data/content';
import { Navbar } from '@/sections/Navbar';
import { HeroSection } from '@/sections/HeroSection';
import { ComparisonAndZones } from '@/sections/ComparisonAndZones';
import { InteractiveSandboxSection } from '@/sections/InteractiveSandboxSection';
import { EngineeringAndQuickStart } from '@/sections/EngineeringAndQuickStart';

const LIGHT_WAVE_COLORS: CursorWaveColor[] = [
  '#14b8a6',
  '#0ea5e9',
  '#38bdf8',
  '#6366f1',
  '#8b5cf6',
  '#f59e0b',
  { stops: ['#0d9488', '#0284c7'] },
  { stops: ['#0ea5e9', '#6366f1'] },
  { stops: ['#8b5cf6', '#14b8a6'] },
  { stops: ['#34d399', '#3b82f6'] },
];

const DARK_WAVE_COLORS: CursorWaveColor[] = [
  '#2dd4bf',
  '#38bdf8',
  '#818cf8',
  '#a78bfa',
  '#34d399',
  { stops: ['#14b8a6', '#38bdf8'] },
  { stops: ['#6366f1', '#2dd4bf'] },
  { stops: ['#8b5cf6', '#38bdf8'] },
];

function readInitialLang(): Lang {
  try {
    const saved = window.localStorage.getItem('serendipity.website.lang');
    if (saved === 'en' || saved === 'zh') return saved;
  } catch {
    // ignore storage failures
  }
  return 'zh';
}

function readInitialTheme(): Theme {
  try {
    const saved = window.localStorage.getItem('serendipity.website.theme');
    if (saved === 'dark' || saved === 'light') return saved;
  } catch {
    // ignore storage failures
  }
  return 'light';
}

export default function App() {
  const [lang, setLang] = useState<Lang>(readInitialLang);
  const [theme, setTheme] = useState<Theme>(readInitialTheme);
  const isLight = theme === 'light';
  const waveColors = useMemo(
    () => (isLight ? LIGHT_WAVE_COLORS : DARK_WAVE_COLORS),
    [isLight],
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem('serendipity.website.theme', theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    try {
      window.localStorage.setItem('serendipity.website.lang', lang);
    } catch {
      // ignore
    }
  }, [lang]);

  const toggleLang = () => setLang((prev) => (prev === 'zh' ? 'en' : 'zh'));
  const toggleTheme = () => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'));

  return (
    <div className="relative isolate min-h-screen" style={{ color: 'var(--fg-primary)' }}>
      {/* Whole-site fixed CursorWave background (never blocks clicks or scrolling) */}
      <div
        aria-hidden="true"
        data-testid="website-cursor-wave-bg"
        className="pointer-events-none fixed inset-0 z-0 overflow-hidden"
      >
        <CursorWave
          width="100%"
          height="100%"
          backgroundColor={isLight ? '#f5f8fc' : '#060b13'}
          colors={waveColors}
          cellSize={44}
          influenceRadiusVmin={24}
          idleScale={0.085}
          minPeakScale={0.85}
          maxPeakScale={2.1}
          attackTime={0.42}
          releaseTime={0.68}
          burstSpeed={1300}
          burstThickness={170}
          opacity={isLight ? 0.54 : 0.46}
          dpr={1.5}
          globalPointer
          clickBurst
        />
      </div>

      {/* Foreground content layer */}
      <div className="relative z-10">
        <Navbar lang={lang} theme={theme} onToggleLang={toggleLang} onToggleTheme={toggleTheme} />
        <main>
          <HeroSection lang={lang} theme={theme} />
          <ComparisonAndZones lang={lang} />
          <InteractiveSandboxSection lang={lang} />
          <EngineeringAndQuickStart
            lang={lang}
            theme={theme}
            onToggleLang={toggleLang}
            onToggleTheme={toggleTheme}
          />
        </main>
      </div>
    </div>
  );
}
