import React from 'react';
import { ArrowUpRight, ShieldCheck } from 'lucide-react';
import { GitHubIcon } from '@/components/GitHubIcon';
import {
  GITHUB_ACTIONS_URL,
  GITHUB_LICENSE_URL,
  GITHUB_REPO_URL,
  NAV_ITEMS,
  type Lang,
  type PageId,
} from '@/data/siteData';

interface FooterProps {
  lang: Lang;
  onNavigate: (page: PageId) => void;
}

export function Footer({ lang, onNavigate }: FooterProps) {
  return (
    <footer
      className="mt-20 border-t"
      style={{
        borderColor: 'var(--border-hairline)',
        background: 'var(--bg-subtle)',
      }}
    >
      <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8">
        <div className="grid gap-8 md:grid-cols-12">
          <div className="md:col-span-6">
            <div className="flex items-center gap-2.5">
              <span className="font-editorial text-2xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                Serendipity OS
              </span>
              <span
                className="font-mono-tech rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                AGPL-3.0
              </span>
            </div>
            <p className="mt-3 max-w-xl text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
              {lang === 'en'
                ? 'Open-source, glass-box personal investment research & point-in-time quantitative operating system. Connect your own local market data; research aid only — never an automated order-execution engine or investment advice.'
                : '开源、玻璃箱透明的个人投研与点时（PIT）量化操作系统。由用户自主接入本地数据，仅供投研辅助与历史复盘验证，非自动下单引擎，亦不构成任何投资建议。'}
            </p>
            <div className="mt-4 inline-flex items-center gap-2 text-xs font-medium" style={{ color: 'var(--fg-muted)' }}>
              <ShieldCheck size={14} style={{ color: 'var(--accent)' }} />
              <span>
                {lang === 'en'
                  ? 'Dual-Graph Knowledge · 4-Bucket News Triage · Air-Gapped Single-Agent Lab · Local Sovereignty'
                  : '双图谱知识架构 · 四桶新闻筛选 · 无网单 Agent 实验室 · 100% 本地数据主权'}
              </span>
            </div>
          </div>

          <div className="md:col-span-3">
            <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en' ? 'Navigation' : '站点导航'}
            </div>
            <ul className="mt-3 space-y-2 text-sm">
              {NAV_ITEMS.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => onNavigate(item.id)}
                    className="transition hover:underline"
                    style={{ color: 'var(--fg-secondary)' }}
                  >
                    {item.label[lang]}
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div className="md:col-span-3">
            <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en' ? 'Open Source' : '开源与验证'}
            </div>
            <ul className="mt-3 space-y-2 text-sm">
              <li>
                <a
                  href={GITHUB_REPO_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 transition hover:underline"
                  style={{ color: 'var(--fg-secondary)' }}
                >
                  <GitHubIcon size={14} />
                  <span>feibaozi/Serendipity</span>
                  <ArrowUpRight size={12} />
                </a>
              </li>
              <li>
                <a
                  href={GITHUB_ACTIONS_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 transition hover:underline"
                  style={{ color: 'var(--fg-secondary)' }}
                >
                  <span>{lang === 'en' ? 'GitHub Actions CI (Passing)' : 'GitHub Actions 云端 CI（全绿）'}</span>
                  <ArrowUpRight size={12} />
                </a>
              </li>
              <li>
                <a
                  href={GITHUB_LICENSE_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 transition hover:underline"
                  style={{ color: 'var(--fg-secondary)' }}
                >
                  <span>GNU AGPL-3.0 License</span>
                  <ArrowUpRight size={12} />
                </a>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </footer>
  );
}
