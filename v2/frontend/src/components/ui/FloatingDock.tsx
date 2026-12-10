import React, { useCallback, useRef, useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';
import { SoundEngine } from './SoundEngine';

export interface FloatingDockItem {
  id: string;
  label: string;
  icon: React.ReactNode;
  active?: boolean;
  dividerBefore?: boolean;
  onClick: () => void;
}

export interface FloatingDockProps {
  items: FloatingDockItem[];
  className?: string;
}

export function FloatingDock({ items, className }: FloatingDockProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mouseX, setMouseX] = useState<number | null>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const { reducedMotion } = useTheme();

  const handleMouseMove = useCallback(
    (event: React.MouseEvent<HTMLElement>) => {
      if (reducedMotion) return;
      setMouseX(event.clientX);
    },
    [reducedMotion],
  );

  const handleMouseLeave = useCallback(() => {
    setMouseX(null);
  }, []);

  if (collapsed) {
    return (
      <div
        className={cn('floating-dock-shell', className)}
        style={{ padding: '4px 10px', borderRadius: 9999 }}
      >
        <button
          type="button"
          onClick={() => {
            SoundEngine.play('tick');
            setCollapsed(false);
          }}
          className="inline-flex items-center gap-1.5 border-0 bg-transparent text-xs font-semibold px-1 py-0.5"
          style={{ color: 'var(--fg-secondary)' }}
          aria-label="展开快捷导航栏"
        >
          <ChevronUp size={14} />
          <span>快捷栏</span>
        </button>
      </div>
    );
  }

  return (
    <nav
      aria-label="磁吸悬浮快捷导航"
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className={cn('floating-dock-shell', className)}
    >
      {items.map((item, idx) => {
        let scale = 1;
        let translateY = 0;
        if (!reducedMotion && mouseX !== null) {
          const el = itemRefs.current[idx];
          if (el) {
            const rect = el.getBoundingClientRect();
            const center = rect.left + rect.width / 2;
            const dist = Math.abs(mouseX - center);
            if (dist < 110) {
              const factor = 1 - dist / 110;
              scale = 1 + factor * 0.34;
              translateY = -factor * 8;
            }
          }
        }

        return (
          <React.Fragment key={item.id}>
            {item.dividerBefore && (
              <span
                className="w-px h-6 mx-0.5 self-center"
                style={{ background: 'var(--border-subtle)' }}
                aria-hidden="true"
              />
            )}
            <button
              ref={(el) => {
                itemRefs.current[idx] = el;
              }}
              type="button"
              data-active={String(Boolean(item.active))}
              aria-label={item.label}
              onClick={() => {
                SoundEngine.play('tick');
                item.onClick();
              }}
              className="dock-btn"
              style={
                !reducedMotion && (scale !== 1 || translateY !== 0)
                  ? { transform: `translateY(${translateY.toFixed(1)}px) scale(${scale.toFixed(3)})` }
                  : undefined
              }
            >
              <span className="dock-tooltip">{item.label}</span>
              {item.icon}
            </button>
          </React.Fragment>
        );
      })}
      <span
        className="w-px h-6 mx-0.5 self-center"
        style={{ background: 'var(--border-subtle)' }}
        aria-hidden="true"
      />
      <button
        type="button"
        aria-label="收起快捷导航栏"
        title="收起快捷导航栏"
        onClick={() => {
          SoundEngine.play('tick');
          setCollapsed(true);
        }}
        className="dock-btn"
        style={{ width: 30, height: 30 }}
      >
        <span className="dock-tooltip">收起快捷栏</span>
        <ChevronDown size={15} />
      </button>
    </nav>
  );
}
