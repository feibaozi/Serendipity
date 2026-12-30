import React, { useRef, useState } from 'react';
import { motion } from 'motion/react';
import { cn } from '@/lib/cn';

interface SpotlightCardProps {
  children: React.ReactNode;
  className?: string;
  spotlightColor?: string;
  onClick?: () => void;
  hoverLift?: boolean;
}

export function SpotlightCard({
  children,
  className,
  spotlightColor = 'var(--spotlight-color)',
  onClick,
  hoverLift = true,
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [pos, setPos] = useState({ x: 0, y: 0, active: false });

  const handleMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = ref.current?.getBoundingClientRect();
    if (!rect) return;
    setPos({
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
      active: true,
    });
  };

  return (
    <motion.div
      ref={ref}
      onMouseMove={handleMove}
      onMouseLeave={() => setPos((p) => ({ ...p, active: false }))}
      onClick={onClick}
      whileHover={hoverLift ? { y: -3 } : undefined}
      transition={{ type: 'spring', stiffness: 320, damping: 28 }}
      className={cn(
        'paper-card relative overflow-hidden rounded-2xl transition-colors duration-200',
        onClick && 'cursor-pointer',
        className,
      )}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 transition-opacity duration-300"
        style={{
          opacity: pos.active ? 1 : 0,
          background: `radial-gradient(380px circle at ${pos.x}px ${pos.y}px, ${spotlightColor}, transparent 68%)`,
        }}
      />
      <div className="relative z-10 h-full">{children}</div>
    </motion.div>
  );
}
