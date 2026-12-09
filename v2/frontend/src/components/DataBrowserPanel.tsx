import { useEffect, useMemo, useState } from 'react';
import { Activity, Archive, ChevronRight, Database, RefreshCw, Search } from 'lucide-react';

import {
  fetchDataBrowserCatalog,
  fetchDataBrowserRecords,
  type DataBrowserCatalog,
  type DataBrowserDataset,
  type DataBrowserRecords,
} from '../api/client';

const RECENT_LIMIT = 100;
const FULL_LIMIT = 5000;

function valueText(value: unknown, empty = '-') {
  if (value === null || value === undefined || value === '') return empty;
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

function shortDate(value: unknown) {
  return valueText(value).slice(0, 19).replace('T', ' ');
}

function recordStatus(record: Record<string, unknown>) {
  return valueText(
    record.quality_status
      ?? record.market_status
      ?? record.status
      ?? record.scope_status
      ?? record.action_label,
  );
}

function statusClass(value: string) {
  if (['passed', 'succeeded', 'settled', 'resolved', 'candidate', 'track', 'research'].includes(value)) return 'passed';
  if (['partial', 'ongoing', 'unknown', 'scope_missing'].includes(value)) return 'partial';
  if (['failed', 'blocked', 'insufficient_data'].includes(value)) return 'failed';
  return 'neutral';
}

function DataBrowserRow({
  record,
  index,
  dateField,
  entityField,
  expanded,
  onToggle,
}: {
  record: Record<string, unknown>;
  index: number;
  dateField: string;
  entityField: string;
  expanded: boolean;
  onToggle: () => void;
}) {
  const status = recordStatus(record);
  const domain = valueText(record.domain_id, '');
  const theme = valueText(record.theme_id, '');
  const identity = [domain, theme].filter(Boolean).join(' · ');
  return (
    <div className={`data-browser-record ${expanded ? 'expanded' : ''}`}>
      <div className="data-browser-record-head">
        <div className="data-browser-record-index">{index + 1}</div>
        <div className="data-browser-record-main">
          <strong>{valueText(record[entityField])}</strong>
          <span>{shortDate(record[dateField])}{identity ? ` · ${identity}` : ''}</span>
        </div>
        <span className={`data-browser-status ${statusClass(status)}`}>{status}</span>
        <button type="button" className="data-browser-detail-toggle" onClick={onToggle} aria-expanded={expanded}>
          <ChevronRight size={14} className={expanded ? 'expanded' : ''} />
          {expanded ? '收起详情' : '查看详情'}
        </button>
      </div>
      {expanded && (
        <div className="data-browser-record-detail">
          <div className="data-browser-detail-meta">
            <span>日期字段：{dateField}</span>
            <span>实体字段：{entityField}</span>
            <span>字段数：{Object.keys(record).length}</span>
          </div>
          <pre>{JSON.stringify(record, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}

export function DataBrowserPanel() {
  const [catalog, setCatalog] = useState<DataBrowserCatalog | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [selectedDatasetId, setSelectedDatasetId] = useState('market_snapshot');
  const [records, setRecords] = useState<DataBrowserRecords | null>(null);
  const [recordsLoading, setRecordsLoading] = useState(false);
  const [recordsError, setRecordsError] = useState<string | null>(null);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [domainId, setDomainId] = useState('');
  const [entity, setEntity] = useState('');
  const [showAll, setShowAll] = useState(false);
  const [expandAll, setExpandAll] = useState(false);
  const [expandedRows, setExpandedRows] = useState<Set<number>>(new Set());

  const selectedDataset = catalog?.datasets.find((item) => item.dataset === selectedDatasetId) ?? null;
  const datasetGroups = useMemo(() => {
    const groups = new Map<string, DataBrowserDataset[]>();
    for (const dataset of catalog?.datasets ?? []) {
      groups.set(dataset.category, [...(groups.get(dataset.category) ?? []), dataset]);
    }
    return Array.from(groups.entries());
  }, [catalog]);
  const supportsDomain = Boolean(selectedDataset?.columns.some((column) => column.name === 'domain_id'));

  const loadRecords = async (datasetId: string, full: boolean, append = false) => {
    const targetDataset = catalog?.datasets.find((item) => item.dataset === datasetId);
    const targetSupportsDomain = Boolean(targetDataset?.columns.some((column) => column.name === 'domain_id'));
    const currentOffset = append && records ? records.offset + records.record_count : 0;
    setRecordsLoading(true);
    setRecordsError(null);
    try {
      const result = await fetchDataBrowserRecords({
        dataset: datasetId,
        startDate: startDate || undefined,
        endDate: endDate || undefined,
        domainId: targetSupportsDomain && domainId ? domainId : undefined,
        entity: entity || undefined,
        limit: full ? FULL_LIMIT : RECENT_LIMIT,
        offset: currentOffset,
      });
      if (!result.ok || !result.data) throw new Error(result.error || '读取数据记录失败');
      const nextRecords = result.data;
      setRecords((previous) => append && previous
        ? {
          ...nextRecords,
          records: [...previous.records, ...nextRecords.records],
          record_count: previous.record_count + nextRecords.record_count,
          offset: previous.offset,
        }
        : nextRecords);
      setShowAll(full);
      setExpandedRows(new Set());
      setExpandAll(false);
    } catch (error) {
      setRecordsError(error instanceof Error ? error.message : '读取数据记录失败');
    } finally {
      setRecordsLoading(false);
    }
  };

  const loadCatalog = async () => {
    setCatalogLoading(true);
    setCatalogError(null);
    try {
      const result = await fetchDataBrowserCatalog();
      if (!result.ok || !result.data) throw new Error(result.error || '读取数据集目录失败');
      setCatalog(result.data);
      const preferred = result.data.datasets.find((item) => item.dataset === selectedDatasetId && item.available)
        ?? result.data.datasets.find((item) => item.dataset === 'market_snapshot' && item.available)
        ?? result.data.datasets.find((item) => item.available)
        ?? result.data.datasets[0];
      if (preferred) {
        setSelectedDatasetId(preferred.dataset);
        await loadRecords(preferred.dataset, false);
      }
    } catch (error) {
      setCatalogError(error instanceof Error ? error.message : '读取数据集目录失败');
    } finally {
      setCatalogLoading(false);
    }
  };

  useEffect(() => {
    void loadCatalog();
  }, []);

  const selectDataset = (datasetId: string) => {
    setSelectedDatasetId(datasetId);
    setRecords(null);
    setRecordsError(null);
    setShowAll(false);
    setExpandedRows(new Set());
    setExpandAll(false);
    void loadRecords(datasetId, false);
  };

  const applyFilters = () => {
    void loadRecords(selectedDatasetId, showAll);
  };

  const toggleRow = (index: number) => {
    setExpandedRows((previous) => {
      const next = new Set(previous);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  const toggleAllRows = () => {
    if (expandAll) {
      setExpandedRows(new Set());
      setExpandAll(false);
      return;
    }
    setExpandedRows(new Set((records?.records ?? []).map((_, index) => index)));
    setExpandAll(true);
  };

  return (
    <section className="data-browser-page">
      <div className="data-browser-hero">
        <div>
          <div className="panel-kicker">V2 FACT STORE</div>
          <h2><Database size={19} /> 数据浏览</h2>
          <p>按数据类型查看当前已经落库的事实、覆盖日期和来源字段。此页面只读，不触发更新，也不修改数据库。</p>
        </div>
        <div className="data-browser-hero-meta">
          <strong>{catalog?.available_count ?? 0}<small> / {catalog?.dataset_count ?? 0} 个数据集</small></strong>
          <span>只读浏览</span>
        </div>
      </div>

      {catalogError && <p className="quality-error">{catalogError}</p>}
      {recordsError && <p className="quality-error">{recordsError}</p>}
      {catalogLoading ? (
        <p className="muted">正在读取数据集目录…</p>
      ) : (
        <div className="data-browser-layout">
          <aside className="data-browser-catalog panel">
            <div className="data-browser-catalog-title">
              <div>
                <strong>数据类型</strong>
                <small>选择后查看该类型的全部字段和记录</small>
              </div>
              <button type="button" onClick={() => void loadCatalog()} disabled={catalogLoading || recordsLoading} title="刷新数据集目录">
                <RefreshCw size={14} />
              </button>
            </div>
            <div className="data-browser-groups">
              {datasetGroups.map(([category, datasets]) => {
                const isAuditGroup = category === '历史审计';
                const datasetButtons = datasets.map((dataset) => (
                    <button
                      type="button"
                      key={dataset.dataset}
                      className={selectedDatasetId === dataset.dataset ? 'data-browser-dataset active' : 'data-browser-dataset'}
                      onClick={() => selectDataset(dataset.dataset)}
                      disabled={!dataset.available || recordsLoading}
                    >
                      <span>
                        <strong>{dataset.label}</strong>
                        <small>{dataset.row_count.toLocaleString()} 行 · {dataset.columns.length} 字段</small>
                      </span>
                      <ChevronRight size={14} />
                    </button>
                ));
                if (!isAuditGroup) {
                  return (
                    <div className="data-browser-group" key={category}>
                      <span className="data-browser-group-label">{category}</span>
                      {datasetButtons}
                    </div>
                  );
                }
                return (
                  <details
                    className="data-browser-group data-browser-audit-group"
                    key={category}
                    open={datasets.some((dataset) => dataset.dataset === selectedDatasetId)}
                  >
                    <summary>
                      <span><Archive size={13} />{category}</span>
                      <small>旧事实已清理 · 仅供追溯</small>
                    </summary>
                    <div className="data-browser-audit-items">{datasetButtons}</div>
                  </details>
                );
              })}
            </div>
          </aside>

          <div className="data-browser-content">
            {selectedDataset && (
              <article className="panel data-browser-record-panel">
                <div className="data-browser-record-title">
                  <div>
                    <div className="panel-title compact"><Activity size={17} /><h2>{selectedDataset.label}</h2></div>
                    <p>{selectedDataset.description}</p>
                    <small><code>{selectedDataset.table}</code> · 日期字段 <code>{selectedDataset.date_field}</code> · 实体字段 <code>{selectedDataset.entity_field}</code></small>
                  </div>
                  <div className="data-browser-date-range">
                    <span>{shortDate(selectedDataset.min_date)} → {shortDate(selectedDataset.max_date)}</span>
                    <small>最后更新 {shortDate(selectedDataset.latest_updated_at)}</small>
                  </div>
                </div>

                <div className="data-browser-filters">
                  <label>起始日期<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></label>
                  <label>结束日期<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label>
                  {supportsDomain && <label>领域<input value={domainId} onChange={(event) => setDomainId(event.target.value)} placeholder="可选" /></label>}
                  <label className="data-browser-entity-filter"><Search size={14} />实体<input value={entity} onChange={(event) => setEntity(event.target.value)} placeholder={selectedDataset.entity_field} /></label>
                  <button type="button" onClick={applyFilters} disabled={recordsLoading}>
                    <Search size={14} />筛选
                  </button>
                </div>

                <div className="data-browser-actions">
                  <span>
                    当前显示 {records?.record_count.toLocaleString() ?? 0} / {records?.total_count.toLocaleString() ?? selectedDataset.row_count.toLocaleString()} 行
                    {records?.has_more ? ' · 仍有更多' : ' · 已到末尾'}
                  </span>
                  <div>
                    <button type="button" onClick={() => void loadRecords(selectedDatasetId, true)} disabled={recordsLoading || (showAll && !records?.has_more)}>
                      <Database size={14} />{showAll ? '已展开全量' : '展开全量'}
                    </button>
                    <button type="button" onClick={toggleAllRows} disabled={!records?.records.length}>
                      <ChevronRight size={14} className={expandAll ? 'expanded' : ''} />{expandAll ? '收起全部详情' : '展开全部详情'}
                    </button>
                    {records?.has_more && <button type="button" onClick={() => void loadRecords(selectedDatasetId, showAll, true)} disabled={recordsLoading}>加载下一页</button>}
                  </div>
                </div>

                {recordsLoading && <p className="muted">正在读取记录…</p>}
                {!recordsLoading && records && records.records.length === 0 && <p className="muted">当前筛选条件下没有记录。</p>}
                {!recordsLoading && records && records.records.length > 0 && (
                  <div className="data-browser-record-list">
                    {records.records.map((record, index) => (
                      <DataBrowserRow
                        key={`${records.dataset}-${records.offset + index}`}
                        record={record}
                        index={records.offset + index}
                        dateField={records.date_field}
                        entityField={records.entity_field}
                        expanded={expandAll || expandedRows.has(index)}
                        onToggle={() => toggleRow(index)}
                      />
                    ))}
                  </div>
                )}
                {records?.has_more && <small className="data-browser-limit-note">大数据集采用分页读取；“展开全量”单次最多读取 {FULL_LIMIT.toLocaleString()} 行，可继续点击“加载下一页”。</small>}
              </article>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
