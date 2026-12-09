import { CalendarPlus, CheckCircle2, Database, RefreshCw } from 'lucide-react';
import { useMemo, useState } from 'react';

import {
  createHistoricalSeed,
  fetchHistoricalSeedCandidates,
  type HistoricalSeedCandidate,
  type HistoricalSeedCandidates,
} from '../api/client';

interface HistoricalSeedPanelProps {
  domainId: string;
  startDate: string;
  endDate: string;
  universeSnapshotId?: string | null;
}

type SeedType = 'first_valid' | 'confirmation' | 'lagged';

const seedLabels: Record<SeedType, string> = {
  first_valid: '首个完整信号日',
  confirmation: '后续确认日',
  lagged: '滞后识别日',
};

function selectedPoint(candidate: HistoricalSeedCandidate, seedType: SeedType) {
  const option = candidate.seed_options.find((item) => item.seed_type === seedType);
  return candidate.valid_dates.find((item) => item.trade_date === option?.trigger_date) ?? null;
}

function readinessLabel(candidate: HistoricalSeedCandidate, seedType: SeedType) {
  const option = candidate.seed_options.find((item) => item.seed_type === seedType);
  if (!option) return '无此日期';
  return option.settlement.horizons['20']?.ready ? 'T+20 已覆盖，可继续结算' : '未达到 T+20 覆盖门槛';
}

export function HistoricalSeedPanel({ domainId, startDate, endDate, universeSnapshotId }: HistoricalSeedPanelProps) {
  const [data, setData] = useState<HistoricalSeedCandidates | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scopeByDate, setScopeByDate] = useState(true);
  const [seedTypes, setSeedTypes] = useState<Record<string, SeedType>>({});
  const [creatingId, setCreatingId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Record<string, string>>({});

  const canScan = Boolean(domainId && startDate && endDate);
  const scan = async () => {
    if (!canScan) return;
    setLoading(true);
    setError(null);
    setMessages({});
    try {
      const result = await fetchHistoricalSeedCandidates({
        domainId,
        startDate,
        endDate,
        universeSnapshotId: scopeByDate ? null : universeSnapshotId,
        stockLimit: 5,
        limit: 200,
      });
      if (!result.ok || !result.data) throw new Error(result.error || '历史种子扫描失败');
      setData(result.data);
      setSeedTypes({});
    } catch (scanError) {
      setData(null);
      setError(scanError instanceof Error ? scanError.message : '历史种子扫描失败');
    } finally {
      setLoading(false);
    }
  };

  const create = async (candidate: HistoricalSeedCandidate) => {
    const seedType = seedTypes[candidate.candidate_id] ?? 'first_valid';
    const point = selectedPoint(candidate, seedType);
    if (!point) return;
    setCreatingId(candidate.candidate_id);
    setError(null);
    try {
      const result = await createHistoricalSeed({
        domainId,
        themeId: candidate.theme_id,
        triggerDate: point.trade_date,
        universeSnapshotId: point.universe_snapshot_id,
        seedType,
        stockLimit: point.selected_signals.length,
        userNote: '历史种子样本：由历史物化快照重构，待后续真实使用样本替代。',
      });
      if (!result.ok || !result.data) throw new Error(result.error || '历史种子创建失败');
      const created = result.data;
      setMessages((current) => ({
        ...current,
        [candidate.candidate_id]: created.already_exists
          ? `已存在：${created.event.research_event_id}`
          : `已创建：${created.event.research_event_id}`,
      }));
    } catch (createError) {
      setMessages((current) => ({
        ...current,
        [candidate.candidate_id]: createError instanceof Error ? createError.message : '历史种子创建失败',
      }));
    } finally {
      setCreatingId(null);
    }
  };

  const summary = useMemo(() => {
    if (!data) return null;
    return `${data.candidate_count} 个题材候选 · ${data.eligible_date_count} 个完整信号日 · ${data.excluded_dates.length} 个日期被排除`;
  }, [data]);

  return (
    <section className="historical-seed-panel" aria-label="历史种子样本">
      <div className="historical-seed-head">
        <div>
          <strong><Database size={15} /> 历史种子样本</strong>
          <small>从已物化的历史日截面重构研究事件；创建时间与事件时间分开保存，收益仍由现有结算流程计算。</small>
        </div>
        <div className="historical-seed-actions">
          <label className="historical-seed-scope-toggle">
            <input type="checkbox" checked={scopeByDate} onChange={(event) => setScopeByDate(event.target.checked)} />
            <span>按交易日自动选择严格宇宙</span>
          </label>
          <button type="button" className="quiet-button" disabled={!canScan || loading} onClick={() => void scan()}>
            {loading ? <RefreshCw size={14} className="spin" /> : <CalendarPlus size={14} />}
            {loading ? '扫描中' : '扫描历史种子'}
          </button>
        </div>
      </div>
      <small className="historical-seed-context">
        当前输入：{domainId || '-'} · {startDate || '-'} → {endDate || '-'} · {scopeByDate ? '逐日严格宇宙' : `指定宇宙 ${universeSnapshotId || '未选择'}`}
      </small>
      {!canScan && <p className="historical-replay-readiness-hint">请先选择领域和历史回放起止交易日。</p>}
      {error && <p className="quality-error">{error}</p>}
      {data && (
        <>
          <div className="historical-seed-summary">
            <span>{summary}</span>
            <span>来源：正式物化快照</span>
            <span>未来数据：否</span>
          </div>
          {data.candidates.length === 0 ? (
            <p className="muted">当前区间没有同时满足四层历史输入且已覆盖 T+20 行情与基准的完整日期。</p>
          ) : (
            <div className="historical-seed-list">
              {data.candidates.slice(0, 50).map((candidate) => {
                const seedType = seedTypes[candidate.candidate_id] ?? 'first_valid';
                const point = selectedPoint(candidate, seedType);
                return (
                  <div className="historical-seed-row" key={candidate.candidate_id}>
                    <div className="historical-seed-row-main">
                      <strong>{candidate.theme_name || candidate.theme_id}</strong>
                      <small>{candidate.theme_id} · {candidate.valid_date_count} 个完整日 · 首个 {candidate.primary_date}</small>
                    </div>
                    <div className="historical-seed-row-facts">
                      <span>题材 {point?.theme_score ?? '-'} · 阶段 {point?.stage_label || '-'} · 产业链 {point?.chain_score ?? '-'}</span>
                      <span>信号 {point?.selected_signals.length ?? 0}/{point?.signal_count ?? 0} · {readinessLabel(candidate, seedType)} · {point?.universe_scope_date_relation === 'fixed_scope' ? `固定宇宙（${point.universe_snapshot_as_of_date || '-'}）` : '同日宇宙'}</span>
                    </div>
                    <div className="historical-seed-row-actions">
                      <select
                        aria-label={`${candidate.theme_name || candidate.theme_id} 历史种子日期`}
                        value={seedType}
                        onChange={(event) => setSeedTypes((current) => ({ ...current, [candidate.candidate_id]: event.target.value as SeedType }))}
                      >
                        {candidate.seed_options.map((option) => (
                          <option key={option.seed_type} value={option.seed_type}>
                            {seedLabels[option.seed_type as SeedType] || option.label} · {option.trigger_date}
                          </option>
                        ))}
                      </select>
                      <button type="button" className="quiet-button" disabled={!point || creatingId === candidate.candidate_id} onClick={() => void create(candidate)}>
                        <CheckCircle2 size={14} />
                        {creatingId === candidate.candidate_id ? '写入中' : '创建种子事件'}
                      </button>
                    </div>
                    {messages[candidate.candidate_id] && <small className="historical-seed-result">{messages[candidate.candidate_id]}</small>}
                  </div>
                );
              })}
            </div>
          )}
          {data.excluded_dates.length > 0 && (
            <details className="historical-seed-excluded">
              <summary>查看被排除的 {data.excluded_dates.length} 个交易日</summary>
              <div>
                {data.excluded_dates.slice(0, 40).map((item) => (
                  <span key={item.trade_date}>{item.trade_date} · {item.reasons.map((reason) => ({
                    theme_stage_missing: '题材阶段缺失',
                    chain_opportunity_missing_for_theme: '产业链机会缺失',
                    trade_signal_missing_for_theme: '动作信号缺失',
                    t20_settlement_data_incomplete: 'T+20 行情或基准覆盖不足',
                    universe_snapshot_missing: '市场宇宙缺失',
                    universe_snapshot_not_strict: '市场宇宙未严格通过',
                    historical_seed_layer_coverage_incomplete: '历史输入层覆盖不足',
                  } as Record<string, string>)[reason] || reason).join('、')}</span>
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </section>
  );
}
