import React, { useCallback, useEffect, useState } from 'react';
import { Bot, CheckCircle2, Play, Plus, RefreshCw, ShieldAlert, ShieldCheck, XCircle } from 'lucide-react';
import {
  adoptQuantAlphaEvolveCandidate,
  createQuantAlphaEvolveSession,
  fetchQuantAlphaEvolveSessions,
  fetchQuantCopilotStatus,
  stepQuantAlphaEvolveSession,
  type QuantAlphaEvolveSession,
  type QuantCopilotStatusResponse,
  type QuantUniverseItem,
} from '../../api/quant';
import { toast } from '../../components/ui';
import { useRequestGuard } from './useLatestAsync';

export function AlphaEvolvePanel({
  universes,
  onAdopted,
}: {
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  onAdopted: () => void;
}) {
  const [sessions, setSessions] = useState<QuantAlphaEvolveSession[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [status, setStatus] = useState<QuantCopilotStatusResponse | null>(null);

  const [name, setName] = useState('量价反转假设演进');
  const [researchGoal, setResearchGoal] = useState('围绕短期超跌反转与流动性过滤探索低换手因果 DSL 因子');
  const [initialHypothesis, setInitialHypothesis] = useState('近 5 日跌幅过大且换手率适中的标的往往存在短期均值回归');
  const [universeId, setUniverseId] = useState('HS300');
  const [maxRounds, setMaxRounds] = useState(5);
  const [userGuidance, setUserGuidance] = useState('');
  const [confirmPaid, setConfirmPaid] = useState(false);

  const [creating, setCreating] = useState(false);
  const [stepping, setStepping] = useState(false);
  const [adoptingId, setAdoptingId] = useState<string | null>(null);
  const loadGuard = useRequestGuard();

  const loadData = useCallback(async () => {
    const token = loadGuard.nextToken();
    try {
      const [sRes, stRes] = await Promise.all([fetchQuantAlphaEvolveSessions(20), fetchQuantCopilotStatus()]);
      if (!loadGuard.isCurrent(token)) return;
      setSessions(sRes.items);
      setStatus(stRes);
      if (sRes.items.length > 0) {
        setSelectedId((prev) => prev || sRes.items[0].session_id);
      }
    } catch (err) {
      if (!loadGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载 Alpha-Evolve 会话失败');
    }
  }, [loadGuard]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeSession = sessions.find((s) => s.session_id === selectedId) ?? sessions[0] ?? null;

  const handleCreate = async () => {
    setCreating(true);
    try {
      const created = await createQuantAlphaEvolveSession({
        name: name.trim() || '假设演进会话',
        research_goal: researchGoal.trim(),
        initial_hypothesis: initialHypothesis.trim(),
        universe_id: universeId,
        max_rounds: Math.min(100, Math.max(1, maxRounds)),
        candidates_per_round: 2,
      });
      toast.success(`已创建假设演进会话 ${created.session_id}（上限 ${created.max_rounds} 轮）`);
      setSelectedId(created.session_id);
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '创建会话失败');
    } finally {
      setCreating(false);
    }
  };

  const handleStep = async () => {
    if (!activeSession) return;
    if (!confirmPaid) {
      toast.error('单步推进必须勾选付费 LLM 确认（confirm_paid_llm=true）');
      return;
    }
    setStepping(true);
    try {
      const res = await stepQuantAlphaEvolveSession(activeSession.session_id, {
        confirm_paid_llm: true,
        provider: 'deepseek',
        user_guidance: userGuidance.trim(),
      });
      toast.success(
        `第 ${res.round_no}/${res.max_rounds} 轮完成：试算 +${res.trials_added} 次已计入不可删 Trial Ledger`,
      );
      setUserGuidance('');
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '推进演进失败');
    } finally {
      setStepping(false);
    }
  };

  const handleReview = async (candidateId: string, action: 'adopt' | 'reject') => {
    if (!activeSession) return;
    setAdoptingId(candidateId);
    try {
      const res = await adoptQuantAlphaEvolveCandidate(activeSession.session_id, {
        candidate_id: candidateId,
        action,
        target_status: 'validated',
      });
      if (action === 'adopt') {
        toast.success(`已人工采纳并注册因子 ${res.factor_id} (validated)`);
        onAdopted();
      } else {
        toast.success('已淘汰该候选表达式');
      }
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '审阅操作失败');
    } finally {
      setAdoptingId(null);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-alpha-evolve-panel">
      {/* Header & Sanitized Slot Status */}
      <div className="quant-card" style={{ padding: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
          <div style={{ fontWeight: 600, fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Bot size={14} />
            <span>假设驱动 LLM 因子演进闭环（Alpha-Evolve · 最多 100 轮 · 人工单步确认）</span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            {status?.mock_transport_active && (
              <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
            )}
            {(status?.copilot_slots || []).slice(0, 2).map((s) => (
              <span key={`${s.provider}-${s.slot_index}`} className="quant-badge quant-badge-neutral">
                {s.label}: {s.configured ? s.health_status : '未配置'}
              </span>
            ))}
            <button type="button" className="quant-btn" onClick={() => void loadData()}>
              <RefreshCw size={12} />
            </button>
          </div>
        </div>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>演进会话名称</span>
            <input
              className="quant-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              data-testid="quant-evolve-name-input"
            />
          </label>
          <label className="quant-field">
            <span>目标股票池 / 最大轮次（1–100）</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <select className="quant-select" value={universeId} onChange={(e) => setUniverseId(e.target.value)}>
                {universes.builtins.map((u) => (
                  <option key={u.universe_id} value={u.universe_id}>
                    {u.name}
                  </option>
                ))}
              </select>
              <input
                type="number"
                className="quant-input"
                style={{ width: 72 }}
                min={1}
                max={100}
                value={maxRounds}
                onChange={(e) => setMaxRounds(Math.min(100, Math.max(1, Number(e.target.value) || 1)))}
              />
            </div>
          </label>
        </div>

        <div className="quant-form-grid" style={{ marginTop: 8 }}>
          <label className="quant-field">
            <span>研究方向 / 目标</span>
            <input className="quant-input" value={researchGoal} onChange={(e) => setResearchGoal(e.target.value)} />
          </label>
          <label className="quant-field">
            <span>初始经济学假设</span>
            <input
              className="quant-input"
              value={initialHypothesis}
              onChange={(e) => setInitialHypothesis(e.target.value)}
            />
          </label>
        </div>

        <div className="quant-toolbar" style={{ marginTop: 10 }}>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={creating}
            onClick={() => void handleCreate()}
            data-testid="quant-evolve-create-btn"
          >
            <Plus size={13} />
            <span>{creating ? '创建中…' : '新建假设演进会话'}</span>
          </button>
          {sessions.length > 0 && (
            <select
              className="quant-select"
              style={{ width: 260 }}
              value={activeSession?.session_id ?? ''}
              onChange={(e) => setSelectedId(e.target.value)}
              data-testid="quant-evolve-session-select"
            >
              {sessions.map((s) => (
                <option key={s.session_id} value={s.session_id}>
                  {s.name} ({s.current_round}/{s.max_rounds} 轮 · Trial={s.total_trials})
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {/* Active Session Stepper & Candidate Queue */}
      {activeSession && (
        <div className="quant-card" style={{ padding: 12 }} data-testid="quant-evolve-active-session">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
            <div>
              <strong>{activeSession.name}</strong>{' '}
              <span className="quant-badge quant-badge-ok" data-testid="quant-evolve-round-badge">
                {activeSession.current_round} / {activeSession.max_rounds} 轮
              </span>{' '}
              <span className="quant-badge quant-badge-warn" data-testid="quant-evolve-trial-badge">
                不可删 Trial Counter: {activeSession.total_trials}
              </span>
            </div>
            <span style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
              候选仅入待审队列，绝不自动转正（ADR-20）
            </span>
          </div>

          <div className="quant-toolbar" style={{ marginBottom: 10 }}>
            <input
              className="quant-input"
              style={{ flex: 1, minWidth: 220 }}
              placeholder="可选：给下一轮的人工研究引导（例如：尝试加入成交量加权抑制高换手）"
              value={userGuidance}
              onChange={(e) => setUserGuidance(e.target.value)}
            />
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={confirmPaid}
                onChange={(e) => setConfirmPaid(e.target.checked)}
                data-testid="quant-evolve-confirm-paid"
              />
              <span>确认付费 LLM（confirm_paid_llm）</span>
            </label>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={stepping || !confirmPaid || activeSession.current_round >= activeSession.max_rounds}
              onClick={() => void handleStep()}
              data-testid="quant-evolve-step-btn"
            >
              <Play size={13} />
              <span>
                {stepping
                  ? '单步演进与安检中…'
                  : activeSession.current_round >= activeSession.max_rounds
                    ? '已达 5 轮硬上限'
                    : '推进 1 轮'}
              </span>
            </button>
          </div>

          <div className="quant-table-wrap">
            <table className="quant-table">
              <thead>
                <tr>
                  <th>轮次</th>
                  <th>候选名称 & DSL 表达式</th>
                  <th>安检门</th>
                  <th>RankIC / ICIR / 换手</th>
                  <th>库内最大相关</th>
                  <th>状态</th>
                  <th>人工裁决</th>
                </tr>
              </thead>
              <tbody>
                {activeSession.candidates.length === 0 && (
                  <tr>
                    <td colSpan={7} style={{ textAlign: 'center', color: 'var(--fg-muted)' }}>
                      勾选付费确认并点击「推进 1 轮」开始假设驱动演进。
                    </td>
                  </tr>
                )}
                {activeSession.candidates.map((c) => (
                  <tr key={c.candidate_id} data-testid={`quant-evolve-cand-${c.candidate_id}`}>
                    <td>R{c.round_no}</td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{c.name}</div>
                      <code style={{ fontSize: 11 }}>{c.dsl_expr}</code>
                    </td>
                    <td>
                      {c.lookahead_passed ? (
                        <span className="quant-badge quant-badge-ok">
                          <ShieldCheck size={11} /> 通过
                        </span>
                      ) : (
                        <span className="quant-badge quant-badge-err">
                          <ShieldAlert size={11} /> 拦截
                        </span>
                      )}
                    </td>
                    <td className="font-mono" style={{ fontSize: 11.5 }}>
                      {c.metrics.rank_ic_mean?.toFixed(4) ?? '—'} / {c.metrics.rank_icir?.toFixed(2) ?? '—'} /{' '}
                      {c.metrics.top_turnover_mean !== undefined
                        ? `${(c.metrics.top_turnover_mean * 100).toFixed(1)}%`
                        : '—'}
                    </td>
                    <td className="font-mono" style={{ fontSize: 11.5 }}>
                      {c.max_abs_corr.toFixed(2)}
                      {c.most_similar_factor ? ` (${c.most_similar_factor})` : ''}
                    </td>
                    <td>
                      <span
                        className={`quant-badge ${
                          c.status === 'adopted' || c.status === 'candidate'
                            ? 'quant-badge-ok'
                            : c.status === 'blocked_lookahead' || c.status === 'failed_eval'
                              ? 'quant-badge-err'
                              : 'quant-badge-warn'
                        }`}
                      >
                        {c.status}
                      </span>
                    </td>
                    <td>
                      <div className="quant-toolbar">
                        <button
                          type="button"
                          className="quant-btn quant-btn-primary"
                          disabled={
                            adoptingId === c.candidate_id ||
                            !c.lookahead_passed ||
                            c.status === 'adopted' ||
                            c.status === 'rejected'
                          }
                          onClick={() => void handleReview(c.candidate_id, 'adopt')}
                          data-testid={`quant-evolve-adopt-${c.candidate_id}`}
                        >
                          <CheckCircle2 size={12} />
                          <span>采纳</span>
                        </button>
                        <button
                          type="button"
                          className="quant-btn"
                          disabled={adoptingId === c.candidate_id || c.status === 'adopted' || c.status === 'rejected'}
                          onClick={() => void handleReview(c.candidate_id, 'reject')}
                        >
                          <XCircle size={12} />
                          <span>淘汰</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
