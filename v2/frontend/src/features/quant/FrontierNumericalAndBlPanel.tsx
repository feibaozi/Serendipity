import React, { useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import { Activity, AlertTriangle, Bot, Cpu, ShieldCheck, Sparkles } from 'lucide-react';
import {
  draftQuantBlViews,
  fetchQuantCopilotStatus,
  fitQuantCausalHmm,
  trainQuantDflPortfolio,
  type QuantBlViewDraftItem,
  type QuantBlViewsDraftResponse,
  type QuantCausalHmmResponse,
  type QuantCopilotStatusResponse,
  type QuantDflTrainResponse,
} from '../../api/quant';
import { useECharts } from '../../components/charts/useECharts';
import { toast } from '../../components/ui';

function FrontierSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  const ref = useECharts(echarts, option, 'svg');
  return <div ref={ref} className="quant-chart-box" style={{ height }} data-testid={testId} />;
}

export function FrontierNumericalAndBlPanel() {
  const [copilotStatus, setCopilotStatus] = useState<QuantCopilotStatusResponse | null>(null);

  // Direction 4: Frozen Intel -> BL Views Draft
  const [lookbackDays, setLookbackDays] = useState(14);
  const [confirmBlPaid, setConfirmBlPaid] = useState(false);
  const [draftingBl, setDraftingBl] = useState(false);
  const [blResult, setBlResult] = useState<QuantBlViewsDraftResponse | null>(null);
  const [approvedIds, setApprovedIds] = useState<Record<string, boolean>>({});

  // Direction 6a: Causal Forward-Filter HMM
  const [nStates, setNStates] = useState(3);
  const [fittingHmm, setFittingHmm] = useState(false);
  const [hmmResult, setHmmResult] = useState<QuantCausalHmmResponse | null>(null);

  // Direction 6b: DFL Net-Sharpe Differentiable Portfolio
  const [dflCostBps, setDflCostBps] = useState(15);
  const [dflMaxWeight, setDflMaxWeight] = useState(0.1);
  const [dflEpochs, setDflEpochs] = useState(15);
  const [trainingDfl, setTrainingDfl] = useState(false);
  const [dflResult, setDflResult] = useState<QuantDflTrainResponse | null>(null);

  useEffect(() => {
    fetchQuantCopilotStatus()
      .then((s) => setCopilotStatus(s))
      .catch(() => {});
  }, []);

  const handleDraftBl = async () => {
    if (!confirmBlPaid) {
      toast.error('请先勾选付费 LLM 确认（confirm_paid_llm=true）');
      return;
    }
    setDraftingBl(true);
    try {
      const res = await draftQuantBlViews({
        lookback_days: lookbackDays,
        max_views: 5,
        provider: 'deepseek',
        confirm_paid_llm: true,
      });
      setBlResult(res);
      setApprovedIds({});
      toast.success(`已草拟 ${res.views.length} 条 BL 观点草案（全部待人工勾选确认）`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '草拟 BL 观点失败');
    } finally {
      setDraftingBl(false);
    }
  };

  const handleFitHmm = async () => {
    setFittingHmm(true);
    try {
      const res = await fitQuantCausalHmm({
        n_states: nStates,
        min_warmup_days: 30,
        refit_interval_days: 10,
      });
      setHmmResult(res);
      toast.success(`因果前向滤波 HMM 拟合完成（${res.trading_days} 日 · 零 Viterbi 泄漏）`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '因果 HMM 拟合失败');
    } finally {
      setFittingHmm(false);
    }
  };

  const handleTrainDfl = async () => {
    setTrainingDfl(true);
    try {
      const res = await trainQuantDflPortfolio({
        name: `DFL 费后可微组合 (${dflCostBps}bps)`,
        max_stocks: 30,
        max_single_weight: dflMaxWeight,
        turnover_cost_bps: dflCostBps,
        epochs: dflEpochs,
        n_splits: 2,
        device_pref: 'auto',
      });
      setDflResult(res);
      toast.success(`DFL 费后可微组合训练完成（OOS Net Sharpe ${res.oos_net_sharpe_annual.toFixed(2)}）`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'DFL 训练失败');
    } finally {
      setTrainingDfl(false);
    }
  };

  const hmmChartOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!hmmResult?.series?.length) return null;
    const days = hmmResult.series.map((s) => s.trade_day);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 46, right: 20, top: 30, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', min: 0, max: 1, name: 'P(S_t|x_{1:t})', nameTextStyle: { fontSize: 10 } },
      series: hmmResult.state_labels.map((label, idx) => ({
        name: label,
        type: 'line',
        stack: 'probs',
        areaStyle: { opacity: 0.45 },
        showSymbol: false,
        data: hmmResult.series.map((s) => Number((s.probs[idx] ?? 0).toFixed(4))),
      })),
    };
  }, [hmmResult]);

  const approvedCount = Object.values(approvedIds).filter(Boolean).length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 14 }} data-testid="quant-q6-frontier-panel">
      {/* 1. Frozen Intel -> BL Views Draft Human Review Table */}
      <section className="quant-section-card" data-testid="quant-bl-draft-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <Sparkles size={15} />
            <span>冻结情报 → Black-Litterman 主观观点草案器（人工审阅勾选 · ADR-05 零改主观总分）</span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {copilotStatus?.mock_transport_active && (
              <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
            )}
            {(copilotStatus?.copilot_slots || []).slice(0, 2).map((s) => (
              <span key={`${s.provider}-${s.slot_index}`} className="quant-badge quant-badge-neutral">
                <Bot size={11} /> {s.label}: {s.configured ? s.health_status : '未配置'}
              </span>
            ))}
          </div>
        </div>

        <div className="quant-toolbar" style={{ marginBottom: 10 }}>
          <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span>回溯天数</span>
            <input
              type="number"
              className="quant-input"
              style={{ width: 72 }}
              min={1}
              max={90}
              value={lookbackDays}
              onChange={(e) => setLookbackDays(Math.min(90, Math.max(1, Number(e.target.value) || 14)))}
            />
          </label>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={confirmBlPaid}
              onChange={(e) => setConfirmBlPaid(e.target.checked)}
              data-testid="quant-bl-draft-confirm-paid"
            />
            <span>确认付费 LLM（仅生成草案，未勾选前绝不改动权重）</span>
          </label>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={draftingBl || !confirmBlPaid}
            onClick={() => void handleDraftBl()}
            data-testid="quant-bl-draft-run-btn"
          >
            <Sparkles size={13} />
            <span>{draftingBl ? '汇总冻结情报中…' : '从冻结情报草拟 BL Views'}</span>
          </button>
        </div>

        {blResult && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }} data-testid="quant-bl-draft-result">
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', fontSize: 12 }}>
              <span className="quant-badge quant-badge-ok">
                <ShieldCheck size={11} /> requires_human_approval=True
              </span>
              <span className="quant-badge quant-badge-neutral">
                冻结新闻 {blResult.frozen_article_count} 篇 · 领域快照 {blResult.domain_snapshot_count} 条
              </span>
              <span className="quant-badge quant-badge-warn">
                已人工勾选：{approvedCount} / {blResult.views.length}
              </span>
            </div>
            {blResult.summary && <div style={{ fontSize: 12, color: 'var(--fg-muted)' }}>{blResult.summary}</div>}
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>人工勾选</th>
                    <th>标的 / 领域</th>
                    <th>方向与预期年化超额</th>
                    <th>置信度</th>
                    <th>传导依据与原文引用</th>
                  </tr>
                </thead>
                <tbody>
                  {blResult.views.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: 'var(--fg-muted)' }}>
                        近 {blResult.lookback_days} 日暂无冻结情报观点草案。
                      </td>
                    </tr>
                  )}
                  {blResult.views.map((v: QuantBlViewDraftItem) => (
                    <tr key={v.view_id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={Boolean(approvedIds[v.view_id])}
                          onChange={(e) =>
                            setApprovedIds((prev) => ({ ...prev, [v.view_id]: e.target.checked }))
                          }
                          data-testid={`quant-bl-approve-${v.view_id}`}
                        />
                      </td>
                      <td>
                        <strong>{v.target_code}</strong>{' '}
                        <span className="quant-badge quant-badge-neutral">{v.target_kind}</span>
                      </td>
                      <td className="font-mono">
                        {v.view_type} · {(v.expected_rel_return * 100).toFixed(1)}%
                      </td>
                      <td className="font-mono">{(v.confidence_0_1 * 100).toFixed(0)}%</td>
                      <td style={{ fontSize: 11.5 }}>
                        <div>{v.rationale}</div>
                        {v.evidence_refs.length > 0 && (
                          <div style={{ color: 'var(--fg-muted)', marginTop: 2 }}>
                            原文引用：
                            {v.evidence_refs.map((r) => `[${r.news_id}] ${r.title}`).join('；')}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* 2. Causal Forward-Filtered HMM + DFL Net-Sharpe Differentiable Portfolio */}
      <div className="quant-charts-two-col">
        {/* Causal HMM */}
        <section className="quant-section-card" data-testid="quant-hmm-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <Activity size={15} />
              <span>因果前向滤波 Gaussian HMM 市场隐状态（SVG）</span>
            </div>
            <span className="quant-badge quant-badge-ok">Forward-Only · 零 Viterbi</span>
          </div>
          <div className="quant-toolbar" style={{ marginBottom: 10 }}>
            <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <span>隐状态数</span>
              <select
                className="quant-select"
                value={String(nStates)}
                onChange={(e) => setNStates(Number(e.target.value))}
              >
                <option value="3">3 状态（熊/震荡/牛）</option>
                <option value="4">4 状态</option>
                <option value="5">5 状态</option>
              </select>
            </label>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={fittingHmm}
              onClick={() => void handleFitHmm()}
              data-testid="quant-hmm-fit-btn"
            >
              <Activity size={13} />
              <span>{fittingHmm ? '因果前向滤波中…' : '拟合因果 HMM'}</span>
            </button>
          </div>
          {hmmResult && (
            <div data-testid="quant-hmm-result">
              {hmmResult.not_for_live_paper && (
                <div className="quant-guard-banner quant-guard-warn" style={{ marginBottom: 8 }}>
                  <AlertTriangle size={13} />
                  <span>
                    ADR-19 短样本门禁（{hmmResult.trading_days} 日 &lt; 250）：仅限原型联调，禁止直上模拟盘。
                  </span>
                </div>
              )}
              <div style={{ fontSize: 12, color: 'var(--fg-muted)', marginBottom: 6 }}>
                最新隐状态：<strong>{hmmResult.latest_state?.dominant_label ?? '—'}</strong>（{hmmResult.latest_state?.trade_day}） · 因果滚动重拟合 {hmmResult.refit_count} 次
              </div>
              <FrontierSvgChart option={hmmChartOption} height={240} testId="quant-hmm-svg-chart" />
            </div>
          )}
        </section>

        {/* DFL Portfolio */}
        <section className="quant-section-card" data-testid="quant-dfl-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <Cpu size={15} />
              <span>端到端费后可微组合学习（DFL Net-Sharpe）</span>
            </div>
            <span className="quant-badge quant-badge-warn">ADR-19 短样本门禁</span>
          </div>
          <div className="quant-form-grid" style={{ marginBottom: 10 }}>
            <label className="quant-field">
              <span>双边换手成本 (bps)</span>
              <input
                type="number"
                className="quant-input"
                min={0}
                max={300}
                value={dflCostBps}
                onChange={(e) => setDflCostBps(Number(e.target.value) || 0)}
              />
            </label>
            <label className="quant-field">
              <span>单票权重上限 / Epochs</span>
              <div style={{ display: 'flex', gap: 6 }}>
                <input
                  type="number"
                  step="0.02"
                  className="quant-input"
                  value={dflMaxWeight}
                  onChange={(e) => setDflMaxWeight(Number(e.target.value) || 0.1)}
                />
                <input
                  type="number"
                  className="quant-input"
                  value={dflEpochs}
                  onChange={(e) => setDflEpochs(Number(e.target.value) || 15)}
                />
              </div>
            </label>
          </div>
          <div className="quant-toolbar" style={{ marginBottom: 10 }}>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={trainingDfl}
              onClick={() => void handleTrainDfl()}
              data-testid="quant-dfl-train-btn"
            >
              <Cpu size={13} />
              <span>{trainingDfl ? 'PyTorch 子进程训练中…' : '训练 DFL 费后可微组合'}</span>
            </button>
          </div>
          {dflResult && (
            <div data-testid="quant-dfl-result">
              {dflResult.not_for_live_paper && (
                <div className="quant-guard-banner quant-guard-warn" style={{ marginBottom: 8 }}>
                  <AlertTriangle size={13} />
                  <span>
                    ADR-19 短样本禁部署门禁（{dflResult.trading_days} 日）：<code>not_for_live_paper=True</code>，部署模拟盘将返回 403。
                  </span>
                </div>
              )}
              <div className="quant-kpi-grid">
                <div className="quant-kpi-card">
                  <div className="quant-kpi-label">样本外费后年化 Sharpe</div>
                  <div className="quant-kpi-value">{dflResult.oos_net_sharpe_annual.toFixed(2)}</div>
                </div>
                <div className="quant-kpi-card">
                  <div className="quant-kpi-label">平均双边换手</div>
                  <div className="quant-kpi-value">{(dflResult.oos_avg_turnover * 100).toFixed(1)}%</div>
                </div>
                <div className="quant-kpi-card">
                  <div className="quant-kpi-label">设备 / 峰值显存</div>
                  <div className="quant-kpi-value">
                    {dflResult.device} · {dflResult.peak_vram_mb} MB
                  </div>
                </div>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
