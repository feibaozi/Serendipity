import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { CheckCircle2, Expand, Filter, Images } from 'lucide-react';
import { SpotlightCard } from '@/components/SpotlightCard';
import { ALL_SCREENSHOTS, ZONES_DETAILED, type Lang } from '@/data/siteData';

interface ZonesPageProps {
  lang: Lang;
  onOpenLightbox: (screenshotId: string) => void;
}

type FilterMode = 'all' | 'zone' | 'tool';

export function ZonesPage({ lang, onOpenLightbox }: ZonesPageProps) {
  const [filter, setFilter] = useState<FilterMode>('all');

  const filteredZones = useMemo(
    () => (filter === 'all' ? ZONES_DETAILED : ZONES_DETAILED.filter((z) => z.category === filter)),
    [filter],
  );

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8">
      {/* Page Header */}
      <div className="flex flex-wrap items-end justify-between gap-6 border-b pb-8" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? 'PRODUCT PANORAMA · 6 ZONES + 3 INDEPENDENT TOOLS' : '产品全景 · 六大认知战区 + 三大独立专业工具'}
          </div>
          <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en'
              ? 'Every cognitive step of A-share research, cleanly separated.'
              : '将 A 股投研的每一步，收敛为边界清晰的专业战区。'}
          </h1>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'en'
              ? 'All 14 screenshots below are real 1440×900 Light-theme captures from local verified data with zero paid LLM calls. Click any screen to inspect full resolution.'
              : '以下 14 张界面均为基于本地真实核验数据、在 1440×900 浅色主题下实拍的高清截图（全程 0 付费 LLM 调用），点击任意截图可全屏无损放大查看细节。'}
          </p>
        </div>

        {/* Category Filter Pills */}
        <div
          className="inline-flex items-center gap-1 rounded-full border p-1"
          style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
        >
          <Filter size={13} className="ml-2 mr-1" style={{ color: 'var(--fg-muted)' }} />
          {(
            [
              { id: 'all', label: { en: 'All (7)', zh: '全部 (7)' } },
              { id: 'zone', label: { en: '6 Cognitive Zones', zh: '六大战区' } },
              { id: 'tool', label: { en: 'Tools & Ops', zh: '独立工具与运维' } },
            ] as const
          ).map((f) => {
            const active = filter === f.id;
            return (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                className="relative rounded-full px-3.5 py-1.5 text-xs font-semibold transition"
                style={{ color: active ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)' }}
              >
                {active && (
                  <motion.span
                    layoutId="zones-filter-pill"
                    transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-full"
                    style={{ background: 'var(--ink-badge)' }}
                  />
                )}
                <span className="relative z-10">{f.label[lang]}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Detailed Zone Sections */}
      <div className="mt-12 space-y-14">
        {filteredZones.map((zone, idx) => (
          <motion.section
            key={zone.id}
            initial={{ opacity: 0, y: 18 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.12 }}
            transition={{ duration: 0.45, delay: idx * 0.03 }}
            className="paper-card overflow-hidden rounded-2xl p-6 sm:p-8"
          >
            <div className="grid gap-8 lg:grid-cols-12">
              {/* Left Narrative Column */}
              <div className="lg:col-span-5">
                <div className="flex items-center gap-2.5">
                  <span
                    className="font-mono-tech rounded-md px-2.5 py-1 text-xs font-bold text-white"
                    style={{ background: zone.accent }}
                  >
                    {zone.code}
                  </span>
                  <span className="font-mono-tech text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
                    {zone.routeCount}
                  </span>
                </div>

                <h2 className="font-editorial mt-3 text-3xl" style={{ color: 'var(--fg-primary)' }}>
                  {zone.name[lang]}
                </h2>
                <div className="mt-1 text-xs font-semibold" style={{ color: zone.accent }}>
                  {zone.subtitle[lang]}
                </div>

                <blockquote
                  className="mt-4 rounded-xl border-l-2 px-4 py-2.5 text-sm italic"
                  style={{
                    borderColor: zone.accent,
                    background: 'var(--bg-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  “{zone.question[lang]}”
                </blockquote>

                <p className="mt-4 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {zone.description[lang]}
                </p>

                <ul className="mt-5 space-y-2.5">
                  {zone.capabilities[lang].map((cap) => (
                    <li key={cap} className="flex items-start gap-2 text-xs leading-relaxed sm:text-sm" style={{ color: 'var(--fg-secondary)' }}>
                      <CheckCircle2 size={15} className="mt-0.5 shrink-0" style={{ color: zone.accent }} />
                      <span>{cap}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Right Screenshots Column */}
              <div className="lg:col-span-7">
                <div className={`grid gap-4 ${zone.screenshots.length === 1 ? 'grid-cols-1' : 'sm:grid-cols-2'}`}>
                  {zone.screenshots.map((shot, sIdx) => (
                    <button
                      key={shot.id}
                      type="button"
                      onClick={() => onOpenLightbox(shot.id)}
                      className={`group relative overflow-hidden rounded-xl border text-left transition hover:shadow-lg ${
                        zone.screenshots.length === 3 && sIdx === 0 ? 'sm:col-span-2' : ''
                      }`}
                      style={{
                        borderColor: 'var(--border-strong)',
                        background: 'var(--bg-subtle)',
                      }}
                    >
                      <div className="relative overflow-hidden bg-[#f1f5f9]">
                        <img
                          src={shot.src}
                          alt={shot.title[lang]}
                          loading="lazy"
                          className="block aspect-[16/10] w-full object-cover object-top transition-transform duration-300 group-hover:scale-[1.02]"
                        />
                        <span className="absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-slate-900/75 px-2.5 py-1 text-[11px] font-semibold text-white opacity-0 backdrop-blur-sm transition-opacity group-hover:opacity-100">
                          <Expand size={11} />
                          {lang === 'en' ? 'Zoom' : '放大'}
                        </span>
                      </div>
                      <div className="p-3">
                        <div className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                          {shot.title[lang]}
                        </div>
                        <div className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed" style={{ color: 'var(--fg-muted)' }}>
                          {shot.caption[lang]}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </motion.section>
        ))}
      </div>

      {/* Full 14-Screenshot Contact Sheet */}
      <section className="mt-20 border-t pt-14" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="mb-6 flex items-center justify-between gap-4">
          <div>
            <div className="font-mono-tech inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              <Images size={14} />
              <span>{lang === 'en' ? 'COMPLETE CONTACT SHEET · 14 CAPTURES' : '完整实景索引墙 · 共 14 张'}</span>
            </div>
            <h2 className="font-editorial mt-1 text-3xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Inspect every screen at full resolution.' : '逐张点开全屏检视完整产品界面。'}
            </h2>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {ALL_SCREENSHOTS.map((shot) => (
            <SpotlightCard
              key={shot.id}
              onClick={() => onOpenLightbox(shot.id)}
              className="overflow-hidden"
            >
              <img
                src={shot.src}
                alt={shot.title[lang]}
                loading="lazy"
                className="aspect-[16/10] w-full object-cover object-top"
              />
              <div className="p-3">
                <div className="flex items-center gap-2">
                  <span
                    className="font-mono-tech rounded px-1.5 py-0.5 text-[10px] font-bold"
                    style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                  >
                    {shot.zoneCode}
                  </span>
                  <span className="truncate text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                    {shot.title[lang]}
                  </span>
                </div>
              </div>
            </SpotlightCard>
          ))}
        </div>
      </section>
    </div>
  );
}
