import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import { AlertTriangle, Cpu, Play, RefreshCw, Sparkles } from 'lucide-react';
import {
  fetchQuantMlGpuStatus,
  fetchQuantMlModels,
  trainQuantDlModel,
  trainQuantTabularMl,
  type QuantDlTrainResponse,
  type QuantFactorListItem,
  type QuantGpuStatus,
  type QuantMlModelItem,
  type QuantTabularTrainResponse,
  type QuantUniverseItem,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { SlideOverDrawer, toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';

function MlSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  return <QuantProSvgChart option={option} height={height} testId={testId} enableZoom={true} />;
}

interface MlModelDrawerProps {
  open: boolean;
  onClose: () => void;
  factors: QuantFactorListItem[];
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
}

export function MlModelDrawer({ open, onClose, factors, universes }: MlModelDrawerProps) {
  const bgTasks = useBackgroundTasks();
  const [gpu, setGpu] = useState<QuantGpuStatus | null>(null);
  const [models, setModels] = useState<QuantMlModelItem[]>([]);
  const [track, setTrack] = useState<'tabular' | 'dl'>('tabular');
  const [modelName, setModelName] = useState('LightGBM LambdaRank 多因子选股');
  const [tabularFamily, setTabularFamily] = useState<
    'ridge' | 'lasso' | 'elasticnet' | 'lightgbm_reg' | 'lightgbm_binary' | 'lightgbm_lambdarank'
  >('lightgbm_lambdarank');
  const [dlArch, setDlArch] = useState<'mlp' | 'gru' | 'transformer' | 'industry_chain_gat'>('industry_chain_gat');
  const [universeId, setUniverseId] = useState('HS300');
  const [selectedFeatures, setSelectedFeatures] = useState<string[]>([
    'style_value_bp',
    'style_momentum',
    'style_size',
  ]);
  const [horizon, setHorizon] = useState(5);
  const [trainDays, setTrainDays] = useState(60);
  const [valDays, setValDays] = useState(20);
  const [embargoDays, setEmbargoDays] = useState(5);
  const [epochs, setEpochs] = useState(4);
  const [training, setTraining] = useState(false);
  const [tabularResult, setTabularResult] = useState<QuantTabularTrainResponse | null>(null);
  const [dlResult, setDlResult] = useState<QuantDlTrainResponse | null>(null);

  const loadStatus = useCallback(async () => {
    const [gRes, mRes] = await Promise.allSettled([fetchQuantMlGpuStatus(), fetchQuantMlModels()]);
    if (gRes.status === 'fulfilled') {
      setGpu(gRes.value);
    }
    if (mRes.status === 'fulfilled') {
      setModels(mRes.value.items);
    }
  }, []);

  useEffect(() => {
    if (open) {
      void loadStatus();
    }
  }, [open, loadStatus]);

  const toggleFeature = (fid: string) => {
    setSelectedFeatures((prev) =>
      prev.includes(fid) ? prev.filter((x) => x !== fid) : [...prev, fid],
    );
  };

  const handleTrain = async () => {
    if (selectedFeatures.length < 2) {
      toast.error('请至少选择 2 个特征因子');
      return;
    }
    setTraining(true);
    const taskId = bgTasks.registerTask({
      id: `quant_ml:${track}:${Date.now()}`,
      kind: 'quant_job',
      title: track === 'tabular' ? `表格 ML 训练 (${tabularFamily})` : `深度学习训练 (${dlArch})`,
      stageText: `正在训练 ${selectedFeatures.length} 特征防泄露滚动模型…`,
      targetView: 'quant',
    });
    try {
      if (track === 'tabular') {
        const res = await trainQuantTabularMl({
          model_id: `ml_${tabularFamily}_${Date.now().toString().slice(-5)}`,
          name: modelName.trim() || `Tabular ${tabularFamily}`,
          model_family: tabularFamily,
          feature_ids: selectedFeatures,
          universe_id: universeId,
          target_horizon: horizon,
          train_days: trainDays,
          val_days: valDays,
          embargo_days: Math.max(embargoDays, horizon),
          mode: 'rolling',
        });
        setTabularResult(res);
        setDlResult(null);
        bgTasks.completeTask(taskId, { stageText: `表格 ML 完成 · OOS RankIC=${res.oos_rank_ic.toFixed(4)}` });
        toast.success(`表格 ML 训练完成：OOS RankIC=${res.oos_rank_ic.toFixed(4)}`);
      } else {
        const res = await trainQuantDlModel({
          model_name: modelName.trim() || `DL ${dlArch}`,
          architecture: dlArch,
          feature_factor_ids: selectedFeatures,
          universe_id: universeId,
          horizon_days: horizon,
          epochs,
          device: gpu?.cuda_available ? 'cuda' : 'cpu',
          max_vram_gb: gpu?.vram_cap_gb ?? 6.0,
          train_window_days: trainDays,
          val_window_days: valDays,
          step_days: valDays,
          embargo_days: Math.max(embargoDays, horizon),
        });
        setDlResult(res);
        setTabularResult(null);
        bgTasks.completeTask(taskId, {
          stageText: `深度学习完成 · OOS RankIC=${res.metrics.oos_rank_ic_mean.toFixed(4)}`,
        });
        toast.success(
          `深度学习 (${dlArch}) 训练完成：OOS RankIC=${res.metrics.oos_rank_ic_mean.toFixed(4)} (${res.metrics.device_used})`,
        );
      }
      void loadStatus();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'AI 模型训练失败';
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setTraining(false);
    }
  };

  const shapDriftOption = useMemo<echarts.EChartsOption | null>(() => {
    const seriesRows = tabularResult?.shap?.drift_series;
    if (!seriesRows?.length) return null;
    const feats = (tabularResult?.shap?.top_features ?? []).map((x) => x.feature).slice(0, 6);
    if (!feats.length) return null;
    const xLabels = seriesRows.map((w, idx) => `F${w.fold_id ?? idx + 1} (${String(w.val_start ?? '').slice(5)})`);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 48, right: 18, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: xLabels, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', name: 'SHAP Share', nameTextStyle: { fontSize: 10 } },
      series: feats.map((f) => ({
        name: f,
        type: 'line',
        smooth: true,
        data: seriesRows.map((w) => Number(w[f] ?? 0)),
      })),
    };
  }, [tabularResult]);

  const dlEpochOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!dlResult?.epoch_history?.length) return null;
    const hist = dlResult.epoch_history;
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 48, right: 48, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: hist.map((h) => `Ep ${h.epoch}`) },
      yAxis: [
        { type: 'value', name: 'Train Loss', nameTextStyle: { fontSize: 10 } },
        { type: 'value', name: 'Val IC', nameTextStyle: { fontSize: 10 } },
      ],
      series: [
        { name: 'Train Loss', type: 'line', yAxisIndex: 0, data: hist.map((h) => h.train_loss) },
        { name: 'Val IC', type: 'bar', yAxisIndex: 1, data: hist.map((h) => h.val_ic) },
      ],
    };
  }, [dlResult]);

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title="AI 模型工坊（防泄漏滚动 ML & RTX 5060 CUDA DL）"
      subtitle="严格 Purged + Embargo 防前视切分 · 训练集独占拟合统计量 · ADR-19 短样本禁部署模拟盘"
    >
      <div className="quant-form-stack" data-testid="quant-ml-model-drawer">
        {/* GPU / VRAM Status Banner */}
        <div className="quant-kpi-card" data-testid="quant-gpu-status-banner">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, fontSize: 12.5 }}>
              <Cpu size={14} />
              <span>{gpu ? gpu.device_name : '探测 GPU 状态中…'}</span>
            </div>
            <span className={`quant-badge ${gpu?.cuda_available ? 'quant-badge-ok' : 'quant-badge-warn'}`}>
              {gpu?.cuda_available ? `CUDA ${gpu.cuda_version ?? ''} · 上限 ${gpu.vram_cap_gb} GB` : 'CPU 模式'}
            </span>
          </div>
          {gpu && (
            <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginTop: 4 }}>
              PyTorch {gpu.torch_version ?? 'N/A'} · 总显存 {gpu.total_vram_mb.toFixed(0)} MB · 当前已占{' '}
              {gpu.allocated_vram_mb.toFixed(1)} MB（独立子进程训练，结束后自动归零释放）
            </div>
          )}
        </div>

        {/* Track switch */}
        <div className="quant-toolbar">
          <button
            type="button"
            className={`quant-btn ${track === 'tabular' ? 'quant-btn-primary' : ''}`}
            onClick={() => setTrack('tabular')}
            data-testid="quant-ml-track-tabular"
          >
            <Sparkles size={13} />
            <span>表格 ML（Ridge / LightGBM LambdaRank + SHAP）</span>
          </button>
          <button
            type="button"
            className={`quant-btn ${track === 'dl' ? 'quant-btn-primary' : ''}`}
            onClick={() => setTrack('dl')}
            data-testid="quant-ml-track-dl"
          >
            <Cpu size={13} />
            <span>CUDA 深度学习（MLP / GRU / Transformer / 产业链 GAT）</span>
          </button>
        </div>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>模型名称</span>
            <input
              className="quant-input"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              data-testid="quant-ml-name-input"
            />
          </label>
          <label className="quant-field">
            <span>{track === 'tabular' ? '表格算法族' : '神经网络架构'}</span>
            {track === 'tabular' ? (
              <select
                className="quant-select"
                value={tabularFamily}
                onChange={(e) => setTabularFamily(e.target.value as typeof tabularFamily)}
                data-testid="quant-ml-family-select"
              >
                <option value="lightgbm_lambdarank">LightGBM LambdaRank（横截面排序）</option>
                <option value="lightgbm_reg">LightGBM 回归</option>
                <option value="lightgbm_binary">LightGBM 二分类</option>
                <option value="ridge">Ridge 岭回归</option>
                <option value="lasso">Lasso 稀疏回归</option>
                <option value="elasticnet">ElasticNet 弹性网</option>
              </select>
            ) : (
              <select
                className="quant-select"
                value={dlArch}
                onChange={(e) => setDlArch(e.target.value as typeof dlArch)}
                data-testid="quant-dl-arch-select"
              >
                <option value="industry_chain_gat">IndustryChainGAT（产业链图注意力网络）</option>
                <option value="gru">StockSeqGRU（L=20 时序门控循环）</option>
                <option value="transformer">StockSeqTransformer（时序自注意力）</option>
                <option value="mlp">CrossSectionMLP（横截面残差 MLP）</option>
              </select>
            )}
          </label>
        </div>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>股票池</span>
            <select className="quant-select" value={universeId} onChange={(e) => setUniverseId(e.target.value)}>
              {universes.builtins.map((u) => (
                <option key={u.universe_id} value={u.universe_id}>
                  {u.name} ({u.universe_id})
                </option>
              ))}
            </select>
          </label>
          <label className="quant-field">
            <span>预测周期 Horizon / Embargo（交易日）</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                type="number"
                className="quant-input"
                min={1}
                max={20}
                value={horizon}
                onChange={(e) => {
                  const v = Number(e.target.value) || 5;
                  setHorizon(v);
                  setEmbargoDays((prev) => Math.max(prev, v));
                }}
              />
              <input
                type="number"
                className="quant-input"
                min={horizon}
                max={60}
                value={embargoDays}
                onChange={(e) => setEmbargoDays(Math.max(horizon, Number(e.target.value) || horizon))}
              />
            </div>
          </label>
        </div>

        <div className="quant-form-grid">
          <label className="quant-field">
            <span>滚动训练窗 / 验证窗（交易日）</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                type="number"
                className="quant-input"
                min={15}
                max={500}
                value={trainDays}
                onChange={(e) => setTrainDays(Number(e.target.value) || 60)}
              />
              <input
                type="number"
                className="quant-input"
                min={5}
                max={120}
                value={valDays}
                onChange={(e) => setValDays(Number(e.target.value) || 20)}
              />
            </div>
          </label>
          {track === 'dl' && (
            <label className="quant-field">
              <span>训练轮数 Epochs</span>
              <input
                type="number"
                className="quant-input"
                min={1}
                max={30}
                value={epochs}
                onChange={(e) => setEpochs(Number(e.target.value) || 4)}
              />
            </label>
          )}
        </div>

        <div className="quant-field">
          <span>输入特征因子（已选 {selectedFeatures.length} 个）</span>
          <div className="quant-factor-picker">
            {factors.slice(0, 16).map((f) => {
              const active = selectedFeatures.includes(f.factor_id);
              return (
                <button
                  key={f.factor_id}
                  type="button"
                  className={`quant-chip-btn ${active ? 'quant-chip-active' : ''}`}
                  onClick={() => toggleFeature(f.factor_id)}
                >
                  {f.name} ({f.factor_id})
                </button>
              );
            })}
          </div>
        </div>

        <div className="quant-toolbar">
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={training}
            onClick={() => void handleTrain()}
            data-testid="quant-ml-train-submit"
          >
            <Play size={13} />
            <span>{training ? 'Purged+Embargo 训练中…' : '启动防泄漏滚动训练'}</span>
          </button>
          <button type="button" className="quant-btn" onClick={() => void loadStatus()}>
            <RefreshCw size={13} />
            <span>刷新模型库</span>
          </button>
        </div>

        {/* Latest Tabular ML Result + SHAP Drift SVG */}
        {tabularResult && (
          <div className="quant-card" style={{ padding: 12 }} data-testid="quant-ml-tabular-result">
            {tabularResult.not_for_live_paper && (
              <div className="quant-guard-banner quant-guard-warn" style={{ marginBottom: 10 }}>
                <AlertTriangle size={14} />
                <span>
                  ADR-19 短样本门禁触发（有效交易日 {tabularResult.trading_days} &lt; 250）：该模型已强制标记{' '}
                  <code>not_for_live_paper=True</code>，禁止一键部署盘后模拟盘。
                </span>
              </div>
            )}
            <div className="quant-kpi-grid" style={{ marginBottom: 10 }}>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">样本外 RankIC</div>
                <div className="quant-kpi-value">{tabularResult.oos_rank_ic.toFixed(4)}</div>
              </div>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">样本外 ICIR</div>
                <div className="quant-kpi-value">{tabularResult.oos_rank_icir.toFixed(3)}</div>
              </div>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">滚动折数 / 交易日</div>
                <div className="quant-kpi-value">
                  {tabularResult.fold_count} 折 · {tabularResult.trading_days} 日
                </div>
              </div>
            </div>
            {shapDriftOption && (
              <div>
                <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>SHAP 特征贡献度时间漂移（SVG）</div>
                <MlSvgChart option={shapDriftOption} height={220} testId="quant-ml-shap-drift-chart" />
              </div>
            )}
          </div>
        )}

        {/* Latest DL Result + Epoch Curve SVG */}
        {dlResult && (
          <div className="quant-card" style={{ padding: 12 }} data-testid="quant-ml-dl-result">
            {dlResult.not_for_live_paper && (
              <div className="quant-guard-banner quant-guard-warn" style={{ marginBottom: 10 }}>
                <AlertTriangle size={14} />
                <span>
                  ADR-19 短样本门禁（{dlResult.effective_days} &lt; 250 日）：已标记{' '}
                  <code>not_for_live_paper=True</code>。
                </span>
              </div>
            )}
            <div className="quant-kpi-grid" style={{ marginBottom: 10 }}>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">OOS RankIC / ICIR</div>
                <div className="quant-kpi-value">
                  {dlResult.metrics.oos_rank_ic_mean.toFixed(4)} / {dlResult.metrics.oos_icir.toFixed(2)}
                </div>
              </div>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">训练设备 / 峰值显存</div>
                <div className="quant-kpi-value" style={{ fontSize: 12.5 }}>
                  {dlResult.metrics.device_used} · {dlResult.metrics.peak_vram_mb.toFixed(1)} MB
                </div>
              </div>
            </div>
            {dlEpochOption && (
              <MlSvgChart option={dlEpochOption} height={210} testId="quant-dl-epoch-chart" />
            )}
          </div>
        )}

        {/* Registered ML Models Table */}
        <div>
          <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 6 }}>
            已归档 AI 模型库（{models.length}）
          </div>
          {models.length === 0 ? (
            <div className="quant-empty">暂无已训练 AI 模型，点击上方按钮即可启动 Purged+Embargo 滚动训练。</div>
          ) : (
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>模型名称 / ID</th>
                    <th>算法族</th>
                    <th>状态 / ADR-19 门禁</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((m) => (
                    <tr key={m.model_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{m.name}</div>
                        <div style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{m.model_id}</div>
                      </td>
                      <td>
                        <span className="quant-chip">{m.model_family}</span>
                      </td>
                      <td>
                        <span className={`quant-badge ${m.not_for_live_paper ? 'quant-badge-warn' : 'quant-badge-ok'}`}>
                          {m.not_for_live_paper ? '短样本原型 (禁实盘模拟)' : m.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </SlideOverDrawer>
  );
}
