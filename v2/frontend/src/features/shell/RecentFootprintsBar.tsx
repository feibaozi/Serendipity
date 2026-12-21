import { Clock, Network, Sparkles, Target, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { ViewKey } from './navigation';

export interface FootprintItem {
  id: string;
  kind: 'stock' | 'domain' | 'object';
  label: string;
  target: string;
  ts: number;
}

const STORAGE_KEY = 'serendipity_os_recent_footprints_v1';
const MAX_FOOTPRINTS = 5;
const EVENT_NAME = 'serendipity:footprints-updated';

export function readFootprints(): FootprintItem[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? (parsed as FootprintItem[]).slice(0, MAX_FOOTPRINTS) : [];
  } catch {
    return [];
  }
}

export function recordFootprint(item: Omit<FootprintItem, 'ts'>): void {
  if (!item.id || !item.label) return;
  const existing = readFootprints().filter((x) => !(x.kind === item.kind && x.id === item.id));
  const next: FootprintItem[] = [{ ...item, ts: Date.now() }, ...existing].slice(0, MAX_FOOTPRINTS);
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    window.dispatchEvent(new CustomEvent(EVENT_NAME));
  } catch {
    // ignore storage errors
  }
}

export function clearFootprints(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
    window.dispatchEvent(new CustomEvent(EVENT_NAME));
  } catch {
    // ignore
  }
}

interface RecentFootprintsBarProps {
  onPickStock: (symbol: string) => void;
  onSelectDomain: (domainId: string) => void;
  onNavigateView: (view: ViewKey) => void;
}

export function RecentFootprintsBar({
  onPickStock,
  onSelectDomain,
  onNavigateView,
}: RecentFootprintsBarProps) {
  const [items, setItems] = useState<FootprintItem[]>(() => readFootprints());

  useEffect(() => {
    const sync = () => setItems(readFootprints());
    window.addEventListener(EVENT_NAME, sync);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener(EVENT_NAME, sync);
      window.removeEventListener('storage', sync);
    };
  }, []);

  if (items.length === 0) return null;

  return (
    <div
      className="flex flex-wrap items-center gap-2 px-3 py-1.5 rounded-xl border text-xs"
      style={{
        background: 'var(--surface-2)',
        borderColor: 'var(--border-subtle)',
        color: 'var(--fg-secondary)',
      }}
      aria-label="最近浏览足迹"
      data-testid="recent-footprints-bar"
    >
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
        <Clock size={12} />
        <span>最近足迹</span>
      </span>
      <div className="flex flex-wrap items-center gap-1.5 flex-1">
        {items.map((item) => (
          <button
            key={`${item.kind}-${item.id}`}
            type="button"
            data-footprint={`${item.kind}:${item.id}`}
            onClick={() => {
              if (item.kind === 'stock') {
                onPickStock(item.target);
              } else if (item.kind === 'domain') {
                onSelectDomain(item.target);
                onNavigateView('domain');
              } else {
                window.location.href = `/?view=domain&section=objects&object_id=${encodeURIComponent(item.target)}`;
              }
            }}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border text-[11px] font-medium cursor-pointer"
            style={{
              background: 'var(--surface-1-solid)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          >
            {item.kind === 'stock' && <Target size={11} style={{ color: 'var(--accent)' }} />}
            {item.kind === 'domain' && <Network size={11} style={{ color: 'var(--up)' }} />}
            {item.kind === 'object' && <Sparkles size={11} style={{ color: 'var(--warn)' }} />}
            <span>{item.label}</span>
          </button>
        ))}
      </div>
      <button
        type="button"
        onClick={clearFootprints}
        title="清空最近足迹"
        className="p-0.5 rounded cursor-pointer"
        style={{ color: 'var(--fg-muted)' }}
      >
        <X size={12} />
      </button>
    </div>
  );
}
