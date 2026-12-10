import { useEffect, useRef } from 'react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export type ThinkingOrbsMode = 'orbit' | 'pulse' | 'wave';

export interface ThinkingOrbsProps {
  mode?: ThinkingOrbsMode;
  size?: number;
  boost?: number;
  className?: string;
}

const ORB_COLORS = [
  'rgba(45, 212, 191, 0.92)',
  'rgba(56, 189, 248, 0.88)',
  'rgba(245, 158, 11, 0.84)',
  'rgba(244, 63, 94, 0.80)',
];

export function ThinkingOrbs({
  mode = 'orbit',
  size = 56,
  boost = 1,
  className,
}: ThinkingOrbsProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const { reducedMotion } = useTheme();

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cx = size / 2;
    const cy = size / 2;
    const baseRadius = size * 0.22;
    const orbSize = Math.max(3.2, size * 0.085);

    const renderFrame = (t: number) => {
      ctx.clearRect(0, 0, size, size);
      for (let i = 0; i < 4; i++) {
        let x = cx;
        let y = cy;
        let r = orbSize;

        if (mode === 'orbit') {
          const angle = t * 1.45 + (i * Math.PI) / 2;
          x = cx + Math.cos(angle) * (baseRadius + Math.sin(t * 2 + i) * (size * 0.05));
          y = cy + Math.sin(angle) * (baseRadius * 0.82 + Math.cos(t * 1.8 + i) * (size * 0.06));
          r = orbSize + Math.sin(t * 2.8 + i) * 1.2;
        } else if (mode === 'pulse') {
          const angle = (i * Math.PI) / 2 + Math.PI / 4;
          const dist = baseRadius * (0.72 + 0.35 * Math.sin(t * 2.4 + i * 0.8));
          x = cx + Math.cos(angle) * dist;
          y = cy + Math.sin(angle) * dist;
          r = orbSize * (0.85 + 0.3 * Math.cos(t * 2.4 + i));
        } else {
          const spacing = size / 5;
          x = spacing * (i + 1);
          y = cy + Math.sin(t * 3 + i * 0.9) * (size * 0.16);
          r = orbSize * 0.9;
        }

        ctx.fillStyle = ORB_COLORS[i];
        ctx.beginPath();
        ctx.arc(x, y, Math.max(2, r), 0, Math.PI * 2);
        ctx.fill();
      }
    };

    if (reducedMotion) {
      renderFrame(0.6);
      return undefined;
    }

    let rafId = 0;
    let phase = 0;
    const loop = () => {
      phase += 0.028 * Math.max(0.5, boost);
      renderFrame(phase);
      rafId = window.requestAnimationFrame(loop);
    };
    rafId = window.requestAnimationFrame(loop);
    return () => window.cancelAnimationFrame(rafId);
  }, [mode, size, boost, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      style={{ width: size, height: size }}
      className={cn('block shrink-0', className)}
      aria-hidden="true"
    />
  );
}
