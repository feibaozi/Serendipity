import React, { useCallback, useRef } from 'react';
import { cn } from './cn';

export interface MagicCardProps extends React.HTMLAttributes<HTMLDivElement> {
  spotlight?: boolean;
  as?: 'div' | 'section' | 'article';
}

export function MagicCard({
  className,
  children,
  spotlight = true,
  as = 'div',
  onMouseMove,
  ...rest
}: MagicCardProps) {
  const ref = useRef<HTMLElement | null>(null);

  const handleMouseMove = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (spotlight && ref.current) {
        const rect = ref.current.getBoundingClientRect();
        ref.current.style.setProperty('--mx', `${event.clientX - rect.left}px`);
        ref.current.style.setProperty('--my', `${event.clientY - rect.top}px`);
      }
      onMouseMove?.(event);
    },
    [spotlight, onMouseMove],
  );

  const Component = as as React.ElementType;

  return (
    <Component
      ref={ref}
      onMouseMove={handleMouseMove}
      className={cn('magic-card rounded-2xl', className)}
      {...rest}
    >
      {children}
    </Component>
  );
}
