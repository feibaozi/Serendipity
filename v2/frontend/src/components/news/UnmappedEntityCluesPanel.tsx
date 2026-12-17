import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowUpRight, Compass, RefreshCw, Sparkles, Tag } from 'lucide-react';
import {
  fetchUnmappedEntityClues,
  type UnmappedEntityClue,
  type UnmappedEntityCluesData,
} from '../../api/client';
import { MagicCard, toast } from '../ui';

const KIND_LABELS: Record<string, string> = {
  organization: '组织机构',
  product_technology: '产品技术',
  commodity: '大宗商品',
  industry_segment: '细分行业',
  economic_variable: '宏观变量',
  financial_asset: '金融资产',
};

export const DOMAIN_WIZARD_SEED_STORAGE_KEY = 'serendipity_domain_wizard_seed';

export function UnmappedEntityCluesPanel() {
  const [data, setData] = useState<UnmappedEntityCluesData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [minNewsCount, setMinNewsCount] = useState(2);
  const [excludeMarketOnly, setExcludeMarketOnly] = useState(true);

  const loadClues = () => {
    setLoading(true);
    setError(null);
    fetchUnmappedEntityClues({
      min_news_count: minNewsCount,
      exclude_market_only: excludeMarketOnly,
      limit: 30,
    })
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '读取未入图实体线索失败');
        setData(res.data);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadClues();
  }, [minNewsCount, excludeMarketOnly]);

  function handleSendToDomainWizard(clue: UnmappedEntityClue) {
    try {
      window.sessionStorage.setItem(
        DOMAIN_WIZARD_SEED_STORAGE_KEY,
        JSON.stringify(clue.wizard_seed),
      );
      toast.success(`已预填「${clue.canonical_name}」线索，正在跳转至 M2 领域配置向导`);
      window.location.assign(clue.wizard_seed.target_route || '/?view=domain&section=config');
    } catch {
      window.location.assign('/?view=domain&section=config');
    }
  }

  return (
    <section className="space-y-4" data-panel="unmapped-entity-clues-panel">
      <MagicCard className="rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold m-0 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
              <Compass size={16} style={{ color: 'var(--accent)' }} />
              未入图高频实体线索（0 LLM · 反哺 M2 图谱生长）
            </h3>
            <p className="text-xs mt-1 mb-0" style={{ color: 'var(--fg-muted)' }}>
              只读扫描已提取新闻事件，自动过滤泛词/财报指标/宽基指数与纯涨跌播报，按语境切簇并归并别名；绝不直插空壳对象，仅支持带入 M2 领域配置向导。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <span style={{ color: 'var(--fg-muted)' }}>最少篇数</span>
              <select
                aria-label="最少出现新闻篇数"
                value={minNewsCount}
                onChange={(e) => setMinNewsCount(Number(e.target.value))}
                className="rounded-lg border px-2 py-1 text-xs"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
              >
                <option value={2}>≥ 2 篇</option>
                <option value={3}>≥ 3 篇</option>
                <option value={5}>≥ 5 篇</option>
              </select>
            </label>

            <label className="inline-flex items-center gap-1.5 cursor-pointer" style={{ color: 'var(--fg-secondary)' }}>
              <input
                type="checkbox"
                checked={excludeMarketOnly}
                onChange={(e) => setExcludeMarketOnly(e.target.checked)}
              />
              <span>过滤纯 [market] 连板播报</span>
            </label>

            <button
              type="button"
              className="quiet-button compact"
              disabled={loading}
              onClick={loadClues}
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
              <span>刷新</span>
            </button>
          </div>
        </div>

        {data && (
          <div className="text-[11px] font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
            已扫描事件画像 {data.scanned_profiles} 篇 · 命中高质量未入图线索 {data.total} 条 · llm_calls=0 · writes_performed=false
          </div>
        )}

        {error && (
          <div className="error-banner text-xs" role="alert">
            <AlertTriangle size={14} />
            <span>{error}</span>
          </div>
        )}

        {loading && !data ? (
          <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
            正在只读聚合未入图高频实体线索…
          </p>
        ) : data && data.items.length === 0 ? (
          <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
            当前筛选阈值下暂无未入图高频实体线索。
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(data?.items ?? []).map((clue) => (
              <div
                key={clue.clue_id}
                data-clue-card={clue.canonical_name}
                className="rounded-xl border p-3.5 space-y-2.5 flex flex-col justify-between"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
              >
                <div className="space-y-2">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
                          {clue.canonical_name}
                        </strong>
                        <span
                          className="text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                          style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                        >
                          {clue.context_label}
                        </span>
                        <span
                          className="text-[10.5px] px-2 py-0.5 rounded-full border"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            color: 'var(--fg-secondary)',
                            background: 'var(--surface-1-solid)',
                          }}
                        >
                          建议：{KIND_LABELS[clue.suggested_kind] || clue.suggested_kind}
                        </span>
                      </div>
                      <div className="text-[11px] font-mono tabular mt-1" style={{ color: 'var(--fg-muted)' }}>
                        出现 {clue.distinct_news_count} 篇 · 非涨跌事件 {clue.non_market_event_count} 条 · 加权分 {clue.weighted_score}
                      </div>
                    </div>
                  </div>

                  {clue.candidate_aliases.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1 text-[11px]">
                      <Tag size={11} style={{ color: 'var(--fg-muted)' }} />
                      {clue.candidate_aliases.map((al) => (
                        <span
                          key={al}
                          className="px-1.5 py-0.5 rounded border"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            background: 'var(--surface-1-solid)',
                            color: 'var(--fg-secondary)',
                          }}
                        >
                          {al}
                        </span>
                      ))}
                    </div>
                  )}

                  {clue.sample_claims.length > 0 && (
                    <details className="text-xs">
                      <summary className="cursor-pointer font-medium" style={{ color: 'var(--fg-secondary)' }}>
                        查看代表性原文事件（{clue.sample_claims.length} 条）
                      </summary>
                      <ul className="mt-1.5 mb-0 pl-4 space-y-1 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        {clue.sample_claims.map((sc, idx) => (
                          <li key={`${sc.news_id}-${idx}`}>
                            <span className="font-mono">[{sc.category}]</span> {sc.claim}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>

                <div className="pt-2 border-t flex items-center justify-between gap-2" style={{ borderColor: 'var(--border-subtle)' }}>
                  <span className="text-[10.5px] inline-flex items-center gap-1" style={{ color: 'var(--fg-muted)' }}>
                    <Sparkles size={11} />
                    仅预填向导上下文，不直写对象表
                  </span>
                  <button
                    type="button"
                    data-action="send-clue-to-m2-wizard"
                    className="quiet-button compact"
                    onClick={() => handleSendToDomainWizard(clue)}
                  >
                    <span>带入 M2 领域配置向导</span>
                    <ArrowUpRight size={13} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </MagicCard>
    </section>
  );
}

export default UnmappedEntityCluesPanel;
