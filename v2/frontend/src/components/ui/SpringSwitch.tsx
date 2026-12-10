import { cn } from './cn';
import { SoundEngine } from './SoundEngine';

export interface SpringSwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  ariaLabel?: string;
  disabled?: boolean;
  className?: string;
}

export function SpringSwitch({
  checked,
  onChange,
  ariaLabel,
  disabled = false,
  className,
}: SpringSwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      disabled={disabled}
      data-checked={String(checked)}
      onClick={() => {
        if (disabled) return;
        SoundEngine.play('pop');
        onChange(!checked);
      }}
      className={cn('spring-switch', disabled && 'opacity-50 cursor-not-allowed', className)}
    >
      <span className="spring-switch-thumb" aria-hidden="true" />
    </button>
  );
}
