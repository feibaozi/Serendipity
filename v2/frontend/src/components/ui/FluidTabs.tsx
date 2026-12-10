import React, { useId } from 'react';
import { motion } from 'motion/react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';
import { SoundEngine } from './SoundEngine';

export interface FluidTabOption<T extends string = string> {
  id: T;
  label: React.ReactNode;
  icon?: React.ReactNode;
  title?: string;
  disabled?: boolean;
}

export interface FluidTabsProps<T extends string = string> {
  options: Array<FluidTabOption<T>>;
  value: T;
  onChange: (value: T) => void;
  ariaLabel?: string;
  size?: 'sm' | 'md';
  layoutId?: string;
  className?: string;
}

export function FluidTabs<T extends string = string>({
  options,
  value,
  onChange,
  ariaLabel,
  size = 'sm',
  layoutId,
  className,
}: FluidTabsProps<T>) {
  const fallbackId = useId();
  const pillId = layoutId || `fluid-tab-pill-${fallbackId}`;
  const { reducedMotion } = useTheme();

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        'inline-flex items-center gap-0.5 rounded-xl p-1 border',
        className,
      )}
      style={{
        background: 'var(--surface-2)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      {options.map((option) => {
        const selected = option.id === value;
        return (
          <button
            key={option.id}
            type="button"
            role="tab"
            title={option.title}
            disabled={option.disabled}
            aria-selected={selected}
            onClick={() => {
              if (option.disabled || selected) return;
              SoundEngine.play('tick');
              onChange(option.id);
            }}
            className={cn(
              'fluid-tab-btn relative z-10 inline-flex items-center justify-center gap-1.5 rounded-lg border-0 bg-transparent font-semibold whitespace-nowrap transition-colors',
              size === 'sm' ? 'px-2.5 py-1 text-xs' : 'px-3.5 py-1.5 text-xs',
              option.disabled && 'opacity-45 cursor-not-allowed',
            )}
            style={{
              color: selected ? 'var(--fg-primary)' : 'var(--fg-secondary)',
            }}
          >
            {selected && (
              <motion.span
                layoutId={pillId}
                transition={
                  reducedMotion
                    ? { duration: 0 }
                    : { type: 'spring', stiffness: 460, damping: 34, mass: 0.7 }
                }
                className="absolute inset-0 -z-10 rounded-lg border"
                style={{
                  background: 'var(--surface-1-solid)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: '0 2px 8px rgba(0, 0, 0, 0.18)',
                }}
              />
            )}
            {option.icon}
            <span>{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}
