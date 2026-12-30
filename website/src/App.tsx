import React, { useCallback, useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Footer } from '@/components/Footer';
import { Navbar } from '@/components/Navbar';
import { ScreenshotLightbox } from '@/components/ScreenshotLightbox';
import { ALL_SCREENSHOTS, type Lang, type PageId, type Theme } from '@/data/siteData';
import { ArchitecturePage } from '@/pages/ArchitecturePage';
import { InteractiveLabPage } from '@/pages/InteractiveLabPage';
import { OverviewPage } from '@/pages/OverviewPage';
import { ZonesPage } from '@/pages/ZonesPage';

const VALID_PAGES: PageId[] = ['overview', 'zones', 'lab', 'architecture'];

function readInitialPage(): PageId {
  try {
    const raw = window.location.hash.replace(/^#\/?/, '').trim() as PageId;
    if (VALID_PAGES.includes(raw)) return raw;
  } catch {
    // ignore
  }
  return 'overview';
}

function readInitialLang(): Lang {
  try {
    const saved = window.localStorage.getItem('serendipity.website.lang');
    if (saved === 'en' || saved === 'zh') return saved;
  } catch {
    // ignore
  }
  return 'en';
}

function readInitialTheme(): Theme {
  try {
    const saved = window.localStorage.getItem('serendipity.website.theme');
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // ignore
  }
  return 'light';
}

export default function App() {
  const [page, setPage] = useState<PageId>(readInitialPage);
  const [lang, setLang] = useState<Lang>(readInitialLang);
  const [theme, setTheme] = useState<Theme>(readInitialTheme);
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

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

  useEffect(() => {
    const onHash = () => setPage(readInitialPage());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const navigate = useCallback((next: PageId) => {
    setPage(next);
    try {
      window.history.replaceState(null, '', `#${next}`);
    } catch {
      // ignore
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  const openLightboxById = useCallback((id: string) => {
    const idx = ALL_SCREENSHOTS.findIndex((s) => s.id === id);
    setLightboxIdx(idx >= 0 ? idx : 0);
  }, []);

  return (
    <div className="min-h-screen transition-colors" style={{ background: 'var(--bg-page)', color: 'var(--fg-primary)' }}>
      <Navbar
        activePage={page}
        lang={lang}
        theme={theme}
        onNavigate={navigate}
        onToggleLang={() => setLang((p) => (p === 'en' ? 'zh' : 'en'))}
        onToggleTheme={() => setTheme((p) => (p === 'light' ? 'dark' : 'light'))}
      />

      <main>
        <AnimatePresence mode="wait">
          <motion.div
            key={page}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.24 }}
          >
            {page === 'overview' && (
              <OverviewPage
                lang={lang}
                theme={theme}
                onNavigate={navigate}
                onOpenLightbox={openLightboxById}
              />
            )}
            {page === 'zones' && <ZonesPage lang={lang} onOpenLightbox={openLightboxById} />}
            {page === 'lab' && <InteractiveLabPage lang={lang} />}
            {page === 'architecture' && <ArchitecturePage lang={lang} theme={theme} />}
          </motion.div>
        </AnimatePresence>
      </main>

      <Footer lang={lang} onNavigate={navigate} />

      <ScreenshotLightbox
        items={ALL_SCREENSHOTS}
        activeIndex={lightboxIdx}
        lang={lang}
        onClose={() => setLightboxIdx(null)}
        onChangeIndex={setLightboxIdx}
      />
    </div>
  );
}
