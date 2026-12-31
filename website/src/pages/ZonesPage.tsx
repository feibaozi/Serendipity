import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { CheckCircle2, ChevronDown, Expand, Sparkles } from 'lucide-react';
import { SpotlightCard } from '@/components/SpotlightCard';
import { ALL_SCREENSHOTS, PRODUCT_MODULES, type Lang } from '@/data/siteData';

interface ZonesPageProps {
  lang: Lang;
  onOpenLightbox: (screenshotId: string) => void;
}

export function ZonesPage({ lang, onOpenLightbox }: ZonesPageProps) {
  const [activeModuleId, setActiveModuleId] = useState<string>(PRODUCT_MODULES[0].id);
  const [activeShotIdx, setActiveShotIdx] = useState<number>(0);
  const [galleryFilter, setGalleryFilter] = useState<string>('ALL');

  const activeModule = useMemo(
    () => PRODUCT_MODULES.find((m) => m.id === activeModuleId) ?? PRODUCT_MODULES[0],
    [activeModuleId],
  );

  const moduleShots = useMemo(
    () =>
      activeModule.screenshotIds
        .map((id) => ALL_SCREENSHOTS.find((s) => s.id === id))
        .filter((s): s is NonNullable<typeof s> => Boolean(s)),
    [activeModule],
  );

  const currentShot = moduleShots[activeShotIdx] ?? moduleShots[0];

  const handleSelectModule = (id: string) => {
    setActiveModuleId(id);
    setActiveShotIdx(0);
  };

  const filteredGallery = useMemo(() => {
    if (galleryFilter === 'ALL') return ALL_SCREENSHOTS;
    return ALL_SCREENSHOTS.filter((s) => s.moduleId === galleryFilter);
  }, [galleryFilter]);

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8 sm:py-16">
      {/* Page Header */}
      <div className="max-w-3xl">
        <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
          {lang === 'en' ? 'PRODUCT DEEP-DIVE TOUR · 7 CORE MODULES' : '产品深度漫游 · 六大认知战区 + 单 Agent 实验室'}
        </div>
        <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
          {lang === 'en'
            ? 'Every module explained in depth, with live panoramic & focused views.'
            : '逐一拆解每个模块的设计逻辑、工作流程与真实界面。'}
        </h1>
        <p className="mt-4 text-base leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
          {lang === 'en'
            ? 'Select any of the 6 research zones or the dedicated Single-Agent Research Lab below to explore why it was built, how the workflow operates step-by-step, and inspect high-resolution screens.'
            : '选择下方任意认知战区或独立的单 Agent 量化研究实验室，深入了解其设计初衷、完整操作动线（如产业链注册、四桶新闻筛选、多股联动对比与无网 Docker 审批流），并点击任意实景图全屏放大查看。'}
        </p>
      </div>

      {/* 7-Module Interactive Switcher */}
      <div
        className="mt-8 flex flex-wrap items-center gap-1.5 rounded-2xl border p-2"
        style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
      >
        {PRODUCT_MODULES.map((m) => {
          const isActive = m.id === activeModule.id;
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => handleSelectModule(m.id)}
              className="relative inline-flex items-center gap-1.5 whitespace-nowrap rounded-xl px-3.5 py-2 text-xs font-bold transition-colors"
              style={{
                color: isActive ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
              }}
            >
              {isActive && (
                <motion.span
                  layoutId="tour-module-pill"
                  transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                  className="absolute inset-0 rounded-xl"
                  style={{ background: 'var(--ink-badge)' }}
                />
              )}
              <span
                className="font-mono-tech relative z-10 rounded px-1.5 py-0.5 text-[10px]"
                style={{
                  background: isActive ? 'rgba(255,255,255,0.18)' : 'var(--bg-paper)',
                  color: isActive ? '#ffffff' : m.accent,
                }}
              >
                {m.code}
              </span>
              <span className="relative z-10">
                {m.name[lang].replace(/^(0\d|LAB)\s*·\s*/, '')}
              </span>
            </button>
          );
        })}
      </div>

      {/* Active Module Deep-Dive Panel */}
      <AnimatePresence mode="wait">
        <motion.div
          key={activeModule.id}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.22 }}
          className="mt-8 space-y-8"
        >
          {/* Top Overview & Highlights Card */}
          <div className="paper-card rounded-2xl p-6 sm:p-8">
            <div className="grid gap-8 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <span
                  className="font-mono-tech inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold text-white"
                  style={{ background: activeModule.accent }}
                >
                  <Sparkles size={12} />
                  <span>{activeModule.code}</span>
                </span>
                <h2 className="font-editorial mt-3 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
                  {activeModule.name[lang]}
                </h2>
                <p className="mt-2 text-sm font-semibold" style={{ color: 'var(--accent)' }}>
                  {activeModule.tagline[lang]}
                </p>
                <p className="mt-4 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {activeModule.purpose[lang]}
                </p>
              </div>

              <div
                className="rounded-xl border p-5 lg:col-span-5"
                style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
              >
                <div className="font-mono-tech text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--fg-muted)' }}>
                  {lang === 'en' ? 'KEY CAPABILITIES' : '核心能力亮点'}
                </div>
                <ul className="mt-3 space-y-3">
                  {activeModule.highlights[lang].map((item) => (
                    <li key={item} className="flex items-start gap-2.5 text-xs leading-relaxed" style={{ color: 'var(--fg-primary)' }}>
                      <CheckCircle2 size={15} className="mt-0.5 shrink-0" style={{ color: activeModule.accent }} />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Step-by-step Workflow Strip */}
            <div className="mt-8 border-t pt-6" style={{ borderColor: 'var(--border-hairline)' }}>
              <div className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                {activeModule.workflowTitle[lang]}
              </div>
              <div className="mt-4 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
                {activeModule.workflowSteps.map((ws) => (
                  <div
                    key={ws.step}
                    className="rounded-xl border p-4"
                    style={{ background: 'var(--bg-page)', borderColor: 'var(--border-hairline)' }}
                  >
                    <div className="font-mono-tech text-xs font-bold" style={{ color: activeModule.accent }}>
                      STEP {ws.step}
                    </div>
                    <div className="mt-1.5 text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                      {ws.title[lang]}
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                      {ws.detail[lang]}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* High-Resolution Multi-View Screenshot Showcase */}
          {currentShot && (
            <div className="device-frame overflow-hidden rounded-2xl">
              <div
                className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3"
                style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  {moduleShots.map((shot, idx) => {
                    const selected = idx === activeShotIdx;
                    return (
                      <button
                        key={shot.id}
                        type="button"
                        onClick={() => setActiveShotIdx(idx)}
                        className="rounded-full border px-3.5 py-1 text-xs font-semibold transition"
                        style={{
                          background: selected ? 'var(--ink-badge)' : 'var(--bg-paper)',
                          color: selected ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                          borderColor: selected ? 'var(--ink-badge)' : 'var(--border-strong)',
                        }}
                      >
                        {shot.title[lang]}
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  onClick={() => onOpenLightbox(currentShot.id)}
                  className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition hover:opacity-85"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--accent)', background: 'var(--bg-paper)' }}
                >
                  <Expand size={12} />
                  <span>{lang === 'en' ? 'Fullscreen' : '全屏无损查看'}</span>
                </button>
              </div>

              <div
                className="group relative cursor-zoom-in overflow-hidden bg-[#f8fafc]"
                onClick={() => onOpenLightbox(currentShot.id)}
              >
                <img
                  src={currentShot.src}
                  alt={currentShot.title[lang]}
                  className="block w-full h-auto"
                />
              </div>

              <div
                className="border-t px-5 py-3.5"
                style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-paper)' }}
              >
                <div className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                  {currentShot.title[lang]}
                </div>
                <p className="mt-0.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {currentShot.caption[lang]}
                </p>
              </div>
            </div>
          )}

          {/* Optional Architecture Diagram for Dual-Graph & Single-Agent Lab */}
          {activeModule.diagramSrc && (
            <div className="paper-card overflow-hidden rounded-2xl p-3 sm:p-5">
              <img
                src={activeModule.diagramSrc[lang]}
                alt={activeModule.name[lang]}
                className="block w-full h-auto rounded-xl"
              />
            </div>
          )}

          {/* Collapsible Technical Footnote (keeps main copy clean!) */}
          <details
            className="rounded-xl border px-5 py-3.5 text-xs"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)', color: 'var(--fg-secondary)' }}
          >
            <summary className="flex cursor-pointer list-none items-center justify-between font-semibold" style={{ color: 'var(--fg-primary)' }}>
              <span>{lang === 'en' ? 'Engineering & Implementation Footnote' : '展开查看底层技术实现注脚'}</span>
              <ChevronDown size={14} style={{ color: 'var(--fg-muted)' }} />
            </summary>
            <p className="mt-2.5 leading-relaxed">{activeModule.techFootnote[lang]}</p>
          </details>
        </motion.div>
      </AnimatePresence>

      {/* ===================================================================== */}
      {/* COMPLETE 16-SCREEN HIGH-RES CONTACT SHEET GALLERY                     */}
      {/* ===================================================================== */}
      <section className="mt-20 border-t pt-14" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'HIGH-RESOLUTION VISUAL GALLERY' : '全站 16 张高清实景画廊'}
            </div>
            <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Click any capture for lossless fullscreen inspection.' : '点击任意画面，全屏灯箱无损检视细节。'}
            </h2>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {[
              { id: 'ALL', label: { en: 'All (16)', zh: '全部 (16)' } },
              { id: 'cockpit', label: { en: 'Cockpit', zh: '盘面' } },
              { id: 'domain', label: { en: 'Dual-Graph', zh: '双图谱' } },
              { id: 'news', label: { en: 'News', zh: '新闻' } },
              { id: 'stock', label: { en: 'Stock', zh: '个股' } },
              { id: 'quant', label: { en: 'Quant', zh: '量化' } },
              { id: 'agent', label: { en: 'Agent Lab', zh: '单 Agent' } },
            ].map((f) => {
              const active = galleryFilter === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setGalleryFilter(f.id)}
                  className="rounded-full border px-3 py-1 text-xs font-semibold transition"
                  style={{
                    background: active ? 'var(--ink-badge)' : 'var(--bg-paper)',
                    color: active ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                    borderColor: active ? 'var(--ink-badge)' : 'var(--border-strong)',
                  }}
                >
                  {f.label[lang]}
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {filteredGallery.map((shot) => (
            <SpotlightCard key={shot.id} className="overflow-hidden">
              <button
                type="button"
                onClick={() => onOpenLightbox(shot.id)}
                className="group block w-full text-left"
              >
                <div className="relative overflow-hidden border-b bg-[#f8fafc]" style={{ borderColor: 'var(--border-hairline)' }}>
                  <img
                    src={shot.src}
                    alt={shot.title[lang]}
                    loading="lazy"
                    className="block w-full h-auto transition-transform duration-300 group-hover:scale-[1.02]"
                  />
                  <span className="font-mono-tech absolute left-3 top-3 rounded-full bg-slate-900/80 px-2.5 py-0.5 text-[10px] font-bold text-white backdrop-blur-sm">
                    {shot.badge}
                  </span>
                </div>
                <div className="p-4">
                  <div className="text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                    {shot.title[lang]}
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                    {shot.caption[lang]}
                  </p>
                </div>
              </button>
            </SpotlightCard>
          ))}
        </div>
      </section>
    </div>
  );
}
