import React from 'react';
import { cn } from './cn';
import { SoundEngine } from './SoundEngine';

export interface ShimmerButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  sound?: boolean;
}

export function ShimmerButton({
  className,
  children,
  sound = true,
  onClick,
  type = 'button',
  ...rest
}: ShimmerButtonProps) {
  return (
    <button
      type={type}
      onClick={(event) => {
        if (sound) SoundEngine.play('pop');
        onClick?.(event);
      }}
      className={cn('shimmer-btn rounded-xl px-3.5 py-2 text-xs', className)}
      {...rest}
    >
      {children}
    </button>
  );
}
