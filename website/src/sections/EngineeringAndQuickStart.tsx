import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { BookOpen, Check, Copy, FileCode2, ShieldAlert, ShieldCheck } from 'lucide-react';
import CipherReveal from '@/components/cipher-reveal';
import InstrumentDial, { type DialStat } from '@/components/instrument-dial';
import TerminalReplay, { type TerminalStep } from '@/components/terminal-replay';
import { BENTO_SPECS, NOT_LIST, RITUAL_STEPS, type Lang, type Theme } from '@/data/content';

interface EngineeringAndQuickStartProps {
  lang: Lang;
  theme: Theme;
  onToggleLang: () => void;
  onToggleTheme: () => void;
}

export function EngineeringAndQuickStart({
  lang,
  theme,
  onToggleLang,
  onToggleTheme,
}: EngineeringAndQuickStartProps) {
  const [copied, setCopied] = useState(false);

  const quickStartCmd = `Copy-Item .env.example .env\npip install -r requirements.txt\ncd v2/frontend; npm ci; cd ../..\n.\\start_v2.ps1`;

  const instrumentStats = useMemo<DialStat[]>(
    () => [
      {
        label: lang === 'zh' ? '全 A 股 PIT 标的' : 'PIT A-SHARES',
        value: 5781,
        min: 0,
        max: 6000,
        decimals: 0,
      },
      {
        label: lang === 'zh' ? '活跃 API 路由' : 'ACTIVE ROUTES',
        value: 329,
        min: 0,
        max: 400,
        decimals: 0,
      },
      {
        label: lang === 'zh' ? '核心自动化回归' : 'CORE TESTS',
        value: 222,
        min: 0,
        max: 250,
        decimals: 0,
      },
      {
        label: lang === 'zh' ? '静动分离手册' : 'HANDBOOK DOCS',
        value: 35,
        min: 0,
        max: 40,
        decimals: 0,
      },
    ],
    [lang],
  );

  const terminalScript = useMemo<TerminalStep[]>(
    () => [
      { type: 'command', text: '.\\start_v2.ps1 -CheckOnly' },
      {
        type: 'output',
        lines: [
          '[Serendipity V2] Python  : C:\\veighna_studio\\python.exe',
          '[Serendipity V2] .env    : found (will pass --env-file ../../.env)',
          '[Serendipity V2] Dual DB : qdc_market.sqlite (?mode=ro) + serendipity_app.sqlite',
          '[Serendipity V2] PIT Lake: quant_lake/pit_panels (2022–2026 · 5,781 A-shares)',
        ],
      },
      { type: 'pause', duration: 600 },
      { type: 'command', text: '.\\start_v2.ps1' },
      {
        type: 'spinner',
        text: 'Starting FastAPI (:8703) & Vite SPA (:5173)...',
        duration: 1100,
        done: 'Serendipity OS online -> http://127.0.0.1:5173 (llm_calls=0, scheduler=off)',
        status: 'success',
      },
      { type: 'pause', duration: 2400 },
    ],
    [],
  );

  const handleCopy = () => {
    navigator.clipboard?.writeText(quickStartCmd).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    });
  };

  return (
    <>
      {/* Section 5: 15-Minute Daily Ritual */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <CipherReveal
            key={`ritual-eyebrow-${lang}`}
            as="span"
            text="DAILY RESEARCH RITUAL"
            fontSize={12}
            fontWeight={800}
            letterSpacing="0.14em"
            color="var(--accent)"
            scrambleColor="#0284c7"
            trigger="view"
            hover="trail"
          />
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
            {lang === 'zh' ? '每天盘后 15 分钟，固定四步闭环' : 'A Repeatable 15-Minute Post-Close Ritual'}
          </h2>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'zh'
              ? '系统很厚重，但日常使用极轻：按固定动线推进，告别信息焦虑与盲目盯盘。'
              : 'Deep underneath, lightweight in daily use — follow four disciplined steps instead of endless tab-hopping.'}
          </p>
        </div>

        <div className="mt-10 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {RITUAL_STEPS.map((item, idx) => (
            <motion.div
              key={item.step}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.45, delay: idx * 0.08 }}
              whileHover={{ y: -4 }}
              className="glass-panel relative flex flex-col justify-between rounded-2xl p-5 transition-shadow hover:shadow-xl"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span
                    className="grid h-8 w-8 place-items-center rounded-xl font-mono text-xs font-black text-white shadow-sm"
                    style={{ background: 'linear-gradient(135deg, #0d9488, #0284c7)' }}
                  >
                    {item.step}
                  </span>
                  <span
                    className="rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold"
                    style={{ background: 'var(--bg-subtle)', color: 'var(--fg-muted)' }}
                  >
                    {item.time[lang]}
                  </span>
                </div>
                <h3 className="mt-4 text-sm font-extrabold">{item.title[lang]}</h3>
                <p className="mt-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {item.desc[lang]}
                </p>
              </div>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Section 6: Hardcore Engineering Instrument Dials + Bento Grid */}
      <section id="architecture" className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <CipherReveal
            key={`arch-eyebrow-${lang}`}
            as="span"
            text="ENGINEERING DEPTH & GUARDRAILS"
            fontSize={12}
            fontWeight={800}
            letterSpacing="0.14em"
            color="var(--accent)"
            scrambleColor="#0284c7"
            trigger="view"
            hover="trail"
          />
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
            {lang === 'zh' ? '经得起审视的底层工程底座' : 'Institutional-Grade Architecture, Local-First'}
          </h2>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'zh'
              ? '每一条指标都对应仓库中真实可验证的表结构、路由、测试与架构决议录（ADR）。点击仪表盘可重放机械指针扫描动效。'
              : 'Every number reflects verified schemas, active routes, automated core tests, and ADRs. Click any dial to replay the mechanical sweep.'}
          </p>
        </div>

        {/* React Bits InstrumentDial — Mechanical hairline gauges */}
        <div
          className="glass-panel mt-8 overflow-x-auto rounded-3xl px-6 py-7"
          data-testid="website-instrument-dials"
        >
          <div className="flex justify-center">
            <InstrumentDial
              key={`dials-${lang}-${theme}`}
              stats={instrumentStats}
              variant="gauge"
              theme={theme === 'dark' ? 'dark' : 'light'}
              accentColor={theme === 'dark' ? '#2dd4bf' : '#0d9488'}
              size={185}
              gap={34}
              duration={1.35}
              bounce={0.22}
              live={false}
              replayOnClick
            />
          </div>
        </div>

        <div className="mt-6 grid gap-5 lg:grid-cols-3">
          {BENTO_SPECS.map((card, idx) => (
            <motion.div
              key={card.metric}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.45, delay: idx * 0.05 }}
              whileHover={{ y: -4 }}
              className={`glass-panel flex flex-col justify-between rounded-2xl p-6 transition-shadow hover:shadow-xl ${card.span}`}
            >
              <div className="flex items-baseline justify-between gap-2">
                <div className="font-mono text-3xl font-black tracking-tight tabular-nums" style={{ color: card.accent }}>
                  {card.metric}
                </div>
                <span
                  className="rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold"
                  style={{ background: 'var(--bg-subtle)', color: 'var(--fg-muted)' }}
                >
                  {card.unit[lang]}
                </span>
              </div>
              <div className="mt-5">
                <h3 className="text-base font-extrabold">{card.title[lang]}</h3>
                <p className="mt-2 text-xs leading-relaxed sm:text-sm" style={{ color: 'var(--fg-secondary)' }}>
                  {card.desc[lang]}
                </p>
              </div>
            </motion.div>
          ))}
        </div>

        {/* Section 7: What Serendipity Is NOT (Trust & Honesty Manifesto) */}
        <div
          className="mt-10 rounded-2xl border p-6 sm:p-8"
          style={{
            background: 'var(--bg-solid)',
            borderColor: 'var(--border-strong)',
          }}
        >
          <div className="flex items-center gap-2 text-xs font-bold tracking-wider uppercase" style={{ color: 'var(--accent)' }}>
            <ShieldAlert size={15} />
            <span>{lang === 'zh' ? '透明边界声明 · WHAT SERENDIPITY IS NOT' : 'TRANSPARENCY BOUNDARIES · WHAT SERENDIPITY IS NOT'}</span>
          </div>
          <div className="mt-5 grid gap-6 md:grid-cols-3">
            {NOT_LIST.map((item) => (
              <div key={item.title.en}>
                <div className="text-sm font-extrabold">{item.title[lang]}</div>
                <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {item.desc[lang]}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Section 8: Quick Start with Live TerminalReplay */}
      <section id="quickstart" className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="grid items-center gap-8 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <CipherReveal
              key={`qs-eyebrow-${lang}`}
              as="span"
              text="QUICK START"
              fontSize={12}
              fontWeight={800}
              letterSpacing="0.14em"
              color="var(--accent)"
              scrambleColor="#0284c7"
              trigger="view"
              hover="trail"
            />
            <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
              {lang === 'zh' ? '3 步在本地启动你的投研终端' : 'Boot Your Local Research Terminal in 3 Steps'}
            </h2>
            <p className="mt-3 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
              {lang === 'zh'
                ? '全部数据、图谱与个人假设留在本地磁盘，复制环境变量模板后一条脚本同时拉起 FastAPI 后端与 React 工作台。'
                : 'Your databases, knowledge graphs, and research ledgers stay strictly local. Copy .env.example and boot both servers with one script.'}
            </p>

            <div className="mt-5 rounded-xl border p-4" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-subtle)' }}>
              <div className="flex items-center justify-between pb-2">
                <span className="font-mono text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                  PowerShell · Windows 10/11
                </span>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition"
                  style={{
                    background: 'var(--bg-solid)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  {copied ? <Check size={12} style={{ color: 'var(--accent)' }} /> : <Copy size={12} />}
                  <span>{copied ? (lang === 'zh' ? '已复制' : 'Copied') : lang === 'zh' ? '复制命令' : 'Copy'}</span>
                </button>
              </div>
              <pre className="overflow-x-auto font-mono text-xs leading-relaxed" style={{ color: 'var(--fg-primary)' }}>
                {quickStartCmd}
              </pre>
            </div>

            <div className="mt-5 grid grid-cols-2 gap-3">
              <div className="rounded-xl border p-3.5" style={{ background: 'var(--bg-elevated)', borderColor: 'var(--border-subtle)' }}>
                <BookOpen size={15} style={{ color: 'var(--accent)' }} />
                <div className="mt-2 text-xs font-bold">{lang === 'zh' ? '35 篇工程手册' : '35-Doc Handbook'}</div>
                <div className="mt-0.5 font-mono text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  v2/docs/handbook/00-README.md
                </div>
              </div>
              <div className="rounded-xl border p-3.5" style={{ background: 'var(--bg-elevated)', borderColor: 'var(--border-subtle)' }}>
                <FileCode2 size={15} style={{ color: 'var(--accent-2)' }} />
                <div className="mt-2 text-xs font-bold">{lang === 'zh' ? '开发者速查表' : 'Dev Quick Ref'}</div>
                <div className="mt-0.5 font-mono text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  v2/README.md
                </div>
              </div>
            </div>
          </div>

          <div className="lg:col-span-7">
            <TerminalReplay
              script={terminalScript}
              title="serendipity-v2 — PowerShell"
              prompt="PS>"
              directory="~/Serendipity"
              theme={theme === 'dark' ? 'dark' : 'light'}
              accentColor="#14b8a6"
              height={320}
              typingSpeed={34}
              loop
              copyable
              interactive
            />
          </div>
        </div>
      </section>

      {/* Section 9: Minimalist Footer */}
      <footer className="border-t py-10" style={{ borderColor: 'var(--border-subtle)' }}>
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-4 px-5 sm:flex-row sm:items-center sm:px-8">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-sm font-extrabold">
              <ShieldCheck size={16} style={{ color: 'var(--accent)' }} />
              <span>Serendipity OS</span>
              <span className="font-mono text-[11px] font-medium" style={{ color: 'var(--fg-muted)' }}>
                v3.0-serendipity-os
              </span>
            </div>
            <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'zh'
                ? '仅作个人投研辅助与量化验证工具，不构成投资建议，非自动实盘交易系统。'
                : 'Personal investment research & PIT quant workbench only. Not investment advice or an automated trading system.'}
            </p>
          </div>

          <div className="flex items-center gap-3 text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
            <button type="button" onClick={onToggleLang} className="cursor-pointer hover:underline">
              {lang === 'zh' ? 'English' : '简体中文'}
            </button>
            <span>·</span>
            <button type="button" onClick={onToggleTheme} className="cursor-pointer hover:underline">
              {theme === 'light' ? (lang === 'zh' ? '暗夜模式' : 'Dark Mode') : lang === 'zh' ? '浅色模式' : 'Light Mode'}
            </button>
            <span>·</span>
            <a href="#top" className="hover:underline">
              {lang === 'zh' ? '返回顶部 ↑' : 'Top ↑'}
            </a>
          </div>
        </div>
      </footer>
    </>
  );
}
