export function signedClass(value: unknown): string {
  const num = Number(value);
  if (!Number.isFinite(num) || num === 0) return 'flat';
  return num > 0 ? 'positive' : 'negative';
}

export function formatReturnPct(value: unknown, digits = 2): string {
  const num = Number(value);
  if (value == null || value === '' || !Number.isFinite(num)) return '-';
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(digits)}%`;
}

export function returnColor(value: unknown): string {
  const num = Number(value);
  if (value == null || value === '' || !Number.isFinite(num) || num === 0) return 'var(--fg-secondary)';
  return num > 0 ? 'var(--up)' : 'var(--down)';
}

export function researchSourceBadge(eventType: string | undefined, sourceSurface?: string): {
  label: string;
  bg: string;
  color: string;
} {
  if (sourceSurface === 'stock') {
    return { label: '个股尽调', bg: 'rgba(59, 130, 246, 0.14)', color: 'var(--accent)' };
  }
  if (sourceSurface === 'backtest') {
    return { label: '题材快检', bg: 'rgba(16, 185, 129, 0.14)', color: 'var(--up)' };
  }
  if (sourceSurface === 'domain' || eventType === 'theme_push') {
    return { label: '领域作战', bg: 'rgba(245, 158, 11, 0.15)', color: 'var(--gold)' };
  }
  if (eventType === 'historical_signal_confirmed') {
    return { label: '历史回放', bg: 'rgba(168, 85, 247, 0.14)', color: '#a855f7' };
  }
  return { label: '手动假设', bg: 'rgba(148, 163, 184, 0.15)', color: 'var(--fg-secondary)' };
}
