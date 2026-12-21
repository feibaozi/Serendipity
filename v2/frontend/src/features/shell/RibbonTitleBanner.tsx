import React, { useEffect, useRef } from 'react';
import RibbonType, { type RibbonTypeHandle } from '@/components/ribbon-type';
import { useTheme } from '@/features/theme/ThemeProvider';

interface RibbonTitleBannerProps {
  title: string;
  accentHex: string;
}

export default function RibbonTitleBanner({ title, accentHex }: RibbonTitleBannerProps) {
  const { theme, reducedMotion } = useTheme();
  const ribbonRef = useRef<RibbonTypeHandle>(null);
  const isLight = theme === 'light';

  // Trigger a gentle celebratory twist whenever the active module title changes
  useEffect(() => {
    if (reducedMotion) return;
    const timer = window.setTimeout(() => {
      ribbonRef.current?.twist(0.5);
    }, 120);
    return () => window.clearTimeout(timer);
  }, [title, reducedMotion]);

  return (
    <div
      className="terminal-ribbon-frame"
      data-testid="terminal-ribbon-title"
      title={`${title}（悬停减速 · 点击/拖拽可扭转丝带）`}
    >
      <RibbonType
        ref={ribbonRef}
        text={title}
        separator="  ✦  "
        colors={isLight ? [accentHex, '#ffffff'] : [accentHex, '#f8fafc']}
        band
        path="wave"
        ribbons={1}
        ribbonWidth={28}
        textScale={0.58}
        fontWeight={800}
        letterSpacing={0.08}
        amplitude={9}
        frequency={1.15}
        depth={26}
        twist={0.14}
        twistSpeed={0.18}
        speed={reducedMotion ? 0 : 48}
        flow={reducedMotion ? 0 : 0.3}
        tilt={-2}
        perspective={28}
        shading={0.48}
        sheen={0.55}
        hoverSpeed={0.18}
        draggable={!reducedMotion}
        clickTwist={!reducedMotion}
        intro={!reducedMotion}
        paused={reducedMotion}
        quality={1.5}
        className="!min-h-0 h-full w-full"
      />
    </div>
  );
}
