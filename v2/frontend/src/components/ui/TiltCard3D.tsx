import React, { useCallback, useRef } from 'react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export interface TiltCard3DProps extends React.HTMLAttributes<HTMLDivElement> {
  maxTiltDeg?: number;
  glare?: boolean;
}

export function TiltCard3D({
  className,
  children,
  maxTiltDeg = 10,
  glare = true,
  onMouseMove,
  onMouseLeave,
  ...rest
}: TiltCard3DProps) {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const { reducedMotion } = useTheme();

  const handleMouseMove = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (!reducedMotion && cardRef.current) {
        const rect = cardRef.current.getBoundingClientRect();
        const px = (event.clientX - rect.left) / rect.width;
        const py = (event.clientY - rect.top) / rect.height;
        const rx = (0.5 - py) * maxTiltDeg;
        const ry = (px - 0.5) * maxTiltDeg;
        cardRef.current.style.transform = `rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
        cardRef.current.style.setProperty('--gx', `${(px * 100).toFixed(1)}%`);
        cardRef.current.style.setProperty('--gy', `${(py * 100).toFixed(1)}%`);
      }
      onMouseMove?.(event);
    },
    [maxTiltDeg, reducedMotion, onMouseMove],
  );

  const handleMouseLeave = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (cardRef.current) {
        cardRef.current.style.transform = 'rotateX(0deg) rotateY(0deg)';
      }
      onMouseLeave?.(event);
    },
    [onMouseLeave],
  );

  return (
    <div className="tilt-scene">
      <div
        ref={cardRef}
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
        className={cn('tilt-card magic-card rounded-2xl relative', className)}
        {...rest}
      >
        {glare && !reducedMotion && <div className="tilt-glare" aria-hidden="true" />}
        {children}
      </div>
    </div>
  );
}
