import React, { lazy, Suspense, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowDownRight, CheckCircle2, ShieldCheck, Sparkles, Terminal } from 'lucide-react';
import CipherReveal from '@/components/cipher-reveal';
import { ZONES, type Lang, type Theme } from '@/data/content';

const LazySpectralTiles = lazy(() => import('@/components/spectral-tiles'));

interface HeroSectionProps {
  lang: Lang;
  theme: Theme;
}

export function HeroSection({ lang, theme }: HeroSectionProps) {
  const [activeId, setActiveId] = useState(ZONES[0].id);
  const activeZone = useMemo(() => ZONES.find((z) => z.id === activeId) ?? ZONES[0], [activeId]);
  const isLight = theme === 'light';

  const badges =
    lang === 'zh'
      ? ['0 未来函数 PIT 湖', '事实与推演严格隔离', '0 LLM 默认护栏', '本地双库资产主权']
      : ['Zero Look-Ahead PIT Lake', 'Facts ≠ Narrative', '0-LLM Default Guardrails', 'Local-First Sovereignty'];

  return (
    <section id="top" className="relative overflow-hidden pb-20 pt-14 sm:pt-20">
      {/* React Bits SpectralTiles — frosted 3D glass tiles lit by drifting caustic light (tuned for Light Mode) */}
      <div className="pointer-events-none absolute inset-0 z-0 overflow-hidden">
        <Suspense fallback={null}>
          <LazySpectralTiles
            backgroundColor={isLight ? '#f5f8fc' : '#060b13'}
            color={isLight ? '#dceaf6' : '#101d32'}
            glowColor={isLight ? '#14b8a6' : '#38bdf8'}
            grid={9}
            gap={0.07}
            frost={isLight ? 0.84 : 0.72}
            lightIntensity={isLight ? 1.15 : 1.0}
            edgeGlow={isLight ? 0.45 : 0.6}
            speed={0.55}
            interactive
            ripple
            className="h-full w-full opacity-80"
          />
        </Suspense>
        {/* Soft vignette veil so Light Mode headline stays ultra-crisp */}
        <div
          className="absolute inset-0"
          style={{
            background: isLight
              ? 'radial-gradient(ellipse 72% 52% at 50% 24%, rgba(245,248,252,0.82) 0%, rgba(245,248,252,0.34) 68%, rgba(245,248,252,0.92) 100%)'
              : 'radial-gradient(ellipse 72% 52% at 50% 24%, rgba(6,11,19,0.72) 0%, rgba(6,11,19,0.35) 68%, rgba(6,11,19,0.94) 100%)',
          }}
        />
        <div
          className="absolute inset-x-0 bottom-0 h-44"
          style={{
            background: isLight
              ? 'linear-gradient(180deg, rgba(245,248,252,0) 0%, #f5f8fc 100%)'
              : 'linear-gradient(180deg, rgba(6,11,19,0) 0%, #060b13 100%)',
          }}
        />
      </div>

      <div className="relative z-10 mx-auto max-w-7xl px-5 sm:px-8">
        <div className="mx-auto max-w-3xl text-center">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="mb-5 inline-flex items-center gap-2 rounded-full border px-4 py-1.5 text-xs font-semibold shadow-sm backdrop-blur-md"
            style={{
              background: 'var(--bg-elevated)',
              borderColor: 'var(--border-strong)',
              color: 'var(--accent)',
            }}
          >
            <Sparkles size={13} />
            <CipherReveal
              key={`hero-eyebrow-${lang}`}
              as="span"
              text={
                lang === 'zh'
                  ? 'SERENDIPITY OS v3.0 · 面向 A 股的个人投研与量化操作系统'
                  : 'SERENDIPITY OS v3.0 · PERSONAL A-SHARE RESEARCH & QUANT OS'
              }
              fontSize={12}
              fontWeight={700}
              color="var(--accent)"
              scrambleColor="#0284c7"
              trigger="mount"
              duration={1.0}
              hover="trail"
            />
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.05 }}
            className="text-4xl font-extrabold tracking-tight sm:text-5xl lg:text-6xl"
            style={{ lineHeight: 1.14 }}
          >
            {lang === 'zh' ? (
              <>
                把 A 股研究，做成一套
                <br className="hidden sm:block" />
                <span
                  className="bg-clip-text text-transparent"
                  style={{
                    backgroundImage: isLight
                      ? 'linear-gradient(135deg, #0d9488 0%, #0284c7 52%, #6d28d9 100%)'
                      : 'linear-gradient(135deg, #2dd4bf 0%, #38bdf8 52%, #c4b5fd 100%)',
                  }}
                >
                  可追溯的操作系统
                </span>
              </>
            ) : (
              <>
                An Auditable OS for{' '}
                <span
                  className="bg-clip-text text-transparent"
                  style={{
                    backgroundImage: isLight
                      ? 'linear-gradient(135deg, #0d9488 0%, #0284c7 52%, #6d28d9 100%)'
                      : 'linear-gradient(135deg, #2dd4bf 0%, #38bdf8 52%, #c4b5fd 100%)',
                  }}
                >
                  A-Share Research &amp; Quant
                </span>
              </>
            )}
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.12 }}
            className="mx-auto mt-5 max-w-2xl text-base leading-relaxed sm:text-lg"
            style={{ color: 'var(--fg-secondary)' }}
          >
            {lang === 'zh'
              ? '将「盘面态势 → 产业链标准对象图谱 → 四桶情报传导 → 个股尽调与假设账本 → 5 年 PIT 量化工作坊 → 单 Agent Docker 实验室」收束为一屏可核验闭环。'
              : 'Unifies market cockpit, industry-chain object graphs, 4-bucket news propagation, stock verification ledgers, a 5-year PIT Quant Studio, and an approval-gated Docker research lab.'}
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.18 }}
            className="mt-7 flex flex-wrap items-center justify-center gap-3"
          >
            <motion.a
              href="#sandbox"
              whileHover={{ y: -2, scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              className="inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-semibold text-white shadow-lg transition hover:brightness-110"
              style={{ background: 'linear-gradient(135deg, #0d9488, #0284c7)' }}
            >
              <span>{lang === 'zh' ? '把玩图谱 × 量化交互沙箱' : 'Try Interactive Graph × Quant Sandbox'}</span>
              <ArrowDownRight size={16} />
            </motion.a>
            <motion.a
              href="#quickstart"
              whileHover={{ y: -2, scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              className="inline-flex h-11 items-center gap-2 rounded-full border px-6 text-sm font-semibold shadow-sm backdrop-blur-md transition hover:opacity-95"
              style={{
                background: 'var(--bg-elevated)',
                borderColor: 'var(--border-strong)',
                color: 'var(--fg-primary)',
              }}
            >
              <Terminal size={15} style={{ color: 'var(--accent)' }} />
              <span>{lang === 'zh' ? '3 步本地启动' : '3-Step Local Start'}</span>
            </motion.a>
          </motion.div>

          <div className="mt-6 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs font-medium" style={{ color: 'var(--fg-muted)' }}>
            {badges.map((b) => (
              <span key={b} className="inline-flex items-center gap-1.5">
                <CheckCircle2 size={13} style={{ color: 'var(--accent)' }} />
                {b}
              </span>
            ))}
          </div>
        </div>

        {/* Interactive 6-Screen Product Showcase Frame */}
        <motion.div
          initial={{ opacity: 0, y: 26 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.65, delay: 0.24 }}
          className="hero-frame mx-auto mt-12 max-w-6xl overflow-hidden rounded-2xl"
        >
          {/* Browser Chrome + 6 View Switcher Pills */}
          <div
            className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3"
            style={{
              background: 'var(--bg-subtle)',
              borderColor: 'var(--border-subtle)',
            }}
          >
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" />
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
              <span className="ml-2 hidden font-mono text-[11px] sm:inline" style={{ color: 'var(--fg-muted)' }}>
                serendipity-os://?view={activeZone.id}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Product views">
              {ZONES.map((z) => {
                const isActive = z.id === activeZone.id;
                return (
                  <button
                    key={z.id}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    onClick={() => setActiveId(z.id)}
                    className="relative cursor-pointer rounded-full px-3 py-1 text-xs font-semibold transition"
                    style={{
                      color: isActive ? '#ffffff' : 'var(--fg-secondary)',
                    }}
                  >
                    {isActive && (
                      <motion.span
                        layoutId="hero-preview-active-tab"
                        className="absolute inset-0 rounded-full"
                        style={{ background: z.accent }}
                        transition={{ type: 'spring', stiffness: 380, damping: 30 }}
                      />
                    )}
                    <span className="relative z-10">{z.badge[lang]}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Animated Screenshot Viewport */}
          <div className="relative aspect-[16/10] w-full overflow-hidden bg-slate-100">
            <AnimatePresence mode="wait">
              <motion.img
                key={activeZone.id}
                src={activeZone.screenshot}
                alt={`${activeZone.name[lang]} — ${activeZone.subtitle[lang]}`}
                initial={{ opacity: 0, scale: 1.015 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.985 }}
                transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
                className="h-full w-full object-cover object-top"
              />
            </AnimatePresence>

            {/* Caption Bar */}
            <div
              className="absolute inset-x-3 bottom-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2 backdrop-blur-md"
              style={{
                background: isLight ? 'rgba(255,255,255,0.9)' : 'rgba(12,20,36,0.88)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center gap-2 text-xs font-semibold">
                <span className="h-2 w-2 rounded-full" style={{ background: activeZone.accent }} />
                <span>{activeZone.name[lang]}</span>
                <span className="hidden sm:inline" style={{ color: 'var(--fg-muted)' }}>
                  — {activeZone.question[lang]}
                </span>
              </div>
              <span className="inline-flex items-center gap-1 font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                <ShieldCheck size={12} style={{ color: 'var(--accent)' }} />
                {lang === 'zh' ? '真实运行态实景截图' : 'Live Production Screenshot'}
              </span>
            </div>
          </div>
        </motion.div>
      </div>
    </section>
  );
}
