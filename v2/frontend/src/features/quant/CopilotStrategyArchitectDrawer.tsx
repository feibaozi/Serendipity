import React, { useEffect, useState } from 'react';
import { ArrowRight, Bot, ShieldCheck, Sparkles, Wand2 } from 'lucide-react';
import {
  architectQuantStrategy,
  fetchQuantCopilotStatus,
  type CopilotStrategyArchitectResponse,
  type QuantCopilotStatusResponse,
  type QuantUniverseItem,
} from '../../api/quant';
import { SlideOverDrawer, toast } from '../../components/ui';
import { getFactorDisplay } from './factorDisplay';

const GOAL_TEMPLATES: ReadonlyArray<{
  id: string;
  label: string;
  universe: string;
  risk: 'conservative' | 'balanced' | 'aggressive';
  goal: string;
}> = [
  {
    id: 'hs300_div_lowvol',
    label: '沪深300红利低波质量稳健',
    universe: 'HS300',
    risk: 'conservative',
    goal: '在沪深300成分股内构建高股息、低波动、质量稳健的防守型组合，先用质量/低负债因子挂入排雷闸门剔除尾部20%，控制单股与单行业权重并启用回撤保护。',
  },
  {
    id: 'zz500_alpha',
    label: '中证500多因子超额增强',
    universe: 'ZZ500',
    risk: 'balanced',
    goal: '在中证500内构建低相关多因子指数增强组合，结合估值、反转与景气/筹码排座次主攻因子，同时用质量排雷闸门过滤绩差尾部，追求较高信息比率。',
  },
  {
    id: 'all_a_defensive',
    label: '全A严控回撤防守组合',
    universe: 'ALL_A',
    risk: 'conservative',
    goal: '在全A股范围内构建严控最大回撤的稳健多因子组合，开启新国九条硬过滤与质量底部淘汰排雷闸门，配合市场环境温度计动态控仓。',
  },
];

export function CopilotStrategyArchitectDrawer({
  open,
  onClose,
  universes,
  onApplyDraft,
}: {
  open: boolean;
  onClose: () => void;
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  onApplyDraft: (draft: CopilotStrategyArchitectResponse) => void;
}) {
  const [status, setStatus] = useState<QuantCopilotStatusResponse | null>(null);
  const [goalText, setGoalText] = useState(GOAL_TEMPLATES[0].goal);
  const [universeHint, setUniverseHint] = useState('HS300');
  const [riskPref, setRiskPref] = useState<'conservative' | 'balanced' | 'aggressive'>('balanced');
  const [provider, setProvider] = useState<'deepseek' | 'qwen'>('deepseek');
  const [confirmPaid, setConfirmPaid] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<CopilotStrategyArchitectResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    fetchQuantCopilotStatus()
      .then((s) => setStatus(s))
      .catch(() => {});
  }, [open]);

  const handleGenerate = async () => {
    if (goalText.trim().length < 10) {
      toast.error('请用至少 10 个字描述你的投资目标与约束偏好');
      return;
    }
    if (!confirmPaid) {
      toast.error('请先勾选付费 LLM 外发确认（ADR-20 强制门禁）');
      return;
    }
    setRunning(true);
    setErrorMsg(null);
    try {
      const res = await architectQuantStrategy({
        goal_text: goalText.trim(),
        universe_hint: universeHint || null,
        risk_preference: riskPref,
        provider,
        confirm_paid_llm: true,
      });
      setResult(res);
      toast.success(`AI 策略架构师已生成白名单校验草案：${res.strategy_name_suggestion}`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'AI 策略架构师生成失败';
      setErrorMsg(msg);
      toast.error(msg);
    } finally {
      setRunning(false);
    }
  };

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title="AI 策略架构师 · 一句话生成可执行策略草案"
      subtitle="基于全库固化体检摘要与低相关性结构（< 8 KB），自动分离「排座次」与「排雷闸门」并经后端白名单校验"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-architect-drawer">
        {/* Status & Cost Transparency Banner */}
        <div className="quant-card" style={{ padding: 10, fontSize: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
            <span style={{ fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <Bot size={13} />
              <span>受控外发说明（1 次调用 · 绑定模型）</span>
            </span>
            {status?.mock_transport_active && (
              <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
            )}
          </div>
          <div style={{ color: 'var(--fg-secondary)' }}>
            将调用 <strong>1 次</strong>付费 LLM（仅发送全库因子固化摘要与相关性 &lt; 8 KB），草案经后端白名单清洗后仅回填表单，绝不自动注册或上架模拟盘。
          </div>
        </div>

        {/* Quick Goal Template Capsules */}
        <div className="quant-field">
          <span>快捷目标模板</span>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {GOAL_TEMPLATES.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                className="quant-btn"
                style={{ fontSize: 11.5, padding: '4px 9px' }}
                onClick={() => {
                  setGoalText(tpl.goal);
                  setUniverseHint(tpl.universe);
                  setRiskPref(tpl.risk);
                }}
                data-testid={`quant-architect-tpl-${tpl.id}`}
              >
                <Wand2 size={11} />
                <span>{tpl.label}</span>
              </button>
            ))}
          </div>
        </div>

        <label className="quant-field">
          <span>自然语言投资目标与风格约束</span>
          <textarea
            className="quant-textarea"
            rows={4}
            placeholder="例如：在沪深300里构建一个高股息+低波动稳健策略，先用质量因子剔除最差20%公司，单股不超8%……"
            value={goalText}
            onChange={(e) => setGoalText(e.target.value)}
            data-testid="quant-architect-goal-input"
          />
        </label>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>股票池倾向</span>
            <select
              className="quant-select"
              value={universeHint}
              onChange={(e) => setUniverseHint(e.target.value)}
              data-testid="quant-architect-universe-select"
            >
              {(universes.builtins.length > 0
                ? universes.builtins.filter((u) => ['ALL_A', 'HS300', 'ZZ500', 'ZZ1000'].includes(u.universe_id))
                : [
                    { universe_id: 'ALL_A', name: '全 A 股' },
                    { universe_id: 'HS300', name: '沪深 300' },
                    { universe_id: 'ZZ500', name: '中证 500' },
                    { universe_id: 'ZZ1000', name: '中证 1000' },
                  ]
              ).map((u) => (
                <option key={u.universe_id} value={u.universe_id}>
                  {u.name} ({u.universe_id})
                </option>
              ))}
            </select>
          </label>
          <label className="quant-field">
            <span>风险偏好</span>
            <select
              className="quant-select"
              value={riskPref}
              onChange={(e) => setRiskPref(e.target.value as typeof riskPref)}
              data-testid="quant-architect-risk-select"
            >
              <option value="conservative">稳健防守（严控回撤）</option>
              <option value="balanced">均衡增强（收益与回撤平衡）</option>
              <option value="aggressive">进取超额（高集中度）</option>
            </select>
          </label>
          <label className="quant-field">
            <span>模型通道</span>
            <select
              className="quant-select"
              value={provider}
              onChange={(e) => setProvider(e.target.value as 'deepseek' | 'qwen')}
            >
              <option value="deepseek">DeepSeek（默认绑定通道）</option>
              <option value="qwen">百炼 Qwen</option>
            </select>
          </label>
        </div>

        <label
          className="quant-card"
          style={{ padding: '8px 10px', display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 12 }}
        >
          <input
            type="checkbox"
            checked={confirmPaid}
            onChange={(e) => setConfirmPaid(e.target.checked)}
            data-testid="quant-architect-confirm-paid"
          />
          <span>
            <strong>显式授权付费 LLM 外发（confirm_paid_llm=true）</strong>：生成草案须经人工复核点击注册与回测。
          </span>
        </label>

        {errorMsg && (
          <div className="quant-badge quant-badge-err" style={{ padding: '8px 10px', borderRadius: 8, whiteSpace: 'normal' }}>
            {errorMsg}
          </div>
        )}

        <div className="quant-toolbar">
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={running || !confirmPaid}
            onClick={() => void handleGenerate()}
            data-testid="quant-architect-run-btn"
          >
            <Sparkles size={13} />
            <span>{running ? 'AI 架构推演与白名单校验中…' : '生成白名单校验策略草案（1 次调用）'}</span>
          </button>
        </div>

        {result && (
          <div
            className="quant-card"
            style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 8, fontSize: 12 }}
            data-testid="quant-architect-result"
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
              <strong style={{ fontSize: 13.5 }}>{result.strategy_name_suggestion}</strong>
              <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                <span className="quant-badge quant-badge-ok">
                  <ShieldCheck size={11} /> 白名单校验通过
                </span>
                <span className="quant-badge quant-badge-neutral">{result.declarative_config.universe_id}</span>
                <span className="quant-badge quant-badge-neutral">
                  输入 {result.input_payload_bytes} B / {result.input_budget_bytes} B
                </span>
              </div>
            </div>

            <div style={{ color: 'var(--fg-secondary)', lineHeight: 1.6 }}>{result.rationale_markdown}</div>

            <div className="quant-card" style={{ padding: 8, background: 'var(--bg-subtle)' }}>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>排座次主攻因子 ({result.declarative_config.combine_config.factors.length})</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                {result.declarative_config.combine_config.factors.map((f) => {
                  const d = getFactorDisplay(f.factor_id, null, null, f.direction);
                  return (
                    <span key={f.factor_id} className="quant-badge quant-badge-neutral">
                      {d.fullLabel} ({(f.direction ?? 1) > 0 ? '+1' : '-1'})
                    </span>
                  );
                })}
              </div>
              {result.role_assignment_explanation.ranking_factors && (
                <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginTop: 4 }}>
                  {result.role_assignment_explanation.ranking_factors}
                </div>
              )}
            </div>

            <div className="quant-card" style={{ padding: 8, background: 'var(--bg-subtle)' }}>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>
                🛡️ 因子底部淘汰排雷闸门 ({(result.declarative_config.factor_gates ?? []).length})
              </div>
              {(result.declarative_config.factor_gates ?? []).length > 0 ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                  {(result.declarative_config.factor_gates ?? []).map((g) => {
                    const d = getFactorDisplay(g.factor_id, null, null, g.direction);
                    return (
                      <span key={g.factor_id} className="quant-badge quant-badge-ok">
                        {d.shortName} · 剔尾 {Math.round(g.drop_bottom_pct * 100)}% ({g.nan_policy === 'drop' ? '缺值剔除' : '缺值保留'})
                      </span>
                    );
                  })}
                </div>
              ) : (
                <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>未配置额外因子排雷闸门</div>
              )}
              {result.role_assignment_explanation.gate_factors && (
                <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginTop: 4 }}>
                  {result.role_assignment_explanation.gate_factors}
                </div>
              )}
            </div>

            <div style={{ fontSize: 11.5, color: 'var(--fg-secondary)' }}>
              风控参数：Top {result.declarative_config.top_n} · {result.declarative_config.rebalance_freq} 调仓 · 单股上限{' '}
              {Math.round(result.declarative_config.max_single_weight * 100)}%
              {result.declarative_config.max_industry_weight != null
                ? ` · 单行业上限 ${Math.round(result.declarative_config.max_industry_weight * 100)}%`
                : ''}
              {result.declarative_config.hard_filters?.enable_guojiutiao_basic ? ' · 新国九条排雷' : ''}
              {result.declarative_config.timing_overlay?.mode
                ? ` · 择时 ${result.declarative_config.timing_overlay.mode}`
                : ''}
            </div>

            {result.sanitization_warnings.length > 0 && (
              <div className="quant-badge quant-badge-warn" style={{ whiteSpace: 'normal', padding: '6px 8px' }}>
                白名单自动纠偏：{result.sanitization_warnings.join('；')}
              </div>
            )}

            <div className="quant-toolbar" style={{ marginTop: 4 }}>
              <button
                type="button"
                className="quant-btn quant-btn-primary"
                onClick={() => {
                  onApplyDraft(result);
                  onClose();
                }}
                data-testid="quant-architect-apply-btn"
              >
                <span>一键载入策略构建器表单</span>
                <ArrowRight size={13} />
              </button>
            </div>
          </div>
        )}
      </div>
    </SlideOverDrawer>
  );
}
