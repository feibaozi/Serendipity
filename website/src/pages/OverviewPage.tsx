import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  ArrowRight,
  CheckCircle2,
  Expand,
  FlaskConical,
  Layers,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react';
import { GitHubIcon } from '@/components/GitHubIcon';
import CipherReveal from '@/components/cipher-reveal';
import InstrumentDial from '@/components/instrument-dial';
import { KnowledgeConstellation3D } from '@/components/KnowledgeConstellation3D';
import { SpotlightCard } from '@/components/SpotlightCard';
import {
  ALL_SCREENSHOTS,
  CORE_PRINCIPLES,
  GITHUB_ACTIONS_URL,
  GITHUB_REPO_URL,
  ZONES_DETAILED,
  type Lang,
  type PageId,
  type Theme,
} from '@/data/siteData';

interface OverviewPageProps {
  lang: Lang;
  theme: Theme;
  onNavigate: (page: PageId) => void;
  onOpenLightbox: (screenshotId: string) => void;
}

const HERO_TABS = [
  { id: '01-cockpit-hero', code: '01', label: { en: 'Today Cockpit', zh: '01 今日驾驶舱' } },
  { id: '02-pro-kline-terminal', code: '01+', label: { en: 'Multi-Pane K-Line', zh: '01 多副图终端' } },
  { id: '05-domain-mindmap-heatmap', code: '02', label: { en: 'Industry Graph', zh: '02 产业图谱' } },
  { id: '06-news-inbox-propagation', code: '03', label: { en: 'News Inbox', zh: '03 新闻情报' } },
  { id: '09-investment-validation', code: '04', label: { en: 'Investment Validation', zh: '04 投资检验' } },
  { id: '11-quant-backtest-regimes', code: '05', label: { en: '10Y Quant Lab', zh: '05 量化工作坊' } },
  { id: '13a-global-ref-glassbox', code: '06', label: { en: 'External Ref', zh: '06 外部参考' } },
];

export function OverviewPage({ lang, theme, onNavigate, onOpenLightbox }: OverviewPageProps) {
  const [activeShotId, setActiveShotId] = useState<string>(HERO_TABS[0].id);
  const activeShot = useMemo(
    () => ALL_SCREENSHOTS.find((s) => s.id === activeShotId) ?? ALL_SCREENSHOTS[0],
    [activeShotId],
  );

  return (
    <div>
      {/* HERO SECTION with WebGL 3D Industry-Chain Constellation */}
      <section className="editorial-grid-bg relative overflow-hidden border-b pb-20 pt-14 sm:pt-20" style={{ borderColor: 'var(--border-hairline)' }}>
        <KnowledgeConstellation3D
          theme={theme}
          className="absolute inset-0 z-0 opacity-95"
        />

        {/* Soft vignette for razor-sharp text legibility */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-[1]"
          style={{
            background:
              theme === 'light'
                ? 'radial-gradient(ellipse 75% 58% at 50% 24%, rgba(247,246,242,0.82) 0%, rgba(247,246,242,0.48) 55%, rgba(247,246,242,0.92) 100%)'
                : 'radial-gradient(ellipse 75% 58% at 50% 24%, rgba(7,11,18,0.72) 0%, rgba(7,11,18,0.45) 55%, rgba(7,11,18,0.92) 100%)',
          }}
        />

        <div className="relative z-10 mx-auto max-w-7xl px-5 sm:px-8">
          <div className="mx-auto max-w-4xl text-center">
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45 }}
              className="mb-6 inline-flex flex-wrap items-center justify-center gap-2 rounded-full border px-4 py-1.5 text-xs shadow-sm backdrop-blur-md"
              style={{
                background: 'var(--bg-elevated)',
                borderColor: 'var(--border-strong)',
              }}
            >
              <Sparkles size={13} style={{ color: 'var(--accent)' }} />
              <CipherReveal
                key={`hero-eyebrow-${lang}`}
                as="span"
                text={
                  lang === 'en'
                    ? 'OPEN-SOURCE AGPL-3.0 · 397 APIS · 10-YEAR PIT QUANT LAKE'
                    : '开源 AGPL-3.0 · 397 活跃路由 · 10 年全 A 股 PIT 量化湖'
                }
                fontSize={11}
                fontWeight={700}
                color="var(--accent)"
                scrambleColor="var(--amber)"
                trigger="mount"
                duration={0.9}
                hover="trail"
              />
              <a
                href={GITHUB_ACTIONS_URL}
                target="_blank"
                rel="noreferrer"
                className="font-mono-tech inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                CI PASSING
              </a>
            </motion.div>

            <motion.h1
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.05 }}
              className="font-editorial text-5xl font-normal tracking-tight sm:text-6xl lg:text-7xl"
              style={{ lineHeight: 1.06, color: 'var(--fg-primary)' }}
            >
              {lang === 'en' ? (
                <>
                  Glass-Box Precision for{' '}
                  <span className="italic" style={{ color: 'var(--accent)' }}>
                    A-Share Research
                  </span>{' '}
                  &amp; Quant.
                </>
              ) : (
                <>
                  面向 A 股的{' '}
                  <span style={{ color: 'var(--accent)' }}>玻璃箱透明</span> 投研与量化操作系统
                </>
              )}
            </motion.h1>

            <motion.p
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.12 }}
              className="mx-auto mt-6 max-w-3xl text-base leading-relaxed sm:text-lg"
              style={{ color: 'var(--fg-secondary)' }}
            >
              {lang === 'en'
                ? 'Serendipity OS unifies 6 cognitive research zones — Market Cockpit, rev=4+ Industry Knowledge Graph, 0-LLM 4-Bucket News Intelligence, Multi-Grid Stock Verification & Investment Validation, a 10-Year Point-in-Time Quant Studio, and Glass-Box External Reference — with zero default paid LLM spend.'
                : '将六大认知战区——盘面总控、rev=4+ 产业链知识图谱、0-LLM 四桶新闻情报、多宫格个股尽调与主观投资检验、10 年点时量化工作坊、玻璃箱外部参考——收束为一套可审计、无未来函数、默认 0 付费 LLM 调用的开源本地操作系统。'}
            </motion.p>

            {/* Primary CTA Row */}
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.18 }}
              className="mt-8 flex flex-wrap items-center justify-center gap-3"
            >
              <motion.button
                type="button"
                whileHover={{ y: -2 }}
                whileTap={{ scale: 0.98 }}
                onClick={() => onNavigate('lab')}
                className="inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-semibold shadow-lg transition hover:opacity-95"
                style={{
                  background: 'var(--ink-badge)',
                  color: 'var(--ink-badge-fg)',
                }}
              >
                <FlaskConical size={15} />
                <span>{lang === 'en' ? 'Launch Interactive Lab' : '进入交互实验室'}</span>
                <ArrowRight size={15} />
              </motion.button>

              <motion.button
                type="button"
                whileHover={{ y: -2 }}
                whileTap={{ scale: 0.98 }}
                onClick={() => onNavigate('zones')}
                className="inline-flex h-11 items-center gap-2 rounded-full border px-6 text-sm font-semibold backdrop-blur-md transition hover:opacity-90"
                style={{
                  background: 'var(--bg-elevated)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--fg-primary)',
                }}
              >
                <Layers size={15} style={{ color: 'var(--accent)' }} />
                <span>{lang === 'en' ? 'Explore 6 Zones & 14 Screens' : '浏览六大战区与 14 张实景'}</span>
              </motion.button>

              <motion.a
                href={GITHUB_REPO_URL}
                target="_blank"
                rel="noreferrer"
                whileHover={{ y: -2 }}
                whileTap={{ scale: 0.98 }}
                className="inline-flex h-11 items-center gap-2 rounded-full border px-5 text-sm font-semibold backdrop-blur-md transition hover:opacity-90"
                style={{
                  background: 'var(--bg-elevated)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--fg-primary)',
                }}
              >
                <GitHubIcon size={15} />
                <span>{lang === 'en' ? 'Source on GitHub' : 'GitHub 源码'}</span>
              </motion.a>
            </motion.div>

            {/* Quick Verification Badges */}
            <div
              className="mt-6 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-xs font-medium"
              style={{ color: 'var(--fg-muted)' }}
            >
              {(lang === 'en'
                ? [
                    'Zero Look-Ahead PIT Lake (2017–2026)',
                    'Facts ≠ LLM Narrative (ADR-05)',
                    'DPAPI Vault · HTTP 403 Confirm Gate',
                    '100% Local-First · Clipboard-Only Obsidian',
                  ]
                : [
                    '10 年零前视 PIT 湖 (2017–2026)',
                    '事实与文本推演严格隔离 (ADR-05)',
                    'DPAPI 加密凭证 · 403 确认门禁',
                    '全本地主权 · Obsidian 纯剪贴板零写盘',
                  ]
              ).map((item) => (
                <span key={item} className="inline-flex items-center gap-1.5">
                  <CheckCircle2 size={13} style={{ color: 'var(--accent)' }} />
                  {item}
                </span>
              ))}
            </div>
          </div>

          {/* Interactive 7-Screen Flagship Terminal Frame */}
          <motion.div
            initial={{ opacity: 0, y: 26 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.65, delay: 0.24 }}
            className="device-frame mx-auto mt-12 max-w-6xl overflow-hidden rounded-2xl"
          >
            {/* Window Chrome + Spring Switcher */}
            <div
              className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" />
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
                <span className="font-mono-tech ml-2 hidden text-[11px] font-medium sm:inline" style={{ color: 'var(--fg-muted)' }}>
                  127.0.0.1:5173 · {activeShot.zoneCode}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1">
                {HERO_TABS.map((tab) => {
                  const isActive = tab.id === activeShotId;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveShotId(tab.id)}
                      className="relative rounded-full px-3 py-1 text-xs font-semibold transition-colors"
                      style={{
                        color: isActive ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                      }}
                    >
                      {isActive && (
                        <motion.span
                          layoutId="hero-shot-pill"
                          transition={{ type: 'spring', stiffness: 360, damping: 30 }}
                          className="absolute inset-0 rounded-full"
                          style={{ background: 'var(--ink-badge)' }}
                        />
                      )}
                      <span className="relative z-10">{tab.label[lang]}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Live Screenshot Stage */}
            <div
              className="group relative cursor-zoom-in overflow-hidden bg-[#f1f5f9]"
              onClick={() => onOpenLightbox(activeShot.id)}
            >
              <AnimatePresence mode="wait">
                <motion.img
                  key={activeShot.id}
                  src={activeShot.src}
                  alt={activeShot.title[lang]}
                  initial={{ opacity: 0.25, scale: 1.01 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0.25 }}
                  transition={{ duration: 0.28 }}
                  className="block aspect-[16/10] w-full object-cover object-top"
                />
              </AnimatePresence>
              <div className="pointer-events-none absolute right-4 top-4 inline-flex items-center gap-1.5 rounded-full bg-slate-900/80 px-3 py-1.5 text-xs font-semibold text-white opacity-0 backdrop-blur-md transition-opacity group-hover:opacity-100">
                <Expand size={13} />
                <span>{lang === 'en' ? 'Click to inspect fullscreen' : '点击全屏无损放大'}</span>
              </div>
            </div>

            {/* Caption Strip */}
            <div
              className="flex flex-wrap items-center justify-between gap-3 border-t px-5 py-3.5"
              style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-paper)' }}
            >
              <div className="min-w-0 flex-1">
                <div className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                  {activeShot.title[lang]}
                </div>
                <p className="mt-0.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {activeShot.caption[lang]}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('zones')}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition hover:opacity-85"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--accent)' }}
              >
                <span>{lang === 'en' ? 'All 14 Screens' : '查看全部 14 张实景'}</span>
                <ArrowRight size={13} />
              </button>
            </div>
          </motion.div>
        </div>
      </section>

      {/* PRECISION TELEMETRY INSTRUMENT DIALS */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'VERIFIED ENGINEERING BASELINE' : '经实测核验的工程规模基线'}
            </div>
            <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en'
                ? 'Measured in contracts, not marketing slogans.'
                : '每一项指标，都有测试与契约可查证。'}
            </h2>
          </div>
          <span className="font-mono-tech text-xs" style={{ color: 'var(--fg-muted)' }}>
            {lang === 'en'
              ? 'Main bundle 406.22 kB < 500 KB · 0 ": any" · Sealed Multi-Agent = 0'
              : '首屏主包 406.22 kB < 500 KB · 0 ": any" · 封存多 Agent = 0'}
          </span>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              value: 397,
              max: 420,
              label: lang === 'en' ? 'Active /api/v2 Routes' : '活跃 /api/v2 路由',
              sub: lang === 'en' ? '25 modules · quant=102' : '25 活跃模块 · 量化 102',
              unit: '',
              color: '#0d7a72',
            },
            {
              value: 343,
              max: 350,
              label: lang === 'en' ? 'CI Core Offline Tests' : '云端 CI 离线核心单测',
              sub: lang === 'en' ? '0 LLM · 0 external network' : '0 LLM · 0 外部网络依赖',
              unit: '',
              color: '#0284c7',
            },
            {
              value: 10,
              max: 10,
              label: lang === 'en' ? 'Years PIT Parquet Lake' : '年全 A 股 PIT 列式湖',
              sub: lang === 'en' ? '2017–2026 · 100 columns' : '2017–2026 · 100 维特征列',
              unit: 'Y',
              color: '#7c3aed',
            },
            {
              value: 26,
              max: 30,
              label: lang === 'en' ? 'Built-In PIT Factors' : '开箱即用 PIT 因子',
              sub: lang === 'en' ? '8 styles + 6 proprietary + 12' : '8 风格 + 6 独门 + 12 经典',
              unit: '',
              color: '#b45309',
            },
          ].map((m) => (
            <SpotlightCard key={m.label} className="p-5">
              <div className="flex flex-col items-center text-center">
                <InstrumentDial
                  stats={[
                    {
                      label: m.label,
                      value: m.value,
                      min: 0,
                      max: m.max,
                      unit: m.unit,
                    },
                  ]}
                  variant="gauge"
                  hand={false}
                  size={172}
                  theme={theme}
                  accentColor={m.color}
                  trackColor={theme === 'light' ? 'rgba(13,27,42,0.12)' : 'rgba(148,163,184,0.18)'}
                  textColor={theme === 'light' ? '#0d1b2a' : '#f1f5f9'}
                  replayOnClick
                />
                <div className="font-mono-tech mt-2 text-xs font-medium" style={{ color: 'var(--fg-muted)' }}>
                  {m.sub}
                </div>
              </div>
            </SpotlightCard>
          ))}
        </div>
      </section>

      {/* FIVE ARCHITECTURAL PRINCIPLES */}
      <section className="border-y py-16" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <div className="max-w-3xl">
            <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'DESIGN CONSTITUTION (ADR-01 — ADR-22)' : '五条不可妥协的工程宪法'}
            </div>
            <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en'
                ? 'Built to cure the five structural failures of retail & AI research.'
                : '直击个人与 AI 投研反复踩坑的五个结构性死结。'}
            </h2>
          </div>

          <div className="mt-10 grid gap-5 md:grid-cols-6">
            {CORE_PRINCIPLES.map((item, idx) => (
              <SpotlightCard
                key={item.adr}
                className={`p-6 ${idx < 2 ? 'md:col-span-3' : 'md:col-span-2'}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="font-mono-tech rounded-md px-2.5 py-1 text-[11px] font-bold"
                    style={{ background: `${item.accent}18`, color: item.accent }}
                  >
                    {item.adr}
                  </span>
                  <ShieldCheck size={16} style={{ color: item.accent }} />
                </div>
                <h3 className="mt-4 text-lg font-bold tracking-tight" style={{ color: 'var(--fg-primary)' }}>
                  {item.title[lang]}
                </h3>
                <p className="mt-2.5 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {item.summary[lang]}
                </p>
                <div
                  className="font-mono-tech mt-4 inline-block rounded-lg border px-2.5 py-1 text-[11px] font-semibold"
                  style={{ borderColor: 'var(--border-hairline)', color: 'var(--fg-muted)', background: 'var(--bg-subtle)' }}
                >
                  {item.proof[lang]}
                </div>
              </SpotlightCard>
            ))}
          </div>
        </div>
      </section>

      {/* DAILY EOD RITUAL BESPOKE SVG */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-2xl">
            <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'REPEATABLE END-OF-DAY WORKFLOW' : '固定可复用的盘后闭环动线'}
            </div>
            <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en'
                ? 'From EOD facts to verified hypotheses & Obsidian cards.'
                : '从盘后 5 步同步到量化验证与 Obsidian 知识沉淀。'}
            </h2>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('architecture')}
            className="inline-flex items-center gap-1.5 text-sm font-semibold transition hover:underline"
            style={{ color: 'var(--accent)' }}
          >
            <span>{lang === 'en' ? 'Inspect 5-Layer Architecture' : '查看五层数据架构'}</span>
            <ArrowRight size={15} />
          </button>
        </div>

        <div className="device-frame overflow-hidden rounded-2xl p-3 sm:p-5">
          <img
            src={lang === 'en' ? './diagrams/daily-ritual-en.svg' : './diagrams/daily-ritual-zh.svg'}
            alt={lang === 'en' ? 'Daily End-of-Day Investment Research Ritual' : '日常盘后投研闭环'}
            className="w-full rounded-xl"
          />
        </div>
      </section>

      {/* THREE DEEP-DIVE DOORWAYS */}
      <section className="mx-auto max-w-7xl px-5 pb-8 sm:px-8">
        <div className="grid gap-5 md:grid-cols-3">
          {[
            {
              page: 'zones' as PageId,
              icon: Layers,
              tag: lang === 'en' ? '01 · PRODUCT PANORAMA' : '01 · 产品全景',
              title: lang === 'en' ? '6 Cognitive Zones & 14 Real Screens' : '六大认知战区与 14 张高清实景',
              desc:
                lang === 'en'
                  ? 'Walk through every single module — from RRG sector rotation and SVG mindmaps to 2×2 synced K-line grids and 10Y PIT Quant Studio.'
                  : '逐一拆解六大战区与三大专业工具，支持全屏无损灯箱逐帧检视 14 张真实数据实拍界面。',
            },
            {
              page: 'lab' as PageId,
              icon: FlaskConical,
              tag: lang === 'en' ? '02 · HANDS-ON PLAYGROUND' : '02 · 交互实验室',
              title: lang === 'en' ? '3 Live Zero-Backend Sandboxes' : '三大零后端可把玩交互沙箱',
              desc:
                lang === 'en'
                  ? 'Simulate rev=4 graph propagation, stress-test strategies across 10-year A-share regimes, and drag sliders in the ADR-22 Glass-Box calculator.'
                  : '亲手切换新闻催化看 rev=4 传导、切换 10 年历史剧本测策略防过拟合，并用滑块实时验算玻璃箱公式。',
            },
            {
              page: 'architecture' as PageId,
              icon: Terminal,
              tag: lang === 'en' ? '03 · ENGINEERING & DEPLOY' : '03 · 架构与上手',
              title: lang === 'en' ? '5-Layer Topology & 3-Step Start' : '五层数据拓扑与 3 步快速启动',
              desc:
                lang === 'en'
                  ? 'Explore the 397-route breakdown, 11 filterable ADRs, Obsidian clipboard companion, and zero-data vs full-database setup guides.'
                  : '查看 397 路由分布、核心 ADR 宪法索引、Obsidian 单向协同，以及零数据快跑与本地库双轨部署指南。',
            },
          ].map((card) => {
            const Icon = card.icon;
            return (
              <SpotlightCard
                key={card.page}
                onClick={() => onNavigate(card.page)}
                className="flex flex-col justify-between p-6"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech text-[11px] font-bold tracking-wider" style={{ color: 'var(--accent)' }}>
                      {card.tag}
                    </span>
                    <Icon size={18} style={{ color: 'var(--accent)' }} />
                  </div>
                  <h3 className="mt-3 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
                    {card.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                    {card.desc}
                  </p>
                </div>
                <div className="mt-5 inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--accent)' }}>
                  <span>{lang === 'en' ? 'Open section' : '进入专页'}</span>
                  <ArrowRight size={14} />
                </div>
              </SpotlightCard>
            );
          })}
        </div>
      </section>

      {/* Subtle summary count footer line */}
      <div className="mx-auto max-w-7xl px-5 pt-4 text-center text-xs sm:px-8" style={{ color: 'var(--fg-muted)' }}>
        {lang === 'en'
          ? `${ZONES_DETAILED.length} architectural workspaces documented · ${ALL_SCREENSHOTS.length} high-resolution Light-theme captures`
          : `已完整收录 ${ZONES_DETAILED.length} 组核心工作区（6 战区 + 3 工具）与 ${ALL_SCREENSHOTS.length} 张高清浅色实景`}
      </div>
    </div>
  );
}
