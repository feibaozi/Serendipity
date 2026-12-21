import React, { useRef } from 'react';
import OrbitalType, { type OrbitalTypeHandle } from '@/components/orbital-type';
import { useTheme } from '@/features/theme/ThemeProvider';

export default function OrbitalBrandCard() {
  const { theme, reducedMotion } = useTheme();
  const globeRef = useRef<OrbitalTypeHandle>(null);
  const isLight = theme === 'light';

  return (
    <div
      className="orbital-brand-card"
      data-testid="orbital-brand-card"
      onMouseEnter={() => {
        if (!reducedMotion) globeRef.current?.pulse(0);
      }}
    >
      <div className="orbital-brand-stage" aria-label="Serendipity OS 3D 轨道字标，可拖拽旋转">
        <OrbitalType
          ref={globeRef}
          text="SERENDIPITY OS · "
          colors={isLight ? ['#0e7490', '#94a3b8'] : ['#67e8f9', '#1e3a5f']}
          bands={7}
          glyphScale={0.88}
          spacing={1.1}
          tilt={0.22}
          spin={reducedMotion ? 0 : 0.16}
          flow={reducedMotion ? 0 : 0.28}
          alternate
          size={0.88}
          perspective={0.35}
          backOpacity={isLight ? 0.3 : 0.26}
          interactive={!reducedMotion}
          clickPulse={!reducedMotion}
          paused={reducedMotion}
          quality={1.5}
          className="!min-h-0 h-full w-full"
        />
      </div>
      <div className="orbital-brand-caption">
        <a
          href="/?cover=1"
          className="orbital-brand-title"
          title="返回 Serendipity 封面"
        >
          <span className="orbital-brand-pill">OS</span>
          <strong>Serendipity OS</strong>
        </a>
        <small>A-SHARE RESEARCH · QUANT</small>
      </div>
    </div>
  );
}
