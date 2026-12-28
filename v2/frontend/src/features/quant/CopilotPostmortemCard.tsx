import React, { useEffect, useState } from 'react';
import { ArrowRight, Bot, Copy, ShieldAlert, Sparkles, Stethoscope } from 'lucide-react';
import {
  fetchQuantCopilotStatus,
  runQuantCopilotPostmortem,
  type PostmortemSuggestedConfigPatch,
  type QuantCopilotStatusResponse,
  type QuantDeclarativeStrategyConfig,
  type QuantPostmortemResponse,
} from '../../api/quant';
import { toast } from '../../components/ui';
import { buildPostmortemObsidianMarkdown, copyMarkdownToClipboard } from '../../utils/quantObsidianCard';

export interface AiTuningDraftPayload {
  nonce: number;
  sourceStrategyId: string | null;
  sourceStrategyVersion: string | null;
  baseConfig: QuantDeclarativeStrategyConfig | null;
  patch: PostmortemSuggestedConfigPatch;
  patchSummary: string;
  verdict: string;
}

export function CopilotPostmortemCard({
  runId,
  paperPortfolioId,
  extraContext,
  baseObsidianMarkdown,
  title = '投委会 AI 诊断医生（< 4 KB 精炼摘要 · 纯剪贴板 Obsidian 导出）',
  testIdPrefix = 'quant-postmortem',
  onApplyPatchToBuilder,
}: {
  runId?: string | null;
  paperPortfolioId?: string | null;
  extraContext?: Record<string, unknown>;
  baseObsidianMarkdown?: string;
  title?: string;
  testIdPrefix?: string;
  onApplyPatchToBuilder?: (draft: AiTuningDraftPayload) => void;
}) {
  const [status, setStatus] = useState<QuantCopilotStatusResponse | null>(null);
  const [confirmPaid, setConfirmPaid] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<QuantPostmortemResponse | null>(null);

  useEffect(() => {
    fetchQuantCopilotStatus()
      .then((s) => setStatus(s))
      .catch(() => {});
  }, []);

  const hasTarget = Boolean((runId && runId.trim()) || (paperPortfolioId && paperPortfolioId.trim()));

  const handleRun = async () => {
    if (!hasTarget) {
      toast.error('请先选择有效的回测运行或盘后模拟盘组合');
      return;
    }
    if (!confirmPaid) {
      toast.error('请先勾选付费 LLM 确认（confirm_paid_llm=true）');
      return;
    }
    setRunning(true);
    try {
      const res = await runQuantCopilotPostmortem({
        run_id: runId || null,
        paper_portfolio_id: paperPortfolioId || null,
        extra_context: extraContext || {},
        provider: 'deepseek',
        confirm_paid_llm: true,
      });
      setResult(res);
      toast.success(`投委会 AI 诊断完成（输入摘要 ${res.input_payload_bytes} B < 4 KB）`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'AI 诊断失败');
    } finally {
      setRunning(false);
    }
  };

  const handleCopyObsidian = async () => {
    if (!result) return;
    const md = buildPostmortemObsidianMarkdown(result, baseObsidianMarkdown);
    const ok = await copyMarkdownToClipboard(md);
    if (ok) {
      toast.success('已将投委会诊断段并入 Obsidian 卡片并复制到剪贴板（ADR-10 零写盘）');
    } else {
      toast.error('剪贴板写入失败，请手动复制');
    }
  };

  return (
    <section className="quant-section-card" style={{ marginTop: 14 }} data-testid={`${testIdPrefix}-card`}>
      <div className="quant-card-header">
        <div className="quant-card-title">
          <Stethoscope size={15} />
          <span>{title}</span>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          {status?.mock_transport_active && (
            <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
          )}
          {(status?.copilot_slots || []).slice(0, 2).map((s) => (
            <span key={`${s.provider}-${s.slot_index}`} className="quant-badge quant-badge-neutral">
              <Bot size={11} /> {s.label}: {s.configured ? s.health_status : '未配置'}
            </span>
          ))}
        </div>
      </div>

      <div className="quant-toolbar" style={{ marginBottom: result ? 10 : 0 }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={confirmPaid}
            onChange={(e) => setConfirmPaid(e.target.checked)}
            data-testid={`${testIdPrefix}-confirm-paid`}
          />
          <span>显式确认发起付费 LLM 诊断（仅传精炼 KPI/归因 JSON，绝不传逐笔大表）</span>
        </label>
        <button
          type="button"
          className="quant-btn quant-btn-primary"
          disabled={running || !confirmPaid || !hasTarget}
          onClick={() => void handleRun()}
          data-testid={`${testIdPrefix}-run-btn`}
        >
          <Stethoscope size={13} />
          <span>{running ? '投委会诊断中…' : '一键 AI 投委会诊断'}</span>
        </button>
        {result && (
          <button
            type="button"
            className="quant-btn"
            onClick={() => void handleCopyObsidian()}
            data-testid={`${testIdPrefix}-obsidian-btn`}
          >
            <Copy size={13} />
            <span>并入 Obsidian 纯剪贴板卡片</span>
          </button>
        )}
      </div>

      {result && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }} data-testid={`${testIdPrefix}-result`}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            <span
              className={`quant-badge ${
                result.verdict === 'approve_prototype'
                  ? 'quant-badge-ok'
                  : result.verdict === 'reject'
                    ? 'quant-badge-err'
                    : 'quant-badge-warn'
              }`}
            >
              投委会裁定：{result.verdict}
            </span>
            <span className="quant-badge quant-badge-neutral">
              输入负载：{result.input_payload_bytes} B / {result.input_budget_bytes} B
            </span>
            <span className="quant-badge quant-badge-neutral">导出模式：纯剪贴板（零写盘）</span>
          </div>

          <div style={{ fontSize: 12.5, lineHeight: 1.6 }}>{result.executive_summary}</div>

          {result.risk_flags.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div style={{ fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <ShieldAlert size={13} /> 风险点清单 ({result.risk_flags.length})
              </div>
              {result.risk_flags.map((rf, idx) => (
                <div key={`${rf.code}-${idx}`} style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'baseline' }}>
                  <span
                    className={`quant-badge ${
                      rf.severity === 'high' ? 'quant-badge-err' : rf.severity === 'medium' ? 'quant-badge-warn' : 'quant-badge-neutral'
                    }`}
                  >
                    {rf.severity}
                  </span>
                  <strong>{rf.title}</strong>
                  <span style={{ color: 'var(--fg-muted)' }}>— {rf.evidence}</span>
                </div>
              ))}
            </div>
          )}

          {result.tuning_recommendations.length > 0 && (
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>参数项</th>
                    <th>当前信号</th>
                    <th>可执行调优建议</th>
                    <th>预期影响</th>
                  </tr>
                </thead>
                <tbody>
                  {result.tuning_recommendations.map((rec, i) => (
                    <tr key={`${rec.parameter}-${i}`}>
                      <td className="font-mono" style={{ fontWeight: 600 }}>{rec.parameter}</td>
                      <td style={{ fontSize: 11.5 }}>{rec.current_signal}</td>
                      <td style={{ fontSize: 11.5 }}>{rec.suggested_action}</td>
                      <td style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>{rec.expected_impact}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Package QF5: Structured Config Patch & One-Click Carry to Tab 3 Revision */}
          {result.suggested_config_patch && Object.keys(result.suggested_config_patch).length > 0 && (
            <div
              className="quant-card"
              style={{
                padding: '10px 12px',
                background: 'var(--bg-subtle)',
                borderColor: 'rgba(99, 102, 241, 0.35)',
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
              }}
              data-testid={`${testIdPrefix}-patch-card`}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <span style={{ fontSize: 12.5, fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#6366f1' }}>
                  <Sparkles size={13} />
                  <span>结构化改版补丁（一键带入 Tab 3 生成新版策略，绝不覆盖旧策略）</span>
                </span>
                {onApplyPatchToBuilder && (
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary"
                    onClick={() =>
                      onApplyPatchToBuilder({
                        nonce: Date.now(),
                        sourceStrategyId: result.strategy_id ?? null,
                        sourceStrategyVersion: result.strategy_version ?? null,
                        baseConfig: result.current_strategy_config ?? null,
                        patch: result.suggested_config_patch ?? {},
                        patchSummary: result.patch_summary ?? '',
                        verdict: result.verdict,
                      })
                    }
                    data-testid={`${testIdPrefix}-apply-patch-btn`}
                  >
                    <span>按 AI 建议带入 Tab 3 生成新版策略</span>
                    <ArrowRight size={13} />
                  </button>
                )}
              </div>
              {result.patch_summary && (
                <div style={{ fontSize: 12, color: 'var(--fg-secondary)' }}>{result.patch_summary}</div>
              )}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 11.5 }}>
                {result.suggested_config_patch.top_n != null && (
                  <span className="quant-badge quant-badge-neutral">持股数 → {result.suggested_config_patch.top_n}</span>
                )}
                {result.suggested_config_patch.rebalance_freq && (
                  <span className="quant-badge quant-badge-neutral">调仓 → {result.suggested_config_patch.rebalance_freq}</span>
                )}
                {result.suggested_config_patch.max_single_weight != null && (
                  <span className="quant-badge quant-badge-neutral">
                    单股上限 → {Math.round(result.suggested_config_patch.max_single_weight * 100)}%
                  </span>
                )}
                {result.suggested_config_patch.max_industry_weight != null && (
                  <span className="quant-badge quant-badge-neutral">
                    行业上限 → {Math.round(result.suggested_config_patch.max_industry_weight * 100)}%
                  </span>
                )}
                {result.suggested_config_patch.enable_guojiutiao_basic != null && (
                  <span className="quant-badge quant-badge-neutral">
                    新国九条 → {result.suggested_config_patch.enable_guojiutiao_basic ? '开启' : '关闭'}
                  </span>
                )}
                {result.suggested_config_patch.timing_overlay_mode && (
                  <span className="quant-badge quant-badge-neutral">
                    择时外挂 → {result.suggested_config_patch.timing_overlay_mode}
                  </span>
                )}
                {(result.suggested_config_patch.factor_adjustments ?? []).map((adj, idx) => (
                  <span key={`${adj.factor_id}-${adj.action}-${idx}`} className="quant-badge quant-badge-ok">
                    {adj.factor_id}: {adj.action}
                    {adj.value != null ? ` (${adj.value})` : ''}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
