import React, { useCallback, useEffect, useState } from 'react';
import {
  Anchor,
  Building2,
  Flame,
  Globe2,
  Landmark,
  Search,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import {
  fetchGlobalRefCatalog,
  fetchGlobalRefDetail,
  type GlobalRefCatalogItem,
  type GlobalRefCategory,
  type GlobalRefDetailPayload,
} from '../../api/globalRef';
import { DataAuditBadge, FluidTabs, KeepAlivePane, MagicCard } from '../../components/ui';
import { GlobalRefDetailView } from './GlobalRefDetailView';

export interface GlobalRefPageProps {
  externalSync?: { tab?: string; key?: string; seq: number };
  onNavigateTab?: (tab: GlobalRefCategory, key?: string) => void;
}

const VALID_TABS: ReadonlyArray<GlobalRefCategory> = [
  'commodity',
  'shipping_energy',
  'us_equity',
  'hk_ccass',
  'tariff_sanction',
  'macro_rate',
];

function isValidTab(raw: string | undefined): raw is GlobalRefCategory {
  return Boolean(raw && (VALID_TABS as ReadonlyArray<string>).includes(raw));
}

function CategoryWorkspacePane({
  category,
  externalKey,
  onSelectKey,
}: {
  category: GlobalRefCategory;
  externalKey?: string;
  onSelectKey: (key: string) => void;
}) {
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<GlobalRefCatalogItem[]>([]);
  const [selectedKey, setSelectedKey] = useState<string>(externalKey || '');
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [detail, setDetail] = useState<GlobalRefDetailPayload | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (externalKey) {
      setSelectedKey(externalKey);
    }
  }, [externalKey]);

  const loadCatalog = useCallback(
    (qText: string) => {
      let active = true;
      setCatalogLoading(true);
      fetchGlobalRefCatalog({ category, q: qText.trim() || undefined, limit: 30 })
        .then((res) => {
          if (!active) return;
          const list = res.data?.items ?? [];
          setItems(list);
          setSelectedKey((prev) => {
            if (prev) return prev;
            return list[0]?.key || '';
          });
        })
        .catch((err: unknown) => {
          if (active) setError(err instanceof Error ? err.message : '加载目录失败');
        })
        .finally(() => {
          if (active) setCatalogLoading(false);
        });
      return () => {
        active = false;
      };
    },
    [category],
  );

  useEffect(() => {
    let cancelCatalog: (() => void) | undefined;
    const timer = window.setTimeout(() => {
      cancelCatalog = loadCatalog(query);
    }, query ? 220 : 0);
    return () => {
      window.clearTimeout(timer);
      cancelCatalog?.();
    };
  }, [loadCatalog, query]);

  useEffect(() => {
    if (!selectedKey) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailLoading(true);
    setError(null);
    fetchGlobalRefDetail({ category, key: selectedKey })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setDetail(res.data);
        } else {
          setError(res.error || '加载详情失败');
        }
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : '加载详情失败');
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [category, selectedKey]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      {/* Left Catalog Picker */}
      <MagicCard className="lg:col-span-3 p-3 space-y-2.5 min-w-0">
        <div className="relative">
          <Search
            size={14}
            className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: 'var(--fg-muted)' }}
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={
              category === 'tariff_sanction'
                ? '输入 HS6（如 854231）或制裁/GTA 英文名…'
                : '搜索代码或名称…'
            }
            className="w-full rounded-lg pl-8 pr-2.5 py-1.5 text-xs border"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          />
        </div>

        <div className="space-y-1 max-h-[560px] overflow-y-auto pr-0.5">
          {catalogLoading && items.length === 0 ? (
            <div className="py-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              正在读取 QDC 目录…
            </div>
          ) : items.length === 0 ? (
            <div className="py-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              无匹配项，请换关键词检索。
            </div>
          ) : (
            items.map((item) => {
              const isSelected = item.key === selectedKey;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => {
                    setSelectedKey(item.key);
                    onSelectKey(item.key);
                  }}
                  className="w-full text-left rounded-lg px-2.5 py-2 border transition-colors motion-reduce:transition-none"
                  style={{
                    background: isSelected ? 'var(--accent-soft)' : 'var(--surface-2)',
                    borderColor: isSelected ? 'var(--border-strong)' : 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  <div className="text-xs font-medium truncate">{item.label}</div>
                  <div className="text-[10px] truncate mt-0.5" style={{ color: 'var(--fg-muted)' }}>
                    {item.sublabel} · <span className="font-mono">{item.key}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </MagicCard>

      {/* Right Glass-Box Detail Workspace */}
      <MagicCard className="lg:col-span-9 p-4 min-w-0">
        {detailLoading ? (
          <div className="py-12 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在零拷贝只读查询 QDC 外部参考明细与本地新闻佐证…
          </div>
        ) : error ? (
          <div className="rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
            {error}
          </div>
        ) : detail ? (
          <GlobalRefDetailView detail={detail} defaultGlassBoxExpanded={true} />
        ) : (
          <div className="py-12 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
            请在左侧选择任意外部参考标的查看玻璃箱拆解。
          </div>
        )}
      </MagicCard>
    </div>
  );
}

export default function GlobalRefPage({ externalSync, onNavigateTab }: GlobalRefPageProps) {
  const initialParams = new URLSearchParams(window.location.search);
  const urlTab = initialParams.get('global_ref_tab') || undefined;
  const urlKey = initialParams.get('global_ref_key') || undefined;

  const [activeTab, setActiveTab] = useState<GlobalRefCategory>(
    isValidTab(urlTab) ? urlTab : 'commodity',
  );
  const [externalKeysByTab, setExternalKeysByTab] = useState<Partial<Record<GlobalRefCategory, string>>>(
    () => (isValidTab(urlTab) && urlKey ? { [urlTab]: urlKey } : {}),
  );

  useEffect(() => {
    if (!externalSync || externalSync.seq === 0) return;
    if (isValidTab(externalSync.tab)) {
      const nextTab = externalSync.tab;
      setActiveTab(nextTab);
      if (externalSync.key) {
        setExternalKeysByTab((prev) => ({ ...prev, [nextTab]: externalSync.key }));
      }
    }
  }, [externalSync]);

  function handleTabChange(next: GlobalRefCategory) {
    setActiveTab(next);
    onNavigateTab?.(next, externalKeysByTab[next]);
  }

  return (
    <div className="space-y-4" data-testid="global-ref-page">
      <MagicCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Globe2 size={18} style={{ color: 'var(--accent)' }} />
            <div>
              <h2 className="text-base font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
                全球跨资产外部参考观测中心
              </h2>
              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                商品、航运能源、美股 13F、港股 CCASS、关税制裁与宏观利率六大外部观测面
              </p>
            </div>
          </div>
          <DataAuditBadge
            source="D:\数据\QDCData 6 大外部参考 Parquet（零拷贝只读）"
            timeMode="美股 13F 遵循 45 天披露滞后口径；商品/利率按交易日对齐（ADR-01）"
            missingPolicy="0 自动盲配挂股；默认 0 LLM 规则拆解；仅在 4 类研究主体人工挂载为气泡（ADR-22）"
          />
        </div>

        <FluidTabs<GlobalRefCategory>
          layoutId="global-ref-category-tabs"
          value={activeTab}
          onChange={handleTabChange}
          ariaLabel="外部参考六大分类"
          options={[
            { id: 'commodity', label: '大宗商品 (56)', icon: <Flame size={14} /> },
            { id: 'shipping_energy', label: '航运·能源·农产', icon: <Anchor size={14} /> },
            { id: 'us_equity', label: '美股 & 13F', icon: <TrendingUp size={14} /> },
            { id: 'hk_ccass', label: '港股 & CCASS', icon: <Building2 size={14} /> },
            { id: 'tariff_sanction', label: '关税 & 制裁', icon: <ShieldAlert size={14} /> },
            { id: 'macro_rate', label: '宏观利率', icon: <Landmark size={14} /> },
          ]}
        />
      </MagicCard>

      {VALID_TABS.map((cat) => (
        <KeepAlivePane key={cat} active={activeTab === cat} paneId={`global-ref-${cat}`}>
          <CategoryWorkspacePane
            category={cat}
            externalKey={externalKeysByTab[cat]}
            onSelectKey={(k) => {
              setExternalKeysByTab((prev) => ({ ...prev, [cat]: k }));
              onNavigateTab?.(cat, k);
            }}
          />
        </KeepAlivePane>
      ))}
    </div>
  );
}
