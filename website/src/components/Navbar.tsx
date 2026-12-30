import React from 'react';
import { motion } from 'motion/react';
import { Globe, Moon, Sun } from 'lucide-react';
import { GitHubIcon } from '@/components/GitHubIcon';
import { GITHUB_REPO_URL, NAV_ITEMS, type Lang, type PageId, type Theme } from '@/data/siteData';

interface NavbarProps {
  activePage: PageId;
  lang: Lang;
  theme: Theme;
  onNavigate: (page: PageId) => void;
  onToggleLang: () => void;
  onToggleTheme: () => void;
}

export function Navbar({
  activePage,
  lang,
  theme,
  onNavigate,
  onToggleLang,
  onToggleTheme,
}: NavbarProps) {
  return (
    <header
      className="sticky top-0 z-40 border-b backdrop-blur-xl transition-colors"
      style={{
        background: 'var(--bg-elevated)',
        borderColor: 'var(--border-hairline)',
      }}
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-8">
        {/* Brand mark */}
        <button
          type="button"
          onClick={() => onNavigate('overview')}
          className="group flex items-center gap-2.5 text-left"
        >
          <span
            className="flex h-9 w-9 items-center justify-center rounded-xl border transition-transform duration-200 group-hover:scale-105"
            style={{
              background: '#0d1b2a',
              borderColor: 'var(--border-strong)',
            }}
          >
            <svg viewBox="0 0 36 36" className="h-5 w-5" fill="none" aria-hidden="true">
              <path
                d="M7 25L14 11L21 20L29 9"
                stroke="#2dd4bf"
                strokeWidth="3.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="29" cy="9" r="3" fill="#f59e0b" />
            </svg>
          </span>
          <span className="flex shrink-0 flex-col leading-tight">
            <span className="whitespace-nowrap text-sm font-extrabold tracking-tight" style={{ color: 'var(--fg-primary)' }}>
              Serendipity OS
            </span>
            <span className="font-mono-tech hidden whitespace-nowrap text-[10px] font-medium uppercase tracking-widest sm:inline" style={{ color: 'var(--fg-muted)' }}>
              AGPL-3.0 · PIT QUANT OS
            </span>
          </span>
        </button>

        {/* 4-Page Spring Pill Navigation */}
        <nav
          aria-label="Primary"
          className="hidden items-center gap-1 rounded-full border p-1 md:flex"
          style={{
            background: 'var(--bg-subtle)',
            borderColor: 'var(--border-hairline)',
          }}
        >
          {NAV_ITEMS.map((item) => {
            const isActive = item.id === activePage;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                className="relative whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition-colors"
                style={{
                  color: isActive ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                }}
              >
                {isActive && (
                  <motion.span
                    layoutId="nav-active-pill"
                    transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-full"
                    style={{ background: 'var(--ink-badge)' }}
                  />
                )}
                <span className="relative z-10">{item.label[lang]}</span>
              </button>
            );
          })}
        </nav>

        {/* Right Controls */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleLang}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-xs font-semibold transition hover:opacity-85"
            style={{
              background: 'var(--bg-paper)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
            }}
            aria-label="Switch language"
          >
            <Globe size={13} style={{ color: 'var(--accent)' }} />
            <span>{lang === 'en' ? '中文' : 'EN'}</span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            className="inline-flex h-8 w-8 items-center justify-center rounded-full border transition hover:opacity-85"
            style={{
              background: 'var(--bg-paper)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
            }}
            aria-label="Toggle color theme"
          >
            {theme === 'light' ? <Moon size={14} /> : <Sun size={14} />}
          </button>

          <a
            href={GITHUB_REPO_URL}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold transition hover:opacity-90"
            style={{
              background: 'var(--ink-badge)',
              color: 'var(--ink-badge-fg)',
            }}
          >
            <GitHubIcon size={14} />
            <span className="hidden sm:inline">GitHub</span>
          </a>
        </div>
      </div>

      {/* Mobile compact 4-tab bar */}
      <div
        className="flex items-center justify-around border-t px-2 py-1.5 md:hidden"
        style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-paper)' }}
      >
        {NAV_ITEMS.map((item) => {
          const isActive = item.id === activePage;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className="rounded-full px-3 py-1 text-xs font-semibold transition"
              style={{
                background: isActive ? 'var(--ink-badge)' : 'transparent',
                color: isActive ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
              }}
            >
              {item.short[lang]}
            </button>
          );
        })}
      </div>
    </header>
  );
}
