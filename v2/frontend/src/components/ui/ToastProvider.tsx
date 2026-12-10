import { Toaster, toast } from 'sonner';
import { useTheme } from '../../features/theme/ThemeProvider';

export function ToastProvider() {
  const { theme } = useTheme();
  return (
    <Toaster
      theme={theme}
      position="top-right"
      offset={72}
      richColors
      closeButton
      visibleToasts={4}
      toastOptions={{
        style: {
          background: 'var(--surface-1-solid)',
          border: '1px solid var(--border-subtle)',
          color: 'var(--fg-primary)',
          boxShadow: 'var(--shadow-card)',
        },
      }}
    />
  );
}

export { toast };
