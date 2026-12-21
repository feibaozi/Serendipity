import React, { useEffect, useState } from 'react';
import type { Lang, Theme } from '@/data/content';
import { Navbar } from '@/sections/Navbar';
import { HeroSection } from '@/sections/HeroSection';
import { ComparisonAndZones } from '@/sections/ComparisonAndZones';
import { InteractiveSandboxSection } from '@/sections/InteractiveSandboxSection';
import { EngineeringAndQuickStart } from '@/sections/EngineeringAndQuickStart';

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
    <div className="min-h-screen" style={{ background: 'var(--bg-page)', color: 'var(--fg-primary)' }}>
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
  );
}
