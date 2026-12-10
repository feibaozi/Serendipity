import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export interface MarqueeTickerItem {
  id: string;
  label: string;
  value: string;
  changeText?: string;
  tone?: 'up' | 'down' | 'neutral' | 'accent';
  onClick?: () => void;
}

export interface MarketMarqueeProps {
  items: MarqueeTickerItem[];
  className?: string;
}

function toneColor(tone?: MarqueeTickerItem['tone']): string {
  if (tone === 'up') return 'var(--up)';
  if (tone === 'down') return 'var(--down)';
  if (tone === 'accent') return 'var(--accent)';
  return 'var(--fg-muted)';
}

export function MarketMarquee({ items, className }: MarketMarqueeProps) {
  const { reducedMotion } = useTheme();
  if (!items.length) return null;

  const displayItems = reducedMotion ? items : [...items, ...items];

  return (
    <div
      className={cn('marquee-wrap py-1.5 border-t', reducedMotion && 'overflow-x-auto', className)}
      style={{
        borderColor: 'var(--border-subtle)',
        background: 'color-mix(in srgb, var(--surface-2-solid) 62%, transparent)',
      }}
      aria-label="只读本地行情跑马灯"
    >
      <div className={cn('marquee-track text-xs tabular', reducedMotion && 'px-3')}>
        {displayItems.map((item, idx) => {
          const isInteractive = Boolean(item.onClick);
          const pillStyle = {
            background: 'var(--surface-1)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--fg-primary)',
          };
          const content = (
            <>
              <span className="font-semibold whitespace-nowrap">{item.label}</span>
              <span className="font-mono whitespace-nowrap" style={{ color: 'var(--fg-muted)' }}>
                {item.value}
              </span>
              {item.changeText && (
                <span className="font-bold whitespace-nowrap" style={{ color: toneColor(item.tone) }}>
                  {item.changeText}
                </span>
              )}
            </>
          );

          if (isInteractive) {
            return (
              <button
                key={`${item.id}-${idx}`}
                type="button"
                onClick={item.onClick}
                className="inline-flex items-center gap-2 px-3 py-1 rounded-full border text-xs transition hover:border-accent"
                style={pillStyle}
              >
                {content}
              </button>
            );
          }

          return (
            <div
              key={`${item.id}-${idx}`}
              className="inline-flex items-center gap-2 px-3 py-1 rounded-full border text-xs"
              style={pillStyle}
            >
              {content}
            </div>
          );
        })}
      </div>
    </div>
  );
}
