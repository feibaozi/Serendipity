import type { LucideIcon } from 'lucide-react';

export type AdminSubWorkspaceItem = {
  key: string;
  label: string;
  hint: string;
  icon: LucideIcon;
};

export function AdminSubWorkspaceNav({ title, subtitle, items, activeKey, onSelect, panelIds }: {
  title: string;
  subtitle: string;
  items: AdminSubWorkspaceItem[];
  activeKey: string;
  onSelect: (key: string) => void;
  panelIds?: Record<string, string>;
}) {
  const focusTab = (index: number) => {
    const nextKey = items[(index + items.length) % items.length]?.key;
    if (!nextKey) return;
    onSelect(nextKey);
    window.requestAnimationFrame(() => document.getElementById('admin-sub-workspace-tab-' + nextKey)?.focus());
  };
  const moveFocus = (currentKey: string, offset: number) => {
    focusTab(items.findIndex((item) => item.key === currentKey) + offset);
  };

  return (
    <nav className='admin-sub-workspace-nav' aria-label={title} role='tablist'>
      <div className='admin-sub-workspace-copy'>
        <strong>{title}</strong>
        <small>{subtitle}</small>
      </div>
      <div className='admin-sub-workspace-items'>
        {items.map(({ key, label, hint, icon: Icon }) => (
          <button
            key={key}
            type='button'
            role='tab'
            id={'admin-sub-workspace-tab-' + key}
            aria-controls={panelIds?.[key]}
            aria-selected={activeKey === key}
            tabIndex={activeKey === key ? 0 : -1}
            className={'admin-sub-workspace-item' + (activeKey === key ? ' is-active' : '')}
            title={hint}
            onClick={() => onSelect(key)}
            onKeyDown={(event) => {
              if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                event.preventDefault();
                moveFocus(key, 1);
              } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
                event.preventDefault();
                moveFocus(key, -1);
              } else if (event.key === 'Home') {
                event.preventDefault();
                focusTab(0);
              } else if (event.key === 'End') {
                event.preventDefault();
                focusTab(items.length - 1);
              }
            }}
          >
            <Icon size={15} />
            <span>{label}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}
