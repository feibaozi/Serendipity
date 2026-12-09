import { useEffect, type ReactNode } from 'react';
import { X } from 'lucide-react';

type AdminTaskDrawerProps = {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
};

export function AdminTaskDrawer({ open, title, subtitle, onClose, children }: AdminTaskDrawerProps) {
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [onClose, open]);

  if (!open) return null;

  return (
    <div className="admin-task-drawer-layer" role="presentation">
      <button type="button" className="admin-task-drawer-backdrop" aria-label="关闭任务详情" onClick={onClose} />
      <aside className="admin-task-drawer" role="dialog" aria-modal="true" aria-label={title}>
        <header className="admin-task-drawer-header">
          <div>
            <strong>{title}</strong>
            {subtitle && <small>{subtitle}</small>}
          </div>
          <button type="button" className="icon-button" title="关闭详情" aria-label="关闭详情" onClick={onClose}>
            <X size={17} />
          </button>
        </header>
        <div className="admin-task-drawer-body">{children}</div>
      </aside>
    </div>
  );
}
