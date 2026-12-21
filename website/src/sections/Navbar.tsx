import React from 'react';
import { Languages, Moon, Sun, Terminal } from 'lucide-react';
import type { Lang, Theme } from '@/data/content';

interface NavbarProps {
  lang: Lang;
  theme: Theme;
  onToggleLang: () => void;
  onToggleTheme: () => void;
}

export function Navbar({ lang, theme, onToggleLang, onToggleTheme }: NavbarProps) {
  const navItems =
    lang === 'zh'
      ? [
          { href: '#zones', label: '五大战区' },
          { href: '#sandbox', label: '图谱×量化沙箱' },
          { href: '#architecture', label: '硬核底座' },
          { href: '#quickstart', label: '快速上手' },
        ]
      : [
          { href: '#zones', label: '5 Zones' },
          { href: '#sandbox', label: 'Live Sandbox' },
          { href: '#architecture', label: 'Architecture' },
          { href: '#quickstart', label: 'Quick Start' },
        ];

  return (
    <header
      className="sticky top-0 z-40 border-b backdrop-blur-xl"
      style={{
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-5 sm:px-8">
        <a
          href="#top"
          className="flex items-center gap-2.5 text-sm font-extrabold tracking-tight"
          style={{ color: 'var(--fg-primary)' }}
        >
          <span
            className="grid h-8 w-8 place-items-center rounded-xl text-xs font-black text-white shadow-md"
            style={{ background: 'linear-gradient(135deg, #14b8a6, #0284c7)' }}
          >
            OS
          </span>
          <span className="text-base">Serendipity OS</span>
          <span
            className="hidden rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold sm:inline-block"
            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
          >
            v3.0
          </span>
        </a>

        <nav className="hidden items-center gap-6 md:flex" aria-label="Primary navigation">
          {navItems.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="text-xs font-semibold transition-opacity hover:opacity-100"
              style={{ color: 'var(--fg-secondary)' }}
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleLang}
            data-testid="website-lang-toggle"
            aria-label={lang === 'zh' ? 'Switch to English' : '切换为简体中文'}
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition hover:opacity-90"
            style={{
              background: 'var(--bg-subtle)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          >
            <Languages size={13} style={{ color: 'var(--accent)' }} />
            <span>{lang === 'zh' ? 'EN' : '中文'}</span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            data-testid="website-theme-toggle"
            aria-label={theme === 'light' ? 'Switch to Dark Mode' : 'Switch to Light Mode'}
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border transition hover:opacity-90"
            style={{
              background: 'var(--bg-subtle)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          >
            {theme === 'light' ? <Moon size={14} /> : <Sun size={14} />}
          </button>

          <a
            href="#quickstart"
            className="hidden h-8 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold text-white shadow-sm transition hover:brightness-110 sm:inline-flex"
            style={{ background: 'linear-gradient(135deg, #0d9488, #0284c7)' }}
          >
            <Terminal size={13} />
            <span>{lang === 'zh' ? '本地启动' : 'Deploy Locally'}</span>
          </a>
        </div>
      </div>
    </header>
  );
}
