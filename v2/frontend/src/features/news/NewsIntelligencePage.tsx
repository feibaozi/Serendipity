import { Suspense, lazy, useState } from 'react';
import { Compass, FileSearch, Inbox, ListChecks, Newspaper } from 'lucide-react';
import { StandardEvidencePanel } from '../../components/admin/StandardEvidencePanel';
import { StandardProcessingRecords } from '../../components/admin/StandardProcessingRecords';
import { NewsInboxPanel } from '../../components/news/NewsInboxPanel';
import { FluidTabs, KeepAlivePane } from '../../components/ui';

const UnmappedEntityCluesPanel = lazy(
  () => import('../../components/news/UnmappedEntityCluesPanel'),
);

type NewsTab = 'inbox' | 'clues' | 'impacts' | 'records';

export function NewsIntelligencePage() {
  const [tab, setTab] = useState<NewsTab>('inbox');

  return (
    <section className="space-y-4" data-page="news-intelligence">
      <div className="surface-2-card rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
            NEWS INTELLIGENCE · ADR-14 盘后研究口径
          </span>
          <h2 className="text-lg font-bold m-0 mt-0.5 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
            <Newspaper size={18} style={{ color: 'var(--accent)' }} />
            新闻情报中心
          </h2>
        </div>

        <FluidTabs<NewsTab>
          layoutId="news-intelligence-tabs"
          ariaLabel="新闻情报中心分区"
          size="sm"
          value={tab}
          onChange={setTab}
          options={[
            { id: 'inbox', label: <span className="inline-flex items-center gap-1.5"><Inbox size={14} />四桶收件箱 & 深读</span> },
            { id: 'clues', label: <span className="inline-flex items-center gap-1.5"><Compass size={14} />未入图实体线索</span> },
            { id: 'impacts', label: <span className="inline-flex items-center gap-1.5"><FileSearch size={14} />对象影响与传导</span> },
            { id: 'records', label: <span className="inline-flex items-center gap-1.5"><ListChecks size={14} />处理记录与按需精读</span> },
          ]}
        />
      </div>

      <KeepAlivePane active={tab === 'inbox'} paneId="news-inbox">
        <NewsInboxPanel />
      </KeepAlivePane>
      <KeepAlivePane active={tab === 'clues'} paneId="news-clues">
        <div data-tab-panel="news-unmapped-clues">
          <Suspense
            fallback={
              <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
                正在加载未入图高频实体线索面板…
              </p>
            }
          >
            <UnmappedEntityCluesPanel />
          </Suspense>
        </div>
      </KeepAlivePane>
      <KeepAlivePane active={tab === 'impacts'} paneId="news-impacts">
        <div data-tab-panel="news-impacts">
          <StandardEvidencePanel />
        </div>
      </KeepAlivePane>
      <KeepAlivePane active={tab === 'records'} paneId="news-records">
        <div data-tab-panel="news-records">
          <StandardProcessingRecords />
        </div>
      </KeepAlivePane>
    </section>
  );
}
