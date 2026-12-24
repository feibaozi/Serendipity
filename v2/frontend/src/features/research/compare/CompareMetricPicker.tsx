import { useMemo, useState } from 'react';
import { RotateCcw, Search, SlidersHorizontal, X } from 'lucide-react';
import type { CompareMetricGroup, CompareMetricMeta } from '../../../api/stocks';

export interface CompareMetricPickerProps {
  groups: CompareMetricGroup[];
  catalogMetrics: CompareMetricMeta[];
  selectedMetrics: string[];
  onChangeMetrics: (next: string[]) => void;
  onResetDefault: () => void;
}

function kindBadge(kind: CompareMetricMeta['kind']): { label: string; bg: string; color: string } {
  if (kind === 'timeseries') {
    return { label: '时序副图+表', bg: 'rgba(56,189,248,0.16)', color: '#38bdf8' };
  }
  if (kind === 'macro_anchor') {
    return { label: '主图宏观锚', bg: 'rgba(245,158,11,0.16)', color: '#f59e0b' };
  }
  if (kind === 'matrix') {
    return { label: '热力矩阵', bg: 'rgba(168,85,247,0.16)', color: '#a855f7' };
  }
  return { label: '仅表格', bg: 'rgba(148,163,184,0.16)', color: '#94a3b8' };
}

export function CompareMetricPicker({
  groups,
  catalogMetrics,
  selectedMetrics,
  onChangeMetrics,
  onResetDefault,
}: CompareMetricPickerProps) {
  const [open, setOpen] = useState(false);
  const [filterText, setFilterText] = useState('');

  const selectedSet = useMemo(() => new Set(selectedMetrics), [selectedMetrics]);

  const grouped = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return groups.map((g) => {
      const items = catalogMetrics.filter((m) => {
        if (m.group !== g.id) return false;
        if (!q) return true;
        return (
          m.label.toLowerCase().includes(q) ||
          m.key.toLowerCase().includes(q) ||
          m.description.toLowerCase().includes(q)
        );
      });
      return { group: g, items };
    });
  }, [groups, catalogMetrics, filterText]);

  function toggleMetric(key: string) {
    if (selectedSet.has(key)) {
      onChangeMetrics(selectedMetrics.filter((k) => k !== key));
    } else {
      onChangeMetrics([...selectedMetrics, key]);
    }
  }

  function toggleGroupAll(groupId: string) {
    const groupKeys = catalogMetrics.filter((m) => m.group === groupId).map((m) => m.key);
    const allSelected = groupKeys.every((k) => selectedSet.has(k));
    if (allSelected) {
      const drop = new Set(groupKeys);
      onChangeMetrics(selectedMetrics.filter((k) => !drop.has(k)));
    } else {
      const merged = new Set([...selectedMetrics, ...groupKeys]);
      onChangeMetrics(Array.from(merged));
    }
  }

  return (
    <div className="space-y-2" data-testid="compare-metric-picker">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="px-3 py-1.5 rounded-lg text-xs font-bold border inline-flex items-center gap-1.5 cursor-pointer"
          style={{
            background: open ? 'var(--accent)' : 'var(--surface-2)',
            color: open ? '#fff' : 'var(--fg-primary)',
            borderColor: open ? 'var(--accent)' : 'var(--border-subtle)',
          }}
          data-testid="compare-metric-picker-toggle"
        >
          <SlidersHorizontal size={13} />
          <span>+ 自由叠加指标（已选 {selectedMetrics.length} 项）</span>
        </button>

        <button
          type="button"
          onClick={onResetDefault}
          className="quiet-button px-2.5 py-1.5 text-xs inline-flex items-center gap-1"
          data-testid="compare-metric-reset-btn"
        >
          <RotateCcw size={12} />
          <span>恢复默认精简</span>
        </button>

        <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          按需零扫描：仅加载已勾选模块的数据源 · 0 LLM
        </span>
      </div>

      {open && (
        <div
          className="rounded-xl border p-3.5 space-y-3"
          style={{
            background: 'var(--surface-2-solid)',
            borderColor: 'var(--border-subtle)',
          }}
          data-testid="compare-metric-picker-drawer"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="relative flex-1 min-w-[200px] max-w-sm">
              <Search
                size={13}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                style={{ color: 'var(--fg-muted)' }}
              />
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="筛选指标名称或说明（如 主力 / ETF / PE / ERP / 相关性）…"
                className="w-full text-xs pl-7 pr-2.5 py-1.5 rounded-lg border"
                style={{
                  background: 'var(--surface-1)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
              />
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="quiet-button px-2 py-1 text-xs inline-flex items-center gap-1"
            >
              <X size={13} />
              <span>收起</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 max-h-[420px] overflow-y-auto pr-1">
            {grouped
              .filter((g) => g.items.length > 0)
              .map(({ group, items }) => {
                const countSelected = items.filter((m) => selectedSet.has(m.key)).length;
                return (
                  <div
                    key={group.id}
                    className="rounded-lg border p-2.5 space-y-2"
                    style={{
                      background: 'var(--surface-1)',
                      borderColor: 'var(--border-subtle)',
                    }}
                  >
                    <div className="flex items-center justify-between gap-2 pb-1 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
                      <span className="inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                        <span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ background: group.color }} />
                        <span>{group.label}</span>
                        <span className="font-mono text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                          ({countSelected}/{items.length})
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => toggleGroupAll(group.id)}
                        className="bg-transparent border-0 p-0 text-[11px] cursor-pointer hover:underline"
                        style={{ color: 'var(--accent)' }}
                      >
                        {countSelected === items.length ? '清空本组' : '全选本组'}
                      </button>
                    </div>

                    <div className="space-y-1">
                      {items.map((m) => {
                        const checked = selectedSet.has(m.key);
                        const badge = kindBadge(m.kind);
                        return (
                          <label
                            key={m.key}
                            title={m.description}
                            className="flex items-center justify-between gap-2 px-1.5 py-1 rounded cursor-pointer text-xs hover:opacity-90"
                            style={{
                              background: checked ? 'rgba(56, 189, 248, 0.08)' : 'transparent',
                              color: 'var(--fg-primary)',
                            }}
                          >
                            <span className="inline-flex items-center gap-1.5 min-w-0">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleMetric(m.key)}
                                data-testid={`compare-metric-chk-${m.key}`}
                              />
                              <span className="truncate">{m.label}</span>
                            </span>
                            <span
                              className="px-1.5 py-0.5 rounded text-[10px] font-semibold shrink-0"
                              style={{ background: badge.bg, color: badge.color }}
                            >
                              {badge.label}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
          </div>
        </div>
      )}
    </div>
  );
}
