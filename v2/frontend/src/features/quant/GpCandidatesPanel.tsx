import React, { useCallback, useEffect, useState } from 'react';
import { Check, Play, RefreshCw, Sparkles, X } from 'lucide-react';
import {
  fetchQuantGpJobs,
  reviewQuantGpCandidate,
  runQuantGpMining,
  type QuantGpJobItem,
  type QuantUniverseItem,
} from '../../api/quant';
import { toast } from '../../components/ui';

interface GpCandidatesPanelProps {
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  onAdopted: () => void;
}

export function GpCandidatesPanel({ universes, onAdopted }: GpCandidatesPanelProps) {
  const [jobs, setJobs] = useState<QuantGpJobItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [mining, setMining] = useState(false);
  const [jobName, setJobName] = useState('GP 符号回归量价挖掘');
  const [universeId, setUniverseId] = useState('HS300');
  const [populationSize, setPopulationSize] = useState(10);
  const [generations, setGenerations] = useState(2);
  const [reviewingId, setReviewingId] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchQuantGpJobs();
      setJobs(res.items);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载 GP 挖掘任务失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const handleMine = async () => {
    setMining(true);
    try {
      const res = await runQuantGpMining({
        job_name: jobName.trim() || 'GP 符号挖掘',
        universe_id: universeId,
        population_size: populationSize,
        generations,
        max_depth: 4,
        horizon_days: 5,
        top_k_candidates: 5,
      });
      toast.success(`GP 挖掘完成：共评估 ${res.total_evaluated} 株树，${res.candidates.length} 个候选通过安检门`);
      void loadJobs();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'GP 挖掘失败');
    } finally {
      setMining(false);
    }
  };

  const handleReview = async (jobId: string, candidateId: string, action: 'adopt' | 'discard') => {
    setReviewingId(candidateId);
    try {
      const res = await reviewQuantGpCandidate(jobId, { candidate_id: candidateId, action });
      if (action === 'adopt') {
        toast.success(`已人工转正纳管为因子 ${res.adopted_factor_id}`);
        onAdopted();
      } else {
        toast.success('已淘汰该 GP 候选因子');
      }
      void loadJobs();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '候选审阅操作失败');
    } finally {
      setReviewingId(null);
    }
  };

  return (
    <div className="quant-form-stack" data-testid="quant-gp-candidates-panel">
      <div className="quant-kpi-card">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
          <label className="quant-field" style={{ flex: '1 1 200px' }}>
            <span>GP 挖掘任务名称（树深 ≤ 4 · 零 eval · 强制安检门）</span>
            <input
              className="quant-input"
              value={jobName}
              onChange={(e) => setJobName(e.target.value)}
              data-testid="quant-gp-name-input"
            />
          </label>
          <label className="quant-field" style={{ width: 150 }}>
            <span>股票池</span>
            <select className="quant-select" value={universeId} onChange={(e) => setUniverseId(e.target.value)}>
              {universes.builtins.map((u) => (
                <option key={u.universe_id} value={u.universe_id}>
                  {u.name}
                </option>
              ))}
            </select>
          </label>
          <label className="quant-field" style={{ width: 90 }}>
            <span>种群</span>
            <input
              type="number"
              className="quant-input"
              min={6}
              max={40}
              value={populationSize}
              onChange={(e) => setPopulationSize(Number(e.target.value) || 10)}
            />
          </label>
          <label className="quant-field" style={{ width: 80 }}>
            <span>代数</span>
            <input
              type="number"
              className="quant-input"
              min={1}
              max={10}
              value={generations}
              onChange={(e) => setGenerations(Number(e.target.value) || 2)}
            />
          </label>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={mining}
            onClick={() => void handleMine()}
            data-testid="quant-gp-mine-btn"
          >
            <Play size={13} />
            <span>{mining ? 'GP 演化搜索中…' : '启动受限 GP 挖掘'}</span>
          </button>
          <button type="button" className="quant-btn" onClick={() => void loadJobs()}>
            <RefreshCw size={13} />
          </button>
        </div>
        <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginTop: 6 }}>
          <Sparkles size={12} style={{ display: 'inline', marginRight: 4 }} />
          所有候选表达式均强制经过 Q1B 截断微扰未来函数安检门与样本外留出集检验，仅进入待审阅队列，<strong>严禁自动转正</strong>。
        </div>
      </div>

      {loading ? (
        <div className="quant-empty">加载 GP 候选队列中…</div>
      ) : jobs.length === 0 ? (
        <div className="quant-empty">尚未运行 GP 符号挖掘任务。点击上方「启动受限 GP 挖掘」生成候选因子。</div>
      ) : (
        jobs.map((job) => (
          <div key={job.job_id} className="quant-card" style={{ padding: 12 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
              <div style={{ fontWeight: 600, fontSize: 13 }}>
                {job.name} <span style={{ color: 'var(--fg-muted)', fontWeight: 400 }}>({job.job_id})</span>
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
                宇宙 {job.universe_id} · {job.generations_completed} 代 · 评估 {job.total_evaluated} 株
              </div>
            </div>
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>DSL 表达式</th>
                    <th>树深</th>
                    <th>Train ICIR</th>
                    <th>OOS RankIC</th>
                    <th>最大相关性</th>
                    <th>状态 / 人工审阅</th>
                  </tr>
                </thead>
                <tbody>
                  {job.candidates.map((c) => (
                    <tr key={c.candidate_id}>
                      <td>
                        <code style={{ fontSize: 11.5 }}>{c.expression}</code>
                      </td>
                      <td>{c.depth}</td>
                      <td>{c.train_rank_icir.toFixed(3)}</td>
                      <td>{c.oos_rank_ic.toFixed(4)}</td>
                      <td>{c.max_corr_existing.toFixed(3)}</td>
                      <td>
                        {c.review_status === 'candidate' ? (
                          <div className="quant-toolbar">
                            <button
                              type="button"
                              className="quant-btn quant-btn-primary"
                              disabled={reviewingId === c.candidate_id}
                              onClick={() => void handleReview(job.job_id, c.candidate_id, 'adopt')}
                              data-testid={`quant-gp-adopt-${c.candidate_id}`}
                            >
                              <Check size={12} />
                              <span>转正纳管</span>
                            </button>
                            <button
                              type="button"
                              className="quant-btn"
                              disabled={reviewingId === c.candidate_id}
                              onClick={() => void handleReview(job.job_id, c.candidate_id, 'discard')}
                            >
                              <X size={12} />
                              <span>淘汰</span>
                            </button>
                          </div>
                        ) : (
                          <span
                            className={`quant-badge ${
                              c.review_status === 'adopted' ? 'quant-badge-ok' : 'quant-badge-warn'
                            }`}
                          >
                            {c.review_status === 'adopted'
                              ? `已纳管 (${c.adopted_factor_id})`
                              : '已淘汰'}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))
      )}
    </div>
  );
}
