import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';

export interface SpotlightBackdropProps {
  className?: string;
}

export function SpotlightBackdrop({ className }: SpotlightBackdropProps) {
  const { reducedMotion } = useTheme();
  if (reducedMotion) return null;

  return (
    <div className={cn('aurora-layer', className)} aria-hidden="true">
      <div
        className="aurora-blob"
        style={{
          width: 440,
          height: 440,
          top: -150,
          left: -100,
          background: '#14b8a6',
        }}
      />
      <div
        className="aurora-blob"
        style={{
          width: 390,
          height: 390,
          top: 120,
          right: -120,
          background: '#0ea5e9',
          animationDelay: '-5s',
        }}
      />
      <div
        className="aurora-blob"
        style={{
          width: 340,
          height: 340,
          bottom: -140,
          left: '36%',
          background: '#f59e0b',
          animationDelay: '-9s',
        }}
      />
    </div>
  );
}
