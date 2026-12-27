import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  Code2,
  Copy,
  Cpu,
  GitBranch,
  Layers,
  Play,
  Plus,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import {
  dryRunQuantPythonSdk,
  fetchQuantFactors,
  fetchQuantStrategies,
  fetchQuantStrategyDetail,
  registerQuantPythonSdk,
  registerQuantStrategy,
  type QuantDeclarativeStrategyConfig,
  type QuantFactorListItem,
  type QuantLineageDag,
  type QuantStrategyDetail,
  type QuantStrategyListItem,
  type QuantUniverseItem,
} from '../../api/quant';
import { SlideOverDrawer, toast } from '../../components/ui';
import {
  buildStrategyArchiveObsidianMarkdown,
  copyMarkdownToClipboard,
} from '../../utils/quantObsidianCard';
import { MlModelDrawer } from './MlModelDrawer';
import { MultiPodPanel } from './MultiPodPanel';
import { FrontierNumericalAndBlPanel } from './FrontierNumericalAndBlPanel';
import { ParamHelpTip } from './QuantMetricHint';
import {
  buildAutoStrategyId,
  QUANT_STRATEGY_PRESETS,
  type QuantStrategyPreset,
} from './quantPresets';
import { getFactorDisplay } from './factorDisplay';

interface StrategyBuilderTabProps {
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  refreshTick: number;
  onSendToBacktest: (strategyId: string) => void;
  factorCart?: string[];
  importCartSignal?: number;
}

export function StrategyBuilderTab({
  universes,
  refreshTick,
  onSendToBacktest,
  factorCart = [],
  importCartSignal = 0,
}: StrategyBuilderTabProps) {
  const [strategies, setStrategies] = useState<QuantStrategyListItem[]>([]);
  const [factors, setFactors] = useState<QuantFactorListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>('');
  const [detail, setDetail] = useState<QuantStrategyDetail | null>(null);
  const [sdkDrawerOpen, setSdkDrawerOpen] = useState(false);
  const [mlDrawerOpen, setMlDrawerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sdkSubmitting, setSdkSubmitting] = useState(false);

  // Python SDK form state
  const [sdkId, setSdkId] = useState('sdk_momentum_q3');
  const [sdkName, setSdkName] = useState('Python SDK 事件驱动示例策略');
  const [sdkUniverse, setSdkUniverse] = useState('HS300');
  const [sdkCode, setSdkCode] = useState(
    `class MomentumSdkStrategy(BaseEventStrategy):\n    def initialize(self, ctx):\n        ctx.user_data["rebal"] = 0\n\n    def handle_bar(self, ctx, bar_slice):\n        if ctx.user_data["rebal"] % 5 == 0:\n            top = sorted(bar_slice.keys())[:10]\n            w = 0.9 / max(1, len(top))\n            for inst in top:\n                ctx.order_target_percent(inst, w, reason="sdk_rebal")\n        ctx.user_data["rebal"] += 1\n`,
  );

  // Builder form state (maxSingleWeightPct & maxIndustryDevPct stored as intuitive % numbers)
  const [strategyId, setStrategyId] = useState(() => buildAutoStrategyId('strat_val_mom'));
  const [strategyName, setStrategyName] = useState('价值动量多因子策略');
  const [description, setDescription] = useState('双因子对称正交 + 买卖 Rank Buffer 降换手 + 市场温度计仓位缩放');
  const [sourceKind, setSourceKind] = useState<'in_house' | 'academic_paper' | 'broker_report' | 'paid_vendor'>('in_house');
  const [universeId, setUniverseId] = useState('HS300');
  const [selectedFactorIds, setSelectedFactorIds] = useState<string[]>(['style_value_bp', 'style_momentum']);
  const [factorDirOverrides, setFactorDirOverrides] = useState<Record<string, 1 | -1>>({});
  const [combineMethod, setCombineMethod] = useState<'equal' | 'rolling_ic' | 'rolling_icir' | 'half_life_icir'>('rolling_icir');
  const [orthogonalize, setOrthogonalize] = useState<'none' | 'symmetric' | 'gram_schmidt'>('symmetric');
  const [rebalanceFreq, setRebalanceFreq] = useState<'daily' | 'weekly' | 'biweekly' | 'monthly'>('weekly');
  const [topN, setTopN] = useState(25);
  const [buyRankLimit, setBuyRankLimit] = useState(25);
  const [holdRankLimit, setHoldRankLimit] = useState(40);
  const [weightingMethod, setWeightingMethod] = useState<QuantDeclarativeStrategyConfig['weighting_method']>('inv_volatility');
  const [maxSingleWeightPct, setMaxSingleWeightPct] = useState(8);
  const [useRegimeScaler, setUseRegimeScaler] = useState(true);
  const [maxIndustryDevPct, setMaxIndustryDevPct] = useState(5);
  const [blBullSymbol, setBlBullSymbol] = useState('600519.XSHG');
  const [blConfidence, setBlConfidence] = useState(0.6);

  // Package QR3/QR4: PIT hard filters, industry caps, pluggable 5-in-1 timing & empty months
  const [enableGuojiutiao, setEnableGuojiutiao] = useState(false);
  const [excludeStar, setExcludeStar] = useState(false);
  const [excludeChinext, setExcludeChinext] = useState(false);
  const [excludeBj, setExcludeBj] = useState(true);
  const [minListedDays, setMinListedDays] = useState(60);
  const [minPeTtm, setMinPeTtm] = useState<string>('');
  const [maxPeTtm, setMaxPeTtm] = useState<string>('');
  const [maxIndustryWeightPct, setMaxIndustryWeightPct] = useState<string>('');
  const [maxStocksPerInd, setMaxStocksPerInd] = useState<string>('');
  const [timingMode, setTimingMode] = useState<'none' | 'thermometer' | 'causal_hmm' | 'vol_rsrs' | 'market_breadth' | 'macro_erp'>('thermometer');
  const [timingMinExpPct, setTimingMinExpPct] = useState(20);
  const [emptyMonths, setEmptyMonths] = useState<number[]>([]);
  // Package QR5: Two-stage industry rotation -> leader stock selection
  const [twoStageEnabled, setTwoStageEnabled] = useState(false);
  const [twoStageTopInds, setTwoStageTopInds] = useState(5);
  const [twoStageStocksPerInd, setTwoStageStocksPerInd] = useState(4);
  const [twoStageMetric, setTwoStageMetric] = useState<'sharpe_60d' | 'breadth_ma20' | 'composite_trend_crowd'>('sharpe_60d');

  const toggleEmptyMonth = (m: number) => {
    setEmptyMonths((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m].sort((a, b) => a - b)));
  };

  const handleImportFactorCart = useCallback(() => {
    if (factorCart.length === 0) return;
    setSelectedFactorIds(factorCart);
    setStrategyId(buildAutoStrategyId('strat_cart'));
    setStrategyName(`候选篮 ${factorCart.length} 因子组合策略`);
    toast.success(`已从候选篮导入 ${factorCart.length} 个因子并生成防重名策略 ID`);
  }, [factorCart]);

  useEffect(() => {
    if (importCartSignal > 0 && factorCart.length > 0) {
      setSelectedFactorIds(factorCart);
      setStrategyId(buildAutoStrategyId('strat_cart'));
      setStrategyName(`候选篮 ${factorCart.length} 因子组合策略`);
    }
  }, [importCartSignal, factorCart]);

  const handleApplyPreset = (preset: QuantStrategyPreset) => {
    const registeredIds = new Set(factors.map((f) => f.factor_id));
    const matched = preset.preferredFactorIds.filter((id) => registeredIds.has(id));
    const finalFactors =
      matched.length > 0
        ? matched
        : factors.length > 0
          ? factors.slice(0, Math.min(2, factors.length)).map((f) => f.factor_id)
          : preset.preferredFactorIds;
    setStrategyId(buildAutoStrategyId(preset.idPrefix));
    setStrategyName(preset.defaultName);
    setDescription(preset.description);
    setUniverseId(preset.universeId);
    setSelectedFactorIds(finalFactors);
    setCombineMethod(preset.combineMethod === 'manual' || preset.combineMethod === 'half_life_ic' ? 'equal' : preset.combineMethod);
    setOrthogonalize(preset.orthogonalize);
    setRebalanceFreq(preset.rebalanceFreq);
    setTopN(preset.topN);
    setBuyRankLimit(preset.buyRankLimit);
    setHoldRankLimit(preset.holdRankLimit);
    setWeightingMethod(preset.weightingMethod);
    setMaxSingleWeightPct(preset.maxSingleWeightPct);
    setMaxIndustryDevPct(preset.maxIndustryDevPct);
    setUseRegimeScaler(preset.useRegimeScaler);
    toast.success(`已套用预设「${preset.title}」并生成防重名策略 ID`);
  };

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const [sRes, fRes] = await Promise.all([fetchQuantStrategies(), fetchQuantFactors()]);
      setStrategies(sRes.items);
      setFactors(fRes.items);
      if (sRes.items.length > 0 && !selectedStrategyId) {
        setSelectedStrategyId(sRes.items[0].strategy_id);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载策略列表失败');
    } finally {
      setLoading(false);
    }
  }, [selectedStrategyId]);

  useEffect(() => {
    void loadList();
  }, [loadList, refreshTick]);

  useEffect(() => {
    if (!selectedStrategyId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    fetchQuantStrategyDetail(selectedStrategyId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedStrategyId, strategies]);

  const toggleFactorSelection = (fid: string) => {
    setSelectedFactorIds((prev) =>
      prev.includes(fid) ? (prev.length > 1 ? prev.filter((x) => x !== fid) : prev) : [...prev, fid],
    );
  };

  const getEffectiveFactorDir = useCallback(
    (fid: string): 1 | -1 => {
      if (factorDirOverrides[fid] === 1 || factorDirOverrides[fid] === -1) {
        return factorDirOverrides[fid];
      }
      const f = factors.find((x) => x.factor_id === fid);
      return getFactorDisplay(fid, f?.name, f?.category, f?.direction).direction;
    },
    [factorDirOverrides, factors],
  );

  const flipFactorDirection = (fid: string) => {
    const cur = getEffectiveFactorDir(fid);
    setFactorDirOverrides((prev) => ({ ...prev, [fid]: cur === 1 ? -1 : 1 }));
  };

  const handleRegisterStrategy = async () => {
    if (!strategyId.trim() || !strategyName.trim()) {
      toast.error('请填写策略 ID 与名称');
      return;
    }
    if (selectedFactorIds.length === 0) {
      toast.error('请至少选择 1 个因子');
      return;
    }
    setSubmitting(true);
    try {
      const cfg: QuantDeclarativeStrategyConfig = {
        universe_id: universeId,
        combine_config: {
          factors: selectedFactorIds.map((fid) => ({
            factor_id: fid,
            direction: getEffectiveFactorDir(fid),
          })),
          method: combineMethod,
          orthogonalize,
          ic_window: 20,
          ic_horizon: 5,
        },
        rebalance_freq: rebalanceFreq,
        top_n: topN,
        buy_rank_limit: buyRankLimit,
        hold_rank_limit: Math.max(holdRankLimit, buyRankLimit),
        weighting_method: weightingMethod,
        max_single_weight: Math.max(0.01, Math.min(0.5, maxSingleWeightPct / 100)),
        max_industry_weight: maxIndustryWeightPct ? Math.max(0.05, Math.min(1.0, Number(maxIndustryWeightPct) / 100)) : null,
        max_stocks_per_industry: maxStocksPerInd ? Math.max(1, Math.round(Number(maxStocksPerInd))) : null,
        hard_filters: {
          enable_guojiutiao_basic: enableGuojiutiao,
          exclude_star_market: excludeStar,
          exclude_chinext: excludeChinext,
          exclude_bj_market: excludeBj,
          min_listed_days: Math.max(0, minListedDays),
          min_pe_ttm: minPeTtm.trim() ? Number(minPeTtm) : null,
          max_pe_ttm: maxPeTtm.trim() ? Number(maxPeTtm) : null,
        },
        empty_months: emptyMonths,
        two_stage_industry: {
          enabled: twoStageEnabled,
          top_industries: Math.max(1, Math.min(31, twoStageTopInds)),
          stocks_per_industry: Math.max(1, Math.min(50, twoStageStocksPerInd)),
          industry_metric: twoStageMetric,
        },
        timing_overlay: {
          mode: useRegimeScaler ? timingMode : 'none',
          min_exposure: Math.max(0, Math.min(1, timingMinExpPct / 100)),
          max_exposure: 1.0,
        },
        use_regime_scaler: useRegimeScaler && timingMode !== 'none',
        optimizer_config:
          weightingMethod === 'mvo_cvxpy'
            ? {
                risk_aversion: 2.0,
                max_industry_dev: Math.max(0.01, Math.min(0.5, maxIndustryDevPct / 100)),
                allow_relaxation: true,
              }
            : {},
        bl_views:
          weightingMethod === 'black_litterman' && blBullSymbol.trim()
            ? [
                {
                  view_id: 'manual_bull_1',
                  source: 'manual',
                  view_type: 'absolute',
                  long_instruments: [blBullSymbol.trim()],
                  expected_return: 0.2,
                  confidence: blConfidence,
                  rationale: '策略构建器主观观点输入 (ADR-05)',
                },
              ]
            : [],
      };
      const res = await registerQuantStrategy({
        strategy_id: strategyId.trim(),
        name: strategyName.trim(),
        description: description.trim(),
        source_kind: sourceKind,
        status: 'testing',
        config: cfg,
      });
      toast.success(`已冻结策略版本 ${res.strategy_id}@${res.version}（SHA256: ${res.config_sha256.slice(0, 10)}）`);
      setSelectedStrategyId(res.strategy_id);
      await loadList();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '注册策略失败');
    } finally {
      setSubmitting(false);
    }
  };

  const lineage: QuantLineageDag | undefined = detail?.lineage;
  const upstreamNodes = (lineage?.nodes ?? []).filter((n) => n.role === 'upstream');
  const rootNodes = (lineage?.nodes ?? []).filter((n) => n.role === 'root');
  const downstreamNodes = (lineage?.nodes ?? []).filter((n) => n.role === 'downstream');

  return (
    <div
      className="sp-workbench-split"
      style={{ '--sp-rail-w': '360px' } as React.CSSProperties}
      data-testid="quant-strategy-builder-tab"
    >
      {/* Left 360px Sticky Strategy Weights & Risk Editor */}
      <aside
        className="quant-section-card quant-rail-card sp-sticky-rail"
        data-testid="quant-strategy-editor-rail"
      >
        <div className="quant-card-header" style={{ marginBottom: 2 }}>
          <div className="quant-card-title" style={{ fontSize: 14 }}>
            <Plus size={15} />
            <span>声明式策略配比 / 风控编辑器</span>
          </div>
        </div>

        {/* 3 Zero-LLM Scenario Presets */}
        <div className="space-y-1.5" data-testid="quant-strategy-presets">
          <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
            一键套用场景预设（0-LLM · 自动防重名）
          </div>
          <div className="grid grid-cols-1 gap-1.5">
            {QUANT_STRATEGY_PRESETS.map((preset) => (
              <button
                key={preset.presetId}
                type="button"
                className="text-left rounded-lg border px-2.5 py-1.5 transition-colors cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  background: 'var(--bg-elevated, rgba(148, 163, 184, 0.06))',
                  color: 'var(--fg-primary)',
                }}
                onClick={() => handleApplyPreset(preset)}
                data-testid={`quant-preset-${preset.presetId}`}
              >
                <div className="flex items-center justify-between gap-2 text-[11.5px] font-semibold">
                  <span>{preset.title}</span>
                  <span className="quant-badge">{preset.tag}</span>
                </div>
                <div className="text-[10.5px] mt-0.5" style={{ color: 'var(--fg-muted)' }}>
                  {preset.subtitle}
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="quant-rail-form">
          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>策略 ID</span>
              <input
                className="quant-input font-mono"
                value={strategyId}
                onChange={(e) => setStrategyId(e.target.value)}
                data-testid="quant-strat-id-input"
              />
            </label>
            <label className="quant-field">
              <span>策略名称</span>
              <input
                className="quant-input"
                value={strategyName}
                onChange={(e) => setStrategyName(e.target.value)}
                data-testid="quant-strat-name-input"
              />
            </label>
          </div>

          <label className="quant-field">
            <span>策略说明 / 逻辑假设</span>
            <input
              className="quant-input"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>股票池宇宙</span>
              <select className="quant-select" value={universeId} onChange={(e) => setUniverseId(e.target.value)}>
                <optgroup label="内置宽基指数（月末前向填充）">
                  {universes.builtins.map((u) => (
                    <option key={u.universe_id} value={u.universe_id}>
                      {u.name} ({u.universe_id})
                    </option>
                  ))}
                </optgroup>
                {universes.customs.length > 0 && (
                  <optgroup label="自定义 / 导入股票池">
                    {universes.customs.map((u) => (
                      <option key={u.universe_id} value={u.universe_id}>
                        {u.name} ({u.symbol_count ?? u.symbols?.length ?? 0}只)
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </label>

            <label className="quant-field">
              <span>来源溯源</span>
              <select
                className="quant-select"
                value={sourceKind}
                onChange={(e) => setSourceKind(e.target.value as typeof sourceKind)}
              >
                <option value="in_house">自研策略</option>
                <option value="academic_paper">学术论文</option>
                <option value="broker_report">券商研报</option>
                <option value="paid_vendor">付费因子库</option>
              </select>
            </label>
          </div>

          {/* Factor Multi-Select */}
          <div className="quant-field">
            <div className="flex items-center justify-between gap-2">
              <span>
                <Layers size={12} style={{ display: 'inline', marginRight: 4 }} />
                选择合成因子（已选 {selectedFactorIds.length} 个）
              </span>
              {factorCart.length > 0 && (
                <button
                  type="button"
                  className="quant-btn quant-btn-primary"
                  style={{ padding: '2px 8px', fontSize: 11 }}
                  onClick={handleImportFactorCart}
                  data-testid="quant-import-cart-btn"
                >
                  导入候选篮 ({factorCart.length})
                </button>
              )}
            </div>
            <div className="quant-factor-picker" style={{ maxHeight: 156 }}>
              {factors.map((f) => {
                const active = selectedFactorIds.includes(f.factor_id);
                const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                const effDir = getEffectiveFactorDir(f.factor_id);
                return (
                  <div
                    key={f.factor_id}
                    style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}
                  >
                    <button
                      type="button"
                      className={`quant-chip-btn ${active ? 'quant-chip-active' : ''}`}
                      onClick={() => toggleFactorSelection(f.factor_id)}
                      title={`${disp.fullLabel} (${f.factor_id}) · ${disp.directionHint}`}
                    >
                      {disp.fullLabel}
                    </button>
                    {active && (
                      <button
                        type="button"
                        className="quant-chip-btn"
                        style={{
                          padding: '2px 5px',
                          fontSize: 10,
                          color: effDir > 0 ? '#10b981' : '#d97706',
                        }}
                        title="点击切换该因子在多因子合成中的买入方向（↑越大越买 / ↓越小越买）"
                        onClick={() => flipFactorDirection(f.factor_id)}
                      >
                        {effDir > 0 ? '↑大' : '↓小'}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>
                多因子加权 (≤T)
                <ParamHelpTip
                  label="多因子合成加权"
                  hint="决定多个因子合成为总分时的权重分配方式；滚动 ICIR 会自动给近期更稳的因子更高权重（严格仅用 ≤T 历史）。"
                  recommended="等权合成 / 滚动 ICIR"
                />
              </span>
              <select
                className="quant-select"
                value={combineMethod}
                onChange={(e) => setCombineMethod(e.target.value as typeof combineMethod)}
              >
                <option value="equal">等权合成</option>
                <option value="rolling_ic">滚动 IC</option>
                <option value="rolling_icir">滚动 ICIR</option>
                <option value="half_life_icir">半衰期 ICIR</option>
              </select>
            </label>

            <label className="quant-field">
              <span>
                横截面正交化
                <ParamHelpTip
                  label="横截面正交化"
                  hint="去除多因子之间的共线性重叠，避免两个相似因子被重复加倍计分；对称正交（Löwdin）对因子顺序不敏感。"
                  recommended="对称正交 Löwdin"
                />
              </span>
              <select
                className="quant-select"
                value={orthogonalize}
                onChange={(e) => setOrthogonalize(e.target.value as typeof orthogonalize)}
              >
                <option value="none">不正交</option>
                <option value="symmetric">对称正交 Löwdin</option>
                <option value="gram_schmidt">施密特正交</option>
              </select>
            </label>
          </div>

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>调仓频率</span>
              <select
                className="quant-select"
                value={rebalanceFreq}
                onChange={(e) => setRebalanceFreq(e.target.value as typeof rebalanceFreq)}
              >
                <option value="daily">日频</option>
                <option value="weekly">周频</option>
                <option value="biweekly">双周</option>
                <option value="monthly">月频</option>
              </select>
            </label>

            <label className="quant-field">
              <span>
                组合配权规则
                <ParamHelpTip
                  label="组合配权规则"
                  hint="选出目标股票池后如何分配资金权重：波动率倒数与 HRP 可自动压低高波标的权重以控回撤，MVO 支持行业偏离硬约束。"
                  recommended="波动率倒数 1/σ 或 HRP"
                />
              </span>
              <select
                className="quant-select"
                value={weightingMethod}
                onChange={(e) => setWeightingMethod(e.target.value as typeof weightingMethod)}
              >
                <option value="equal">等权</option>
                <option value="score_linear">打分线性</option>
                <option value="softmax">Softmax</option>
                <option value="market_cap">市值加权</option>
                <option value="inv_volatility">波动率倒数 1/σ</option>
                <option value="mvo_cvxpy">CVXPY MVO</option>
                <option value="hrp">分层风险平价 HRP</option>
                <option value="risk_parity">等风险贡献</option>
                <option value="black_litterman">Black-Litterman</option>
              </select>
            </label>
          </div>

          {weightingMethod === 'mvo_cvxpy' && (
            <label className="quant-field">
              <span>
                申万一级行业偏离上限 (%)
                <ParamHelpTip
                  label="最大行业偏离 (%)"
                  hint="组合相对基准指数在单个申万一级行业上的最大超配/低配比例，越小越接近行业中性。"
                  recommended="5% ~ 8%"
                />
              </span>
              <div className="flex items-center gap-1.5">
                <input
                  type="number"
                  step={1}
                  min={1}
                  max={50}
                  className="quant-input"
                  value={maxIndustryDevPct}
                  onChange={(e) => setMaxIndustryDevPct(Math.max(1, Math.min(50, Number(e.target.value) || 5)))}
                  data-testid="quant-strat-max-ind-pct"
                />
                <span className="text-xs font-mono" style={{ color: 'var(--fg-muted)' }}>%</span>
              </div>
            </label>
          )}

          {weightingMethod === 'black_litterman' && (
            <div className="quant-rail-row-2">
              <label className="quant-field">
                <span>BL 看多标的</span>
                <input
                  className="quant-input"
                  value={blBullSymbol}
                  onChange={(e) => setBlBullSymbol(e.target.value)}
                />
              </label>
              <label className="quant-field">
                <span>置信度 (0–1)</span>
                <input
                  type="number"
                  step={0.1}
                  min={0}
                  max={1}
                  className="quant-input"
                  value={blConfidence}
                  onChange={(e) => setBlConfidence(Number(e.target.value) || 0.5)}
                />
              </label>
            </div>
          )}

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>
                目标持股 / 买入上限
                <ParamHelpTip
                  label="目标持股数 (Top N)"
                  hint="每次调仓目标持有的股票只数，新开仓仅买入综合排名前 N 名；数量太少易受单票黑天鹅冲击。"
                  recommended="20 ~ 35 只"
                />
              </span>
              <input
                type="number"
                className="quant-input"
                min={1}
                max={200}
                value={topN}
                onChange={(e) => {
                  const v = Math.max(1, Number(e.target.value) || 20);
                  setTopN(v);
                  setBuyRankLimit(v);
                }}
              />
            </label>
            <label className="quant-field">
              <span>
                持有缓冲 (Buffer)
                <ParamHelpTip
                  label="持仓排名缓冲 (Rank Buffer)"
                  hint="已持仓股票只要排名未跌出此上限就继续持有，避免排名在边界小幅抖动导致反复无效换手。"
                  recommended="目标持股数的 1.5 ~ 2 倍"
                />
              </span>
              <input
                type="number"
                className="quant-input"
                min={buyRankLimit}
                max={500}
                value={holdRankLimit}
                onChange={(e) => setHoldRankLimit(Math.max(buyRankLimit, Number(e.target.value) || buyRankLimit))}
              />
            </label>
          </div>

          <label className="quant-field">
            <span>
              单股权重硬上限 (%)
              <ParamHelpTip
                label="单票权重上限 (%)"
                hint="任意单只股票的最高仓位占比，用来控制个股暴雷或连续跌停对组合净值的最大拖累。"
                recommended="5% ~ 10%"
              />
            </span>
            <div className="flex items-center gap-1.5">
              <input
                type="number"
                step={1}
                min={1}
                max={50}
                className="quant-input"
                value={maxSingleWeightPct}
                onChange={(e) => setMaxSingleWeightPct(Math.max(1, Math.min(50, Number(e.target.value) || 8)))}
                data-testid="quant-strat-max-single-pct"
              />
              <span className="text-xs font-mono" style={{ color: 'var(--fg-muted)' }}>%</span>
            </div>
          </label>

          <label className="flex items-center gap-2 text-xs" style={{ cursor: 'pointer', padding: '2px 0' }}>
            <input
              type="checkbox"
              checked={useRegimeScaler}
              onChange={(e) => setUseRegimeScaler(e.target.checked)}
            />
            <span>
              启用因果择时仓位外挂（5 选 1）
            </span>
          </label>

          {/* Collapsible QR4: PIT Hard Filters & New Nine Articles */}
          <details className="quant-field" style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
              🛡️ PIT 硬过滤与新国九条排雷
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
              <label className="flex items-center gap-2 text-xs" style={{ cursor: 'pointer' }}>
                <input type="checkbox" checked={enableGuojiutiao} onChange={(e) => setEnableGuojiutiao(e.target.checked)} data-testid="quant-strat-guojiutiao-chk" />
                <span>新国九条基础排雷（营收&gt;1亿 &amp; 净利&gt;0 &amp; 扣非ROE&gt;0）</span>
              </label>
              <div className="flex flex-wrap gap-3 text-xs">
                <label className="flex items-center gap-1" style={{ cursor: 'pointer' }}>
                  <input type="checkbox" checked={excludeStar} onChange={(e) => setExcludeStar(e.target.checked)} />
                  <span>剔科创688</span>
                </label>
                <label className="flex items-center gap-1" style={{ cursor: 'pointer' }}>
                  <input type="checkbox" checked={excludeChinext} onChange={(e) => setExcludeChinext(e.target.checked)} />
                  <span>剔创业300</span>
                </label>
                <label className="flex items-center gap-1" style={{ cursor: 'pointer' }}>
                  <input type="checkbox" checked={excludeBj} onChange={(e) => setExcludeBj(e.target.checked)} />
                  <span>剔北交所</span>
                </label>
              </div>
              <div className="quant-rail-row-2">
                <label className="quant-field">
                  <span>PE-TTM 下限</span>
                  <input type="number" className="quant-input" placeholder="如 0" value={minPeTtm} onChange={(e) => setMinPeTtm(e.target.value)} />
                </label>
                <label className="quant-field">
                  <span>PE-TTM 上限</span>
                  <input type="number" className="quant-input" placeholder="如 50" value={maxPeTtm} onChange={(e) => setMaxPeTtm(e.target.value)} />
                </label>
              </div>
              <label className="quant-field">
                <span>最少上市天数</span>
                <input type="number" className="quant-input" min={0} max={1000} value={minListedDays} onChange={(e) => setMinListedDays(Number(e.target.value) || 0)} />
              </label>
            </div>
          </details>

          {/* Collapsible QR4: SW L1 Industry Risk Caps */}
          <details className="quant-field" style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
              ⚖️ 申万行业风控（通用配权生效）
            </summary>
            <div className="quant-rail-row-2" style={{ marginTop: 8 }}>
              <label className="quant-field">
                <span>单行业权重上限 (%)</span>
                <input
                  type="number"
                  className="quant-input"
                  min={5}
                  max={100}
                  placeholder="不限"
                  value={maxIndustryWeightPct}
                  onChange={(e) => setMaxIndustryWeightPct(e.target.value)}
                  data-testid="quant-strat-max-ind-weight"
                />
              </label>
              <label className="quant-field">
                <span>单行业最多只数</span>
                <input
                  type="number"
                  className="quant-input"
                  min={1}
                  max={50}
                  placeholder="不限"
                  value={maxStocksPerInd}
                  onChange={(e) => setMaxStocksPerInd(e.target.value)}
                  data-testid="quant-strat-max-ind-stocks"
                />
              </label>
            </div>
          </details>

          {/* Collapsible QR5: Two-Stage Industry -> Leader Selection */}
          <details className="quant-field" style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
              🏭 两阶段行业轮动 → 龙头选股
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
              <label className="flex items-center gap-2 text-xs" style={{ cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={twoStageEnabled}
                  onChange={(e) => setTwoStageEnabled(e.target.checked)}
                  data-testid="quant-strat-twostage-chk"
                />
                <span>先选强势申万一级行业，再在行业内按因子选龙头</span>
              </label>
              {twoStageEnabled && (
                <>
                  <label className="quant-field">
                    <span>行业截面排序指标（严格因果 ≤ t）</span>
                    <select
                      className="quant-select"
                      value={twoStageMetric}
                      onChange={(e) => setTwoStageMetric(e.target.value as typeof twoStageMetric)}
                    >
                      <option value="sharpe_60d">行业 60 日夏普动量</option>
                      <option value="breadth_ma20">行业站上 MA20 宽度</option>
                      <option value="composite_trend_crowd">趋势+宽度综合得分</option>
                    </select>
                  </label>
                  <div className="quant-rail-row-2">
                    <label className="quant-field">
                      <span>精选行业数 (M)</span>
                      <input
                        type="number"
                        className="quant-input"
                        min={1}
                        max={20}
                        value={twoStageTopInds}
                        onChange={(e) => setTwoStageTopInds(Number(e.target.value) || 5)}
                      />
                    </label>
                    <label className="quant-field">
                      <span>每行业龙头数 (K)</span>
                      <input
                        type="number"
                        className="quant-input"
                        min={1}
                        max={20}
                        value={twoStageStocksPerInd}
                        onChange={(e) => setTwoStageStocksPerInd(Number(e.target.value) || 4)}
                      />
                    </label>
                  </div>
                </>
              )}
            </div>
          </details>

          {/* Collapsible QR4: 5-in-1 Pluggable Timing Overlay & Empty Months */}
          <details className="quant-field" style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
              🧭 可插拔择时外挂槽（5 选 1）与空仓月
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
              <label className="quant-field">
                <span>因果择时外挂</span>
                <select
                  className="quant-select"
                  value={timingMode}
                  onChange={(e) => setTimingMode(e.target.value as typeof timingMode)}
                  data-testid="quant-strat-timing-select"
                >
                  <option value="thermometer">市场环境温度计（默认 5 档）</option>
                  <option value="causal_hmm">因果前向滤波 HMM (3 态)</option>
                  <option value="vol_rsrs">成交量加权右偏 RSRS (N=18, M=200)</option>
                  <option value="market_breadth">全市场宽度（站上 MA20 占比）</option>
                  <option value="macro_erp">宏观 ERP 10Y 因果分位</option>
                  <option value="none">关闭择时（满仓 100%）</option>
                </select>
              </label>
              <label className="quant-field">
                <span>防守底仓下限 (%)</span>
                <input
                  type="number"
                  className="quant-input"
                  min={0}
                  max={100}
                  step={5}
                  value={timingMinExpPct}
                  onChange={(e) => setTimingMinExpPct(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                />
              </label>
              <div className="quant-field">
                <span>空仓月（如 1月/4月 财报季避险）</span>
                <div className="flex flex-wrap gap-1">
                  {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map((m) => (
                    <button
                      key={m}
                      type="button"
                      className={`quant-chip-btn ${emptyMonths.includes(m) ? 'quant-chip-active' : ''}`}
                      style={{ padding: '2px 6px', fontSize: 11 }}
                      onClick={() => toggleEmptyMonth(m)}
                    >
                      {m}月
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </details>
        </div>

        <div className="quant-rail-actions">
          <button
            type="button"
            className="quant-btn quant-btn-primary quant-btn-block"
            onClick={handleRegisterStrategy}
            disabled={submitting}
            data-testid="quant-submit-strategy-btn"
          >
            <Plus size={13} />
            <span>{submitting ? '注册中…' : '冻结并注册策略版本'}</span>
          </button>
          <div className="quant-rail-row-2">
            <button
              type="button"
              className="quant-btn"
              style={{ justifyContent: 'center' }}
              onClick={() => setMlDrawerOpen(true)}
              data-testid="quant-open-ml-drawer"
            >
              <Sparkles size={12} />
              <span>AI 模型工坊</span>
            </button>
            <button
              type="button"
              className="quant-btn"
              style={{ justifyContent: 'center' }}
              onClick={() => setSdkDrawerOpen(true)}
              data-testid="quant-open-sdk-drawer"
            >
              <Code2 size={12} />
              <span>Python SDK</span>
            </button>
          </div>
        </div>
      </aside>

      {/* Right Canvas: Strategy Library, Lineage DAG Summary, Frontier BL & Multi-Pod */}
      <div className="quant-canvas-stack" data-testid="quant-strategy-canvas">
        <div className="quant-section-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <Cpu size={15} />
              <span>策略版本库（{strategies.length} 个策略）</span>
            </div>
            <div className="quant-toolbar">
              <button type="button" className="quant-btn" onClick={() => void loadList()} disabled={loading}>
                <RefreshCw size={13} />
                <span>刷新</span>
              </button>
              <button
                type="button"
                className="quant-btn"
                onClick={() => {
                  setStrategyId(buildAutoStrategyId('strat_custom'));
                  toast.info('已生成防重名新策略 ID，可在左侧编辑器直接冻结注册');
                }}
                data-testid="quant-open-strategy-drawer"
              >
                <Plus size={13} />
                <span>新建草稿 ID</span>
              </button>
            </div>
          </div>

          {loading ? (
            <div className="quant-empty">加载策略库中…</div>
          ) : strategies.length === 0 ? (
            <div className="quant-empty">
              尚未注册策略。在左侧编辑器勾选因子并点击「冻结并注册策略版本」即可自动生成血缘 DAG。
            </div>
          ) : (
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>策略 ID / 名称</th>
                    <th>版本</th>
                    <th>类型 / 来源</th>
                    <th>上游因子</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {strategies.map((s) => (
                    <tr
                      key={s.strategy_id}
                      className={selectedStrategyId === s.strategy_id ? 'quant-row-selected' : ''}
                      onClick={() => setSelectedStrategyId(s.strategy_id)}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{s.name}</div>
                        <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>{s.strategy_id}</div>
                      </td>
                      <td>
                        <span className="quant-badge quant-badge-ok">{s.active_version || 'v1'}</span>
                      </td>
                      <td>
                        <span style={{ fontSize: 12 }}>{s.strategy_kind} · {s.source_kind}</span>
                      </td>
                      <td>
                        <div className="flex flex-wrap gap-1">
                          {s.upstream_factors.map((f) => (
                            <span key={`${f.factor_id}@${f.version}`} className="quant-chip">
                              {f.factor_id}@{f.version}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td>
                        <span className="quant-badge">{s.status}</span>
                      </td>
                      <td>
                        <div className="quant-toolbar">
                          <button
                            type="button"
                            className="quant-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedStrategyId(s.strategy_id);
                            }}
                          >
                            <GitBranch size={12} />
                            <span>血缘</span>
                          </button>
                          <button
                            type="button"
                            className="quant-btn quant-btn-primary"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSendToBacktest(s.strategy_id);
                            }}
                            data-testid={`quant-send-backtest-${s.strategy_id}`}
                          >
                            <Play size={12} />
                            <span>去回测</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Interactive Lineage DAG & Active Version Detail */}
        {detail && (
          <div className="quant-section-card" data-testid="quant-strategy-lineage-card">
            <div className="quant-card-header">
              <div className="quant-card-title">
                <GitBranch size={15} />
                <span>因子 ↔ 策略 ↔ 回测 双向血缘 DAG：{detail.name}（{detail.active_version}）</span>
              </div>
              <div className="quant-toolbar">
                <button
                  type="button"
                  className="quant-btn"
                  onClick={async () => {
                    const ok = await copyMarkdownToClipboard(buildStrategyArchiveObsidianMarkdown(detail));
                    if (ok) toast.success('已复制策略 Obsidian 档案卡至剪贴板（零写盘）');
                  }}
                >
                  <Copy size={12} />
                  <span>复制 Obsidian 档案卡</span>
                </button>
                <span style={{ fontSize: 12, color: 'var(--fg-muted)' }}>
                  上游 {lineage?.upstream_count ?? 0} · 下游 {lineage?.downstream_count ?? 0} · 版本 {detail.versions.length}
                </span>
              </div>
            </div>

            <div className="quant-lineage-grid">
              <div className="quant-lineage-col">
                <div className="quant-lineage-col-title">上游数据源 / 股票池 / 因子</div>
                {upstreamNodes.length === 0 ? (
                  <div className="quant-empty-sm">暂无上游节点</div>
                ) : (
                  upstreamNodes.map((n) => (
                    <div key={n.node_key} className="quant-lineage-node quant-lineage-up">
                      <span className="quant-badge">{n.kind}</span>
                      <strong>{n.id}</strong>
                      {n.version && <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>@{n.version}</span>}
                    </div>
                  ))
                )}
              </div>

              <div className="quant-lineage-arrow">
                <ArrowRight size={18} />
              </div>

              <div className="quant-lineage-col">
                <div className="quant-lineage-col-title">当前策略版本（SHA-256 不可变）</div>
                {rootNodes.map((n) => (
                  <div key={n.node_key} className="quant-lineage-node quant-lineage-root">
                    <span className="quant-badge quant-badge-ok">{n.kind}</span>
                    <strong>{n.id}@{n.version}</strong>
                    {detail.versions[0] && (
                      <div style={{ fontSize: 11, color: 'var(--fg-muted)', marginTop: 4 }}>
                        宇宙 {detail.versions[0].config.universe_id} · {detail.versions[0].config.rebalance_freq} · Rank Buffer{' '}
                        {detail.versions[0].config.buy_rank_limit}/{detail.versions[0].config.hold_rank_limit} ·{' '}
                        {detail.versions[0].config.weighting_method} · 温度计缩放{' '}
                        {detail.versions[0].config.use_regime_scaler ? '开' : '关'}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="quant-lineage-arrow">
                <ArrowRight size={18} />
              </div>

              <div className="quant-lineage-col">
                <div className="quant-lineage-col-title">下游回测运行（Backtest Runs）</div>
                {downstreamNodes.length === 0 ? (
                  <div className="quant-empty-sm">尚未在回测实验室运行</div>
                ) : (
                  downstreamNodes.map((n) => (
                    <div key={n.node_key} className="quant-lineage-node quant-lineage-down">
                      <span className="quant-badge">{n.version || n.kind}</span>
                      <strong>{n.id}</strong>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        <FrontierNumericalAndBlPanel />

        <MultiPodPanel refreshTick={refreshTick} />
      </div>

      {/* Python Event-Driven SDK Strategy Drawer */}
      <SlideOverDrawer
        open={sdkDrawerOpen}
        onClose={() => setSdkDrawerOpen(false)}
        title="Python 事件驱动策略 SDK（子进程隔离 + AST 预检 + 防未来函数）"
      >
        <div className="quant-drawer-form">
          <div className="quant-form-grid">
            <label className="quant-field">
              <span>策略 ID</span>
              <input className="quant-input" value={sdkId} onChange={(e) => setSdkId(e.target.value)} />
            </label>
            <label className="quant-field">
              <span>策略名称</span>
              <input className="quant-input" value={sdkName} onChange={(e) => setSdkName(e.target.value)} />
            </label>
          </div>
          <label className="quant-field">
            <span>股票池</span>
            <select className="quant-select" value={sdkUniverse} onChange={(e) => setSdkUniverse(e.target.value)}>
              {universes.builtins.map((u) => (
                <option key={u.universe_id} value={u.universe_id}>
                  {u.name} ({u.universe_id})
                </option>
              ))}
            </select>
          </label>
          <label className="quant-field">
            <span>Python 策略代码（支持 .py 文件导入，仅开放只读步进式 DataAPI）</span>
            <input
              type="file"
              accept=".py"
              style={{ fontSize: 11.5, marginBottom: 4 }}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                file.text().then((txt) => setSdkCode(txt)).catch(() => {});
              }}
            />
            <textarea
              className="quant-input"
              rows={12}
              style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}
              value={sdkCode}
              onChange={(e) => setSdkCode(e.target.value)}
            />
          </label>
          <div className="quant-toolbar" style={{ justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="quant-btn"
              disabled={sdkSubmitting}
              onClick={async () => {
                setSdkSubmitting(true);
                try {
                  const res = await dryRunQuantPythonSdk({
                    strategy_id: sdkId,
                    code: sdkCode,
                    universe_id: sdkUniverse,
                  });
                  toast.success(`子进程试跑通过 (${res.sdk_elapsed_seconds}s) · 成交 ${res.kpis.total_trades} 笔`);
                } catch (err) {
                  toast.error(err instanceof Error ? err.message : 'Python SDK 试跑失败');
                } finally {
                  setSdkSubmitting(false);
                }
              }}
            >
              子进程安全试跑
            </button>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={sdkSubmitting}
              onClick={async () => {
                setSdkSubmitting(true);
                try {
                  const res = await registerQuantPythonSdk({
                    strategy_id: sdkId.trim(),
                    name: sdkName.trim(),
                    code: sdkCode,
                    universe_id: sdkUniverse,
                  });
                  toast.success(`已注册 Python SDK 策略 ${res.strategy_id}@${res.version}`);
                  setSdkDrawerOpen(false);
                  await loadList();
                } catch (err) {
                  toast.error(err instanceof Error ? err.message : '注册失败');
                } finally {
                  setSdkSubmitting(false);
                }
              }}
            >
              AST 校验并注册
            </button>
          </div>
        </div>
      </SlideOverDrawer>

      <MlModelDrawer
        open={mlDrawerOpen}
        onClose={() => setMlDrawerOpen(false)}
        factors={factors}
        universes={universes}
      />
    </div>
  );
}
