import { useState } from 'react';
import { Cpu, Network, RefreshCw } from 'lucide-react';
import {
  createQuantUniverse,
  type DomainChainMarketHeatmap,
  type DomainListItem,
  type DomainOverview,
  type ThemeDetail,
} from '../../api/client';
import { ResearchActionBar, toast } from '../../components/ui';
import { textValue } from '../../utils/display';
import { Metric } from '../shell/navigation';

export function DomainSelector({
  domains,
  selectedDomain,
  onSelect,
}: {
  domains: DomainListItem[];
  selectedDomain: string;
  onSelect: (domainId: string) => void;
}) {
  return (
    <div className="domain-strip">
      {domains.map((domain) => (
        <button
          className={selectedDomain === domain.domain_id ? 'domain-tab active' : 'domain-tab'}
          key={domain.domain_id}
          type="button"
          onClick={() => onSelect(domain.domain_id)}
        >
          <strong>{domain.name}</strong>
          <span>{domain.domain_id}</span>
        </button>
      ))}
    </div>
  );
}

export function DomainOverviewPanel({ overview }: { overview: DomainOverview | null }) {
  const summary = overview?.chain_summary ?? {};
  const domain = overview?.domain ?? {};
  const origin = (domain.origin ?? {}) as Record<string, unknown>;
  const preferences = (domain.research_preferences ?? {}) as Record<string, unknown>;
  const creationMode = String(domain.creation_mode ?? origin.type ?? 'direct_creation');
  const originLabel = creationMode === 'reverse_discovery' ? '异动反向发现' : '主动创建';
  const horizon = Array.isArray(preferences.horizon_days)
    ? preferences.horizon_days.map(String).join(' / ')
    : '';
  return (
    <article className="panel">
      <div className="panel-title">
        <Network size={18} />
        <h2>领域概览</h2>
      </div>
      <div className="metric-grid four">
        <Metric label="产业链层数" value={textValue(summary.layer_count)} />
        <Metric label="节点数" value={textValue(summary.node_count)} />
        <Metric label="映射节点" value={textValue(summary.mapped_node_count)} />
        <Metric label="映射个股" value={textValue(summary.mapped_stock_count)} />
      </div>
      <p className="panel-copy">{textValue(domain.description, '暂无领域说明')}</p>
      <div className="fact-coverage-meta" aria-label="领域来源与研究偏好">
        <span>创建来源 {originLabel}</span>
        {Boolean(origin.trigger_date) && <span>触发日 {String(origin.trigger_date)}</span>}
        {Boolean(origin.candidate_id) && <span>候选 {String(origin.candidate_id)}</span>}
        {horizon && <span>复盘周期 T+{horizon.split(' / ').join(' / T+')}</span>}
      </div>
    </article>
  );
}

export function DomainOverviewBar({
  domains,
  selectedDomain,
  onSelectDomain,
  overview,
  heatmap,
  themeDetail,
  selectedTheme,
  tradeDate,
  refreshingSnapshots,
  onRefreshSnapshots,
}: {
  domains: DomainListItem[];
  selectedDomain: string;
  onSelectDomain: (domainId: string) => void;
  overview: DomainOverview | null;
  heatmap: DomainChainMarketHeatmap | null;
  themeDetail: ThemeDetail | null;
  selectedTheme: string;
  tradeDate?: string | null;
  refreshingSnapshots: boolean;
  onRefreshSnapshots: (lookbackDays: number) => void;
}) {
  const [lookbackDays, setLookbackDays] = useState<number>(30);
  const [minExposureWeight, setMinExposureWeight] = useState<number>(0);
  const [quantBusy, setQuantBusy] = useState(false);

  const domainName = textValue(overview?.domain?.name, selectedDomain);
  const effectiveTradeDate = heatmap?.trade_date || tradeDate || '';
  const mappedSymbols = (themeDetail?.theme?.stocks ?? [])
    .slice(0, 10)
    .map((s) => s.stock_code)
    .filter(Boolean);

  return (
    <div className="panel space-y-3" data-testid="domain-overview-bar">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <DomainSelector
            domains={domains}
            selectedDomain={selectedDomain}
            onSelect={onSelectDomain}
          />
          {effectiveTradeDate && (
            <span className="pill" title="QDC 最新行情水位">
              行情水位 {effectiveTradeDate}
            </span>
          )}
          {heatmap?.config_hash && (
            <span className="pill" title="当前领域配置指纹">
              配置 #{heatmap.config_hash.slice(0, 8)}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="快照回填天数"
            className="text-xs rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1.5 text-[var(--text)]"
            value={lookbackDays}
            onChange={(e) => setLookbackDays(Number(e.target.value))}
            disabled={refreshingSnapshots}
          >
            <option value={1}>单日刷新 (1D)</option>
            <option value={30}>近 30 日回填 (30D)</option>
          </select>
          <button
            type="button"
            className="quiet-button inline-flex items-center gap-1.5"
            data-action="refresh-domain-snapshots"
            disabled={!selectedDomain || refreshingSnapshots}
            onClick={() => onRefreshSnapshots(lookbackDays)}
          >
            <RefreshCw size={14} className={refreshingSnapshots ? 'animate-spin' : ''} />
            <span>{refreshingSnapshots ? '刷新快照中…' : '刷新领域快照（0 LLM）'}</span>
          </button>
          <select
            aria-label="导入量化池最低纯度门槛"
            data-quant-min-exposure
            className="text-xs rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1.5 text-[var(--text)]"
            value={minExposureWeight}
            onChange={(e) => setMinExposureWeight(Number(e.target.value))}
            disabled={quantBusy}
          >
            <option value={0}>纯度不限 (≥0.0)</option>
            <option value={0.5}>兼营及以上 (≥0.5)</option>
            <option value={0.8}>仅核心标的 (≥0.8)</option>
          </select>
          <button
            type="button"
            className="quiet-button inline-flex items-center gap-1.5"
            data-action="import-domain-to-quant"
            disabled={!selectedDomain || quantBusy}
            onClick={async () => {
              if (!selectedDomain) return;
              setQuantBusy(true);
              try {
                const suffix = minExposureWeight > 0 ? `·纯度≥${minExposureWeight}` : '';
                const created = await createQuantUniverse({
                  name: `${domainName}（领域成分${suffix}）`,
                  source_type: 'domain',
                  domain_id: selectedDomain,
                  theme_id: selectedTheme || undefined,
                  min_exposure_weight: minExposureWeight > 0 ? minExposureWeight : undefined,
                });
                toast.success(`已将领域「${domainName}」导入量化工作坊股票池（${created.symbol_count ?? 0} 只）`);
              } catch (err) {
                toast.error(err instanceof Error ? err.message : '导入量化股票池失败');
              } finally {
                setQuantBusy(false);
              }
            }}
          >
            <Cpu size={14} />
            <span>导入量化股票池</span>
          </button>
          <a
            href={`/?tool=visual-workbench&domain_id=${encodeURIComponent(selectedDomain)}`}
            className="quiet-button inline-flex items-center gap-1.5"
            data-action="open-domain-in-workbench"
          >
            <Network size={14} />
            <span>图谱工作台</span>
          </a>
        </div>
      </div>

      {selectedDomain && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border)]">
          <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--muted)]">
            <span>节点 <strong>{textValue(overview?.chain_summary?.node_count, '-')}</strong></span>
            <span>映射个股 <strong>{textValue(overview?.chain_summary?.mapped_stock_count, '-')}</strong></span>
            {heatmap && (
              <span>
                有效行情 <strong>{heatmap.summary.valid_ticker_count}/{heatmap.summary.total_unique_tickers}</strong>
              </span>
            )}
          </div>
          <ResearchActionBar
            compact
            payload={{
              kind: 'theme',
              title: themeDetail?.theme?.theme_name || domainName,
              sourceSurface: '领域研究 · 领域作战图',
              tradeDate: effectiveTradeDate || undefined,
              domainId: selectedDomain,
              objectId: selectedTheme || undefined,
              symbols: mappedSymbols,
              summary: `研究领域 ${domainName}${selectedTheme ? ` · 题材 ${themeDetail?.theme?.theme_name || selectedTheme}` : ''}`,
            }}
          />
        </div>
      )}
    </div>
  );
}
