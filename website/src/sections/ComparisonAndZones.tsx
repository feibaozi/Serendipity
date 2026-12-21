import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowRight, Check, X } from 'lucide-react';
import CipherReveal from '@/components/cipher-reveal';
import ParallaxPills, { type ParallaxPillItem } from '@/components/parallax-pills';
import { COMPARISONS, ZONES, type Lang } from '@/data/content';

interface ComparisonAndZonesProps {
  lang: Lang;
}

export function ComparisonAndZones({ lang }: ComparisonAndZonesProps) {
  const [selectedZoneIdx, setSelectedZoneIdx] = useState(0);
  const currentZone = ZONES[selectedZoneIdx];

  const capabilityPills = useMemo<ParallaxPillItem[]>(
    () => [
      {
        label: lang === 'zh' ? '5,781 全 A 股 PIT 湖' : '5,781 A-Share PIT Lake',
        background: '#ccfbf1',
        color: '#0f766e',
        x: 20,
        y: 28,
        width: 29,
        rotate: -3.5,
        parallax: 1.15,
      },
      {
        label: lang === 'zh' ? 'rev=4 有向产业链图谱' : 'rev=4 Typed Chain Graph',
        background: '#e0f2fe',
        color: '#0369a1',
        x: 52,
        y: 22,
        width: 30,
        rotate: 2.2,
        parallax: 1.45,
      },
      {
        label: lang === 'zh' ? '0-LLM 默认成本门禁' : '0-LLM Default Guard',
        background: '#fef3c7',
        color: '#b45309',
        x: 82,
        y: 34,
        width: 27,
        rotate: -2.4,
        parallax: 0.95,
      },
      {
        label: lang === 'zh' ? '5 大独门开箱量化因子' : '5 Proprietary PIT Factors',
        background: '#ede9fe',
        color: '#6d28d9',
        x: 33,
        y: 72,
        width: 31,
        rotate: 2.8,
        parallax: 1.35,
      },
      {
        label: lang === 'zh' ? 'Docker 断网单 Agent 实验室' : 'Offline Docker Agent Lab',
        background: '#e0e7ff',
        color: '#3730a3',
        x: 70,
        y: 74,
        width: 32,
        rotate: -2.0,
        parallax: 1.1,
      },
    ],
    [lang],
  );

  return (
    <>
      {/* Section 2: Pain Points vs Engineering Invariants */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <CipherReveal
            key={`why-eyebrow-${lang}`}
            as="span"
            text="WHY SERENDIPITY OS"
            fontSize={12}
            fontWeight={800}
            letterSpacing="0.14em"
            color="var(--accent)"
            scrambleColor="#0284c7"
            trigger="view"
            hover="trail"
          />
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
            {lang === 'zh' ? '为什么需要一套个人投研操作系统？' : 'Built to fix four failures of retail equity workflows'}
          </h2>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'zh'
              ? '围绕“证据可回溯、时间无泄漏、事实与推演分离、资产本地闭环”四条工程铁律，彻底告别凭感觉复盘与暗箱 AI 打分。'
              : 'Engineered around four strict invariants — auditability, point-in-time discipline, fact/narrative separation, and local data ownership.'}
          </p>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-2">
          {COMPARISONS.map((row, idx) => (
            <motion.div
              key={row.tag}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.25 }}
              transition={{ duration: 0.45, delay: idx * 0.06 }}
              whileHover={{ y: -4 }}
              className="glass-panel rounded-2xl p-6 transition-shadow hover:shadow-xl"
            >
              <span
                className="inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold tracking-wider"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                {row.tag}
              </span>

              <div className="mt-4 space-y-4">
                <div className="flex items-start gap-3">
                  <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-rose-500/15 text-rose-500">
                    <X size={12} />
                  </span>
                  <div>
                    <div className="text-sm font-bold" style={{ color: 'var(--fg-secondary)' }}>
                      {row.painTitle[lang]}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--fg-muted)' }}>
                      {row.painDesc[lang]}
                    </p>
                  </div>
                </div>

                <div className="h-px w-full" style={{ background: 'var(--border-subtle)' }} />

                <div className="flex items-start gap-3">
                  <span
                    className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full"
                    style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                  >
                    <Check size={12} />
                  </span>
                  <div>
                    <div className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                      {row.fixTitle[lang]}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                      {row.fixDesc[lang]}
                    </p>
                  </div>
                </div>
              </div>
            </motion.div>
          ))}
        </div>

        {/* React Bits ParallaxPills — Interactive bouncy capability showcase */}
        <div
          className="glass-panel mt-10 overflow-hidden rounded-3xl px-4 py-3"
          data-testid="website-parallax-pills"
        >
          <div className="flex items-center justify-between px-3 pb-1 pt-2 text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
            <span>
              {lang === 'zh'
                ? '核心能力悬浮视差带 · 移动鼠标感受弹性视差'
                : 'Core Capability Parallax Stage · Move cursor to drift'}
            </span>
            <span className="font-mono">React Bits · ParallaxPills</span>
          </div>
          <ParallaxPills
            key={`pills-${lang}`}
            pills={capabilityPills}
            width="100%"
            height={190}
            pillHeight={42}
            pillRadius={999}
            fontSize={13}
            fontWeight={700}
            parallaxStrength={22}
            entryStagger={0.07}
            hingeChance={0.45}
          />
        </div>
      </section>

      {/* Section 3: Five Cognitive Zones + 3D Workbench Interactive Showcase */}
      <section id="zones" className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <CipherReveal
            key={`zones-eyebrow-${lang}`}
            as="span"
            text={lang === 'zh' ? 'FIVE COGNITIVE ZONES' : 'PRODUCT ARCHITECTURE'}
            fontSize={12}
            fontWeight={800}
            letterSpacing="0.14em"
            color="var(--accent)"
            scrambleColor="#0284c7"
            trigger="view"
            hover="trail"
          />
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
            {lang === 'zh' ? '五大认知战区 + 按需 3D 工作台' : 'Five Cognitive Zones + On-Demand Power Tools'}
          </h2>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'zh'
              ? '每个战区只回答一个清晰的投研问题，点击左侧卡片实时切换视角与关键能力。'
              : 'Each workspace answers one focused research question. Select any zone to inspect its workflow and real interface.'}
          </p>
        </div>

        <div className="mt-10 grid items-start gap-6 lg:grid-cols-12">
          {/* Left selector list echoing Serendipity SideNav */}
          <div className="flex flex-col gap-2.5 lg:col-span-5">
            {ZONES.map((zone, idx) => {
              const active = idx === selectedZoneIdx;
              return (
                <motion.button
                  key={zone.id}
                  type="button"
                  whileHover={{ x: 4 }}
                  whileTap={{ scale: 0.985 }}
                  onClick={() => setSelectedZoneIdx(idx)}
                  className="group relative flex w-full cursor-pointer items-center justify-between gap-3 overflow-hidden rounded-2xl border p-4 text-left transition"
                  style={{
                    background: active ? 'var(--bg-solid)' : 'var(--bg-elevated)',
                    borderColor: active ? zone.accent : 'var(--border-subtle)',
                    boxShadow: active ? `0 14px 32px -18px ${zone.accent}` : undefined,
                  }}
                >
                  {active && (
                    <motion.span
                      layoutId="website-zone-rail"
                      className="absolute inset-y-3 left-1 w-1 rounded-full"
                      style={{ background: zone.accent }}
                      transition={{ type: 'spring', stiffness: 360, damping: 28 }}
                    />
                  )}
                  <div className="flex min-w-0 items-center gap-3.5 pl-1.5">
                    <span
                      className="grid h-9 w-9 shrink-0 place-items-center rounded-xl font-mono text-xs font-bold transition-transform group-hover:scale-105"
                      style={{
                        background: active ? zone.accent : 'var(--bg-subtle)',
                        color: active ? '#ffffff' : zone.accent,
                      }}
                    >
                      {zone.code}
                    </span>
                    <div className="min-w-0">
                      <div className="text-sm font-bold" style={{ color: active ? zone.accent : 'var(--fg-primary)' }}>
                        {zone.name[lang]}
                      </div>
                      <div className="truncate text-xs" style={{ color: 'var(--fg-muted)' }}>
                        {zone.subtitle[lang]}
                      </div>
                    </div>
                  </div>
                  <ArrowRight
                    size={15}
                    className="shrink-0 transition-transform group-hover:translate-x-1"
                    style={{ color: active ? zone.accent : 'var(--fg-muted)' }}
                  />
                </motion.button>
              );
            })}
          </div>

          {/* Right detail card + high-res screenshot */}
          <div className="lg:col-span-7">
            <AnimatePresence mode="wait">
              <motion.div
                key={currentZone.id}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -12 }}
                transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
                className="glass-panel overflow-hidden rounded-2xl"
              >
                <div className="aspect-[16/10] w-full overflow-hidden border-b" style={{ borderColor: 'var(--border-subtle)' }}>
                  <img
                    src={currentZone.screenshot}
                    alt={currentZone.name[lang]}
                    className="h-full w-full object-cover object-top"
                  />
                </div>

                <div className="p-6">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="rounded-full px-2.5 py-0.5 font-mono text-[11px] font-bold text-white"
                      style={{ background: currentZone.accent }}
                    >
                      ZONE {currentZone.code}
                    </span>
                    <span className="text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
                      {currentZone.question[lang]}
                    </span>
                  </div>

                  <p className="mt-3 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                    {currentZone.summary[lang]}
                  </p>

                  <ul className="mt-4 grid gap-2 sm:grid-cols-3">
                    {currentZone.highlights[lang].map((h) => (
                      <li
                        key={h}
                        className="rounded-xl border px-3 py-2.5 text-xs font-medium leading-snug"
                        style={{
                          background: 'var(--bg-subtle)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--fg-primary)',
                        }}
                      >
                        {h}
                      </li>
                    ))}
                  </ul>
                </div>
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      </section>
    </>
  );
}
