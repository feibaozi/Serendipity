import React, { useEffect, useState } from 'react';
import { ArrowDownToLine, Bot, ShieldAlert, ShieldCheck, Sparkles } from 'lucide-react';
import {
  compileQuantPaperToFactor,
  fetchQuantCopilotStatus,
  type QuantCopilotStatusResponse,
  type QuantPaperToFactorResponse,
} from '../../api/quant';
import { SlideOverDrawer, toast } from '../../components/ui';

export interface CompiledFactorPrefill {
  compute_mode: 'dsl' | 'python_code';
  code_or_expr: string;
  name: string;
  category: string;
  hypothesis: string;
  direction: number;
  source_kind: 'academic_paper' | 'broker_report' | 'in_house' | 'paid_vendor';
  source_ref: string;
}

export function CopilotPaperFactorDrawer({
  open,
  onClose,
  onLoadDraftToRegistry,
  onOneStopRegistered,
}: {
  open: boolean;
  onClose: () => void;
  onLoadDraftToRegistry: (prefill: CompiledFactorPrefill) => void;
  onOneStopRegistered?: () => void;
}) {
  const [status, setStatus] = useState<QuantCopilotStatusResponse | null>(null);
  const [paperTitle, setPaperTitle] = useState('');
  const [authors, setAuthors] = useState('');
  const [year, setYear] = useState('2025');
  const [sourceKind, setSourceKind] = useState<'academic_paper' | 'broker_report' | 'in_house' | 'paid_vendor'>(
    'academic_paper',
  );
  const [preferredMode, setPreferredMode] = useState<'auto' | 'dsl' | 'python_panel'>('auto');
  const [provider, setProvider] = useState<'deepseek' | 'qwen'>('deepseek');
  const [paperText, setPaperText] = useState('');
  const [confirmPaid, setConfirmPaid] = useState(false);
  const [autoRegisterDossier, setAutoRegisterDossier] = useState(false);
  const [generateAiMemo, setGenerateAiMemo] = useState(false);
  const [factorIdHint, setFactorIdHint] = useState('');
  const [compiling, setCompiling] = useState(false);
  const [result, setResult] = useState<QuantPaperToFactorResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    fetchQuantCopilotStatus()
      .then((s) => setStatus(s))
      .catch(() => {});
  }, [open]);

  const handleCompile = async () => {
    if (!paperText.trim() || paperText.trim().length < 5) {
      toast.error('请先粘贴论文摘要、公式或研报要点（至少 5 个字符）');
      return;
    }
    if (!confirmPaid) {
      toast.error('请先勾选付费 LLM 外发确认（ADR-20 强制门禁）');
      return;
    }
    setCompiling(true);
    setErrorMsg(null);
    try {
      const yr = Number(year);
      const res = await compileQuantPaperToFactor({
        paper_text: paperText.trim(),
        paper_title: paperTitle.trim(),
        authors: authors.trim(),
        year: Number.isFinite(yr) && yr >= 1900 ? yr : null,
        source_kind: sourceKind,
        preferred_mode: preferredMode,
        provider,
        confirm_paid_llm: true,
        max_repair_rounds: 5,
        auto_register_and_dossier: autoRegisterDossier,
        generate_ai_memo: autoRegisterDossier && generateAiMemo,
        factor_id_hint: factorIdHint.trim() || null,
      });
      setResult(res);
      if (res.lookahead_passed) {
        if (res.registered_factor) {
          toast.success(
            `一条龙入库完成：${res.registered_factor.factor_id} 已建 draft 草稿并固化 0-LLM 档案`,
          );
          onOneStopRegistered?.();
        } else {
          toast.success(`编译并通过未来函数安检（自修复 ${res.repair_rounds} 轮）`);
        }
      } else {
        toast.error('编译草案未通过未来函数安检门（已红牌拦截）');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Paper-to-Factor 编译失败';
      setErrorMsg(msg);
      toast.error(msg);
    } finally {
      setCompiling(false);
    }
  };

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title="Paper-to-Factor 自动编译器 · 受控量化副驾"
      subtitle="注入 60+ DSL 算子表与 414 列 QDC 字段字典 → 强制串过 AST + 未来函数截断安检门（最多自修复 5 轮）"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-paper-copilot-drawer">
        {/* Sanitized slot_health badges */}
        <div className="quant-card" style={{ padding: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
            <span style={{ fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <Bot size={13} />
              脱敏模型槽位健康看板（零密钥输出）
            </span>
            {status?.mock_transport_active && (
              <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
            )}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {(status?.copilot_slots || []).map((slot) => (
              <span
                key={`${slot.provider}-${slot.slot_index}`}
                className={`quant-badge ${
                  slot.health_status === 'healthy'
                    ? 'quant-badge-ok'
                    : slot.health_status === 'quota_exhausted_402' || slot.health_status === 'auth_forbidden_403'
                      ? 'quant-badge-err'
                      : 'quant-badge-neutral'
                }`}
              >
                {slot.label}: {slot.configured ? slot.health_status : '未配置'}
              </span>
            ))}
          </div>
        </div>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>论文 / 研报标题</span>
            <input
              className="quant-input"
              placeholder="例如 WorldQuant 101 Alphas / 券商金工专题"
              value={paperTitle}
              onChange={(e) => setPaperTitle(e.target.value)}
              data-testid="quant-paper-title-input"
            />
          </label>
          <label className="quant-field">
            <span>作者与年份</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                className="quant-input"
                placeholder="作者 / 机构"
                value={authors}
                onChange={(e) => setAuthors(e.target.value)}
              />
              <input
                className="quant-input"
                style={{ width: 82 }}
                value={year}
                onChange={(e) => setYear(e.target.value)}
              />
            </div>
          </label>
          <label className="quant-field">
            <span>来源类型 / 输出模式</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <select
                className="quant-select"
                value={sourceKind}
                onChange={(e) => setSourceKind(e.target.value as typeof sourceKind)}
              >
                <option value="academic_paper">学术论文</option>
                <option value="broker_report">券商研报</option>
                <option value="paid_vendor">付费因子库</option>
                <option value="in_house">自研笔记</option>
              </select>
              <select
                className="quant-select"
                value={preferredMode}
                onChange={(e) => setPreferredMode(e.target.value as typeof preferredMode)}
              >
                <option value="auto">自动优选 DSL</option>
                <option value="dsl">强制 DSL</option>
                <option value="python_panel">Python 子进程</option>
              </select>
            </div>
          </label>
          <label className="quant-field">
            <span>模型通道</span>
            <select
              className="quant-select"
              value={provider}
              onChange={(e) => setProvider(e.target.value as typeof provider)}
            >
              <option value="deepseek">DeepSeek（402 自动切健康槽位）</option>
              <option value="qwen">百炼 Qwen</option>
            </select>
          </label>
        </div>

        <label className="quant-field">
          <span>粘贴论文摘要 / 数学公式 / 研报因子逻辑</span>
          <textarea
            className="quant-textarea"
            rows={5}
            placeholder="例如：计算个股近 5 日收益率均值并在当日横截面做百分比排名，捕捉短期动量效应……"
            value={paperText}
            onChange={(e) => setPaperText(e.target.value)}
            data-testid="quant-paper-text-input"
          />
        </label>

        {/* Explicit paid-LLM confirmation gate */}
        <label
          className="quant-card"
          style={{ padding: '8px 10px', display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 12 }}
        >
          <input
            type="checkbox"
            checked={confirmPaid}
            onChange={(e) => setConfirmPaid(e.target.checked)}
            data-testid="quant-paper-confirm-paid"
          />
          <span>
            <strong>显式授权付费 LLM 外发（confirm_paid_llm=true）</strong>：生成结果仅作为 <code>draft</code> 草案，强制通过未来函数安检并经人工复核，绝不自动晋级 <code>validated</code>。
          </span>
        </label>

        {/* Package QF4: Optional One-Stop Auto-Register + 0-LLM Dossier + AI Memo */}
        <div
          className="quant-card"
          style={{ padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}
        >
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={autoRegisterDossier}
              onChange={(e) => {
                setAutoRegisterDossier(e.target.checked);
                if (!e.target.checked) setGenerateAiMemo(false);
              }}
              data-testid="quant-paper-auto-register-checkbox"
            />
            <span>
              <strong>安检通过后自动入库（draft 草稿）并固化 0-LLM 体检档案</strong>（严守 ADR-20，待人工审核晋级）
            </span>
          </label>
          {autoRegisterDossier && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingLeft: 20 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={generateAiMemo}
                  onChange={(e) => setGenerateAiMemo(e.target.checked)}
                  data-testid="quant-paper-gen-memo-checkbox"
                />
                <span>同时生成并永久缓存 AI 白话说明书（额外 1 次付费调用）</span>
              </label>
              <input
                className="quant-input font-mono"
                style={{ fontSize: 11.5 }}
                placeholder="可选：指定因子 ID 提示（例如 paper_alpha_rev3，留空自动生成）"
                value={factorIdHint}
                onChange={(e) => setFactorIdHint(e.target.value)}
                data-testid="quant-paper-factor-id-hint"
              />
            </div>
          )}
        </div>

        {errorMsg && (
          <div className="quant-badge quant-badge-err" style={{ padding: '8px 10px', borderRadius: 8, whiteSpace: 'normal' }}>
            {errorMsg}
          </div>
        )}

        <div className="quant-toolbar">
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={compiling || !confirmPaid}
            onClick={() => void handleCompile()}
            data-testid="quant-paper-compile-btn"
          >
            <Sparkles size={13} />
            <span>{compiling ? '编译与安检门核验中…' : '编译因子并过未来函数安检门'}</span>
          </button>
        </div>

        {result && (
          <div className="quant-card" style={{ padding: 12 }} data-testid="quant-paper-compile-result">
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginBottom: 8 }}>
              {result.lookahead_passed ? (
                <span className="quant-badge quant-badge-ok" data-testid="quant-paper-lookahead-ok">
                  <ShieldCheck size={12} /> 未来函数安检门通过
                </span>
              ) : (
                <span className="quant-badge quant-badge-err" data-testid="quant-paper-lookahead-blocked">
                  <ShieldAlert size={12} /> 未来函数安检门红牌拦截 (lookahead_passed=False)
                </span>
              )}
              <span className="quant-badge quant-badge-neutral">状态: {result.lifecycle_status}</span>
              <span className="quant-badge quant-badge-neutral">自修复轮数: {result.repair_rounds}/5</span>
              <span className="quant-badge quant-badge-neutral">
                字典: {result.dictionary_meta.dsl_operator_count} 算子 / {result.dictionary_meta.pit_panel_column_count} 列
              </span>
            </div>

            {result.draft && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
                <div>
                  <strong>{result.draft.name}</strong>{' '}
                  <span className="quant-badge quant-badge-neutral">{result.draft.compute_mode}</span>{' '}
                  <span className="quant-badge quant-badge-neutral">{result.draft.category}</span>
                </div>
                <pre
                  className="font-mono"
                  style={{
                    margin: 0,
                    padding: 8,
                    borderRadius: 6,
                    background: 'var(--bg-subtle)',
                    overflowX: 'auto',
                    fontSize: 11.5,
                  }}
                >
                  {result.draft.code_or_expr}
                </pre>
                {result.draft.hypothesis && (
                  <div style={{ color: 'var(--fg-muted)' }}>经济学假设：{result.draft.hypothesis}</div>
                )}
                {result.draft.provenance?.paper_title && (
                  <div style={{ color: 'var(--fg-muted)' }}>
                    论文溯源：{result.draft.provenance.paper_title}
                    {result.draft.provenance.year ? ` (${result.draft.provenance.year})` : ''}
                  </div>
                )}
                {result.registered_factor && (
                  <div
                    className="quant-card"
                    style={{
                      padding: '8px 10px',
                      background: 'rgba(16, 185, 129, 0.08)',
                      borderColor: 'rgba(16, 185, 129, 0.30)',
                    }}
                    data-testid="quant-paper-onestop-receipt"
                  >
                    <div style={{ fontWeight: 700, color: '#10b981', marginBottom: 4 }}>
                      ✓ 已一条龙入库为 <code>{result.registered_factor.status}</code> 草稿：{result.registered_factor.factor_id} ({result.registered_factor.version})
                    </div>
                    {result.registered_factor.intake_dossier && (
                      <div style={{ fontSize: 11.5, color: 'var(--fg-secondary)' }}>
                        0-LLM 固化体检：最优 T+{result.registered_factor.intake_dossier.best_horizon} · 角色{' '}
                        <code>{result.registered_factor.usage_role}</code> · 水印{' '}
                        {result.registered_factor.intake_dossier.pit_panel_end_date || '—'}
                      </div>
                    )}
                    {result.ai_memo && (
                      <div style={{ fontSize: 11.5, color: 'var(--fg-secondary)', marginTop: 4 }}>
                        AI 白话说明书已缓存：{result.ai_memo.plain_summary}
                      </div>
                    )}
                  </div>
                )}
                {result.auto_register_warning && (
                  <div className="quant-badge quant-badge-warn">{result.auto_register_warning}</div>
                )}
                <div className="quant-toolbar" style={{ marginTop: 6 }}>
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary"
                    disabled={!result.lookahead_passed}
                    onClick={() => {
                      if (!result.draft) return;
                      onLoadDraftToRegistry({
                        compute_mode: result.draft.registry_compute_mode,
                        code_or_expr: result.draft.code_or_expr,
                        name: result.draft.name,
                        category: result.draft.category,
                        hypothesis: result.draft.hypothesis,
                        direction: result.draft.direction,
                        source_kind: sourceKind,
                        source_ref: result.draft.provenance?.paper_title || paperTitle,
                      });
                      onClose();
                    }}
                    data-testid="quant-paper-load-draft-btn"
                  >
                    <ArrowDownToLine size={13} />
                    <span>一键载入注册抽屉（仍需人工确认）</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </SlideOverDrawer>
  );
}
