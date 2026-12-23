import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Archive,
  ArrowRight,
  BarChart3,
  CalendarClock,
  Cpu,
  Database,
  FlaskConical,
  Layers,
  Moon,
  Network,
  Newspaper,
  Search,
  Sparkles,
  Star,
  Sun,
  Target,
  X,
} from 'lucide-react';
import {
  createPersonalBackup,
  fetchGlobalSearch,
  type DomainListItem,
  type GlobalSearchCandidate,
} from '../../api/client';
import { toast } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';
import type { ViewKey } from './navigation';

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  domains: DomainListItem[];
  selectedDomain: string;
  onNavigateView: (view: ViewKey) => void;
  onSelectDomain: (domainId: string) => void;
  onPickStock: (symbol: string) => void;
  onOpenTool: (tool: 'visual-workbench' | 'research-lab') => void;
  onNavigateUrl?: (url: string) => void;
}

interface PaletteRow {
  id: string;
  group: string;
  title: string;
  subtitle: string;
  badge: string;
  icon: 'stock' | 'watchlist' | 'object' | 'domain' | 'board' | 'action' | 'view';
  onSelect: () => void;
}

export default function CommandPalette({
  open,
  onOpenChange,
  domains,
  onNavigateView,
  onSelectDomain,
  onPickStock,
  onOpenTool,
}: CommandPaletteProps) {
  const { theme, setTheme } = useTheme();
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [remoteItems, setRemoteItems] = useState<GlobalSearchCandidate[]>([]);
  const [elapsedMs, setElapsedMs] = useState<number | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [backingUp, setBackingUp] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setRemoteItems([]);
    setElapsedMs(null);
    setActiveIndex(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setRemoteItems([]);
      setElapsedMs(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(() => {
      fetchGlobalSearch(trimmed, 20)
        .then((res) => {
          if (cancelled) return;
          setRemoteItems(res.data?.items ?? []);
          setElapsedMs(res.data?.elapsed_ms ?? null);
        })
        .catch(() => {
          if (!cancelled) setRemoteItems([]);
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 120);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const rows = useMemo<PaletteRow[]>(() => {
    const q = query.trim().toLowerCase();
    const list: PaletteRow[] = [];

    // 1. Remote cross-DB search candidates
    for (const item of remoteItems) {
      list.push({
        id: `remote-${item.entity_type}-${item.id}`,
        group:
          item.entity_type === 'watchlist'
            ? '个人自选池'
            : item.entity_type === 'stock'
              ? 'A 股标的'
              : item.entity_type === 'object'
                ? '标准对象'
                : item.entity_type === 'domain'
                  ? '产业领域'
                  : '东财板块',
        title: item.title,
        subtitle: item.subtitle,
        badge: item.badge,
        icon: item.entity_type,
        onSelect: () => {
          onOpenChange(false);
          if (item.entity_type === 'stock' || item.entity_type === 'watchlist') {
            const sym = item.target_params.symbol || item.id.split('.')[0];
            onPickStock(sym);
          } else if (item.entity_type === 'domain') {
            const did = item.target_params.domain_id || item.id;
            onSelectDomain(did);
            onNavigateView('domain');
          } else if (item.entity_type === 'board') {
            onNavigateView('discovery');
          } else {
            window.location.href = item.url;
          }
        },
      });
    }

    // 2. Built-in quick actions (0 LLM)
    const quickActions: Array<{
      id: string;
      title: string;
      subtitle: string;
      keywords: string;
      badge: string;
      onSelect: () => void;
    }> = [
      {
        id: 'act-backup',
        title: backingUp ? '正在执行个人资产冷备…' : '一键冷备个人资产（WAL 在线快照）',
        subtitle: '打包 serendipity_app.sqlite + 领域/图谱配置（严格不含 .env · 0 LLM）',
        keywords: '冷备 备份 backup zip snapshot 个人资产',
        badge: '冷备',
        onSelect: () => {
          if (backingUp) return;
          setBackingUp(true);
          createPersonalBackup()
            .then((res) => {
              if (!res.ok || !res.data) throw new Error(res.error || '冷备失败');
              toast.success(`个人资产冷备完成：${res.data.archive_name}`, {
                description: `quick_check=${res.data.sqlite_quick_check} · 保留 ${res.data.retained_count}/${res.data.max_backups} 份`,
              });
              onOpenChange(false);
            })
            .catch((err: Error) => toast.error(err.message))
            .finally(() => setBackingUp(false));
        },
      },
      {
        id: 'act-eod',
        title: '运行盘后一键更新（QDC EOD）',
        subtitle: '前往系统管理触发 QDC 9 域同步与盘后快照（默认 0 LLM）',
        keywords: '盘后 更新 eod qdc 同步 admin 系统管理',
        badge: '运维',
        onSelect: () => {
          onOpenChange(false);
          onNavigateView('admin');
        },
      },
      {
        id: 'act-hypothesis',
        title: '新建研究假设 / 查看假设账本',
        subtitle: '前往个股验证 · 假设账本管理 T+5/10/20 跟踪事件',
        keywords: '研究 假设 账本 research hypothesis 结算',
        badge: '研究',
        onSelect: () => {
          onOpenChange(false);
          onNavigateView('research');
        },
      },
      {
        id: 'act-theme',
        title: theme === 'dark' ? '切换至浅色研报主题' : '切换至暗夜金融终端主题',
        subtitle: '双主题即时切换（Tailwind v4 + CSS Tokens）',
        keywords: '主题 暗夜 浅色 theme dark light',
        badge: '主题',
        onSelect: () => {
          const next = theme === 'dark' ? 'light' : 'dark';
          setTheme(next);
          toast.success(next === 'dark' ? '已切换至暗夜金融终端主题' : '已切换至浅色研报主题');
          onOpenChange(false);
        },
      },
      {
        id: 'act-visual-wb',
        title: '打开 3D/2D 图谱全屏工作台',
        subtitle: '查看全局标准对象 rev=4 边角色/极性与纯度暴露',
        keywords: '图谱 工作台 3d 2d visual workbench graph',
        badge: '工具',
        onSelect: () => {
          onOpenChange(false);
          onOpenTool('visual-workbench');
        },
      },
      {
        id: 'act-research-lab',
        title: '打开单 Agent 研究实验室',
        subtitle: '受控方案 A 桥接与无网 Docker 沙箱研究计算',
        keywords: '单 agent 实验室 research lab docker',
        badge: '工具',
        onSelect: () => {
          onOpenChange(false);
          onOpenTool('research-lab');
        },
      },
    ];

    for (const act of quickActions) {
      if (
        !q ||
        act.title.toLowerCase().includes(q) ||
        act.subtitle.toLowerCase().includes(q) ||
        act.keywords.toLowerCase().includes(q)
      ) {
        list.push({
          id: act.id,
          group: '快捷动作',
          title: act.title,
          subtitle: act.subtitle,
          badge: act.badge,
          icon: 'action',
          onSelect: act.onSelect,
        });
      }
    }

    // 3. When query is empty, show 5 primary zones + configured domains
    if (!q) {
      const zoneItems: Array<{ view: ViewKey; title: string; subtitle: string }> = [
        { view: 'workspace', title: '1. 盘面总控（今日驾驶舱 / 板块发现）', subtitle: '市场气候、自选池、模拟盘与板块轮动雷达' },
        { view: 'domain', title: '2. 产业图谱（领域作战图 / 对象百科）', subtitle: '产业链热力、标准对象百科与树形编辑' },
        { view: 'news', title: '3. 新闻情报（QDC 四桶收件箱）', subtitle: '0-LLM 四桶分流、深读抽屉与未入图实体线索' },
        { view: 'stock', title: '4. 个股验证（尽调 / 假设账本 / 题材快检）', subtitle: '个股 5 域尽调、研究假设追踪与纯度回测' },
        { view: 'quant', title: '5. 量化工作坊（因子中心 / 回测 / 模拟盘）', subtitle: '6 个独门 PIT 因子、策略实验室与盘后模拟盘' },
        { view: 'global_ref', title: '6. 外部参考（商品 / 航运 / 美股13F / 港股CCASS / 关税制裁 / 宏观）', subtitle: '0-LLM 规则玻璃箱解读、本地新闻佐证与按需 AI 专题研判' },
      ];
      for (const z of zoneItems) {
        list.push({
          id: `zone-${z.view}`,
          group: '六大认知主战区',
          title: z.title,
          subtitle: z.subtitle,
          badge: '主战区',
          icon: 'view',
          onSelect: () => {
            onOpenChange(false);
            onNavigateView(z.view);
          },
        });
      }
      for (const dom of domains.slice(0, 6)) {
        list.push({
          id: `dom-local-${dom.domain_id}`,
          group: '已建产业领域',
          title: dom.name || dom.domain_id,
          subtitle: dom.description || `domain_id: ${dom.domain_id}`,
          badge: '领域',
          icon: 'domain',
          onSelect: () => {
            onOpenChange(false);
            onSelectDomain(dom.domain_id);
            onNavigateView('domain');
          },
        });
      }
    }

    return list;
  }, [remoteItems, query, backingUp, theme, domains, onOpenChange, onPickStock, onSelectDomain, onNavigateView, onOpenTool, setTheme]);

  useEffect(() => {
    setActiveIndex(0);
  }, [rows.length, query]);

  if (!open) return null;

  function renderIcon(kind: PaletteRow['icon']) {
    switch (kind) {
      case 'watchlist':
        return <Star size={15} style={{ color: 'var(--warn)' }} />;
      case 'stock':
        return <Target size={15} style={{ color: 'var(--accent)' }} />;
      case 'object':
        return <Sparkles size={15} style={{ color: 'var(--accent)' }} />;
      case 'domain':
        return <Network size={15} style={{ color: 'var(--up)' }} />;
      case 'board':
        return <Layers size={15} style={{ color: 'var(--down)' }} />;
      case 'view':
        return <BarChart3 size={15} style={{ color: 'var(--accent)' }} />;
      default:
        return <Archive size={15} style={{ color: 'var(--fg-secondary)' }} />;
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Escape') {
      e.preventDefault();
      onOpenChange(false);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (rows.length ? (prev + 1) % rows.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (rows.length ? (prev - 1 + rows.length) % rows.length : 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = rows[activeIndex];
      if (target) target.onSelect();
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[10vh] px-4"
      style={{ background: 'rgba(2, 6, 23, 0.65)', backdropFilter: 'blur(6px)' }}
      role="dialog"
      aria-modal="true"
      aria-label="全局命令与实体检索面板"
      data-testid="os-command-palette"
      onClick={() => onOpenChange(false)}
    >
      <div
        className="w-full max-w-2xl rounded-2xl border overflow-hidden shadow-2xl"
        style={{
          background: 'var(--surface-1-solid)',
          borderColor: 'var(--border-strong)',
          color: 'var(--fg-primary)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center gap-3 px-4 py-3 border-b"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <Search size={18} style={{ color: 'var(--accent)' }} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="搜索 A 股代码/名称、标准对象、领域、东财板块，或输入「冷备」「盘后」「主题」…"
            className="flex-1 bg-transparent border-none outline-none text-sm"
            style={{ color: 'var(--fg-primary)' }}
            data-testid="os-command-palette-input"
          />
          {loading && (
            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              检索中…
            </span>
          )}
          {elapsedMs != null && !loading && (
            <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
              {elapsedMs.toFixed(1)} ms
            </span>
          )}
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            aria-label="关闭命令面板"
            className="p-1 rounded-lg cursor-pointer"
            style={{ color: 'var(--fg-muted)' }}
          >
            <X size={16} />
          </button>
        </div>

        <div className="max-h-[60vh] overflow-y-auto p-2 space-y-1">
          {rows.length === 0 ? (
            <div className="py-10 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              未匹配到实体或快捷命令，请尝试输入股票代码（如 688256）、概念（如 液冷）或「冷备」
            </div>
          ) : (
            rows.map((row, idx) => {
              const isActive = idx === activeIndex;
              const prevGroup = idx > 0 ? rows[idx - 1].group : null;
              return (
                <div key={row.id}>
                  {row.group !== prevGroup && (
                    <div
                      className="px-3 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider"
                      style={{ color: 'var(--fg-muted)' }}
                    >
                      {row.group}
                    </div>
                  )}
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={row.onSelect}
                    data-palette-item={row.id}
                    className="w-full flex items-center justify-between gap-3 px-3 py-2 rounded-xl text-left transition-colors cursor-pointer"
                    style={{
                      background: isActive ? 'var(--surface-2)' : 'transparent',
                      border: isActive ? '1px solid var(--border-strong)' : '1px solid transparent',
                    }}
                  >
                    <div className="flex items-center gap-2.5 flex-1 min-w-0">
                      <span className="shrink-0">{renderIcon(row.icon)}</span>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-semibold truncate" style={{ color: 'var(--fg-primary)' }}>
                          {row.title}
                        </div>
                        <div className="text-xs truncate" style={{ color: 'var(--fg-muted)' }}>
                          {row.subtitle}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span
                        className="px-2 py-0.5 rounded-full text-[11px] font-medium"
                        style={{ background: 'var(--surface-2-solid)', color: 'var(--fg-secondary)' }}
                      >
                        {row.badge}
                      </span>
                      <ArrowRight size={13} style={{ color: 'var(--fg-muted)' }} />
                    </div>
                  </button>
                </div>
              );
            })
          )}
        </div>

        <div
          className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-t text-[11px]"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
        >
          <span>↑/↓ 选择 · Enter 确认 · Esc 关闭</span>
          <span>全只读跨库检索 · 0 LLM 费用</span>
        </div>
      </div>
    </div>
  );
}
