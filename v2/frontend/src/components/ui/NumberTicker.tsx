import { useEffect, useRef, useState } from 'react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export interface NumberTickerProps {
  value: number | null | undefined;
  decimals?: number;
  durationMs?: number;
  prefix?: string;
  suffix?: string;
  placeholder?: string;
  locale?: string;
  className?: string;
}

export function NumberTicker({
  value,
  decimals = 0,
  durationMs = 520,
  prefix = '',
  suffix = '',
  placeholder = '-',
  locale = 'zh-CN',
  className,
}: NumberTickerProps) {
  const { reducedMotion } = useTheme();
  const isValid = typeof value === 'number' && Number.isFinite(value);
  const [display, setDisplay] = useState<number>(isValid ? value : 0);
  const prevRef = useRef<number>(isValid ? value : 0);

  useEffect(() => {
    if (!isValid) return undefined;
    if (reducedMotion || durationMs <= 0) {
      prevRef.current = value;
      setDisplay(value);
      return undefined;
    }

    const from = prevRef.current;
    const to = value;
    if (from === to) {
      setDisplay(to);
      return undefined;
    }

    let rafId = 0;
    const start = performance.now();

    const step = (now: number) => {
      const progress = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = from + (to - from) * eased;
      setDisplay(next);
      if (progress < 1) {
        rafId = window.requestAnimationFrame(step);
      } else {
        prevRef.current = to;
        setDisplay(to);
      }
    };

    rafId = window.requestAnimationFrame(step);
    return () => {
      window.cancelAnimationFrame(rafId);
      prevRef.current = to;
    };
  }, [isValid, value, durationMs, reducedMotion]);

  if (!isValid) {
    return <span className={cn('tabular', className)}>{placeholder}</span>;
  }

  const formatted = display.toLocaleString(locale, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });

  return (
    <span className={cn('tabular', className)}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}
