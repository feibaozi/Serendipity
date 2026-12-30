import {
  ArrowUpRight,
  Database,
  GitBranch,
  Newspaper,
  ShieldCheck,
} from 'lucide-react';

export type AdminWorkspacePage =
  | 'operations'
  | 'routes'
  | 'browser';

type AdminWorkspaceNavProps = {
  activePage: AdminWorkspacePage;
  onSelect: (page: AdminWorkspacePage) => void;
};

type AdminWorkspaceItem = {
  id: AdminWorkspacePage;
  label: string;
  description: string;
  icon: typeof ShieldCheck;
};

const coreItems: AdminWorkspaceItem[] = [
  { id: 'operations', label: '运行与闭环', description: 'QDC 9 域水位与盘后一键更新', icon: ShieldCheck },
  { id: 'routes', label: '任务路由与槽位体检', description: '模型路线与脱敏槽位健康度', icon: GitBranch },
  { id: 'browser', label: '数据只读浏览', description: '按类型查看本地库记录', icon: Database },
];

export function AdminWorkspaceNav({ activePage, onSelect }: AdminWorkspaceNavProps) {
  const renderItem = (item: AdminWorkspaceItem) => {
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
        className={active ? 'admin-workspace-nav-item active' : 'admin-workspace-nav-item'}
        onClick={() => onSelect(item.id)}
      >
        <Icon size={15} aria-hidden="true" />
        <span>
          <strong>{item.label}</strong>
          <small>{item.description}</small>
        </span>
      </button>
    );
  };

  return (
    <aside className="admin-workspace-nav" aria-label="系统管理模块导航">
      <div className="admin-workspace-nav-header">
        <span className="admin-workspace-nav-kicker">ADMIN WORKSPACE</span>
        <strong>运维中枢</strong>
        <small>聚焦 QDC 运行闭环、槽位体检与只读浏览</small>
      </div>
      <div className="admin-workspace-nav-groups" role="tablist" aria-orientation="vertical" aria-label="系统管理模块">
        <section className="admin-workspace-nav-group tone-operations">
          <div className="admin-workspace-nav-group-title">
            <strong>核心运维</strong>
            <small>QDC 水位、盘后更新、槽位健康与数据浏览</small>
          </div>
          <div className="admin-workspace-nav-items">
            {coreItems.map(renderItem)}
          </div>
        </section>

        <section className="admin-workspace-nav-group tone-governance">
          <a
            href="/?view=news"
            className="admin-workspace-nav-item no-underline"
            data-action="admin-jump-news"
          >
            <Newspaper size={15} aria-hidden="true" />
            <span>
              <strong className="inline-flex items-center gap-1">
                前往新闻情报中心
                <ArrowUpRight size={13} />
              </strong>
              <small>收件箱勾选 1–5 篇盘后轻导航与精读</small>
            </span>
          </a>
        </section>
      </div>
    </aside>
  );
}
