import {
  CalendarClock,
  Cpu,
  Database,
  FlaskConical,
  Newspaper,
  RefreshCw,
} from 'lucide-react';
import type { CommandStripData, CommandStripItem } from '../../api/workspace';
import type { ViewKey } from '../shell/navigation';

export interface CommandStripBarProps {
  data: CommandStripData | null;
  loading: boolean;
  error: string | null;
  onNavigateView: (view: ViewKey) => void;
  onRefresh: () => void;
}

function itemIcon(id: string) {
  switch (id) {
    case 'qdc_watermark':
      return <Database size={14} />;
    case 'news_inbox':
      return <Newspaper size={14} />;
    case 'research_settlement':
      return <CalendarClock size={14} />;
    case 'quant_paper':
      return <Cpu size={14} />;
    case 'single_agent_lab':
      return <FlaskConical size={14} />;
    default:
      return <Database size={14} />;
  }
}

function levelStyles(level: CommandStripItem['level']): {
  dot: string;
  border: string;
  bg: string;
  badgeBg: string;
  badgeColor: string;
} {
  if (level === 'warn') {
    return {
      dot: 'var(--up)',
      border: 'color-mix(in srgb, var(--gold) 48%, var(--border-subtle))',
      bg: 'color-mix(in srgb, var(--gold-bg) 55%, var(--surface-1))',
      badgeBg: 'var(--gold-bg)',
      badgeColor: 'var(--gold)',
    };
  }
  if (level === 'ok') {
    return {
      dot: 'var(--down)',
      border: 'var(--border-subtle)',
      bg: 'var(--surface-1)',
      badgeBg: 'var(--down-bg)',
      badgeColor: 'var(--down)',
    };
  }
  if (level === 'info') {
    return {
      dot: 'var(--accent)',
      border: 'color-mix(in srgb, var(--accent) 36%, var(--border-subtle))',
      bg: 'var(--surface-1)',
      badgeBg: 'var(--accent-soft)',
      badgeColor: 'var(--accent)',
    };
  }
  return {
    dot: 'var(--fg-muted)',
    border: 'var(--border-subtle)',
    bg: 'var(--surface-1)',
    badgeBg: 'var(--surface-2)',
    badgeColor: 'var(--fg-muted)',
  };
}

const VALID_VIEWS: ReadonlySet<string> = new Set<ViewKey>([
  'workspace',
  'discovery',
  'domain',
  'stock',
  'news',
  'research',
  'backtest',
  'quant',
  'admin',
]);

export function CommandStripBar({
  data,
  loading,
  error,
  onNavigateView,
  onRefresh,
}: CommandStripBarProps) {
  const items = data?.items ?? [];

  function handleActivate(item: CommandStripItem) {
    if (item.target_tool === 'research-lab') {
      window.location.href = '/?tool=research-lab';
      return;
    }
    if (item.target_view && VALID_VIEWS.has(item.target_view)) {
      onNavigateView(item.target_view as ViewKey);
    }
  }

  return (
    <section
      className="rounded-2xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5"
      style={{
        background: 'var(--surface-1)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--rim-highlight)',
      }}
      aria-label="全站每日盘后指挥条"
      data-panel="command-strip-bar"
    >
      <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
        <span
          className="text-[11px] font-extrabold tracking-wide uppercase px-2 py-1 rounded-lg shrink-0"
          style={{
            background: 'var(--accent-soft)',
            color: 'var(--accent)',
          }}
        >
          每日指挥条
        </span>

        {items.length > 0 ? (
          items.map((item) => {
            const st = levelStyles(item.level);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleActivate(item)}
                title={`${item.label}：${item.summary}（只读脉冲，点击直达）`}
                data-command-capsule={item.id}
                data-level={item.level}
                className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-xs transition hover:border-accent cursor-pointer"
                style={{
                  background: st.bg,
                  borderColor: st.border,
                  color: 'var(--fg-primary)',
                }}
              >
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ background: st.dot }}
                  aria-hidden="true"
                />
                <span style={{ color: 'var(--fg-secondary)' }} aria-hidden="true">
                  {itemIcon(item.id)}
                </span>
                <span className="font-semibold whitespace-nowrap">{item.label}</span>
                <span
                  className="px-1.5 py-0.5 rounded-md text-[11px] font-bold tabular whitespace-nowrap"
                  style={{
                    background: st.badgeBg,
                    color: st.badgeColor,
                  }}
                >
                  {item.badge_text}
                </span>
              </button>
            );
          })
        ) : (
          <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
            {loading
              ? '正在读取全站 5 项只读待办脉冲…'
              : error
                ? `指挥条加载降级：${error}`
                : '暂无指挥条脉冲数据'}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {data && (
          <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            {data.attention_count > 0 ? `${data.attention_count} 项待关注` : '全站已对齐'} · 0 LLM
          </span>
        )}
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          title="刷新全站只读待办脉冲"
          aria-label="刷新全站只读待办脉冲"
          className="inline-flex items-center justify-center w-7 h-7 rounded-lg border transition cursor-pointer"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--fg-secondary)',
          }}
        >
          <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>
    </section>
  );
}
