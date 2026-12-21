import React, { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowRight, Check, X } from 'lucide-react';
import { COMPARISONS, ZONES, type Lang } from '@/data/content';

interface ComparisonAndZonesProps {
  lang: Lang;
}

export function ComparisonAndZones({ lang }: ComparisonAndZonesProps) {
  const [selectedZoneIdx, setSelectedZoneIdx] = useState(0);
  const currentZone = ZONES[selectedZoneIdx];

  return (
    <>
      {/* Section 2: Pain Points vs Engineering Invariants */}
      <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <span className="font-mono text-xs font-bold tracking-widest uppercase" style={{ color: 'var(--accent)' }}>
            {lang === 'zh' ? 'WHY SERENDIPITY OS' : 'WHY SERENDIPITY OS'}
          </span>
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
          {COMPARISONS.map((row) => (
            <div key={row.tag} className="glass-panel rounded-2xl p-6">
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
            </div>
          ))}
        </div>
      </section>

      {/* Section 3: Five Cognitive Zones + 3D Workbench Interactive Showcase */}
      <section id="zones" className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-24">
        <div className="max-w-2xl">
          <span className="font-mono text-xs font-bold tracking-widest uppercase" style={{ color: 'var(--accent)' }}>
            {lang === 'zh' ? 'FIVE COGNITIVE ZONES' : 'PRODUCT ARCHITECTURE'}
          </span>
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
                <button
                  key={zone.id}
                  type="button"
                  onClick={() => setSelectedZoneIdx(idx)}
                  className="group relative flex w-full cursor-pointer items-center justify-between gap-3 rounded-2xl border p-4 text-left transition"
                  style={{
                    background: active ? 'var(--bg-solid)' : 'var(--bg-elevated)',
                    borderColor: active ? zone.accent : 'var(--border-subtle)',
                    boxShadow: active ? `0 14px 32px -18px ${zone.accent}` : undefined,
                  }}
                >
                  <div className="flex items-center gap-3.5 min-w-0">
                    <span
                      className="grid h-9 w-9 shrink-0 place-items-center rounded-xl font-mono text-xs font-bold"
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
                    className="shrink-0 transition-transform group-hover:translate-x-0.5"
                    style={{ color: active ? zone.accent : 'var(--fg-muted)' }}
                  />
                </button>
              );
            })}
          </div>

          {/* Right detail card + high-res screenshot */}
          <div className="lg:col-span-7">
            <AnimatePresence mode="wait">
              <motion.div
                key={currentZone.id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -10 }}
                transition={{ duration: 0.24 }}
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
