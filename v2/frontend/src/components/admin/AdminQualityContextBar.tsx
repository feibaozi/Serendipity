import { CalendarClock, ShieldCheck, SlidersHorizontal, Target } from 'lucide-react';
import type { DomainListItem, UniverseCoverage, UniverseScope } from '../../api/client';

type AdminQualityContextBarProps = {
  domains: DomainListItem[];
  selectedDomain: string;
  onSelectDomain: (domainId: string) => void;
  startDate: string;
  endDate: string;
  minDate?: string;
  maxDate: string;
  onStartDateChange: (date: string) => void;
  onEndDateChange: (date: string) => void;
  coverage: UniverseCoverage | null;
  universeScope: UniverseScope | null;
  selectedSnapshotId: string;
  scopeLoading: boolean;
  onSelectSnapshot: (snapshotId: string) => void;
};

function scopeStatusLabel(scope: UniverseScope | null) {
  if (!scope?.universe_snapshot_id) return 'QDC 原生全 A 口径 (qdc_native_all_a)';
  if (scope.is_strict) return '严格可用';
  if (scope.status === 'resolved') return '已解析，非严格';
  if (scope.status === 'scope_missing') return 'QDC 原生全 A 口径 (qdc_native_all_a)';
  return scope.status || 'QDC 原生可用';
}

export function AdminQualityContextBar({
  domains,
  selectedDomain,
  onSelectDomain,
  startDate,
  endDate,
  minDate,
  maxDate,
  onStartDateChange,
  onEndDateChange,
  coverage,
  universeScope,
  selectedSnapshotId,
  scopeLoading,
  onSelectSnapshot,
}: AdminQualityContextBarProps) {
  const snapshotOptions = [...(coverage?.snapshots ?? [])]
    .filter((row) => typeof row.snapshot_id === 'string')
    .sort((left, right) => String(right.as_of_date ?? '').localeCompare(String(left.as_of_date ?? '')))
    .slice(0, 120);
  const contextReady = Boolean(selectedDomain && startDate && endDate);
  const scopeReady = Boolean(!selectedSnapshotId || universeScope?.is_strict || universeScope?.status !== 'blocked');

  return (
    <section className="admin-quality-context" aria-label="数据质量分析上下文">
      <div className="admin-quality-context-heading">
        <div>
          <span className="admin-quality-context-kicker">当前工作范围</span>
          <strong>历史分析与回放</strong>
          <small>以下选择只影响数据质量页内的分析、回放和修复工具。</small>
        </div>
        <span className={contextReady && scopeReady ? 'admin-quality-context-status is-ready' : 'admin-quality-context-status'}>
          <ShieldCheck size={14} />
          {contextReady && scopeReady ? '输入已具备' : '需要完善输入'}
        </span>
      </div>
      <div className="admin-quality-context-controls">
        <label className="admin-quality-context-control admin-quality-context-domain">
          <span><Target size={14} />分析领域</span>
          <select value={selectedDomain} disabled={!domains.length} onChange={(event) => onSelectDomain(event.target.value)}>
            {!domains.length && <option value="">暂无可用领域</option>}
            {domains.map((domain) => <option key={domain.domain_id} value={domain.domain_id}>{domain.name || domain.domain_id}</option>)}
          </select>
        </label>
        <label className="admin-quality-context-control">
          <span><CalendarClock size={14} />起始交易日</span>
          <input type="date" value={startDate} min={minDate || undefined} max={maxDate} onChange={(event) => onStartDateChange(event.target.value)} />
        </label>
        <label className="admin-quality-context-control">
          <span><CalendarClock size={14} />结束交易日</span>
          <input type="date" value={endDate} min={minDate || undefined} max={maxDate} onChange={(event) => onEndDateChange(event.target.value)} />
        </label>
        <label className="admin-quality-context-control admin-quality-context-snapshot">
          <span><SlidersHorizontal size={14} />市场范围口径</span>
          <select value={selectedSnapshotId} disabled={scopeLoading} onChange={(event) => onSelectSnapshot(event.target.value)}>
            <option value="">QDC 原生全 A（默认 qdc_native_all_a）</option>
            {snapshotOptions.map((row) => {
              const snapshotId = String(row.snapshot_id);
              const label = [row.as_of_date, row.rule_id, row.rule_version, snapshotId].filter(Boolean).join(' / ');
              return <option key={snapshotId} value={snapshotId}>{label}</option>;
            })}
          </select>
        </label>
      </div>
      <div className="admin-quality-context-meta">
        <span>宇宙状态：<strong>{scopeLoading ? '解析中' : scopeStatusLabel(universeScope)}</strong></span>
        <span>领域：<strong>{selectedDomain || '未选择'}</strong></span>
        <span>区间：<strong>{startDate || '-'} → {endDate || '-'}</strong></span>
      </div>
    </section>
  );
}
