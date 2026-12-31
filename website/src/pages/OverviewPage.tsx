import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Expand,
  FlaskConical,
  GitBranch,
  Layers,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react';
import { GitHubIcon } from '@/components/GitHubIcon';
import CipherReveal from '@/components/cipher-reveal';
import { KnowledgeConstellation3D } from '@/components/KnowledgeConstellation3D';
import { SpotlightCard } from '@/components/SpotlightCard';
import {
  ALL_SCREENSHOTS,
  GITHUB_ACTIONS_URL,
  GITHUB_REPO_URL,
  PRODUCT_PRINCIPLES,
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
  { id: '01-cockpit-hero', label: { en: 'Market Cockpit', zh: '盘面驾驶舱' } },
  { id: '05-domain-mindmap-panoramic', label: { en: 'Industry Mindmap', zh: '产业链全貌' } },
  { id: '06b-news-pipeline-graph', label: { en: 'News Propagation', zh: '新闻图谱传导' } },
  { id: '03-multi-kline-grid', label: { en: 'Multi-Stock K-Line', zh: '多股联动看盘' } },
  { id: '11-quant-backtest-regimes', label: { en: 'Quant Regimes', zh: '量化剧本评测' } },
  { id: '14-single-agent-lab', label: { en: 'Single-Agent Lab', zh: '单 Agent 实验室' } },
];

export function OverviewPage({ lang, theme, onNavigate, onOpenLightbox }: OverviewPageProps) {
  const [activeShotId, setActiveShotId] = useState<string>(HERO_TABS[0].id);
  const activeShot = useMemo(
    () => ALL_SCREENSHOTS.find((s) => s.id === activeShotId) ?? ALL_SCREENSHOTS[0],
    [activeShotId],
  );

  return (
    <div>
      {/* ===================================================================== */}
      {/* STAGE 1: HERO + CRISP WIDE TERMINAL PREVIEW                           */}
      {/* ===================================================================== */}
      <section
        className="editorial-grid-bg relative overflow-hidden border-b pb-20 pt-14 sm:pt-20"
        style={{ borderColor: 'var(--border-hairline)' }}
      >
        <KnowledgeConstellation3D theme={theme} className="absolute inset-0 z-0 opacity-95" />

        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-[1]"
          style={{
            background:
              theme === 'light'
                ? 'radial-gradient(ellipse 76% 58% at 50% 24%, rgba(247,246,242,0.86) 0%, rgba(247,246,242,0.55) 55%, rgba(247,246,242,0.94) 100%)'
                : 'radial-gradient(ellipse 76% 58% at 50% 24%, rgba(7,11,18,0.78) 0%, rgba(7,11,18,0.50) 55%, rgba(7,11,18,0.94) 100%)',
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
                    ? 'OPEN-SOURCE AGPL-3.0 · LOCAL-FIRST INVESTMENT RESEARCH OS'
                    : '开源 AGPL-3.0 · 本地优先的玻璃箱投研与量化操作系统'
                }
                fontSize={11}
                fontWeight={700}
                color="var(--accent)"
                scrambleColor="var(--amber)"
                trigger="mount"
                duration={0.85}
                hover="none"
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
              style={{ lineHeight: 1.07, color: 'var(--fg-primary)' }}
            >
              {lang === 'en' ? (
                <>
                  Glass-Box Precision for{' '}
                  <span className="italic" style={{ color: 'var(--accent)' }}>
                    Investment Research
                  </span>{' '}
                  &amp; Quant.
                </>
              ) : (
                <>
                  面向深度研究者的{' '}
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
                ? 'Serendipity OS is an open-source research operating system — not a black-box stock picker. Connect your own local market data to unify market tracking, unlimited custom industry chains, noise-filtered news propagation, multi-grid equity verification, point-in-time quant testing, and an approval-gated Single-Agent Research Lab.'
                : 'Serendipity OS 是一套开源个人投研操作系统，而非黑箱选股工具。通过标准化只读接口自主接入你的本地行情与基本面数据，将盘面复盘、可无限扩展的双层产业链图谱、四桶降噪新闻传导、多股联动个股验证、点时量化工作坊与单 Agent 量化实验室融为一体。'}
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
                onClick={() => onNavigate('zones')}
                className="inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-semibold shadow-lg transition hover:opacity-95"
                style={{
                  background: 'var(--ink-badge)',
                  color: 'var(--ink-badge-fg)',
                }}
              >
                <Layers size={15} />
                <span>{lang === 'en' ? 'Explore Product Tour' : '进入模块深度漫游'}</span>
                <ArrowRight size={15} />
              </motion.button>

              <motion.button
                type="button"
                whileHover={{ y: -2 }}
                whileTap={{ scale: 0.98 }}
                onClick={() => onNavigate('lab')}
                className="inline-flex h-11 items-center gap-2 rounded-full border px-6 text-sm font-semibold backdrop-blur-md transition hover:opacity-90"
                style={{
                  background: 'var(--bg-elevated)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--fg-primary)',
                }}
              >
                <FlaskConical size={15} style={{ color: 'var(--accent)' }} />
                <span>{lang === 'en' ? 'Try Interactive Lab' : '体验交互实验室'}</span>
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

            {/* Clean Product Promises */}
            <div
              className="mt-6 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-xs font-medium"
              style={{ color: 'var(--fg-muted)' }}
            >
              {(lang === 'en'
                ? [
                    'Unlimited Custom Industry Chains',
                    'Bring Your Own Local Market Data',
                    'Facts & AI Narrative Strictly Decoupled',
                    'Human-Approved Air-Gapped Agent Lab',
                  ]
                : [
                    '支持按需注册无限产业链领域',
                    '预留标准接口自主接入本地数据',
                    '客观量化事实与 AI 推演物理隔离',
                    '人类审批 + 无网容器单 Agent 实验室',
                  ]
              ).map((item) => (
                <span key={item} className="inline-flex items-center gap-1.5">
                  <CheckCircle2 size={13} style={{ color: 'var(--accent)' }} />
                  {item}
                </span>
              ))}
            </div>
          </div>

          {/* Crisp 1680×1050 Product Preview Frame */}
          <motion.div
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.22 }}
            className="device-frame mx-auto mt-12 max-w-6xl overflow-hidden rounded-2xl"
          >
            <div
              className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" />
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
                <span className="font-mono-tech ml-2 hidden text-[11px] font-medium sm:inline" style={{ color: 'var(--fg-muted)' }}>
                  Serendipity OS · {activeShot.badge}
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
                      className="relative whitespace-nowrap rounded-full px-3 py-1 text-xs font-semibold transition-colors"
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

            <div
              className="group relative cursor-zoom-in overflow-hidden bg-[#f8fafc]"
              onClick={() => onOpenLightbox(activeShot.id)}
            >
              <AnimatePresence mode="wait">
                <motion.img
                  key={activeShot.id}
                  src={activeShot.src}
                  alt={activeShot.title[lang]}
                  initial={{ opacity: 0.35 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0.35 }}
                  transition={{ duration: 0.22 }}
                  className="block w-full h-auto"
                />
              </AnimatePresence>
              <div className="pointer-events-none absolute right-4 top-4 inline-flex items-center gap-1.5 rounded-full bg-slate-900/80 px-3 py-1.5 text-xs font-semibold text-white opacity-0 backdrop-blur-md transition-opacity group-hover:opacity-100">
                <Expand size={13} />
                <span>{lang === 'en' ? 'Click to inspect fullscreen' : '点击全屏无损查看'}</span>
              </div>
            </div>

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
                <span>{lang === 'en' ? 'Deep Dive All Modules' : '深入探索 7 大模块'}</span>
                <ArrowRight size={13} />
              </button>
            </div>
          </motion.div>
        </div>
      </section>

      {/* ===================================================================== */}
      {/* STAGE 2: CORE HIGHLIGHT 1 — DUAL-GRAPH × STANDARD OBJECTS × NEWS      */}
      {/* ===================================================================== */}
      <section className="mx-auto max-w-7xl px-5 py-18 sm:px-8">
        <div className="grid gap-8 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-8">
            <div className="inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-bold" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
              <GitBranch size={13} />
              <span>{lang === 'en' ? 'CORE ARCHITECTURE · 01' : '核心亮点一 · 双图谱与新闻筛选'}</span>
            </div>
            <h2 className="font-editorial mt-3 text-3xl sm:text-4xl lg:text-[42px]" style={{ lineHeight: 1.12, color: 'var(--fg-primary)' }}>
              {lang === 'en'
                ? 'Dual-Graph Knowledge Architecture & 4-Bucket News Filtering'
                : '双图谱知识架构、标准对象母画像与四桶新闻筛选'}
            </h2>
            <p className="mt-3 max-w-3xl text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
              {lang === 'en'
                ? 'Because Serendipity is an investment research OS rather than a stock screener, we separate your subjective industry chains from an objective Global Standard Object Graph. Every segment and company builds an immutable versioned profile once and is reused across unlimited domains — powering noise-filtered 4-bucket news triage and traceable causal propagation.'
                : '因为我们做的是深度投研工具而非简单选股器，系统将「你主观关注的产业链视角」与「客观唯一的全局标准对象底座」彻底解耦：每个环节与公司只沉淀一次不可变母画像与有向业务关系，跨任意新赛道自动复用；再结合四桶新闻降噪分拣，让真正重要的催化沿图谱精准传导。'}
            </p>
          </div>
          <div className="flex lg:col-span-4 lg:justify-end">
            <button
              type="button"
              onClick={() => onNavigate('zones')}
              className="inline-flex items-center gap-1.5 rounded-full border px-4 py-2 text-xs font-semibold transition hover:opacity-85"
              style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)', background: 'var(--bg-paper)' }}
            >
              <span>{lang === 'en' ? 'See Full Graph & News Walkthrough' : '查看产业链注册与新闻流水线详解'}</span>
              <ArrowRight size={13} style={{ color: 'var(--accent)' }} />
            </button>
          </div>
        </div>

        <div className="paper-card mt-8 overflow-hidden rounded-2xl p-3 sm:p-5">
          <img
            src={lang === 'en' ? './diagrams/dual-graph-architecture-en.svg' : './diagrams/dual-graph-architecture-zh.svg'}
            alt={lang === 'en' ? 'Dual-Graph Architecture and 4-Bucket News Triage' : '双图谱架构与四桶新闻筛选流程图'}
            className="block w-full h-auto rounded-xl"
          />
        </div>

        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {[
            {
              title: { en: '1. Unlimited Custom Domain Graphs', zh: '1. 领域研究图谱（无限扩展）' },
              body: {
                en: 'Register any industry theme via conversational wizard or market anomaly discovery, define upstream/downstream structure, and weight each company by real business purity.',
                zh: '按你的研究兴趣随时注册任意数量的新产业链，自定义上下游层级并为每家公司标注核心/部分/概念业务纯度。',
              },
            },
            {
              title: { en: '2. Canonical Standard Objects & Profiles', zh: '2. 全局标准对象与不可变母画像' },
              body: {
                en: 'Resolves duplicate concepts into one canonical entity, anchors listed equities, extracts versioned profiles & fact-only cards, and maps directional edges (demand pull, bottleneck, cost squeeze).',
                zh: '跨赛道消歧归并同一实体，锚定证券身份，沉淀带来源与时间戳的不可变母画像、纯事实简卡及有向业务关系边。',
              },
            },
            {
              title: { en: '3. 4-Bucket Triage Before AI Reading', zh: '3. 四桶降噪筛选与只读传导' },
              body: {
                en: 'Separates Direct Watchlist, Graph-Linked, Macro Context, and Background Noise before you hand-pick key catalysts for causal propagation — never polluting objective quant scores.',
                zh: '先把资讯分入直接持仓、图谱关联、宏观背景与噪声四桶，再由人工挑选重点新闻沿图推演因果，绝不篡改客观分。',
              },
            },
          ].map((c) => (
            <SpotlightCard key={c.title.en} className="p-5">
              <h3 className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                {c.title[lang]}
              </h3>
              <p className="mt-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {c.body[lang]}
              </p>
            </SpotlightCard>
          ))}
        </div>
      </section>

      {/* ===================================================================== */}
      {/* STAGE 3: CORE HIGHLIGHT 2 — SINGLE-AGENT RESEARCH LAB                 */}
      {/* ===================================================================== */}
      <section className="border-y py-18" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <div className="grid gap-8 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-8">
              <div className="inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-bold" style={{ background: 'rgba(79,70,229,0.12)', color: '#4f46e5' }}>
                <Bot size={13} />
                <span>{lang === 'en' ? 'CORE ARCHITECTURE · 02' : '核心亮点二 · 单 Agent 量化研究实验室'}</span>
              </div>
              <h2 className="font-editorial mt-3 text-3xl sm:text-4xl lg:text-[42px]" style={{ lineHeight: 1.12, color: 'var(--fg-primary)' }}>
                {lang === 'en'
                  ? 'Single-Agent Research Lab: Lowering the Barrier to Open-Ended Quant'
                  : '单 Agent 量化研究实验室：让开放式研究不再被编程门槛卡住'}
              </h2>
              <p className="mt-3 max-w-3xl text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
                {lang === 'en'
                  ? 'Turn any open-ended market hypothesis into reproducible Python research without sacrificing data privacy or rigor. One end-to-end agent inspects metadata, writes code, and tests on synthetic samples — then freezes a hashed plan for your explicit approval before executing inside a one-shot, air-gapped Docker container.'
                  : '当你脑海里冒出一个无法用固定页面验证的开放式想法（如极值反转、跨板块共振、资金背离），只需用自然语言发问：单个端到端 Agent 自主查目录、写代码并在合成样例中试跑，随后冻结研究计划交由你审批——只有获得你的明确批准，系统才会拉起一次性无网 Docker 容器用真实本地数据执行并交付图表结论。'}
              </p>
            </div>
            <div className="flex lg:col-span-4 lg:justify-end">
              <button
                type="button"
                onClick={() => onNavigate('zones')}
                className="inline-flex items-center gap-1.5 rounded-full border px-4 py-2 text-xs font-semibold transition hover:opacity-85"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)', background: 'var(--bg-paper)' }}
              >
                <span>{lang === 'en' ? 'Inspect Lab UI & Harness Details' : '查看实验室实景与底层 Harness 详解'}</span>
                <ArrowRight size={13} style={{ color: '#4f46e5' }} />
              </button>
            </div>
          </div>

          <div className="paper-card mt-8 overflow-hidden rounded-2xl p-3 sm:p-5">
            <img
              src={lang === 'en' ? './diagrams/single-agent-harness-en.svg' : './diagrams/single-agent-harness-zh.svg'}
              alt={lang === 'en' ? 'Single-Agent Research Lab Harness Architecture' : '单 Agent 量化研究实验室审批计算隔离架构'}
              className="block w-full h-auto rounded-xl"
            />
          </div>
        </div>
      </section>

      {/* ===================================================================== */}
      {/* STAGE 4: 4 PRODUCT VALUE PRINCIPLES (CLEAN, ZERO JARGON)              */}
      {/* ===================================================================== */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? 'DESIGN PHILOSOPHY' : '核心产品理念'}
          </div>
          <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en'
              ? 'Built for intellectual honesty, not black-box predictions.'
              : '为严谨求真的个人研究员而建，拒绝黑箱幻觉。'}
          </h2>
        </div>

        <div className="mt-8 grid gap-5 md:grid-cols-2">
          {PRODUCT_PRINCIPLES.map((p, idx) => (
            <SpotlightCard key={p.id} className="p-6">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                  0{idx + 1} · {p.subtitle[lang]}
                </span>
                <ShieldCheck size={16} style={{ color: 'var(--fg-muted)' }} />
              </div>
              <h3 className="mt-3 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
                {p.title[lang]}
              </h3>
              <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {p.summary[lang]}
              </p>
            </SpotlightCard>
          ))}
        </div>
      </section>

      {/* ===================================================================== */}
      {/* STAGE 5: DAILY POST-CLOSE WORKFLOW (FIXED SVG) + DEEP DIVE PORTALS    */}
      {/* ===================================================================== */}
      <section className="border-t py-16" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-3xl">
              <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
                {lang === 'en' ? 'DAILY RESEARCH RITUAL' : '日常盘后投研动线'}
              </div>
              <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
                {lang === 'en'
                  ? 'One repeatable post-close workflow from market scan to knowledge capture.'
                  : '一条低摩擦、可复现的盘后投研闭环。'}
              </h2>
            </div>
          </div>

          <div className="paper-card mt-8 overflow-hidden rounded-2xl p-3 sm:p-5">
            <img
              src={lang === 'en' ? './diagrams/daily-ritual-en.svg' : './diagrams/daily-ritual-zh.svg'}
              alt={lang === 'en' ? 'Daily Post-Close Research Ritual' : '日常盘后投研闭环'}
              className="block w-full h-auto rounded-xl"
            />
          </div>

          {/* 3 Deep-Dive Doorway Cards */}
          <div className="mt-10 grid gap-5 md:grid-cols-3">
            {[
              {
                page: 'zones' as PageId,
                icon: Layers,
                tag: { en: '7 Modules · 16 HD Screens', zh: '7 大模块深度漫游' },
                title: { en: 'Product Tour & Gallery', zh: '模块深度拆解与高清画廊' },
                desc: {
                  en: 'Explore all 6 research zones plus the dedicated Single-Agent Lab seat with panoramic & targeted screenshots.',
                  zh: '逐一拆解六大认知战区与单 Agent 实验室的设计逻辑、注册流程、筛选机制与高清实景截图。',
                },
              },
              {
                page: 'lab' as PageId,
                icon: FlaskConical,
                tag: { en: 'Zero-Backend Sandboxes', zh: '浏览器端实时交互' },
                title: { en: 'Interactive Research Lab', zh: '交互实验室（3 大沙盒）' },
                desc: {
                  en: 'Test industry-chain propagation, multi-regime strategy evaluation, and glass-box formula transparency live.',
                  zh: '亲手操作产业链因果传导、多市场剧本策略评估与玻璃箱公式验算器，直观感受透明设计。',
                },
              },
              {
                page: 'architecture' as PageId,
                icon: Terminal,
                tag: { en: 'Pluggable Local Data', zh: '可插拔数据接口与启动' },
                title: { en: 'Architecture & Quick Start', zh: '系统架构与本地接入指南' },
                desc: {
                  en: 'Inspect the 5-layer pluggable local data topology, Single-Agent Harness stack, and 5-minute startup guide.',
                  zh: '查看可插拔五层本地数据架构、单 Agent 底层 Harness 技术栈与零数据演示 / 本地数据对接步骤。',
                },
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <SpotlightCard key={item.page} className="flex flex-col justify-between p-6">
                  <div>
                    <div className="flex items-center justify-between">
                      <span
                        className="inline-flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                      >
                        <Icon size={18} />
                      </span>
                      <span className="font-mono-tech text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                        {item.tag[lang]}
                      </span>
                    </div>
                    <h3 className="mt-4 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
                      {item.title[lang]}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                      {item.desc[lang]}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onNavigate(item.page)}
                    className="mt-5 inline-flex items-center gap-1.5 text-xs font-bold transition hover:gap-2.5"
                    style={{ color: 'var(--accent)' }}
                  >
                    <span>{lang === 'en' ? 'Open section' : '立即进入'}</span>
                    <ArrowRight size={14} />
                  </button>
                </SpotlightCard>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
