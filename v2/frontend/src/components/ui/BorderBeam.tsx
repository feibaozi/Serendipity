import React from 'react';
import { cn } from './cn';

export interface BorderBeamProps {
  children: React.ReactNode;
  active?: boolean;
  className?: string;
  innerClassName?: string;
}

export function BorderBeam({
  children,
  active = true,
  className,
  innerClassName,
}: BorderBeamProps) {
  if (!active) {
    return (
      <div
        className={cn('rounded-2xl border', className)}
        style={{
          background: 'var(--surface-1-solid)',
          borderColor: 'var(--border-subtle)',
        }}
      >
        <div className={innerClassName}>{children}</div>
      </div>
    );
  }

  return (
    <div className={cn('border-beam-wrap', className)}>
      <div className={cn('border-beam-inner', innerClassName)}>{children}</div>
    </div>
  );
}
