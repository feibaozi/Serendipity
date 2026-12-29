import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Archive,
  ArrowRight,
  Code2,
  Copy,
  Cpu,
  GitBranch,
  Layers,
  Play,
  Plus,
  RefreshCw,
  Shield,
  Sparkles,
  Star,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import {
  deleteQuantStrategy,
  dryRunQuantPythonSdk,
  fetchQuantFactors,
  fetchQuantStrategies,
  fetchQuantStrategyDetail,
  registerQuantPythonSdk,
  registerQuantStrategy,
  updateQuantStrategyStatus,
  type CopilotStrategyArchitectResponse,
  type QuantDeclarativeStrategyConfig,
  type QuantFactorGateConfig,
  type QuantFactorListItem,
  type QuantFactorStatus,
  type QuantLineageDag,
  type QuantStrategyDetail,
  type QuantStrategyListItem,
  type QuantStrategyRole,
  type QuantUniverseItem,
} from '../../api/quant';
import { SlideOverDrawer, toast } from '../../components/ui';
import {
  buildStrategyArchiveObsidianMarkdown,
  copyMarkdownToClipboard,
} from '../../utils/quantObsidianCard';
import type { AiTuningDraftPayload } from './CopilotPostmortemCard';
import { CopilotStrategyArchitectDrawer } from './CopilotStrategyArchitectDrawer';
import { MlModelDrawer } from './MlModelDrawer';
import { MultiPodPanel } from './MultiPodPanel';
import { FrontierNumericalAndBlPanel } from './FrontierNumericalAndBlPanel';
import { ParamHelpTip } from './QuantMetricHint';
import {
  buildAutoStrategyId,
  QUANT_STRATEGY_PRESETS,
  type QuantStrategyPreset,
} from './quantPresets';
import { useRequestGuard } from './useLatestAsync';
import { getFactorDisplay, getFactorRoleMeta } from './factorDisplay';

interface StrategyBuilderTabProps {
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  refreshTick: number;
  onSendToBacktest: (strategyId: string) => void;
  factorCart?: string[];
  importCartSignal?: number;
  pendingAiTuningDraft?: AiTuningDraftPayload | null;
  onConsumeAiTuningDraft?: () => void;
}

export function StrategyBuilderTab({
  universes,
  refreshTick,
  onSendToBacktest,
  factorCart = [],
  importCartSignal = 0,
  pendingAiTuningDraft = null,
  onConsumeAiTuningDraft,
}: StrategyBuilderTabProps) {
  const [strategies, setStrategies] = useState<QuantStrategyListItem[]>([]);
  const [factors, setFactors] = useState<QuantFactorListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>('');
  const [detail, setDetail] = useState<QuantStrategyDetail | null>(null);
  const [strategyGroupTab, setStrategyGroupTab] = useState<'curated' | 'experimental' | 'active' | 'archived'>('active');
  const [strategyKindFilter, setStrategyKindFilter] = useState<'all' | 'declarative' | 'multi_pod' | 'python_event'>('all');
  const [focusMultipodId, setFocusMultipodId] = useState<string | null>(null);
  const [mpSyncTick, setMpSyncTick] = useState(0);
  const [sdkDrawerOpen, setSdkDrawerOpen] = useState(false);
  const [mlDrawerOpen, setMlDrawerOpen] = useState(false);
  const [architectDrawerOpen, setArchitectDrawerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sdkSubmitting, setSdkSubmitting] = useState(false);

  // Package QF5: Factor bottom-tail screening gates & AI tuning change-diff banner
  const [factorGates, setFactorGates] = useState<QuantFactorGateConfig[]>([]);
  const [gateCandidateId, setGateCandidateId] = useState<string>('');
  const [aiTuningBanner, setAiTuningBanner] = useState<{
    sourceStrategyId: string | null;
    summary: string;
    changes: string[];
  } | null>(null);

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

  const listGuard = useRequestGuard();
  const detailGuard = useRequestGuard();

  const loadList = useCallback(async () => {
    const token = listGuard.nextToken();
    setLoading(true);
    try {
      const [sRes, fRes] = await Promise.all([fetchQuantStrategies(), fetchQuantFactors()]);
      if (!listGuard.isCurrent(token)) return;
      setStrategies(sRes.items);
      setFactors(fRes.items);
      if (sRes.items.length > 0) {
        setSelectedStrategyId((prev) => prev || sRes.items[0].strategy_id);
      }
    } catch (err) {
      if (!listGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载策略列表失败');
    } finally {
      if (listGuard.isCurrent(token)) setLoading(false);
    }
  }, [listGuard]);

  useEffect(() => {
    void loadList();
  }, [loadList, refreshTick]);

  useEffect(() => {
    const token = detailGuard.nextToken();
    if (!selectedStrategyId) {
      setDetail(null);
      return;
    }
    fetchQuantStrategyDetail(selectedStrategyId)
      .then((res) => {
        if (detailGuard.isCurrent(token)) setDetail(res);
      })
      .catch((err: unknown) => {
        if (!detailGuard.isCurrent(token)) return;
        setDetail(null);
        toast.error(err instanceof Error ? err.message : '加载策略详情失败');
      });
  }, [selectedStrategyId, strategies, detailGuard]);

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
      if (f?.intake_dossier?.empirical_direction === 1 || f?.intake_dossier?.empirical_direction === -1) {
        return f.intake_dossier.empirical_direction;
      }
      return getFactorDisplay(fid, f?.name, f?.category, f?.direction).direction;
    },
    [factorDirOverrides, factors],
  );

  const flipFactorDirection = (fid: string) => {
    const cur = getEffectiveFactorDir(fid);
    setFactorDirOverrides((prev) => ({ ...prev, [fid]: cur === 1 ? -1 : 1 }));
  };

  const addFactorGate = useCallback(
    (fid: string, dropPct = 0.2) => {
      const clean = fid.trim();
      if (!clean) return;
      setFactorGates((prev) => {
        if (prev.some((g) => g.factor_id === clean)) return prev;
        return [
          ...prev,
          {
            factor_id: clean,
            direction: getEffectiveFactorDir(clean),
            drop_bottom_pct: dropPct,
            nan_policy: 'keep',
          },
        ];
      });
    },
    [getEffectiveFactorDir],
  );

  const updateFactorGate = (fid: string, patch: Partial<QuantFactorGateConfig>) => {
    setFactorGates((prev) => prev.map((g) => (g.factor_id === fid ? { ...g, ...patch } : g)));
  };

  const removeFactorGate = (fid: string) => {
    setFactorGates((prev) => prev.filter((g) => g.factor_id !== fid));
  };

  const misplacedScreeningFactors = useMemo(
    () =>
      selectedFactorIds.filter((fid) => {
        const f = factors.find((x) => x.factor_id === fid);
        return f?.usage_role === 'screening_filter';
      }),
    [selectedFactorIds, factors],
  );

  const moveScreeningFactorsToGates = () => {
    if (misplacedScreeningFactors.length === 0) return;
    for (const fid of misplacedScreeningFactors) {
      addFactorGate(fid, 0.2);
    }
    setSelectedFactorIds((prev) => {
      const remaining = prev.filter((id) => !misplacedScreeningFactors.includes(id));
      return remaining.length > 0 ? remaining : prev;
    });
    toast.success(`已将 ${misplacedScreeningFactors.length} 个排雷过滤因子移入排雷闸门槽`);
  };

  const applyDeclarativeConfigToForm = useCallback(
    (cfg: QuantDeclarativeStrategyConfig) => {
      setUniverseId(cfg.universe_id || 'HS300');
      const fList = cfg.combine_config?.factors ?? [];
      if (fList.length > 0) {
        setSelectedFactorIds(fList.map((f) => f.factor_id));
        const dirs: Record<string, 1 | -1> = {};
        for (const f of fList) {
          dirs[f.factor_id] = (f.direction ?? 1) < 0 ? -1 : 1;
        }
        setFactorDirOverrides(dirs);
      }
      setFactorGates(cfg.factor_gates ?? []);
      const cm = cfg.combine_config?.method;
      if (cm === 'equal' || cm === 'rolling_ic' || cm === 'rolling_icir' || cm === 'half_life_icir') {
        setCombineMethod(cm);
      } else {
        setCombineMethod('equal');
      }
      if (cfg.combine_config?.orthogonalize) {
        setOrthogonalize(cfg.combine_config.orthogonalize);
      }
      if (cfg.rebalance_freq) setRebalanceFreq(cfg.rebalance_freq);
      if (cfg.top_n) {
        setTopN(cfg.top_n);
        setBuyRankLimit(cfg.buy_rank_limit || cfg.top_n);
        setHoldRankLimit(cfg.hold_rank_limit || Math.round(cfg.top_n * 1.6));
      }
      if (cfg.weighting_method) setWeightingMethod(cfg.weighting_method);
      if (cfg.max_single_weight) setMaxSingleWeightPct(Math.round(cfg.max_single_weight * 100));
      setMaxIndustryWeightPct(
        cfg.max_industry_weight != null ? String(Math.round(cfg.max_industry_weight * 100)) : '',
      );
      setMaxStocksPerInd(cfg.max_stocks_per_industry != null ? String(cfg.max_stocks_per_industry) : '');
      if (cfg.hard_filters) {
        setEnableGuojiutiao(Boolean(cfg.hard_filters.enable_guojiutiao_basic));
        setExcludeStar(Boolean(cfg.hard_filters.exclude_star_market));
        setExcludeChinext(Boolean(cfg.hard_filters.exclude_chinext));
        setExcludeBj(cfg.hard_filters.exclude_bj_market ?? true);
        if (cfg.hard_filters.min_listed_days != null) setMinListedDays(cfg.hard_filters.min_listed_days);
        setMinPeTtm(cfg.hard_filters.min_pe_ttm != null ? String(cfg.hard_filters.min_pe_ttm) : '');
        setMaxPeTtm(cfg.hard_filters.max_pe_ttm != null ? String(cfg.hard_filters.max_pe_ttm) : '');
      }
      if (cfg.timing_overlay?.mode) {
        const tm = cfg.timing_overlay.mode;
        if (
          tm === 'none' ||
          tm === 'thermometer' ||
          tm === 'causal_hmm' ||
          tm === 'vol_rsrs' ||
          tm === 'market_breadth' ||
          tm === 'macro_erp'
        ) {
          setTimingMode(tm);
          setUseRegimeScaler(tm !== 'none');
        } else {
          setTimingMode('thermometer');
          setUseRegimeScaler(true);
        }
      }
    },
    [],
  );

  const handleApplyArchitectDraft = (draft: CopilotStrategyArchitectResponse) => {
    setStrategyId(buildAutoStrategyId('strat_ai'));
    setStrategyName(draft.strategy_name_suggestion);
    setDescription(draft.rationale_markdown.slice(0, 180));
    applyDeclarativeConfigToForm(draft.declarative_config);
    setAiTuningBanner({
      sourceStrategyId: null,
      summary: `已载入 AI 策略架构师草案「${draft.strategy_name_suggestion}」`,
      changes: [
        `排座次因子 ${draft.declarative_config.combine_config.factors.length} 个`,
        `排雷闸门 ${(draft.declarative_config.factor_gates ?? []).length} 个`,
        `持股 Top ${draft.declarative_config.top_n} · ${draft.declarative_config.rebalance_freq} 调仓`,
      ],
    });
    toast.success(`已将 AI 策略架构师草案载入表单（已生成全新策略 ID，请审阅后注册）`);
  };

  useEffect(() => {
    if (!pendingAiTuningDraft) return;
    const { sourceStrategyId, baseConfig, patch, patchSummary } = pendingAiTuningDraft;
    const changes: string[] = [];

    if (baseConfig) {
      applyDeclarativeConfigToForm(baseConfig);
    }

    // Always generate a brand-new revision strategy_id — NEVER overwrite old strategy!
    const prefix = sourceStrategyId ? `${sourceStrategyId.slice(0, 24)}_rev` : 'strat_ai_rev';
    setStrategyId(buildAutoStrategyId(prefix));
    setStrategyName(
      sourceStrategyId ? `${sourceStrategyId} · AI 诊断改版` : 'AI 投委会诊断改版策略',
    );
    if (patchSummary) {
      setDescription(`AI 诊断改版：${patchSummary}`);
    }

    if (patch.top_n != null) {
      setTopN(patch.top_n);
      setBuyRankLimit(patch.top_n);
      setHoldRankLimit(Math.max(patch.top_n, Math.round(patch.top_n * 1.5)));
      changes.push(`目标持股 → ${patch.top_n} 只`);
    }
    if (patch.rebalance_freq) {
      setRebalanceFreq(patch.rebalance_freq);
      changes.push(`调仓频率 → ${patch.rebalance_freq}`);
    }
    if (patch.max_single_weight != null) {
      const pct = Math.round(patch.max_single_weight * 100);
      setMaxSingleWeightPct(pct);
      changes.push(`单股权重上限 → ${pct}%`);
    }
    if (patch.max_industry_weight != null) {
      const pct = Math.round(patch.max_industry_weight * 100);
      setMaxIndustryWeightPct(String(pct));
      changes.push(`单行业权重上限 → ${pct}%`);
    }
    if (patch.enable_guojiutiao_basic != null) {
      setEnableGuojiutiao(patch.enable_guojiutiao_basic);
      changes.push(`新国九条排雷 → ${patch.enable_guojiutiao_basic ? '开启' : '关闭'}`);
    }
    if (patch.timing_overlay_mode) {
      const tm = patch.timing_overlay_mode;
      if (tm === 'none') {
        setTimingMode('none');
        setUseRegimeScaler(false);
      } else {
        setTimingMode(
          tm === 'thermometer' ||
            tm === 'causal_hmm' ||
            tm === 'vol_rsrs' ||
            tm === 'market_breadth' ||
            tm === 'macro_erp'
            ? tm
            : 'thermometer',
        );
        setUseRegimeScaler(true);
      }
      changes.push(`择时外挂 → ${tm}`);
    }
    if (patch.factor_adjustments && patch.factor_adjustments.length > 0) {
      for (const adj of patch.factor_adjustments) {
        if (adj.action === 'flip_direction') {
          setFactorDirOverrides((prev) => ({
            ...prev,
            [adj.factor_id]: (prev[adj.factor_id] ?? 1) === 1 ? -1 : 1,
          }));
          changes.push(`因子 ${adj.factor_id} 翻转方向`);
        } else if (adj.action === 'remove') {
          setSelectedFactorIds((prev) => (prev.length > 1 ? prev.filter((x) => x !== adj.factor_id) : prev));
          changes.push(`移除因子 ${adj.factor_id}`);
        } else if (adj.action === 'move_to_gate') {
          addFactorGate(adj.factor_id, adj.value && adj.value > 0 && adj.value <= 0.5 ? adj.value : 0.2);
          setSelectedFactorIds((prev) => (prev.length > 1 ? prev.filter((x) => x !== adj.factor_id) : prev));
          changes.push(`因子 ${adj.factor_id} 移至排雷闸门`);
        }
      }
    }

    setAiTuningBanner({
      sourceStrategyId,
      summary: patchSummary || '已按投委会 AI 诊断建议预填改版参数（已生成新策略 ID，绝不覆盖旧策略）',
      changes,
    });
    toast.success('已按 AI 诊断建议预填 Tab 3 表单并生成全新改版策略 ID');
    onConsumeAiTuningDraft?.();
  }, [pendingAiTuningDraft, applyDeclarativeConfigToForm, addFactorGate, onConsumeAiTuningDraft]);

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
        factor_gates: factorGates,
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

        {/* Package QF5: Prominent AI Strategy Architect Entry */}
        <button
          type="button"
          className="quant-btn quant-btn-primary quant-btn-block"
          onClick={() => setArchitectDrawerOpen(true)}
          data-testid="quant-open-architect-btn"
          style={{ justifyContent: 'center' }}
        >
          <Wand2 size={13} />
          <span>✨ AI 策略架构师：一句话生成策略草案</span>
        </button>

        {/* Package QF5: Change-Diff Banner when loaded from Tab 4/5 Postmortem or AI Architect */}
        {aiTuningBanner && (
          <div
            className="rounded-lg border p-2.5 text-xs space-y-1.5"
            style={{
              borderColor: 'rgba(99, 102, 241, 0.38)',
              background: 'rgba(99, 102, 241, 0.08)',
            }}
            data-testid="quant-ai-tuning-diff-banner"
          >
            <div className="flex items-center justify-between gap-2">
              <strong style={{ color: '#6366f1' }}>
                ✨ {aiTuningBanner.sourceStrategyId ? `来自 ${aiTuningBanner.sourceStrategyId} 的 AI 改版预填` : 'AI 草案已载入'}
              </strong>
              <button
                type="button"
                className="border-0 bg-transparent p-0 cursor-pointer"
                style={{ color: 'var(--fg-muted)' }}
                onClick={() => setAiTuningBanner(null)}
                aria-label="关闭改版提示"
              >
                <X size={12} />
              </button>
            </div>
            <div style={{ color: 'var(--fg-secondary)' }}>{aiTuningBanner.summary}</div>
            {aiTuningBanner.changes.length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {aiTuningBanner.changes.map((ch, idx) => (
                  <span key={idx} className="quant-badge quant-badge-ok" style={{ fontSize: 10.5 }}>
                    {ch}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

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

          {/* Factor Multi-Select (Ranking Alpha Slot with Role Badges) */}
          <div className="quant-field">
            <div className="flex items-center justify-between gap-2">
              <span>
                <Layers size={12} style={{ display: 'inline', marginRight: 4 }} />
                排座次主攻槽（已选 {selectedFactorIds.length} 个）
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
            {misplacedScreeningFactors.length > 0 && (
              <div
                className="rounded-lg border px-2 py-1.5 text-[11px] flex items-center justify-between gap-2"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.38)',
                  background: 'rgba(245, 158, 11, 0.10)',
                  color: '#d97706',
                }}
                data-testid="quant-misplaced-screening-hint"
              >
                <span>
                  检测到 {misplacedScreeningFactors.length} 个「排雷过滤」因子放入了打分槽，建议移入下方排雷闸门
                </span>
                <button
                  type="button"
                  className="quant-btn"
                  style={{ fontSize: 10.5, padding: '2px 6px', flexShrink: 0 }}
                  onClick={moveScreeningFactorsToGates}
                  data-testid="quant-move-screening-to-gate-btn"
                >
                  一键移至排雷闸门 →
                </button>
              </div>
            )}
            <div className="quant-factor-picker" style={{ maxHeight: 172 }}>
              {factors.map((f) => {
                const active = selectedFactorIds.includes(f.factor_id);
                const inGate = factorGates.some((g) => g.factor_id === f.factor_id);
                const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                const roleMeta = getFactorRoleMeta(f.usage_role);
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
                      title={`${disp.fullLabel} (${f.factor_id}) · 角色：${roleMeta.label} · ${disp.directionHint}`}
                    >
                      <span
                        style={{
                          fontSize: 9.5,
                          marginRight: 3,
                          color: active ? 'inherit' : roleMeta.badgeStyle.fg,
                          fontWeight: 700,
                        }}
                      >
                        [{roleMeta.shortLabel}]
                      </span>
                      {disp.shortName}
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
                        title="点击切换该因子在多因子合成中的买入方向（默认优先采用固化实测方向）"
                        onClick={() => flipFactorDirection(f.factor_id)}
                      >
                        {effDir > 0 ? '↑大' : '↓小'}
                      </button>
                    )}
                    {!inGate && (
                      <button
                        type="button"
                        className="quant-chip-btn"
                        style={{ padding: '2px 4px', fontSize: 9.5, color: '#10b981' }}
                        title="挂入下方 PIT 因子底部淘汰排雷闸门"
                        onClick={() => addFactorGate(f.factor_id, 0.2)}
                        data-testid={`quant-quick-gate-${f.factor_id}`}
                      >
                        +闸门
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Package QF5: Independent Factor Bottom-Tail Screening Gates Slot (factor_gates) */}
          <div
            className="quant-field"
            style={{
              border: '1px solid rgba(16, 185, 129, 0.32)',
              borderRadius: 8,
              padding: '8px 9px',
              background: 'rgba(16, 185, 129, 0.04)',
            }}
            data-testid="quant-factor-gates-section"
          >
            <div className="flex items-center justify-between gap-2">
              <span style={{ fontWeight: 700, fontSize: 12, color: '#10b981', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <Shield size={12} />
                <span>🛡️ 因子底部淘汰排雷闸门（{factorGates.length}）</span>
              </span>
              <span style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>先排雷、后打分 (≤t)</span>
            </div>

            <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
              <select
                className="quant-select"
                style={{ flex: 1, fontSize: 11.5 }}
                value={gateCandidateId}
                onChange={(e) => setGateCandidateId(e.target.value)}
                data-testid="quant-gate-candidate-select"
              >
                <option value="">选择因子挂入排雷闸门（优先推荐排雷过滤类）…</option>
                {factors.map((f) => {
                  const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                  const roleMeta = getFactorRoleMeta(f.usage_role);
                  return (
                    <option key={f.factor_id} value={f.factor_id}>
                      [{roleMeta.shortLabel}] {disp.fullLabel}
                    </option>
                  );
                })}
              </select>
              <button
                type="button"
                className="quant-btn"
                style={{ fontSize: 11.5, padding: '3px 8px' }}
                disabled={!gateCandidateId}
                onClick={() => {
                  if (!gateCandidateId) return;
                  addFactorGate(gateCandidateId, 0.2);
                  setGateCandidateId('');
                }}
                data-testid="quant-add-factor-gate-btn"
              >
                + 挂入
              </button>
            </div>

            {factorGates.length === 0 ? (
              <div style={{ fontSize: 11, color: 'var(--fg-muted)', marginTop: 4 }}>
                尚未挂入因子排雷闸门。可将质量/低负债等因子挂入此处，每期先剔除最差 10%–40% 标的再进入多因子排序。
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
                {factorGates.map((g) => {
                  const f = factors.find((x) => x.factor_id === g.factor_id);
                  const disp = getFactorDisplay(g.factor_id, f?.name, f?.category, f?.direction);
                  return (
                    <div
                      key={g.factor_id}
                      className="rounded-md border px-2 py-1.5 text-[11px]"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        background: 'var(--bg-surface, var(--surface-1))',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                      }}
                      data-testid={`quant-factor-gate-row-${g.factor_id}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <strong>{disp.fullLabel}</strong>
                        <button
                          type="button"
                          className="border-0 bg-transparent p-0 cursor-pointer"
                          style={{ color: 'var(--fg-muted)' }}
                          onClick={() => removeFactorGate(g.factor_id)}
                          aria-label={`移除闸门 ${g.factor_id}`}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          className="quant-select"
                          style={{ fontSize: 11, padding: '2px 5px' }}
                          value={String(g.drop_bottom_pct)}
                          onChange={(e) =>
                            updateFactorGate(g.factor_id, { drop_bottom_pct: Number(e.target.value) })
                          }
                        >
                          <option value="0.1">剔尾 10%</option>
                          <option value="0.2">剔尾 20%</option>
                          <option value="0.3">剔尾 30%</option>
                          <option value="0.4">剔尾 40%</option>
                        </select>
                        <select
                          className="quant-select"
                          style={{ fontSize: 11, padding: '2px 5px' }}
                          value={String(g.direction)}
                          onChange={(e) =>
                            updateFactorGate(g.factor_id, { direction: Number(e.target.value) < 0 ? -1 : 1 })
                          }
                        >
                          <option value="1">+1 剔最小</option>
                          <option value="-1">-1 剔最大</option>
                        </select>
                        <select
                          className="quant-select"
                          style={{ fontSize: 11, padding: '2px 5px' }}
                          value={g.nan_policy}
                          onChange={(e) =>
                            updateFactorGate(g.factor_id, {
                              nan_policy: e.target.value === 'drop' ? 'drop' : 'keep',
                            })
                          }
                        >
                          <option value="keep">缺值保留</option>
                          <option value="drop">缺值剔除</option>
                        </select>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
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
        {(() => {
          const isCuratedStatus = (st: string) => st === 'validated' || st === 'production_paper';
          const curatedCount = strategies.filter((s) => isCuratedStatus(s.status)).length;
          const experimentalCount = strategies.filter((s) => s.status === 'testing' || s.status === 'draft').length;
          const activeCount = strategies.filter((s) => s.status !== 'deprecated').length;
          const archivedCount = strategies.filter((s) => s.status === 'deprecated').length;

          const filteredStrategies = strategies.filter((s) => {
            if (strategyGroupTab === 'curated' && !isCuratedStatus(s.status)) return false;
            if (strategyGroupTab === 'experimental' && s.status !== 'testing' && s.status !== 'draft') return false;
            if (strategyGroupTab === 'active' && s.status === 'deprecated') return false;
            if (strategyGroupTab === 'archived' && s.status !== 'deprecated') return false;
            if (strategyKindFilter !== 'all' && s.strategy_kind !== strategyKindFilter) return false;
            return true;
          });

          const handleRoleChange = async (s: QuantStrategyListItem, role: QuantStrategyRole | '') => {
    try {
      const res = await updateQuantStrategyStatus(s.strategy_id, {
        status: s.status as QuantFactorStatus,
        strategy_role: role,
      });
      setStrategies((prev) =>
        prev.map((item) =>
          item.strategy_id === s.strategy_id
            ? { ...item, source_metadata: res.source_metadata }
            : item,
        ),
      );
      toast.success(`已更新「${s.name}」定位角色`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '更新策略角色失败');
    }
  };

  const handleEditStudyNote = async (s: QuantStrategyListItem) => {
    const current =
      typeof s.source_metadata?.study_note === 'string' ? s.source_metadata.study_note : '';
    const next = window.prompt(`编辑「${s.name}」学习备注（留空清除）：`, current);
    if (next === null) return;
    try {
      const res = await updateQuantStrategyStatus(s.strategy_id, {
        status: s.status as QuantFactorStatus,
        study_note: next.trim(),
      });
      setStrategies((prev) =>
        prev.map((item) =>
          item.strategy_id === s.strategy_id
            ? { ...item, source_metadata: res.source_metadata }
            : item,
        ),
      );
      toast.success('策略学习备注已保存');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '保存学习备注失败');
    }
  };

  const handleStatusChange = async (s: QuantStrategyListItem, targetStatus: QuantFactorStatus) => {
            try {
              const res = await updateQuantStrategyStatus(s.strategy_id, { status: targetStatus });
              const labelMap: Record<QuantFactorStatus, string> = {
                validated: '⭐ 成熟精选',
                production_paper: '实盘模拟',
                testing: '🧪 实验打磨中',
                draft: '草稿',
                deprecated: '🗄️ 已归档',
              };
              toast.success(`策略「${s.name}」已移入 ${labelMap[res.status]}`);
              void loadList();
            } catch (err) {
              toast.error(err instanceof Error ? err.message : '更新策略状态失败');
            }
          };

          const handleDeleteStrategy = async (s: QuantStrategyListItem) => {
            const extra =
              s.strategy_kind === 'multi_pod'
                ? '（将同步清理对应 Multi-Pod 组合记录）'
                : '（将同步清理历史回测运行与磁盘缓存，但永不删防过拟合试错账本）';
            if (!window.confirm(`确认物理删除策略「${s.name}」(${s.strategy_id}) 吗？\n${extra}`)) {
              return;
            }
            try {
              await deleteQuantStrategy(s.strategy_id);
              toast.success(`已删除策略「${s.name}」`);
              if (selectedStrategyId === s.strategy_id) {
                setSelectedStrategyId('');
                setDetail(null);
              }
              setMpSyncTick((t) => t + 1);
              void loadList();
            } catch (err) {
              toast.error(err instanceof Error ? err.message : '删除策略失败');
            }
          };

          const handleJumpToMultipod = (s: QuantStrategyListItem) => {
            const mpId =
              s.multipod_summary?.multipod_id ||
              (typeof s.source_metadata?.multipod_id === 'string' ? s.source_metadata.multipod_id : null) ||
              (s.strategy_id.startsWith('mp_') ? s.strategy_id.slice(3) : null);
            if (mpId) {
              setFocusMultipodId(mpId);
            }
            const el = document.getElementById('quant-multipod-section');
            el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          };

          return (
        <div className="quant-section-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <Cpu size={15} />
              <span>策略版本库（共 {strategies.length} 个 · 成熟精选 {curatedCount} 个）</span>
            </div>
            <div className="quant-toolbar">
              <select
                className="quant-select"
                style={{ width: 132, height: 28, fontSize: 12 }}
                value={strategyKindFilter}
                onChange={(e) => setStrategyKindFilter(e.target.value as typeof strategyKindFilter)}
                data-testid="quant-strategy-kind-filter"
              >
                <option value="all">全部类型</option>
                <option value="declarative">声明式多因子</option>
                <option value="multi_pod">Multi-Pod 组合</option>
                <option value="python_event">Python SDK</option>
              </select>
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

          {/* 4 Lifecycle Curation Group Tabs */}
          <div className="quant-toolbar" style={{ marginBottom: 10, gap: 6, flexWrap: 'wrap' }} data-testid="quant-strategy-group-tabs">
            {(
              [
                { key: 'curated', label: `⭐ 成熟精选 (${curatedCount})` },
                { key: 'experimental', label: `🧪 实验打磨中 (${experimentalCount})` },
                { key: 'active', label: `📦 全部活跃 (${activeCount})` },
                { key: 'archived', label: `🗄️ 已归档 (${archivedCount})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                className={`quant-chip-btn ${strategyGroupTab === tab.key ? 'quant-chip-active' : ''}`}
                onClick={() => setStrategyGroupTab(tab.key)}
                data-testid={`quant-strategy-tab-${tab.key}`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {loading ? (
            <div className="quant-empty">加载策略库中…</div>
          ) : filteredStrategies.length === 0 ? (
            <div className="quant-empty">
              {strategyGroupTab === 'curated'
                ? '成熟精选分组暂无策略。可在「全部活跃」中点击任一已打磨成熟策略或 Multi-Pod 组合的「⭐ 精选」移入此分组。'
                : '当前分组暂无匹配策略。'}
            </div>
          ) : (
            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>策略 ID / 名称</th>
                    <th>版本</th>
                    <th>类型</th>
                    <th>上游因子 / 组合构成</th>
                    <th>分组状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredStrategies.map((s) => {
                    const isCurated = isCuratedStatus(s.status);
                    const isMp = s.strategy_kind === 'multi_pod';
                    const mpKpis = s.multipod_summary?.kpis;
                    const mpRunCount = s.multipod_summary?.run_ids?.length;
                    return (
                    <tr
                      key={s.strategy_id}
                      className={selectedStrategyId === s.strategy_id ? 'quant-row-selected' : ''}
                      onClick={() => setSelectedStrategyId(s.strategy_id)}
                    >
                      <td>
                        <div style={{ fontWeight: 600, display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                          {isCurated && <Star size={12} style={{ color: '#f59e0b', fill: '#f59e0b' }} />}
                          <span>{s.name}</span>
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>{s.strategy_id}</div>
                      </td>
                      <td>
                        <span className="quant-badge quant-badge-ok">{s.active_version || 'v1'}</span>
                      </td>
                      <td>
                        {isMp ? (
                          <span
                            className="quant-badge"
                            style={{ background: 'rgba(99, 102, 241, 0.14)', color: '#6366f1', fontWeight: 600 }}
                          >
                            {s.capabilities?.mode_label || 'Multi-Pod 组合'}
                          </span>
                        ) : s.capabilities?.execution_mode === 'multi_asset_etf' || s.asset_scope === 'cn_etf' ? (
                          <span
                            className="quant-badge"
                            style={{ background: 'rgba(2, 132, 199, 0.14)', color: '#0284c7', fontWeight: 600 }}
                          >
                            {s.capabilities?.mode_label || 'ETF 动量轮动'}
                          </span>
                        ) : (
                          <span style={{ fontSize: 12 }}>
                            {s.capabilities?.mode_label || (s.strategy_kind === 'python_event' ? 'Python SDK' : '声明式')} · {s.source_kind}
                          </span>
                        )}
                      </td>
                      <td>
                        {isMp ? (
                          <div style={{ fontSize: 11.5, display: 'flex', flexDirection: 'column', gap: 2 }}>
                            <div>
                              <span className="quant-chip">{mpRunCount ?? 2} 子策略</span>{' '}
                              <span className="quant-chip">{s.multipod_summary?.allocation_method || 'risk_parity'}</span>
                            </div>
                            {mpKpis && typeof mpKpis.annual_return === 'number' && typeof mpKpis.max_drawdown === 'number' && (
                              <div className="font-mono" style={{ fontSize: 11, color: 'var(--fg-secondary)' }}>
                                年化 {(mpKpis.annual_return * 100).toFixed(2)}% · 夏普{' '}
                                {typeof mpKpis.sharpe === 'number' ? mpKpis.sharpe.toFixed(2) : '—'} · 回撤{' '}
                                {(mpKpis.max_drawdown * 100).toFixed(2)}%
                              </div>
                            )}
                          </div>
                        ) : (
                          <div className="flex flex-wrap gap-1">
                            {s.upstream_factors.map((f) => (
                              <span key={`${f.factor_id}@${f.version}`} className="quant-chip">
                                {getFactorDisplay(f.factor_id).shortName}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td>
                        <div className="flex flex-col gap-1">
                          <span
                            className={`quant-badge ${
                              isCurated
                                ? 'quant-badge-ok'
                                : s.status === 'deprecated'
                                  ? 'quant-badge-neutral'
                                  : 'quant-badge-warn'
                            }`}
                          >
                            {isCurated ? '⭐ 成熟精选' : s.status === 'deprecated' ? '已归档' : '🧪 实验打磨'}
                          </span>
                          <select
                            className="quant-select"
                            style={{ fontSize: 11, padding: '2px 6px', height: 'auto' }}
                            value={
                              typeof s.source_metadata?.strategy_role === 'string'
                                ? s.source_metadata.strategy_role
                                : ''
                            }
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) =>
                              void handleRoleChange(s, e.target.value as QuantStrategyRole | '')
                            }
                            data-testid={`quant-strat-role-select-${s.strategy_id}`}
                          >
                            <option value="">角色：未标注</option>
                            <option value="core">🛡️ 核心压舱石</option>
                            <option value="satellite">🎯 卫星战术</option>
                            <option value="hedge">🧯 熊市防盾</option>
                            <option value="observe">🔍 观察待打磨</option>
                          </select>
                          {typeof s.source_metadata?.study_note === 'string' &&
                            s.source_metadata.study_note.trim() && (
                              <div
                                className="text-[10.5px] truncate max-w-[160px]"
                                style={{ color: 'var(--fg-muted)' }}
                                title={s.source_metadata.study_note}
                                data-testid={`quant-strat-note-preview-${s.strategy_id}`}
                              >
                                📝 {s.source_metadata.study_note}
                              </div>
                            )}
                        </div>
                      </td>
                      <td>
                        <div className="quant-toolbar" style={{ flexWrap: 'wrap', gap: 4 }}>
                          <button
                            type="button"
                            className="quant-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleEditStudyNote(s);
                            }}
                            data-testid={`quant-strat-note-btn-${s.strategy_id}`}
                            title="编辑策略复盘/学习备注"
                          >
                            <span>📝 备注</span>
                          </button>
                          <button
                            type="button"
                            className="quant-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleStatusChange(s, isCurated ? 'testing' : 'validated');
                            }}
                            data-testid={`quant-curate-strategy-${s.strategy_id}`}
                            title={isCurated ? '移回「实验打磨中」分组' : '晋升至「⭐ 成熟精选」分组（Tab 4 置顶）'}
                          >
                            <Star size={12} style={isCurated ? { color: '#f59e0b', fill: '#f59e0b' } : undefined} />
                            <span>{isCurated ? '退回实验' : '移入精选'}</span>
                          </button>
                          {isMp ? (
                            <>
                              <button
                                type="button"
                                className="quant-btn quant-btn-primary"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onSendToBacktest(s.strategy_id);
                                }}
                                data-testid={`quant-send-backtest-${s.strategy_id}`}
                                title="送入 Tab 4 回测实验室：支持与单策略/基准同屏叠加对比、调减仓阈值与切区间重测"
                              >
                                <Play size={12} />
                                <span>去回测</span>
                              </button>
                              <button
                                type="button"
                                className="quant-btn"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleJumpToMultipod(s);
                                }}
                                data-testid={`quant-view-multipod-${s.strategy_id}`}
                              >
                                <Layers size={12} />
                                <span>查看组合</span>
                              </button>
                            </>
                          ) : (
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
                          )}
                          {s.status !== 'deprecated' && (
                            <button
                              type="button"
                              className="quant-btn"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleStatusChange(s, 'deprecated');
                              }}
                              title="移入「已归档」分组"
                            >
                              <Archive size={12} />
                            </button>
                          )}
                          <button
                            type="button"
                            className="quant-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleDeleteStrategy(s);
                            }}
                            data-testid={`quant-delete-strategy-${s.strategy_id}`}
                            style={{ color: 'var(--color-danger, #ef4444)' }}
                            title="物理删除策略与回测缓存（活跃模拟盘占用时自动拦截）"
                          >
                            <Trash2 size={12} />
                          </button>
                        </div>
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
          );
        })()}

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
                    {detail.versions[0] && detail.strategy_kind !== 'multi_pod' && (
                      <div style={{ fontSize: 11, color: 'var(--fg-muted)', marginTop: 4 }}>
                        宇宙 {detail.versions[0].config.universe_id} · {detail.versions[0].config.rebalance_freq} · Rank Buffer{' '}
                        {detail.versions[0].config.buy_rank_limit}/{detail.versions[0].config.hold_rank_limit} ·{' '}
                        {detail.versions[0].config.weighting_method} · 温度计缩放{' '}
                        {detail.versions[0].config.use_regime_scaler ? '开' : '关'}
                      </div>
                    )}
                    {detail.strategy_kind === 'multi_pod' && detail.description && (
                      <div style={{ fontSize: 11, color: 'var(--fg-muted)', marginTop: 4 }}>
                        {detail.description}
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

        <div id="quant-multipod-section">
          <MultiPodPanel
            refreshTick={refreshTick + mpSyncTick}
            focusMultipodId={focusMultipodId}
            onComposed={() => void loadList()}
            onDeleted={() => void loadList()}
            onSendToBacktest={onSendToBacktest}
          />
        </div>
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

      <CopilotStrategyArchitectDrawer
        open={architectDrawerOpen}
        onClose={() => setArchitectDrawerOpen(false)}
        universes={universes}
        onApplyDraft={handleApplyArchitectDraft}
      />
    </div>
  );
}
