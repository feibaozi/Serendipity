import React, { lazy, Suspense, useCallback, useRef } from 'react';
import { motion } from 'motion/react';
import {
  BarChart3,
  ChevronRight,
  Cpu,
  Globe2,
  Network,
  Newspaper,
  Target,
} from 'lucide-react';
import type { HealthResponse } from '../../api/client';
import { useTheme } from '../theme/ThemeProvider';
import { PRIMARY_ZONES, primaryZoneForView, type PrimaryZoneKey, type ViewKey } from './navigation';

const OrbitalBrandCard = lazy(() => import('./OrbitalBrandCard'));

interface SideNavProps {
  view: ViewKey;
  health: HealthResponse | null;
  onChangeView: (next: ViewKey) => void;
}

const ZONE_ACCENT: Record<PrimaryZoneKey, { color: string; glow: string; code: string }> = {
  workspace: { color: '#14b8a6', glow: 'rgba(20, 184, 166, 0.24)', code: '01' },
  domain: { color: '#38bdf8', glow: 'rgba(56, 189, 248, 0.24)', code: '02' },
  news: { color: '#f59e0b', glow: 'rgba(245, 158, 11, 0.22)', code: '03' },
  stock: { color: '#818cf8', glow: 'rgba(129, 140, 248, 0.24)', code: '04' },
  quant: { color: '#a855f7', glow: 'rgba(168, 85, 247, 0.24)', code: '05' },
  global_ref: { color: '#06b6d4', glow: 'rgba(6, 182, 212, 0.24)', code: '06' },
};

function zoneIcon(id: PrimaryZoneKey) {
  switch (id) {
    case 'workspace':
      return <BarChart3 size={18} />;
    case 'domain':
      return <Network size={18} />;
    case 'news':
      return <Newspaper size={18} />;
    case 'stock':
      return <Target size={18} />;
    case 'quant':
      return <Cpu size={18} />;
    case 'global_ref':
      return <Globe2 size={18} />;
  }
}

interface KineticZoneButtonProps {
  id: PrimaryZoneKey;
  label: string;
  shortDesc: string;
  active: boolean;
  reducedMotion: boolean;
  onSelect: () => void;
}

function KineticZoneButton({
  id,
  label,
  shortDesc,
  active,
  reducedMotion,
  onSelect,
}: KineticZoneButtonProps) {
  const btnRef = useRef<HTMLButtonElement>(null);
  const accent = ZONE_ACCENT[id];

  const handleMouseMove = useCallback(
    (e: React.MouseEvent<HTMLButtonElement>) => {
      const el = btnRef.current;
      if (!el || reducedMotion) return;
      const rect = el.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const y = e.clientY - rect.top;
      const rx = ((y / rect.height) - 0.5) * -7;
      const ry = ((x / rect.width) - 0.5) * 9;
      el.style.setProperty('--mx', `${x}px`);
      el.style.setProperty('--my', `${y}px`);
      el.style.setProperty('--rx', `${rx.toFixed(2)}deg`);
      el.style.setProperty('--ry', `${ry.toFixed(2)}deg`);
    },
    [reducedMotion],
  );

  const handleMouseLeave = useCallback(() => {
    const el = btnRef.current;
    if (!el) return;
    el.style.setProperty('--rx', '0deg');
    el.style.setProperty('--ry', '0deg');
  }, []);

  return (
    <motion.button
      ref={btnRef}
      type="button"
      data-nav-zone={id}
      className={`side-nav-card ${active ? 'active' : ''}`}
      onClick={onSelect}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      title={shortDesc}
      whileTap={reducedMotion ? undefined : { scale: 0.975 }}
      style={
        {
          '--zone-accent': accent.color,
          '--zone-glow': accent.glow,
        } as React.CSSProperties
      }
    >
      {/* Shared-element sliding backdrop for the active zone */}
      {active && (
        <motion.span
          layoutId="side-nav-active-surface"
          aria-hidden="true"
          className="side-nav-active-surface"
          transition={
            reducedMotion
              ? { duration: 0.05 }
              : { type: 'spring', stiffness: 360, damping: 30, mass: 0.8 }
          }
        />
      )}

      {/* Cursor-tracking radial spotlight */}
      <span aria-hidden="true" className="side-nav-spotlight" />

      {/* Active shimmer sweep */}
      {active && !reducedMotion && (
        <motion.span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 -left-1/2 z-[1] w-1/2 -skew-x-12"
          style={{
            background:
              'linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.16) 50%, transparent 100%)',
          }}
          initial={{ x: '-60%' }}
          animate={{ x: '340%' }}
          transition={{ duration: 2.8, repeat: Infinity, repeatDelay: 3.5, ease: 'easeInOut' }}
        />
      )}

      {/* Left vertical indicator bar */}
      <span aria-hidden="true" className="side-nav-rail" />

      {/* Icon medallion */}
      <span className="side-nav-icon-badge" aria-hidden="true">
        {zoneIcon(id)}
      </span>

      {/* Two-line title + subtitle */}
      <span className="side-nav-text">
        <span className="side-nav-title-row">
          <span className="side-nav-label">{label}</span>
          <span className="side-nav-index">{accent.code}</span>
        </span>
        <span className="side-nav-desc">{shortDesc}</span>
      </span>

      {/* Kinetic arrow */}
      <ChevronRight size={14} className="side-nav-chevron" aria-hidden="true" />
    </motion.button>
  );
}

export function SideNav({ view, health, onChangeView }: SideNavProps) {
  const activeZone = primaryZoneForView(view);
  const { reducedMotion } = useTheme();

  return (
    <aside className="side-nav" data-testid="os-side-nav">
      <Suspense
        fallback={
          <div className="orbital-brand-card orbital-brand-fallback">
            <div className="orbital-brand-caption">
              <div className="orbital-brand-title">
                <span className="orbital-brand-pill">OS</span>
                <strong>Serendipity OS</strong>
              </div>
              <small>A-SHARE RESEARCH · QUANT</small>
            </div>
          </div>
        }
      >
        <OrbitalBrandCard />
      </Suspense>

      <nav aria-label="六大认知主战区" data-testid="os-primary-nav" className="side-nav-zones">
        {PRIMARY_ZONES.map((zone) => (
          <KineticZoneButton
            key={zone.id}
            id={zone.id}
            label={zone.label}
            shortDesc={zone.shortDesc}
            active={activeZone === zone.id}
            reducedMotion={reducedMotion}
            onSelect={() => onChangeView(zone.id)}
          />
        ))}
      </nav>

      <div className="api-state">
        <div className="api-state-row">
          <span className={health?.ok ? 'status-dot live-pulse' : 'status-dot muted-dot'} />
          <strong>{health?.ok ? 'API 已连接' : 'API 未连接'}</strong>
          <small className="api-version-tag">v{health?.version ?? '-'}</small>
        </div>
        <div className="api-state-foot">
          <span>双库只读 · 0 LLM 默认</span>
          <kbd>Ctrl+K</kbd>
        </div>
      </div>
    </aside>
  );
}
