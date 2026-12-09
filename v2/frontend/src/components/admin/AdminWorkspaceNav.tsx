import {
  Activity,
  Database,
  FileSearch,
  GitBranch,
  Globe2,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react';

export type AdminWorkspacePage =
  | 'operations'
  | 'routes'
  | 'quality'
  | 'governance'
  | 'evidence'
  | 'browser'
  | 'sectors'
  | 'crosswalk'
  | 'ledger'
  | 'overseas';

type AdminWorkspaceNavProps = {
  activePage: AdminWorkspacePage;
  onSelect: (page: AdminWorkspacePage) => void;
};

type AdminWorkspaceItem = {
  id: AdminWorkspacePage;
  label: string;
  description: string;
  icon: typeof Activity;
};

type AdminWorkspaceGroup = {
  id: string;
  label: string;
  description: string;
  tone: 'operations' | 'quality' | 'governance' | 'assets';
  items: AdminWorkspaceItem[];
};

const groups: AdminWorkspaceGroup[] = [
  {
    id: 'operations',
    label: '运行中枢',
    description: '每日任务与闭环验收',
    tone: 'operations',
    items: [
      { id: 'operations', label: '运行与闭环', description: '数据更新与任务进度', icon: ShieldCheck },
      { id: 'routes', label: '任务路由', description: '模型路线与运行状态', icon: GitBranch },
    ],
  },
  {
    id: 'quality',
    label: '数据质量',
    description: '覆盖、回放与质量检查',
    tone: 'quality',
    items: [
      { id: 'quality', label: '数据质量', description: '历史质量与回放工具', icon: Activity },
      { id: 'ledger', label: '覆盖与缺口', description: '覆盖矩阵与一键修复', icon: Search },
    ],
  },
  {
    id: 'governance',
    label: '来源治理',
    description: '来源审计与主源确认',
    tone: 'governance',
    items: [
      { id: 'governance', label: '来源治理', description: '审计、探针、基线', icon: GitBranch },
      { id: 'evidence', label: '证据与文本', description: '标准对象影响与知识出处', icon: FileSearch },
    ],
  },
  {
    id: 'assets',
    label: '数据资产',
    description: '浏览、板块与口径资料',
    tone: 'assets',
    items: [
      { id: 'browser', label: '数据浏览', description: '按类型查看数据记录', icon: Database },
      { id: 'sectors', label: '全市场板块', description: '目录、成分与任务进度', icon: RefreshCw },
      { id: 'crosswalk', label: '口径对照', description: '板块口径映射关系', icon: GitBranch },
      { id: 'overseas', label: '海外事实', description: '商品与宏观序列覆盖', icon: Globe2 },
    ],
  },
];

export function AdminWorkspaceNav({ activePage, onSelect }: AdminWorkspaceNavProps) {
  const tabs = groups.flatMap((group) => group.items);
  const focusTab = (index: number) => {
    const nextPage = tabs[(index + tabs.length) % tabs.length]?.id;
    if (!nextPage) return;
    onSelect(nextPage);
    window.requestAnimationFrame(() => document.getElementById(`admin-workspace-tab-${nextPage}`)?.focus());
  };
  const moveFocus = (currentPage: AdminWorkspacePage, offset: number) => {
    focusTab(tabs.findIndex((item) => item.id === currentPage) + offset);
  };

  return (
    <aside className="admin-workspace-nav" aria-label="系统管理模块导航">
      <div className="admin-workspace-nav-header">
        <span className="admin-workspace-nav-kicker">ADMIN WORKSPACE</span>
        <strong>管理目录</strong>
        <small>选择一个模块，右侧只显示当前内容</small>
      </div>
      <div className="admin-workspace-nav-groups" role="tablist" aria-orientation="vertical" aria-label="系统管理模块">
        {groups.map((group) => (
          <section className={`admin-workspace-nav-group tone-${group.tone}`} key={group.id}>
            <div className="admin-workspace-nav-group-title">
              <strong>{group.label}</strong>
              <small>{group.description}</small>
            </div>
            <div className="admin-workspace-nav-items">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = activePage === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    id={`admin-workspace-tab-${item.id}`}
                    aria-controls={`admin-workspace-panel-${item.id}`}
                    aria-selected={active}
                    tabIndex={active ? 0 : -1}
                    className={active ? 'admin-workspace-nav-item active' : 'admin-workspace-nav-item'}
                    onClick={() => onSelect(item.id)}
                    onKeyDown={(event) => {
                      if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
                        event.preventDefault();
                        moveFocus(item.id, 1);
                      } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
                        event.preventDefault();
                        moveFocus(item.id, -1);
                      } else if (event.key === 'Home') {
                        event.preventDefault();
                        focusTab(0);
                      } else if (event.key === 'End') {
                        event.preventDefault();
                        focusTab(tabs.length - 1);
                      }
                    }}
                  >
                    <Icon size={15} aria-hidden="true" />
                    <span>
                      <strong>{item.label}</strong>
                      <small>{item.description}</small>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </aside>
  );
}
