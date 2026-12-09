import { Activity, Database, History, RefreshCw, Wrench } from 'lucide-react';

export type QualityWorkspacePage = 'summary' | 'operations' | 'coverage' | 'analysis' | 'backfill';

const items: Array<{ key: QualityWorkspacePage; label: string; hint: string; icon: typeof Activity }> = [
  { key: 'summary', label: '质量总览', hint: '全局状态与业务质量域', icon: Activity },
  { key: 'operations', label: '每日闭环', hint: '运行任务与连续验收', icon: RefreshCw },
  { key: 'coverage', label: '数据覆盖', hint: '源事实、市场与财务', icon: Database },
  { key: 'analysis', label: '历史分析', hint: '快照、回放与高级诊断', icon: History },
  { key: 'backfill', label: '缺口修复', hint: '历史状态与补齐任务', icon: Wrench },
];

const panelIds: Record<QualityWorkspacePage, string> = {
  summary: 'quality-summary',
  operations: 'quality-operations',
  coverage: 'quality-coverage-matrix',
  analysis: 'quality-theme-preview',
  backfill: 'source-backfill',
};

export function QualityWorkspaceNav({ activePage, onSelect }: {
  activePage: QualityWorkspacePage;
  onSelect: (page: QualityWorkspacePage) => void;
}) {
  const focusTab = (index: number) => {
    const nextPage = items[(index + items.length) % items.length]?.key;
    if (!nextPage) return;
    onSelect(nextPage);
    window.requestAnimationFrame(() => document.getElementById('quality-workspace-tab-' + nextPage)?.focus());
  };
  const moveFocus = (currentPage: QualityWorkspacePage, offset: number) => {
    focusTab(items.findIndex((item) => item.key === currentPage) + offset);
  };

  return (
    <nav className='quality-workspace-nav' aria-label='数据质量工作区导航' role='tablist'>
      <div className='quality-workspace-nav-copy'>
        <strong>数据质量工作区</strong>
        <small>只展开当前工作，减少纵向滚动</small>
      </div>
      <div className='quality-workspace-nav-items'>
        {items.map(({ key, label, hint, icon: Icon }) => (
          <button
            key={key}
            type='button'
            role='tab'
            id={'quality-workspace-tab-' + key}
            aria-controls={panelIds[key]}
            aria-selected={activePage === key}
            tabIndex={activePage === key ? 0 : -1}
            className={'quality-workspace-nav-item' + (activePage === key ? ' is-active' : '')}
            onClick={() => onSelect(key)}
            title={hint}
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
