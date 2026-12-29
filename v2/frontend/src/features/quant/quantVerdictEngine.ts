import type {
  QuantBacktestRunItem,
  QuantBarraAttributionResponse,
  QuantBrinsonResponse,
  QuantCapacityResponse,
  QuantCpcvResponse,
  QuantFactorListItem,
  QuantFactorOrthogonalityResponse,
  QuantPaperPortfolioDetail,
  QuantParamSweepResponse,
  QuantSingleFactorDiagnosticResponse,
  QuantSingleFactorEvalResponse,
  QuantTournamentRow,
  QuantTrialLedgerResponse,
  SampleAdequacyDetail,
} from '../../api/quant';

export type MetricHealthLevel = 'good' | 'warn' | 'bad' | 'neutral';
export type OverallVerdictLevel = 'usable' | 'caution' | 'reject' | 'insufficient';

export interface MetricBenchmarkEval {
  key: string;
  label: string;
  formattedValue: string;
  level: MetricHealthLevel;
  referenceRange: string;
  plainHint: string;
  reason?: string;
}

export type BacktestEvalTrack = 'auto' | 'core' | 'satellite';

export interface QuantVerdictReport {
  scope: 'single_factor' | 'backtest' | 'attribution_overfit' | 'paper_trading';
  level: OverallVerdictLevel;
  badgeText: string;
  headline: string;
  actionAdvice: string;
  sampleCappedByAdr19: boolean;
  resolvedEvalTrack?: 'core' | 'satellite';
  fullPeriodRiskBanner?: string | null;
  highlights: string[];
  warnings: string[];
  metrics: Record<string, MetricBenchmarkEval>;
}

const STYLE_LABELS: Record<string, string> = {
  size: '市值(Size)',
  beta: '贝塔(Beta)',
  momentum: '动量(Momentum)',
  volatility: '波动(Volatility)',
  resvol: '残差波动(ResVol)',
  value: '估值(Value)',
  value_bp: '估值(BP)',
  liquidity: '流动性(Liquidity)',
  quality: '质量(Quality)',
  earnings_yield: '盈利收益(EY)',
  growth: '成长(Growth)',
};

function isNum(v: number | null | undefined): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  return isNum(v) ? v.toFixed(digits) : '缺失/待计算';
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  return isNum(v) ? `${(v * 100).toFixed(digits)}%` : '缺失/待计算';
}

function fmtSignedPct(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return '缺失/待计算';
  const pct = v * 100;
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(digits)}%`;
}

function fmtYuanCompact(v: number | null | undefined): string {
  if (!isNum(v)) return '缺失/待计算';
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${(v / 1e4).toFixed(0)} 万`;
  return `${v.toFixed(0)} 元`;
}

function isShortSampleAdr19(
  tradingDays: number | null | undefined,
  sampleAdequacy?: SampleAdequacyDetail | string | null,
): boolean {
  if (typeof sampleAdequacy === 'object' && sampleAdequacy) {
    if (sampleAdequacy.level === 'short_sample_prototype') return true;
    if (isNum(sampleAdequacy.trading_days) && sampleAdequacy.trading_days < 250) return true;
  } else if (typeof sampleAdequacy === 'string' && sampleAdequacy === 'short_sample_prototype') {
    return true;
  }
  return isNum(tradingDays) && tradingDays > 0 && tradingDays < 250;
}

function badgeForLevel(level: OverallVerdictLevel): string {
  if (level === 'usable') return '建议可用';
  if (level === 'caution') return '谨慎观察';
  if (level === 'reject') return '暂不建议';
  return '数据不足';
}

// ---------------------------------------------------------------------------
// 3.1 Tab 2: Single Factor + 183-dim Orthogonality Mirror
// ---------------------------------------------------------------------------

export function evaluateSingleFactorVerdict(
  evalData: QuantSingleFactorEvalResponse,
  orthoData?: QuantFactorOrthogonalityResponse | null,
  factorMeta?: {
    category?: string | null;
    compute_mode?: string | null;
    source_kind?: string | null;
  } | null,
): QuantVerdictReport {
  const fidLower = (evalData.factor_id || '').toLowerCase();
  const isTraditionalBaseline =
    fidLower.startsWith('style_') ||
    fidLower.startsWith('classic_') ||
    factorMeta?.category === 'style_barra' ||
    factorMeta?.compute_mode === 'qdc_native' ||
    factorMeta?.source_kind === 'paid_vendor';

  const ic = evalData.ic_summary;
  const mono = evalData.quantiles?.monotonicity;
  const topTurn = evalData.quantiles?.turnover?.top_mean;
  const cost20 =
    (evalData.quantiles?.cost_decay ?? []).find((c) => Math.abs(c.cost_bps - 20) < 0.01) ??
    (evalData.quantiles?.cost_decay ?? [])[0] ??
    null;

  const absRankIc = isNum(ic?.rank_ic_mean) ? Math.abs(ic.rank_ic_mean) : null;
  const absRankIcir = isNum(ic?.rank_icir) ? Math.abs(ic.rank_icir) : null;
  const absNwT = isNum(ic?.rank_ic_nw_t) ? Math.abs(ic.rank_ic_nw_t) : null;
  const winRate = isNum(ic?.rank_ic_win_rate) ? ic.rank_ic_win_rate : null;
  const effectiveWinRate = winRate != null ? Math.max(winRate, 1 - winRate) : null;
  const monoScore = isNum(mono?.score) ? mono.score : null;
  const strictMono = Boolean(mono?.is_strictly_monotonic);
  const ls20Ann = isNum(cost20?.ls_annualized_return) ? cost20.ls_annualized_return : null;
  const orthoReady = Boolean(orthoData && orthoData.status === 'ready');
  const retention =
    orthoReady && isNum(orthoData?.ic_comparison?.ic_retention_ratio)
      ? orthoData!.ic_comparison!.ic_retention_ratio
      : null;
  const meanOlsR2 = orthoReady && isNum(orthoData?.mean_ols_r2) ? orthoData!.mean_ols_r2 : null;

  const metrics: Record<string, MetricBenchmarkEval> = {};

  // 1. |RankIC|
  metrics.rank_ic_mean = {
    key: 'rank_ic_mean',
    label: 'RankIC 均值',
    formattedValue: fmtNum(ic?.rank_ic_mean, 4),
    level:
      absRankIc == null
        ? 'neutral'
        : absRankIc >= 0.03
          ? 'good'
          : absRankIc >= 0.015
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 0.030 达标 · 0.015~0.030 观察',
    plainHint: '因子排位与未来收益的平均相关强度（绝对值越大预测力越强）',
    reason:
      absRankIc == null
        ? undefined
        : absRankIc >= 0.03
          ? '横截面选股信号强度达到实战门槛'
          : absRankIc < 0.015
            ? '信号偏弱，易被交易摩擦吞噬'
            : '处于临界观察区间，宜配合其他正交因子复合使用',
  };

  // 2. |RankICIR|
  metrics.rank_icir = {
    key: 'rank_icir',
    label: 'RankICIR（稳定性）',
    formattedValue: fmtNum(ic?.rank_icir, 3),
    level:
      absRankIcir == null
        ? 'neutral'
        : absRankIcir >= 0.5
          ? 'good'
          : absRankIcir >= 0.25
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 0.50 达标 · 0.25~0.50 观察',
    plainHint: '预测力均值 ÷ 波动率，越高说明信号越稳定、不靠单段运气',
    reason:
      absRankIcir == null
        ? undefined
        : absRankIcir >= 0.5
          ? '时序稳定性良好'
          : absRankIcir < 0.25
            ? 'IC 波动过大，稳定性不足'
            : '稳定性中等，建议结合市场状态切片复核',
  };

  // 3. |NW-t|
  metrics.rank_ic_nw_t = {
    key: 'rank_ic_nw_t',
    label: 'Newey-West t 值',
    formattedValue: fmtNum(ic?.rank_ic_nw_t, 2),
    level:
      absNwT == null
        ? 'neutral'
        : absNwT >= 2.5
          ? 'good'
          : absNwT >= 1.96
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 2.50 强显著 · 1.96~2.50 临界',
    plainHint: '扣除自相关后的统计显著性（≥ 1.96 代表 95% 置信度非随机噪声）',
    reason:
      absNwT == null
        ? undefined
        : absNwT >= 2.5
          ? '统计显著性充分'
          : absNwT < 1.96
            ? '未通过 95% 统计显著性检验（|t| < 1.96）'
            : '勉强过 95% 门槛，建议拉长样本期复验',
  };

  // 4. IC Win Rate
  metrics.rank_ic_win_rate = {
    key: 'rank_ic_win_rate',
    label: 'IC 方向胜率',
    formattedValue: fmtPct(winRate, 1),
    level:
      effectiveWinRate == null
        ? 'neutral'
        : effectiveWinRate >= 0.55
          ? 'good'
          : effectiveWinRate >= 0.52
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 55%（或反向 ≤ 45%）达标 · 52%~55% 观察',
    plainHint: '因子方向猜对的交易日占比（正向越高或反向越低越好）',
  };

  // 5. Monotonicity
  metrics.monotonicity = {
    key: 'monotonicity',
    label: '分层单调性',
    formattedValue: monoScore != null ? `${fmtNum(monoScore, 2)}${strictMono ? ' (严格)' : ''}` : '缺失/待计算',
    level:
      monoScore == null
        ? 'neutral'
        : monoScore >= 0.8 && strictMono
          ? 'good'
          : monoScore >= 0.5
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 0.80 且严格单调 达标 · 0.50~0.80 观察',
    plainHint: '排名前后各组收益是否按阶梯顺滑拉开，避免中间组乱序',
  };

  // 6. 20bps LS annualized return
  metrics.ls_20bps_ann = {
    key: 'ls_20bps_ann',
    label: '扣 20bps 费后多空年化',
    formattedValue: fmtSignedPct(ls20Ann, 1),
    level:
      ls20Ann == null
        ? 'neutral'
        : ls20Ann > 0.05
          ? 'good'
          : ls20Ann > 0
            ? 'warn'
            : 'bad',
    referenceRange: '> +5.0% 达标 · 0%~5% 观察 · ≤ 0% 警报',
    plainHint: '扣除双边千二摩擦成本后多空组合是否仍具可观年化收益',
    reason:
      ls20Ann != null && ls20Ann <= 0
        ? '扣除 20bps 成本后多空年化已转负，摩擦成本吞噬严重'
        : undefined,
  };

  // 7. Top turnover
  metrics.top_turnover = {
    key: 'top_turnover',
    label: '多头日均换手率',
    formattedValue: fmtPct(topTurn, 1),
    level:
      !isNum(topTurn)
        ? 'neutral'
        : topTurn <= 0.25
          ? 'good'
          : topTurn <= 0.45
            ? 'warn'
            : 'bad',
    referenceRange: '≤ 25% 达标 · 25%~45% 观察 · > 45% 偏高',
    plainHint: 'Top 组每日换手占比，过高会在实盘大幅放大滑点与印花税',
  };

  // 8. 183-dim Ortho Retention
  metrics.ortho_retention = {
    key: 'ortho_retention',
    label: '183 维正交残差留存',
    formattedValue: fmtPct(retention, 1),
    level:
      retention == null || isTraditionalBaseline
        ? 'neutral'
        : retention >= 0.5
          ? 'good'
          : retention >= 0.25
            ? 'warn'
            : 'bad',
    referenceRange: isTraditionalBaseline
      ? '传统基准/风格因子（豁免换皮红牌，仅供共线性参考）'
      : '≥ 50% 独立增量 · 25%~50% 观察 · < 25% 疑似换皮',
    plainHint: isTraditionalBaseline
      ? '本因子本身属于传统风格/基准因子，与 183 维传统库高重合属正常现象，结果仅用于多因子合成排共线性'
      : '剥离 183 维传统因子中最像的 Top 3 后，剩余纯增量 IC 的留存比例',
    reason: isTraditionalBaseline
      ? '传统基础/风格因子豁免换皮红牌判定'
      : undefined,
  };

  // 9. 183-dim OLS R2
  metrics.ortho_ols_r2 = {
    key: 'ortho_ols_r2',
    label: 'Top 3 传统因子解释 R²',
    formattedValue: fmtPct(meanOlsR2, 1),
    level:
      meanOlsR2 == null || isTraditionalBaseline
        ? 'neutral'
        : meanOlsR2 <= 0.3
          ? 'good'
          : meanOlsR2 <= 0.6
            ? 'warn'
            : 'bad',
    referenceRange: isTraditionalBaseline
      ? '传统基准/风格因子（豁免换皮红牌，仅供共线性参考）'
      : '≤ 30% 低重叠 · 30%~60% 中等 · > 60% 高度雷同',
    plainHint: isTraditionalBaseline
      ? '高 R² 仅表明其归属于对应传统风格族，用于提醒多因子合成时避免重复叠加同类风格'
      : 'R² 过高说明当前因子大部分截面方差可由传统因子线性拼出',
    reason: isTraditionalBaseline
      ? '传统基础/风格因子豁免换皮红牌判定'
      : undefined,
  };

  const highlights: string[] = [];
  const warnings: string[] = [];

  if (absRankIc != null && absRankIc >= 0.03) {
    highlights.push(`|RankIC| = ${absRankIc.toFixed(4)}（≥ 0.03），横截面预测信号较强`);
  }
  if (absRankIcir != null && absRankIcir >= 0.5) {
    highlights.push(`|RankICIR| = ${absRankIcir.toFixed(3)}（≥ 0.50），时序稳定性优秀`);
  }
  if (absNwT != null && absNwT >= 2.5) {
    highlights.push(`Newey-West |t| = ${absNwT.toFixed(2)}（≥ 2.50），统计显著性充分`);
  }
  if (monoScore != null && monoScore >= 0.8 && strictMono) {
    highlights.push(`分层单调性 ${monoScore.toFixed(2)} 且严格单调，头部与尾部收益区分清晰`);
  }
  if (ls20Ann != null && ls20Ann > 0.05) {
    highlights.push(`扣 20bps 费后多空年化 ${fmtSignedPct(ls20Ann, 1)}，能覆盖常见双边摩擦`);
  }
  if (!isTraditionalBaseline && retention != null && retention >= 0.5) {
    highlights.push(`183 维正交剥离后仍留存 ${fmtPct(retention, 1)} 独立 Alpha 增量`);
  }
  if (isTraditionalBaseline && orthoReady) {
    highlights.push(
      `传统基础/风格因子（已豁免换皮红牌，183 维 OLS R² ${fmtPct(meanOlsR2, 1)} 仅作多因子共线性参考）`,
    );
  }

  const isReverseFactor = isNum(ic?.rank_ic_mean) && ic.rank_ic_mean < -0.02;
  if (isReverseFactor) {
    warnings.push(
      `显著反向因子（RankIC = ${ic.rank_ic_mean!.toFixed(4)}）：加入策略组合时请务必将因子方向设为 -1`,
    );
  }

  const isSkinSwapRed =
    !isTraditionalBaseline &&
    orthoReady &&
    retention != null &&
    retention < 0.25 &&
    meanOlsR2 != null &&
    meanOlsR2 > 0.6;
  if (isSkinSwapRed) {
    warnings.push(
      `183 维照妖镜命中疑似换皮：Top 3 传统因子 OLS R² 达 ${fmtPct(meanOlsR2, 1)} 且剥离后残差留存仅 ${fmtPct(retention, 1)}`,
    );
  } else if (!isTraditionalBaseline && orthoReady && retention != null && retention < 0.5) {
    warnings.push(
      `与传统因子存在一定共线性（残差留存 ${fmtPct(retention, 1)}），建议在策略组合层开启对称正交`,
    );
  }

  if (absRankIc != null && absRankIc < 0.015) {
    warnings.push(`|RankIC| = ${absRankIc.toFixed(4)} < 0.015，预测强度偏弱`);
  }
  if (absRankIcir != null && absRankIcir < 0.25) {
    warnings.push(`|RankICIR| = ${absRankIcir.toFixed(3)} < 0.25，信号波动过大`);
  }
  if (absNwT != null && absNwT < 1.96) {
    warnings.push(`Newey-West |t| = ${absNwT.toFixed(2)} < 1.96，未达 95% 统计显著性`);
  }
  if (ls20Ann != null && ls20Ann <= 0) {
    warnings.push(`扣 20bps 成本后多空年化 ${fmtSignedPct(ls20Ann, 1)} ≤ 0%，不具净收益覆盖力`);
  }
  if (isNum(topTurn) && topTurn > 0.45) {
    warnings.push(`多头日均换手率 ${fmtPct(topTurn, 1)} 偏高，构建策略时建议提高持仓缓冲 Rank Buffer`);
  }

  const shortSample = isShortSampleAdr19(evalData.trading_days, evalData.sample_adequacy_detail ?? evalData.sample_adequacy);
  let sampleCappedByAdr19 = false;
  let level: OverallVerdictLevel;

  const hasCoreMetrics = absRankIc != null || absRankIcir != null || absNwT != null;
  if (!hasCoreMetrics) {
    level = 'insufficient';
  } else {
    const rejectHit =
      (absRankIc != null && absRankIc < 0.015) ||
      (absRankIcir != null && absRankIcir < 0.25) ||
      (absNwT != null && absNwT < 1.96) ||
      (ls20Ann != null && ls20Ann <= 0) ||
      isSkinSwapRed;

    const usableHit =
      absRankIc != null &&
      absRankIc >= 0.03 &&
      absRankIcir != null &&
      absRankIcir >= 0.5 &&
      absNwT != null &&
      absNwT >= 2.5 &&
      (monoScore == null || monoScore >= 0.6) &&
      !isSkinSwapRed;

    if (rejectHit) {
      level = 'reject';
    } else if (usableHit) {
      if (shortSample) {
        level = 'caution';
        sampleCappedByAdr19 = true;
        warnings.unshift(
          `ADR-19 短样本封顶：当前仅 ${evalData.trading_days} 个交易日（< 250 日），即使指标达标也最高仅给「谨慎观察」原型结论`,
        );
      } else {
        level = 'usable';
      }
    } else {
      level = 'caution';
      if (shortSample) {
        sampleCappedByAdr19 = true;
        warnings.push(`当前样本仅 ${evalData.trading_days} 个交易日（< 250 日），跨周期稳健性尚待验证`);
      }
    }
  }

  let headline: string;
  let actionAdvice: string;
  if (level === 'insufficient') {
    headline = '核心 IC / 统计检验指标缺失，暂无法给出可靠性判定。';
    actionAdvice = '请检查所选股票池与日期区间是否覆盖足够有效样本后重新运行检验。';
  } else if (level === 'usable') {
    headline = isTraditionalBaseline
      ? '传统基础/风格因子信号强度、稳定性与统计显著性均达实战门槛（已豁免换皮拦截），适合作为基础风格纳入策略池。'
      : `因子信号强度、稳定性与统计显著性均达 A 股实战门槛${orthoReady ? '且通过 183 维防换皮核验' : ''}，建议纳入多因子策略池。`;
    actionAdvice = isReverseFactor
      ? '可将本因子加入策略候选篮，注意在策略配置中把因子方向设为 -1（反向做多低值组），随后进入回测与防过拟合体检。'
      : '可将本因子加入策略候选篮或直接构建策略，进一步通过高保真 A 股事件回测与 CPCV 样本外检验。';
  } else if (level === 'reject') {
    headline = isSkinSwapRed
      ? '疑似传统因子换皮（高 OLS R² 且正交残差留存过低），暂不建议直接入池。'
      : '核心预测力、统计显著性或费后收益未过门槛，暂不建议直接用于实盘策略。';
    actionAdvice = isSkinSwapRed
      ? '建议保留正交剥离后的残差思路或换用 Serendipity 独门基本面/资金/图谱增量特征重新构造因子。'
      : '建议调整持有期（Horizon）、加强行业/市值中性化预处理，或尝试与其他互补信号组合后再测。';
  } else {
    headline = sampleCappedByAdr19
      ? `因子在近 ${evalData.trading_days} 日表现亮眼，但受 ADR-19 短样本门禁约束（< 250 日），暂列为「原型观察」。`
      : '因子具备一定选股信号，但部分指标处于临界区间，建议谨慎观察或复合增强后使用。';
    actionAdvice = sampleCappedByAdr19
      ? '建议补齐 250+ 交易日历史 PIT 面板复验跨牛熊表现；当前可先加入策略候选篮做原型探索。'
      : isReverseFactor
        ? '建议将该反向因子（方向 -1）与正交度高的新因子复合，或调大 Rank Buffer 压低换手后再进回测。'
        : '建议开启行业+市值中性化或与互补因子组合后，送入 Tab 4 高保真回测观察扣费后真实超额。';
  }

  return {
    scope: 'single_factor',
    level,
    badgeText: badgeForLevel(level),
    headline,
    actionAdvice,
    sampleCappedByAdr19,
    highlights,
    warnings,
    metrics,
  };
}

// ---------------------------------------------------------------------------
// 3.2 Tab 4: Backtest Lab
// ---------------------------------------------------------------------------

export function evaluateBacktestVerdict(
  run: QuantBacktestRunItem,
  opts?: {
    trialLedger?: QuantTrialLedgerResponse | null;
    capacity?: QuantCapacityResponse | null;
    blockedTotal?: number | null;
    strategyProfile?: 'auto' | 'index_enhancement' | 'absolute_return' | 'multi_asset';
    evalTrack?: BacktestEvalTrack;
  },
): QuantVerdictReport {
  const kpis = run.kpis;
  const rawProfile = opts?.strategyProfile ?? kpis?.strategy_profile ?? 'auto';
  const rawTrack: BacktestEvalTrack = opts?.evalTrack ?? 'auto';
  const annExcess = isNum(kpis?.annual_excess_return) ? kpis.annual_excess_return : null;
  const sharpe = isNum(kpis?.sharpe_annual) ? kpis.sharpe_annual : null;
  const ir = isNum(kpis?.information_ratio) ? kpis.information_ratio : null;
  const maxDdAbs = isNum(kpis?.max_drawdown) ? Math.abs(kpis.max_drawdown) : null;
  const excMaxDdAbs = isNum(kpis?.excess_max_drawdown) ? Math.abs(kpis.excess_max_drawdown) : null;
  const calmar = isNum(kpis?.calmar_ratio) ? kpis.calmar_ratio : null;
  const annTurn = isNum(kpis?.annual_turnover) ? kpis.annual_turnover : null;

  // Adaptive Eval v2 blocks (AE2)
  const bc = kpis?.benchmark_comparison;
  const es = kpis?.era_slices;
  const sp = kpis?.scenario_portrait;
  const pc = kpis?.portfolio_complementarity;
  const ddRatio = isNum(bc?.drawdown_ratio) ? bc!.drawdown_ratio! : null;
  const sharpeDelta = isNum(bc?.sharpe_delta) ? bc!.sharpe_delta! : null;
  const posYearRatio = isNum(bc?.positive_year_ratio) ? bc!.positive_year_ratio! : null;
  const yearlyExcessWinRate = isNum(kpis?.yearly_excess_win_rate) ? kpis.yearly_excess_win_rate! : null;
  const modernEra = es?.modern_era_2019_plus ?? null;
  const fullStress = es?.full_period_stress ?? null;
  const modSharpeDelta = isNum(modernEra?.sharpe_delta) ? modernEra!.sharpe_delta! : null;
  const modAnnExcess = isNum(modernEra?.annual_excess_return) ? modernEra!.annual_excess_return! : null;
  const modDdRatio = isNum(modernEra?.drawdown_ratio) ? modernEra!.drawdown_ratio! : null;
  const modDdAbs = isNum(modernEra?.max_drawdown) ? Math.abs(modernEra!.max_drawdown!) : null;
  const modPosYr = isNum(modernEra?.positive_year_ratio) ? modernEra!.positive_year_ratio! : null;
  const modSharpe = isNum(modernEra?.sharpe) ? modernEra!.sharpe! : null;

  const resolvedTrack: 'core' | 'satellite' =
    rawTrack === 'auto'
      ? sp?.suggested_role === 'satellite'
        ? 'satellite'
        : 'core'
      : rawTrack;

  // Dual-track blocked rate: prefer market_blocked_rate (excludes cash-tail / lot-size rounding)
  const bb = kpis?.blocked_breakdown;
  const sizingBlockedCount = bb && isNum(bb.sizing_blocked_count) ? bb.sizing_blocked_count : 0;
  const dedupRetryRows = bb && isNum(bb.deduplicated_retry_rows) ? bb.deduplicated_retry_rows : 0;
  let blockedRate: number | null = null;
  if (bb && isNum(bb.market_blocked_rate)) {
    blockedRate = bb.market_blocked_rate;
  } else {
    const blockedCount = isNum(opts?.blockedTotal)
      ? opts!.blockedTotal!
      : isNum(kpis?.blocked_order_count)
        ? kpis.blocked_order_count
        : null;
    const totalTrades = isNum(kpis?.total_trades) ? kpis.total_trades : null;
    blockedRate =
      blockedCount != null && totalTrades != null && totalTrades + blockedCount > 0
        ? blockedCount / (totalTrades + blockedCount)
        : blockedCount != null && totalTrades != null && totalTrades > 0
          ? blockedCount / totalTrades
          : null;
  }

  const isMultiAssetPod =
    kpis?.pod_track_type === 'multi_pod' ||
    kpis?.pod_track_type === 'multi_asset_etf' ||
    kpis?.pod_track_type === 'multi_asset_cb' ||
    kpis?.pod_track_type === 'futures_hedge' ||
    run.universe_id === 'MULTI_POD';

  const effectiveProfile: 'index_enhancement' | 'absolute_return' | 'multi_asset' =
    rawProfile === 'auto'
      ? isMultiAssetPod
        ? 'multi_asset'
        : annExcess != null && ir != null && annExcess >= 0.04 && ir >= 0.5
          ? 'index_enhancement'
          : 'absolute_return'
      : rawProfile;

  const profileLabel =
    effectiveProfile === 'index_enhancement'
      ? '指数增强标尺'
      : effectiveProfile === 'multi_asset'
        ? '多资产轮动标尺'
        : '绝对收益标尺';

  // Prefer dynamically recomputed trialLedger DSR (empirical dispersion) over stale snapshot trial_audit
  const dsrProb = isNum(opts?.trialLedger?.latest_dsr_probability)
    ? opts!.trialLedger!.latest_dsr_probability
    : isNum(kpis?.trial_audit?.dsr_probability)
      ? kpis.trial_audit!.dsr_probability
      : null;
  const breakevenCap = isNum(opts?.capacity?.breakeven_capacity_yuan)
    ? opts!.capacity!.breakeven_capacity_yuan
    : null;
  const topYearShare = isNum(kpis?.top_year_profit_share) ? kpis.top_year_profit_share : null;
  const oosDecay = isNum(kpis?.is_oos_split?.oos_sharpe_decay_ratio)
    ? kpis.is_oos_split!.oos_sharpe_decay_ratio!
    : null;
  const corruptDivBlocked = isNum(kpis?.data_sanity_audit?.corrupt_dividends_blocked)
    ? kpis.data_sanity_audit!.corrupt_dividends_blocked
    : 0;

  const metrics: Record<string, MetricBenchmarkEval> = {};

  const hasAdaptiveBench = bc?.has_real_benchmark === true;

  metrics.annual_excess_return = {
    key: 'annual_excess_return',
    label: '年化超额收益',
    formattedValue: fmtSignedPct(annExcess, 2),
    level:
      annExcess == null
        ? 'neutral'
        : hasAdaptiveBench
          ? annExcess >= 0.04
            ? 'good'
            : annExcess >= 0.0
              ? 'warn'
              : 'bad'
          : annExcess >= 0.08
            ? 'good'
            : annExcess >= 0.02
              ? 'warn'
              : 'bad',
    referenceRange: hasAdaptiveBench
      ? 'A股实战：≥ +4% 达标 · 0%~+4% 观察 · < 0% 跑输基准'
      : '≥ +8% 达标 · +2%~+8% 观察 · < +2% 偏弱',
    plainHint: '跑赢所选基准指数（如沪深300/中证500）的年化超额幅度',
  };

  const sharpeGood = hasAdaptiveBench ? 0.70 : effectiveProfile === 'multi_asset' ? 1.0 : 1.2;
  const sharpeWarn = hasAdaptiveBench ? 0.45 : effectiveProfile === 'multi_asset' ? 0.5 : 0.6;
  const sharpeAdaptiveGood =
    sharpe != null &&
    (sharpe >= 0.70 ||
      (sharpe >= 0.45 && sharpeDelta != null && sharpeDelta >= 0.35) ||
      (effectiveProfile === 'index_enhancement' && sharpeDelta != null && sharpeDelta >= 0.35));
  const sharpeAdaptiveWarn =
    sharpe != null && (sharpe >= 0.25 || (sharpeDelta != null && sharpeDelta >= 0.15));
  metrics.sharpe_annual = {
    key: 'sharpe_annual',
    label: '年化夏普比率（扣 r_f）',
    formattedValue: fmtNum(sharpe, 2),
    level:
      sharpe == null
        ? 'neutral'
        : hasAdaptiveBench
          ? sharpeAdaptiveGood
            ? 'good'
            : sharpeAdaptiveWarn
              ? 'warn'
              : 'bad'
          : effectiveProfile === 'index_enhancement'
            ? sharpe >= 0.8
              ? 'good'
              : 'warn'
            : sharpe >= sharpeGood
              ? 'good'
              : sharpe >= sharpeWarn
                ? 'warn'
                : 'bad',
    referenceRange: hasAdaptiveBench
      ? 'A股实战：≥ 0.45 且相对基准 Δ≥+0.35 达标（≥ 0.70 优秀）'
      : effectiveProfile === 'index_enhancement'
        ? '指增参考：受大盘贝塔影响，核心看超额与 IR'
        : `≥ ${sharpeGood.toFixed(2)} 达标 · ${sharpeWarn.toFixed(2)}~${sharpeGood.toFixed(2)} 观察 · < ${sharpeWarn.toFixed(2)} 偏低`,
    plainHint: '扣除无风险利率后的风险调整收益，结合同期基准夏普增量综合评估',
  };

  metrics.information_ratio = {
    key: 'information_ratio',
    label: '信息比率（IR）',
    formattedValue: fmtNum(ir, 2),
    level:
      ir == null
        ? 'neutral'
        : hasAdaptiveBench
          ? ir >= 0.45
            ? 'good'
            : ir >= 0.20
              ? 'warn'
              : 'bad'
          : ir >= 0.8
            ? 'good'
            : ir >= 0.4
              ? 'warn'
              : 'bad',
    referenceRange: hasAdaptiveBench
      ? 'A股实战：≥ 0.45 达标 · 0.20~0.45 观察 · < 0.20 偏弱'
      : '≥ 0.80 达标 · 0.40~0.80 观察 · < 0.40 偏弱',
    plainHint: '超额收益 ÷ 跟踪误差，衡量稳定持续跑赢基准的能力',
  };

  const ddGood = hasAdaptiveBench
    ? effectiveProfile === 'index_enhancement'
      ? 0.25
      : 0.20
    : effectiveProfile === 'multi_asset'
      ? 0.12
      : effectiveProfile === 'absolute_return'
        ? 0.15
        : 0.22;
  const ddWarn = hasAdaptiveBench
    ? 0.35
    : effectiveProfile === 'multi_asset'
      ? 0.20
      : effectiveProfile === 'absolute_return'
        ? 0.25
        : 0.35;
  const ddAdaptiveGood =
    maxDdAbs != null &&
    ((ddRatio != null && ddRatio <= (effectiveProfile === 'index_enhancement' ? 0.85 : 0.65)) ||
      maxDdAbs <= ddGood);
  const ddAdaptiveWarn =
    maxDdAbs != null &&
    ((ddRatio != null && ddRatio <= 0.95) || maxDdAbs <= ddWarn);
  metrics.max_drawdown = {
    key: 'max_drawdown',
    label: '最大回撤',
    formattedValue: maxDdAbs != null ? `-${(maxDdAbs * 100).toFixed(2)}%` : '缺失/待计算',
    level:
      maxDdAbs == null
        ? 'neutral'
        : hasAdaptiveBench
          ? ddAdaptiveGood
            ? 'good'
            : ddAdaptiveWarn
              ? 'warn'
              : 'bad'
          : maxDdAbs <= ddGood
            ? 'good'
            : maxDdAbs <= ddWarn
              ? 'warn'
              : 'bad',
    referenceRange: hasAdaptiveBench
      ? `相对基准 ≤ ${effectiveProfile === 'index_enhancement' ? '0.85×' : '0.65×'} 或 ≤ ${(ddGood * 100).toFixed(0)}% 优良 · ≤ 0.95× 观察`
      : `≤ ${(ddGood * 100).toFixed(0)}% 优良 · ${(ddGood * 100).toFixed(0)}%~${(ddWarn * 100).toFixed(0)}% 观察 · > ${(ddWarn * 100).toFixed(0)}% 高风险`,
    plainHint: '历史上从最高点到最低点的最痛跌幅，结合同期基准回撤压降比综合评估',
  };

  if (excMaxDdAbs != null) {
    metrics.excess_max_drawdown = {
      key: 'excess_max_drawdown',
      label: '超额最大回撤',
      formattedValue: `-${(excMaxDdAbs * 100).toFixed(2)}%`,
      level: excMaxDdAbs <= 0.08 ? 'good' : excMaxDdAbs <= 0.15 ? 'warn' : 'bad',
      referenceRange: '≤ 8% 优良 · 8%~15% 观察 · > 15% 超额回撤偏深',
      plainHint: '相对基准净值的最大回撤幅度，指数增强核心风控指标',
    };
  }

  metrics.calmar_ratio = {
    key: 'calmar_ratio',
    label: '卡尔玛比率',
    formattedValue: fmtNum(calmar, 2),
    level: calmar == null ? 'neutral' : calmar >= 0.8 ? 'good' : calmar >= 0.4 ? 'warn' : 'bad',
    referenceRange: '≥ 0.80 达标 · 0.40~0.80 观察 · < 0.40 偏低',
    plainHint: '年化收益 ÷ 最大回撤，直观反映回撤性价比',
  };

  metrics.annual_turnover = {
    key: 'annual_turnover',
    label: '年化双边换手率',
    formattedValue: fmtPct(annTurn, 0),
    level: annTurn == null ? 'neutral' : annTurn <= 6.0 ? 'good' : annTurn <= 12.0 ? 'warn' : 'bad',
    referenceRange: '≤ 600% 达标 · 600%~1200% 观察 · > 1200% 过高',
    plainHint: '全年买卖换手倍数，过高会对实盘滑点与冲击成本极度敏感',
  };

  metrics.blocked_rate = {
    key: 'blocked_rate',
    label: '真实流动性受阻率',
    formattedValue: fmtPct(blockedRate, 1),
    level:
      blockedRate == null
        ? 'neutral'
        : blockedRate <= 0.05
          ? 'good'
          : blockedRate <= 0.15
            ? 'warn'
            : 'bad',
    referenceRange: '≤ 5% 顺畅 · 5%~15% 观察 · > 15% 执行受阻偏高',
    plainHint:
      dedupRetryRows > 0 && sizingBlockedCount > 0
        ? `按事件去重仅计真实流动性受阻（已合并 ${dedupRetryRows} 条同股连续停牌/退市跨日重试单，并剔除 ${sizingBlockedCount} 笔碎股尾款）`
        : dedupRetryRows > 0
          ? `按事件去重仅计真实流动性受阻（已合并 ${dedupRetryRows} 条同股连续停牌/退市跨日重试单）`
          : sizingBlockedCount > 0
            ? `仅计涨跌停/停牌/T+1 真实受阻（已自动剔除 ${sizingBlockedCount} 笔碎股尾款/不足1手）`
            : 'A 股一字板买不进/跌停停牌卖不出的真实流动性损耗占比',
  };

  metrics.dsr_probability = {
    key: 'dsr_probability',
    label: '试参折扣夏普 DSR',
    formattedValue: fmtPct(dsrProb, 1),
    level: dsrProb == null ? 'neutral' : dsrProb >= 0.8 ? 'good' : dsrProb >= 0.5 ? 'warn' : 'bad',
    referenceRange: '≥ 80% 达标 · 50%~80% 观察 · < 50% 过拟合风险',
    plainHint: '考虑同策略族历史试参次数后，真实有效而非运气的概率',
  };

  metrics.breakeven_capacity = {
    key: 'breakeven_capacity',
    label: '盈亏平衡资金容量',
    formattedValue:
      breakevenCap != null
        ? fmtYuanCompact(breakevenCap)
        : isMultiAssetPod
          ? '组合层按子策略考察'
          : fmtYuanCompact(breakevenCap),
    level:
      breakevenCap == null
        ? 'neutral'
        : breakevenCap >= 5e7
          ? 'good'
          : breakevenCap >= 1e7
            ? 'warn'
            : 'bad',
    referenceRange: isMultiAssetPod
      ? 'Multi-Pod / ETF 组合请分别核查各子策略容量'
      : '≥ 5,000万 充裕 · 1,000万~5,000万 观察 · < 1,000万 偏小',
    plainHint: isMultiAssetPod
      ? '组合由底层子策略或 ETF 加权合成，资金容量瓶颈取决于最小容量的单条股票子策略'
      : '考虑市场冲击后策略能容纳的理论资金上限，过小易实盘失真',
  };

  const highlights: string[] = [];
  const warnings: string[] = [];

  highlights.push(`当前评测口径：${profileLabel}${rawProfile === 'auto' ? '（自动匹配）' : ''}`);
  if (annExcess != null && annExcess >= 0.08) {
    highlights.push(`年化超额收益 ${fmtSignedPct(annExcess, 2)}（≥ +8%），相对基准优势明显`);
  }
  if (ir != null && ir >= 0.8) {
    highlights.push(`信息比率 IR = ${ir.toFixed(2)}（≥ 0.80），超额稳定性优良`);
  }
  if (sharpe != null && sharpe >= sharpeGood) {
    highlights.push(`年化夏普 ${sharpe.toFixed(2)}（≥ ${sharpeGood.toFixed(2)}），风险调整收益优秀`);
  }
  if (maxDdAbs != null && maxDdAbs <= ddGood) {
    highlights.push(`最大回撤 -${(maxDdAbs * 100).toFixed(2)}%（≤ ${(ddGood * 100).toFixed(0)}%），回撤控制稳健`);
  }
  if (dsrProb != null && dsrProb >= 0.8) {
    highlights.push(`试参折扣夏普 DSR = ${fmtPct(dsrProb, 1)}（≥ 80%），抗多重检验能力较强`);
  }
  if (breakevenCap != null && breakevenCap >= 5e7) {
    highlights.push(`盈亏平衡资金容量 ${fmtYuanCompact(breakevenCap)}，个人/中小资金冲击极低`);
  }

  const isVectorized = run.engine_type === 'vectorized';
  if (isVectorized) {
    warnings.push(
      '当前为向量化快速粗测（vectorized）：请切换「A 股高保真事件撮合 (event_astock)」复验涨跌停、T+1 与冲击成本后再下结论',
    );
  }
  if (annExcess != null && annExcess <= 0 && effectiveProfile !== 'absolute_return') {
    warnings.push(`年化超额收益 ${fmtSignedPct(annExcess, 2)} ≤ 0%，未能跑赢基准`);
  }
  if (sharpe != null && effectiveProfile !== 'index_enhancement') {
    if (hasAdaptiveBench) {
      if (!sharpeAdaptiveGood && sharpe < 0.45) {
        warnings.push(`年化夏普 ${sharpe.toFixed(2)} < 0.45，风险收益比偏低`);
      }
    } else if (sharpe < 0.5) {
      warnings.push(`年化夏普 ${sharpe.toFixed(2)} < 0.50，风险收益比偏低`);
    }
  }
  if (effectiveProfile === 'index_enhancement' && excMaxDdAbs != null && excMaxDdAbs > 0.20) {
    warnings.push(`超额最大回撤 -${(excMaxDdAbs * 100).toFixed(2)}% > 20%，相对基准阶段性跑输较深`);
  }
  if (maxDdAbs != null && effectiveProfile !== 'index_enhancement') {
    if (hasAdaptiveBench) {
      if (!ddAdaptiveGood && maxDdAbs > ddWarn) {
        warnings.push(`最大回撤 -${(maxDdAbs * 100).toFixed(2)}% 超过 ${(ddWarn * 100).toFixed(0)}% 红线，实盘承受压力极大`);
      } else if (!ddAdaptiveGood && maxDdAbs > ddGood) {
        warnings.push(`最大回撤 -${(maxDdAbs * 100).toFixed(2)}% 偏高，建议启用市场温度计仓位缩放或收紧单票上限`);
      }
    } else if (maxDdAbs > ddWarn) {
      warnings.push(`最大回撤 -${(maxDdAbs * 100).toFixed(2)}% 超过 ${(ddWarn * 100).toFixed(0)}% 红线，实盘承受压力极大`);
    } else if (maxDdAbs > ddGood) {
      warnings.push(`最大回撤 -${(maxDdAbs * 100).toFixed(2)}% 偏高，建议启用市场温度计仓位缩放或收紧单票上限`);
    }
  }
  if (dsrProb != null && dsrProb < 0.5) {
    warnings.push(`DSR = ${fmtPct(dsrProb, 1)} < 50%，历史试参次数过多导致显著过拟合风险`);
  }
  if (annTurn != null && annTurn > 12.0) {
    warnings.push(`年化双边换手 ${fmtPct(annTurn, 0)} 过高，建议增大持仓缓冲 Rank Buffer 或拉长调仓周期`);
  }
  if (blockedRate != null && blockedRate > 0.15) {
    warnings.push(`真实流动性受阻率达 ${fmtPct(blockedRate, 1)}，实盘存在明显涨跌停/停牌成交损耗`);
  }
  if (topYearShare != null && topYearShare > 0.6) {
    warnings.push(
      `单年盈利集中度偏高（最高年份贡献 ${(topYearShare * 100).toFixed(1)}% > 60%），警惕单一行情年份掩盖常态平庸`,
    );
  }
  if (oosDecay != null && oosDecay < 0.5) {
    warnings.push(
      `样本外夏普衰减显著（OOS/IS = ${oosDecay.toFixed(2)} < 0.50），存在过拟合衰减风险`,
    );
  }
  if (corruptDivBlocked > 0) {
    warnings.push(
      `数据健康护栏已自动拦截 ${corruptDivBlocked} 条上游异常分红脏数据，净值未受污染`,
    );
  }

  const tradingDays = kpis?.trading_days ?? run.trading_days;
  const shortSample = isShortSampleAdr19(tradingDays, kpis?.sample_adequacy ?? run.sample_adequacy);
  let sampleCappedByAdr19 = false;
  let level: OverallVerdictLevel;
  let fullPeriodRiskBanner: string | null = null;

  // 4 non-negotiable hard bottom lines (SOP §3.4.1)
  const oosSplit = kpis?.is_oos_split;
  const oosDays = isNum(oosSplit?.oos_days) ? oosSplit!.oos_days : 0;
  const oosSharpe = isNum(oosSplit?.oos_kpis?.sharpe) ? oosSplit!.oos_kpis.sharpe : null;
  const oosExcess = isNum(oosSplit?.oos_kpis?.excess_return) ? oosSplit!.oos_kpis.excess_return : null;

  const hardBlockedReject =
    (blockedRate != null && blockedRate > 0.25) || (annTurn != null && annTurn > 30.0);
  const hardDsrReject = dsrProb != null && dsrProb < 0.35;
  const softDsrCap = dsrProb != null && dsrProb < 0.50;
  const hardOosReject =
    oosDays >= 120 && oosSharpe != null && oosSharpe < -0.2 && oosExcess != null && oosExcess < -0.05;

  if (hardBlockedReject) {
    warnings.unshift('触及不可妥协底线：真实流动性受阻率 > 25% 或年化双边换手 > 3000%，实盘不可落地');
  }
  if (hardDsrReject) {
    warnings.unshift(`触及不可妥协底线：试参折扣夏普 DSR = ${fmtPct(dsrProb, 1)} < 35%，过拟合风险过高`);
  }
  if (hardOosReject) {
    warnings.unshift('触及不可妥协底线：样本外 OOS（≥120日）夏普 < -0.20 且超额 < -5%，实盘外推失效');
  }

  // Relative benchmark highlights
  if (ddRatio != null && ddRatio <= 0.65) {
    highlights.push(`回撤压降比 ${ddRatio.toFixed(2)}×（≤ 0.65×基准），熊市防守远优于同期指数`);
  }
  if (sharpeDelta != null && sharpeDelta >= 0.35) {
    highlights.push(`相对同期基准夏普增量 +${sharpeDelta.toFixed(2)}（≥ +0.35），风险调整超额显著`);
  }
  if (pc?.verdict === 'high_diversifier') {
    highlights.push(`精选组合互补雷达判定「💎 稀缺增厚源」（最高相关 ${fmtNum(pc.max_correlation, 2)}，20% 混仓有效增厚旗舰）`);
  }

  // Mandatory orange full-period stress banner when satellite view has severe full-period DD > 30%
  const fullDdAbsVal = isNum(fullStress?.full_max_drawdown)
    ? Math.abs(fullStress!.full_max_drawdown!)
    : maxDdAbs;
  if (resolvedTrack === 'satellite' && fullDdAbsVal != null && fullDdAbsVal > 0.30) {
    const failNames = (sp?.fail_regime_badges ?? [])
      .slice(0, 3)
      .map((b) => b.label)
      .join(' / ');
    fullPeriodRiskBanner =
      `⚠️ 全周期压力强制披露：本策略全周期最大回撤达 -${(fullDdAbsVal * 100).toFixed(1)}%` +
      (isNum(fullStress?.pre_2019_max_drawdown)
        ? `（2019年前最大回撤 ${(fullStress!.pre_2019_max_drawdown! * 100).toFixed(1)}%）`
        : '') +
      (failNames ? ` · 历史雷区剧本：${failNames}` : '') +
      ' · 仅宜作为低仓位卫星战术腿，严禁充当全天候核心压舱石。';
  }

  if (annExcess == null && sharpe == null && maxDdAbs == null) {
    level = 'insufficient';
  } else if (hardBlockedReject || hardDsrReject || hardOosReject) {
    level = 'reject';
  } else {
    const hasAdaptive = bc?.has_real_benchmark === true;
    let rejectHit = false;
    let usableHit = false;

    if (resolvedTrack === 'satellite' && (modernEra != null || pc?.verdict === 'high_diversifier')) {
      // 🎯 Satellite / Scenario Tactical Track (2019+ modern era + mandatory full-period disclosure)
      const modRetOk =
        (modSharpeDelta != null && modSharpeDelta >= 0.35) ||
        (modAnnExcess != null && modAnnExcess >= 0.05);
      const modDdOk =
        (modDdRatio != null && modDdRatio <= 0.85) ||
        (modDdAbs != null && modDdAbs <= 0.25);
      const modWinOk = modPosYr == null || modPosYr >= 0.65;
      const diversifierPass =
        pc?.verdict === 'high_diversifier' &&
        (modSharpe == null || modSharpe >= 0.25) &&
        (sharpe == null || sharpe >= 0.15);

      const severeModernFail =
        (modSharpe != null && modSharpe < 0.20) ||
        (modDdAbs != null && modDdAbs > 0.45 && (modDdRatio == null || modDdRatio > 1.05)) ||
        (sharpe != null && sharpe < 0.05 && (modSharpeDelta == null || modSharpeDelta < 0.20));

      rejectHit = severeModernFail;
      usableHit = !isVectorized && !softDsrCap && ((modRetOk && modDdOk && modWinOk) || diversifierPass);
    } else if (hasAdaptive) {
      // 🛡️ Core Ballast Track (Full-period adaptive relative-to-benchmark gauges, SOP §3.4.2)
      const ddOk =
        effectiveProfile === 'index_enhancement'
          ? (excMaxDdAbs == null || excMaxDdAbs <= 0.20) && (ddRatio == null || ddRatio <= 0.90)
          : (ddRatio != null && ddRatio <= 0.65) || (maxDdAbs != null && maxDdAbs <= 0.20);
      const retOk =
        effectiveProfile === 'index_enhancement'
          ? annExcess != null && annExcess >= 0.04 && (ir == null || ir >= 0.45)
          : sharpeDelta != null && sharpeDelta >= 0.35 && (sharpe == null || sharpe >= 0.45);
      const concOk = topYearShare == null || topYearShare <= 0.60;
      const winOk =
        (posYearRatio == null || posYearRatio >= 0.60) ||
        (yearlyExcessWinRate != null && yearlyExcessWinRate >= 0.60);

      const severeCoreFail =
        (sharpe != null && sharpe < 0.15 && (sharpeDelta == null || sharpeDelta < 0.10)) ||
        (effectiveProfile === 'index_enhancement' && annExcess != null && annExcess <= 0) ||
        (maxDdAbs != null && maxDdAbs > 0.38 && (ddRatio == null || ddRatio > 0.95));

      rejectHit = severeCoreFail;
      usableHit = !isVectorized && !softDsrCap && ddOk && retOk && concOk && winOk;
    } else {
      // Fallback when benchmark_comparison is unavailable (legacy fixture without real benchmark)
      const dsrReject = softDsrCap;
      if (effectiveProfile === 'index_enhancement') {
        rejectHit =
          (annExcess != null && annExcess <= 0) ||
          (excMaxDdAbs != null && excMaxDdAbs > 0.20) ||
          dsrReject;
        usableHit =
          !isVectorized &&
          annExcess != null &&
          annExcess >= 0.08 &&
          (ir == null || ir >= 0.8) &&
          (excMaxDdAbs == null || excMaxDdAbs <= 0.12) &&
          (dsrProb == null || dsrProb >= 0.8);
      } else if (effectiveProfile === 'multi_asset') {
        rejectHit =
          (sharpe != null && sharpe < 0.3) ||
          (maxDdAbs != null && maxDdAbs > 0.25) ||
          dsrReject;
        usableHit =
          !isVectorized &&
          sharpe != null &&
          sharpe >= 1.0 &&
          maxDdAbs != null &&
          maxDdAbs <= 0.15 &&
          (dsrProb == null || dsrProb >= 0.8);
      } else {
        rejectHit =
          (sharpe != null && sharpe < 0.5) ||
          (maxDdAbs != null && maxDdAbs > 0.30) ||
          dsrReject;
        usableHit =
          !isVectorized &&
          sharpe != null &&
          sharpe >= 1.2 &&
          maxDdAbs != null &&
          maxDdAbs <= 0.18 &&
          (dsrProb == null || dsrProb >= 0.8);
      }
    }

    if (rejectHit) {
      level = 'reject';
    } else if (usableHit) {
      if (shortSample) {
        level = 'caution';
        sampleCappedByAdr19 = true;
        warnings.unshift(
          `ADR-19 短样本封顶：回测仅覆盖 ${tradingDays} 个交易日（< 250 日），最高仅给「谨慎观察」原型评级`,
        );
      } else {
        level = 'usable';
      }
    } else {
      level = 'caution';
      if (shortSample) {
        sampleCappedByAdr19 = true;
        warnings.push(`当前回测仅覆盖 ${tradingDays} 个交易日（< 250 日），建议补齐长周期数据复核`);
      }
    }
  }

  let headline: string;
  let actionAdvice: string;
  let badgeText = badgeForLevel(level);
  if (level === 'insufficient') {
    headline = '回测核心收益与风险指标尚未就绪，暂无法判定。';
    actionAdvice = '请确认策略已成功跑完并选择有效回测记录。';
  } else if (level === 'usable') {
    if (resolvedTrack === 'satellite') {
      badgeText = '✅ 卫星场景可用';
      headline = '🎯 卫星战术视角（2019+ 现代制度窗）相对基准与正年占比达标，可作为低仓位场景增厚腿。';
      actionAdvice = '请结合下方剧本通关单与精选组合互补雷达核验相关性，并严控卫星仓位上限与止损纪律。';
    } else {
      badgeText = '✅ 核心达标';
      headline = '🛡️ 核心压舱石视角（全周期）相对同期基准回撤压降、夏普增量与稳健度全面达标。';
      actionAdvice = '建议送入 Tab 5 执行 CPCV / PBO 防过拟合审计，通过后可晋升核心精选或部署盘后模拟盘。';
    }
  } else if (level === 'reject') {
    headline =
      resolvedTrack === 'satellite'
        ? '🎯 即使在卫星战术（2019+ 现代窗）视角下仍触及底线红牌或现代窗显著失效，暂不建议采用。'
        : '🛡️ 回测触及不可妥协底线或全周期相对基准明显偏弱/回撤失控，暂不建议进入模拟盘。';
    actionAdvice = '建议回到 Tab 2/3 检查因子角色分工与排雷闸门，或切换至剧本库排查弱势行情原因。';
  } else if (isVectorized) {
    headline = '当前仅完成向量化快速粗测（vectorized），结果仅供初筛观察，尚未经过 A 股真实撮合检验。';
    actionAdvice = '请在左侧将引擎切换为「A 股高保真事件撮合 (event_astock)」重跑，核验涨跌停与 T+1 约束。';
  } else if (sampleCappedByAdr19) {
    headline = `回测在近 ${tradingDays} 日表现良好，但受 ADR-19 短样本门禁封顶（< 250 日），当前仅作原型观察。`;
    actionAdvice = '可先送入 Tab 5 查看行业/风格归因结构，并择机补全更长历史年度 PIT 面板做跨周期复验。';
  } else {
    headline =
      resolvedTrack === 'satellite'
        ? '🎯 卫星战术视角下具一定场景特点，但现代窗收益/回撤或互补度仍有临界项，建议结合剧本通关单细查。'
        : '🛡️ 全周期核心压舱石视角存在临界项（可切换「🎯 卫星战术」查看 2019+ 现代窗表现或查剧本通关单）。';
    actionAdvice = '建议查看下方历史剧本通关成绩单与组合互补雷达，明确适用场景后再决定定位角色。';
  }

  return {
    scope: 'backtest',
    level,
    badgeText,
    headline,
    actionAdvice,
    sampleCappedByAdr19,
    resolvedEvalTrack: resolvedTrack,
    fullPeriodRiskBanner,
    highlights,
    warnings,
    metrics,
  };
}

// ---------------------------------------------------------------------------
// 3.3 Tab 5: Attribution & Overfit Audit
// ---------------------------------------------------------------------------

export function evaluateAttributionOverfitVerdict(opts: {
  cpcv?: QuantCpcvResponse | null;
  barra?: QuantBarraAttributionResponse | null;
  brinson?: QuantBrinsonResponse | null;
  sweep?: QuantParamSweepResponse | null;
  tradingDays?: number | null;
  sampleAdequacy?: SampleAdequacyDetail | string | null;
  isPortfolioStrategy?: boolean;
  sweepSupported?: boolean;
}): QuantVerdictReport {
  const { cpcv, barra, brinson, sweep } = opts;
  const isPortfolio = Boolean(opts.isPortfolioStrategy);
  const sweepSupported = opts.sweepSupported ?? true;

  const pbo = isNum(cpcv?.pbo_probability) ? cpcv!.pbo_probability : null;
  const oosSharpe = isNum(cpcv?.median_oos_sharpe) ? cpcv!.median_oos_sharpe : null;
  const probPosSharpe = isNum(cpcv?.block_bootstrap?.prob_positive_sharpe)
    ? cpcv!.block_bootstrap.prob_positive_sharpe
    : null;
  const plateauScore = isNum(sweep?.plateau?.plateau_score) ? sweep!.plateau.plateau_score : null;

  // Barra specific alpha ratio & max single style dependence
  let specificAlphaRatio: number | null = null;
  let specificAlphaRaw: number | null = null;
  let maxStyleShare: number | null = null;
  let topStyleName: string | null = null;

  if (barra && isNum(barra.specific_alpha_effect)) {
    specificAlphaRaw = barra.specific_alpha_effect;
    const absTotalActive = Math.abs(barra.total_excess_return);
    if (isNum(absTotalActive) && absTotalActive > 1e-6) {
      specificAlphaRatio = barra.specific_alpha_effect / absTotalActive;
    }
    const entries = Object.entries(barra.style_effects ?? {}).filter(([, val]) => isNum(val));
    if (entries.length > 0 && isNum(absTotalActive) && absTotalActive > 1e-6) {
      let bestK = '';
      let bestAbs = -1;
      for (const [k, val] of entries) {
        if (Math.abs(val) > bestAbs) {
          bestAbs = Math.abs(val);
          bestK = k;
        }
      }
      maxStyleShare = bestAbs / absTotalActive;
      topStyleName = STYLE_LABELS[bestK] ?? bestK;
    }
  }

  // Brinson selection effect
  let brinsonSelection: number | null = null;
  let brinsonSelectionShare: number | null = null;
  if (brinson && isNum(brinson.selection_effect)) {
    brinsonSelection = brinson.selection_effect;
    const absExcess = Math.abs(brinson.total_excess_return);
    if (isNum(absExcess) && absExcess > 1e-6) {
      brinsonSelectionShare = brinson.selection_effect / absExcess;
    }
  }

  const metrics: Record<string, MetricBenchmarkEval> = {};

  metrics.pbo_probability = {
    key: 'pbo_probability',
    label: 'PBO 过拟合概率',
    formattedValue: fmtPct(pbo, 1),
    level: pbo == null ? 'neutral' : pbo <= 0.25 ? 'good' : pbo <= 0.5 ? 'warn' : 'bad',
    referenceRange: '≤ 25% 安全 · 25%~50% 观察 · > 50% 高风险',
    plainHint: '样本内最优参数在样本外跑输中位数的概率，越低越不易过拟合',
  };

  const oosGood = isPortfolio ? 0.6 : 0.8;
  metrics.median_oos_sharpe = {
    key: 'median_oos_sharpe',
    label: 'CPCV 样本外中位夏普',
    formattedValue: fmtNum(oosSharpe, 2),
    level: oosSharpe == null ? 'neutral' : oosSharpe >= oosGood ? 'good' : oosSharpe >= 0.3 ? 'warn' : 'bad',
    referenceRange: isPortfolio
      ? '≥ 0.60 达标（组合层） · 0.30~0.60 观察 · < 0.30 偏弱'
      : '≥ 0.80 达标 · 0.30~0.80 观察 · < 0.30 偏弱',
    plainHint: '多路径纯样本外真实风险收益比，剔除时间泄露后的硬实力',
  };

  metrics.prob_positive_sharpe = {
    key: 'prob_positive_sharpe',
    label: 'Bootstrap 正夏普概率',
    formattedValue: fmtPct(probPosSharpe, 1),
    level:
      probPosSharpe == null
        ? 'neutral'
        : probPosSharpe >= 0.85
          ? 'good'
          : probPosSharpe >= 0.65
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 85% 达标 · 65%~85% 观察 · < 65% 不稳',
    plainHint: '分块重抽样下夏普比率保持为正的统计置信度',
  };

  metrics.plateau_score = {
    key: 'plateau_score',
    label: '2D 参数高原稳健度',
    formattedValue: fmtNum(plateauScore, 2),
    level:
      plateauScore == null
        ? 'neutral'
        : plateauScore >= 0.65
          ? 'good'
          : plateauScore >= 0.4
            ? 'warn'
            : 'bad',
    referenceRange: '≥ 0.65 参数高原 · 0.40~0.65 观察 · < 0.40 尖峰孤岛',
    plainHint: '邻近参数组合是否成片有效，高分代表不依赖单一巧合参数',
  };

  metrics.specific_alpha_ratio = {
    key: 'specific_alpha_ratio',
    label: '特质选股 Alpha 贡献占比',
    formattedValue:
      specificAlphaRatio != null
        ? `${(specificAlphaRatio * 100).toFixed(1)}% (${fmtSignedPct(specificAlphaRaw, 2)})`
        : specificAlphaRaw != null
          ? fmtSignedPct(specificAlphaRaw, 2)
          : isPortfolio
            ? '组合层不适用'
            : '缺失/待计算',
    level:
      specificAlphaRatio == null
        ? specificAlphaRaw == null
          ? 'neutral'
          : specificAlphaRaw > 0
            ? 'warn'
            : 'bad'
        : specificAlphaRatio >= 0.4
          ? 'good'
          : specificAlphaRatio >= 0.15
            ? 'warn'
            : 'bad',
    referenceRange: isPortfolio
      ? '组合/多资产不持单股，请查各子策略个股归因'
      : '≥ 40% 真选股 · 15%~40% 观察 · < 15% 偏风格驱动',
    plainHint: isPortfolio
      ? 'Multi-Pod/多资产组合按子策略或 ETF 合成，不含个股持仓权重，不适用个股 Barra 归因'
      : '超额收益中真正来自个股特质选股的比例，而非押注大盘/风格',
  };

  metrics.max_style_dependence = {
    key: 'max_style_dependence',
    label: '单一风格依赖度',
    formattedValue:
      maxStyleShare != null
        ? `${(maxStyleShare * 100).toFixed(1)}%${topStyleName ? ` · ${topStyleName}` : ''}`
        : isPortfolio
          ? '组合层不适用'
          : '缺失/待计算',
    level:
      maxStyleShare == null
        ? 'neutral'
        : maxStyleShare < 0.45
          ? 'good'
          : maxStyleShare <= 0.7
            ? 'warn'
            : 'bad',
    referenceRange: isPortfolio
      ? '组合层改看子策略相关性与回撤控仓稳健度'
      : '< 45% 均衡 · 45%~70% 观察 · > 70% 风格过度集中',
    plainHint: isPortfolio
      ? '组合层风险分散度请结合 Multi-Pod 子策略相关矩阵与 2D 参数高原热力图考察'
      : '若超 70% 超额来自单一风格（如小盘/动量），风格切换时易剧烈回撤',
  };

  metrics.brinson_selection = {
    key: 'brinson_selection',
    label: 'Brinson 行业内选股效应',
    formattedValue:
      brinsonSelection != null
        ? `${fmtSignedPct(brinsonSelection, 2)}${brinsonSelectionShare != null ? ` (占比 ${(brinsonSelectionShare * 100).toFixed(0)}%)` : ''}`
        : isPortfolio
          ? '组合层不适用'
          : '缺失/待计算',
    level:
      brinsonSelection == null
        ? 'neutral'
        : brinsonSelection > 0 && (brinsonSelectionShare == null || brinsonSelectionShare >= 0.5)
          ? 'good'
          : brinsonSelection > 0
            ? 'warn'
            : 'bad',
    referenceRange: isPortfolio
      ? '组合/多资产不适用申万行业个股归因'
      : '> 0 且占比 ≥ 50% 达标 · > 0 观察 · ≤ 0 警报',
    plainHint: isPortfolio
      ? '如需查看行业选股贡献，请切换至各底层股票子策略的回测 Run'
      : '在相同申万行业内部是否真正选出了跑赢同行的强势个股',
  };

  const highlights: string[] = [];
  const warnings: string[] = [];

  if (pbo != null && pbo <= 0.25) {
    highlights.push(`PBO 过拟合概率仅 ${fmtPct(pbo, 1)}（≤ 25%），样本外泛化风险受控`);
  }
  if (oosSharpe != null && oosSharpe >= oosGood) {
    highlights.push(`CPCV 样本外中位夏普 ${oosSharpe.toFixed(2)}（≥ ${oosGood.toFixed(2)}），样本外表现扎实`);
  }
  if (probPosSharpe != null && probPosSharpe >= 0.85) {
    highlights.push(`Bootstrap 正夏普置信度 ${fmtPct(probPosSharpe, 1)}（≥ 85%）`);
  }
  if (plateauScore != null && plateauScore >= 0.65) {
    highlights.push(`2D 参数高原得分 ${plateauScore.toFixed(2)}（≥ 0.65），参数邻域成片稳健`);
  }
  if (specificAlphaRatio != null && specificAlphaRatio >= 0.4) {
    highlights.push(`Barra 特质 Alpha 贡献占比 ${(specificAlphaRatio * 100).toFixed(1)}%，真选股驱动`);
  }
  if (brinsonSelection != null && brinsonSelection > 0 && (brinsonSelectionShare == null || brinsonSelectionShare >= 0.5)) {
    highlights.push(`Brinson 行业内选股效应 ${fmtSignedPct(brinsonSelection, 2)}，同行精选能力突出`);
  }

  const fakeAlphaRed = specificAlphaRaw != null && specificAlphaRaw <= 0 && maxStyleShare != null && maxStyleShare > 0.7;
  if (pbo != null && pbo > 0.5) {
    warnings.push(`PBO 过拟合概率高达 ${fmtPct(pbo, 1)}（> 50%），存在显著样本内过拟合警报`);
  }
  if (oosSharpe != null && oosSharpe < 0.3) {
    warnings.push(`CPCV 样本外中位夏普仅 ${oosSharpe.toFixed(2)}（< 0.30），样本外衰减严重`);
  }
  if (plateauScore != null && plateauScore < 0.4) {
    warnings.push(`2D 参数高原得分 ${plateauScore.toFixed(2)} < 0.40，当前参数疑似尖峰孤岛`);
  }
  if (fakeAlphaRed) {
    warnings.push(
      `假 Alpha 警报：特质选股贡献 ≤ 0 且超 ${(maxStyleShare! * 100).toFixed(0)}% 收益依赖单一风格${topStyleName ? `（${topStyleName}）` : ''}`,
    );
  } else if (maxStyleShare != null && maxStyleShare > 0.7) {
    warnings.push(
      `单一风格依赖度高达 ${(maxStyleShare * 100).toFixed(1)}%${topStyleName ? `（${topStyleName}）` : ''}，风格切换期回撤风险偏大`,
    );
  }
  if (brinsonSelection != null && brinsonSelection <= 0) {
    warnings.push(`Brinson 行业内选股效应为 ${fmtSignedPct(brinsonSelection, 2)} ≤ 0%，未体现行业内选股优势`);
  }

  const resolvedDays = opts.tradingDays ?? cpcv?.trading_days ?? barra?.trading_days ?? brinson?.trading_days ?? null;
  const resolvedAdequacy = opts.sampleAdequacy ?? cpcv?.sample_adequacy ?? null;
  const shortSample = isShortSampleAdr19(resolvedDays, resolvedAdequacy);
  let sampleCappedByAdr19 = false;
  let level: OverallVerdictLevel;

  const hasAny = pbo != null || oosSharpe != null || specificAlphaRaw != null || brinsonSelection != null || plateauScore != null;
  if (!hasAny) {
    level = 'insufficient';
  } else {
    const rejectHit =
      (pbo != null && pbo > 0.5) ||
      (oosSharpe != null && oosSharpe < 0.3) ||
      (plateauScore != null && plateauScore < 0.4) ||
      fakeAlphaRed;

    const usableHit =
      pbo != null &&
      pbo <= 0.25 &&
      oosSharpe != null &&
      oosSharpe >= oosGood &&
      probPosSharpe != null &&
      probPosSharpe >= 0.85 &&
      (specificAlphaRaw == null || specificAlphaRaw > 0) &&
      (maxStyleShare == null || maxStyleShare <= 0.7) &&
      (plateauScore == null || plateauScore >= 0.4);

    if (rejectHit) {
      level = 'reject';
    } else if (usableHit) {
      if (shortSample) {
        level = 'caution';
        sampleCappedByAdr19 = true;
        warnings.unshift(
          `ADR-19 短样本封顶：有效样本仅 ${resolvedDays ?? '--'} 个交易日（< 250 日），即使防过拟合与归因通过也仅作原型观察`,
        );
      } else {
        level = 'usable';
      }
    } else {
      level = 'caution';
      if (shortSample) {
        sampleCappedByAdr19 = true;
        warnings.push(`当前样本仅 ${resolvedDays ?? '--'} 个交易日（< 250 日），长周期过拟合检验效力受限`);
      }
    }
  }

  let headline: string;
  let actionAdvice: string;
  if (level === 'insufficient') {
    headline = '请选择已完成的回测记录并加载归因/CPCV 数据以生成体检结论。';
    actionAdvice = '先在顶部选择目标回测 Run，并按需运行「二维参数扫描」补齐参数高原得分。';
  } else if (level === 'usable') {
    headline = isPortfolio
      ? '组合通过 CPCV 防过拟合与样本外置信度体检，泛化稳健，建议部署或持续跟踪观察。'
      : '通过 CPCV 防过拟合与 Barra/Brinson 归因体检，特质 Alpha 扎实，建议部署至盘后模拟盘实测跟踪。';
    actionAdvice =
      isPortfolio && sweepSupported && plateauScore == null
        ? '可按需点击上方「运行 2D 参数热力图」补充核查回撤减仓阈值/协方差窗口的参数高原稳健度，或直接进入模拟盘跟踪。'
        : '可一键部署至 Tab 6 盘后模拟盘，连续推进 ≥ 20 个交易日观测样本外执行偏差（Shortfall）。';
  } else if (level === 'reject') {
    headline = fakeAlphaRed
      ? '命中假 Alpha 警报：超额收益高度依赖单一风格暴露且缺乏特质选股贡献，暂不建议部署。'
      : '命中高过拟合或参数孤岛警报（PBO 偏高 / 样本外夏普衰减 / 高原得分低），暂不建议部署模拟盘。';
    actionAdvice = fakeAlphaRed
      ? '建议在 Tab 2/3 加强市值与行业中性化预处理，并剥离主导风格暴露后重测。'
      : '建议减少参数微调次数、提高持仓分散度与 Rank Buffer，并用更长样本期复验。';
  } else if (sampleCappedByAdr19) {
    headline = `归因与样本外结构整体健康，但受 ADR-19 短样本封顶（${resolvedDays ?? '--'} 日 < 250 日），当前列为原型观察。`;
    actionAdvice = '建议补齐 250+ 日 PIT 面板复核；若确需先行跟踪，可部署轻量观察模拟盘并严控预期。';
  } else {
    headline = '防过拟合或归因指标存在临界项（或尚未跑全 CPCV / 2D 扫描），建议补齐检验或微调约束后再部署。';
    actionAdvice =
      maxStyleShare != null && maxStyleShare >= 0.45
        ? `当前对 ${topStyleName ?? '单一风格'} 暴露偏高，建议增加市值/行业中性化或提高 Rank Buffer 降换手。`
        : isPortfolio && sweepSupported
          ? '建议运行 Multi-Pod 2D 参数热力图（回撤减仓阈值 / 协方差窗口 / 配权算法）核查参数高原稳健度后再决定仓位。'
          : !sweepSupported
            ? '当前策略为多资产/对冲类策略（不适用选股 2D 参数网格），请重点结合 CPCV 样本外夏普与压力测试做综合判断。'
            : '建议补充运行二维参数热力图核查参数高原稳健度，确认无孤岛尖峰后再进入模拟盘。';
  }

  return {
    scope: 'attribution_overfit',
    level,
    badgeText: badgeForLevel(level),
    headline,
    actionAdvice,
    sampleCappedByAdr19,
    highlights,
    warnings,
    metrics,
  };
}

// ---------------------------------------------------------------------------
// 3.4 Tab 6: Paper Trading Execution Shortfall
// ---------------------------------------------------------------------------

export function evaluatePaperTradingVerdict(detail: QuantPaperPortfolioDetail): QuantVerdictReport {
  const curve = detail.nav_curve ?? [];
  const lastNav = curve.length > 0 ? curve[curve.length - 1] : null;
  const trackedDays = curve.length;

  const shortfallAbs = isNum(lastNav?.implementation_shortfall_bps)
    ? Math.abs(lastNav!.implementation_shortfall_bps)
    : null;
  const navGap =
    isNum(lastNav?.nav) && isNum(lastNav?.theoretical_nav)
      ? lastNav!.nav - lastNav!.theoretical_nav
      : null;
  const excessVsBench =
    isNum(lastNav?.nav) && isNum(lastNav?.benchmark_nav)
      ? lastNav!.nav - lastNav!.benchmark_nav
      : null;

  const orders = detail.recent_orders ?? [];
  const blockedOrders = orders.filter(
    (o) => Boolean(o.block_reason) || o.status === 'blocked' || o.status === 'rejected',
  ).length;
  const recentBlockedRatio = orders.length > 0 ? blockedOrders / orders.length : null;

  const metrics: Record<string, MetricBenchmarkEval> = {};

  metrics.implementation_shortfall_bps = {
    key: 'implementation_shortfall_bps',
    label: '累计执行偏差 Shortfall',
    formattedValue: isNum(lastNav?.implementation_shortfall_bps)
      ? `${lastNav!.implementation_shortfall_bps.toFixed(1)} bps`
      : '缺失/待计算',
    level:
      shortfallAbs == null
        ? 'neutral'
        : shortfallAbs <= 30
          ? 'good'
          : shortfallAbs <= 80
            ? 'warn'
            : 'bad',
    referenceRange: '≤ 30 bps 正常 · 30~80 bps 关注 · > 80 bps 告警',
    plainHint: '模拟盘实测净值相对理论无摩擦净值的累计滑点与成本损耗',
  };

  metrics.nav_gap = {
    key: 'nav_gap',
    label: '实测 vs 理论净值偏离',
    formattedValue: fmtSignedPct(navGap, 2),
    level:
      navGap == null ? 'neutral' : navGap >= -0.01 ? 'good' : navGap >= -0.03 ? 'warn' : 'bad',
    referenceRange: '≥ -1.0% 正常 · -1.0%~-3.0% 关注 · < -3.0% 偏离过大',
    plainHint: '连续负偏离扩大说明实盘流动性/冲击成本已超出回测假设',
  };

  metrics.recent_blocked_ratio = {
    key: 'recent_blocked_ratio',
    label: '近期受阻/未成交订单占比',
    formattedValue: fmtPct(recentBlockedRatio, 1),
    level:
      recentBlockedRatio == null
        ? 'neutral'
        : recentBlockedRatio <= 0.1
          ? 'good'
          : recentBlockedRatio <= 0.25
            ? 'warn'
            : 'bad',
    referenceRange: '≤ 10% 顺畅 · 10%~25% 关注 · > 25% 执行受阻异常',
    plainHint: '因一字涨跌停或停牌导致调仓未能按计划成交的订单占比',
  };

  metrics.excess_vs_benchmark = {
    key: 'excess_vs_benchmark',
    label: '模拟期相对基准超额',
    formattedValue: fmtSignedPct(excessVsBench, 2),
    level:
      excessVsBench == null
        ? 'neutral'
        : excessVsBench > 0
          ? 'good'
          : excessVsBench >= -0.02
            ? 'warn'
            : 'bad',
    referenceRange: '> 0% 跑赢基准 · -2%~0% 观察 · < -2% 落后',
    plainHint: '样本外盘后模拟跟踪阶段相对于基准指数的真实净值超额',
  };

  const highlights: string[] = [];
  const warnings: string[] = [];

  if (shortfallAbs != null && shortfallAbs <= 30) {
    highlights.push(`累计执行偏差 ${shortfallAbs.toFixed(1)} bps（≤ 30 bps），实盘摩擦贴合回测假设`);
  }
  if (navGap != null && navGap >= -0.01) {
    highlights.push(`实测与理论净值偏离 ${fmtSignedPct(navGap, 2)}（≥ -1.0%），跟踪误差受控`);
  }
  if (excessVsBench != null && excessVsBench > 0) {
    highlights.push(`模拟期相对基准超额 ${fmtSignedPct(excessVsBench, 2)}，样本外保持正向超额`);
  }

  if (shortfallAbs != null && shortfallAbs > 80) {
    warnings.push(`累计执行偏差达 ${shortfallAbs.toFixed(1)} bps（> 80 bps），滑点或冲击成本显著偏高`);
  }
  if (navGap != null && navGap < -0.03) {
    warnings.push(`实测相对理论净值偏离 ${fmtSignedPct(navGap, 2)}（< -3.0%），请核查停牌/一字板与流动性约束`);
  }
  if (recentBlockedRatio != null && recentBlockedRatio > 0.25) {
    warnings.push(`近期受阻订单占比 ${fmtPct(recentBlockedRatio, 1)}（> 25%），调仓执行受阻严重`);
  }
  if (excessVsBench != null && excessVsBench < -0.02) {
    warnings.push(`模拟期相对基准落后 ${fmtSignedPct(excessVsBench, 2)}，需关注因子失效或风格切换`);
  }

  let level: OverallVerdictLevel;
  let headline: string;
  let actionAdvice: string;
  const sampleCappedByAdr19 = trackedDays > 0 && trackedDays < 250 && trackedDays >= 5;

  if (trackedDays < 5) {
    level = 'caution';
    warnings.unshift(
      `样本外跟踪天数不足（当前 ${trackedDays} 日，建议至少连续手工推进 20 个交易日后再评估实盘偏差）`,
    );
    headline = `样本外跟踪天数不足（当前仅 ${trackedDays} 个交易日），暂不作红/绿定性判定。`;
    actionAdvice = '请每日盘后持续手工点击「推进今日收盘记账」积累至少 20 个交易日样本，同时可用明日建议调仓单做主观排雷。';
  } else {
    const rejectHit =
      (shortfallAbs != null && shortfallAbs > 80) ||
      (navGap != null && navGap < -0.03) ||
      (recentBlockedRatio != null && recentBlockedRatio > 0.25);

    const normalHit =
      (shortfallAbs == null || shortfallAbs <= 30) &&
      (navGap == null || navGap >= -0.01) &&
      (recentBlockedRatio == null || recentBlockedRatio <= 0.1) &&
      (excessVsBench == null || excessVsBench > 0);

    if (rejectHit) {
      level = 'reject';
      headline = '模拟盘出现显著执行偏差或高受阻率告警，实盘摩擦已偏离回测假设。';
      actionAdvice = '建议检查近期受阻订单原因、提高流动性剔除比例或降低换手率后重新评估策略。';
    } else if (normalHit) {
      if (trackedDays < 20) {
        level = 'caution';
        warnings.unshift(`当前已跟踪 ${trackedDays} 个交易日（< 20 日），执行正常但仍建议继续观察满 1 个月`);
        headline = `模拟盘已跟踪 ${trackedDays} 日，执行偏差与样本外超额表现良好，建议继续观察至 20+ 日。`;
        actionAdvice = '继续按日推进收盘记账并关注明日建议调仓单的主观排雷质量。';
      } else {
        level = 'usable';
        headline = `模拟盘已连续跟踪 ${trackedDays} 日，执行偏差受控且样本外保持正向超额，运行状态健康。`;
        actionAdvice = '可继续保持盘后手工记账跟踪，并结合主观「04 多标的对比」对明日调仓标的做二次基本面复核。';
      }
    } else {
      level = 'caution';
      headline = `模拟盘已跟踪 ${trackedDays} 日，部分执行偏差或超额指标处于关注区间，建议持续跟踪核对。`;
      actionAdvice = '建议对比近期受阻订单与明日调仓清单，若偏离持续扩大可回到 Tab 3 调优约束参数。';
    }
  }

  return {
    scope: 'paper_trading',
    level,
    badgeText: badgeForLevel(level),
    headline,
    actionAdvice,
    sampleCappedByAdr19,
    highlights,
    warnings,
    metrics,
  };
}

// ---------------------------------------------------------------------------
// Package QD2: One-Click 6-Group Diagnostic & Tournament Row Verdict Rules
// ---------------------------------------------------------------------------

export function evaluateDiagnosticVerdict(
  diag: QuantSingleFactorDiagnosticResponse,
): QuantVerdictReport {
  const base = evaluateSingleFactorVerdict(
    diag.primary_detail,
    diag.orthogonality,
    diag.factor_meta,
  );

  const metrics: Record<string, MetricBenchmarkEval> = { ...base.metrics };
  const highlights = [...base.highlights];
  const warnings = [...base.warnings];
  let level: OverallVerdictLevel = base.level;
  let actionAdvice = base.actionAdvice;

  // 1. Neutralization Retention (all_a_neutral vs all_a_raw)
  const ret = diag.neutralization_retention;
  metrics.neutralization_retention = {
    key: 'neutralization_retention',
    label: '中性化留存率',
    formattedValue: fmtPct(ret, 1),
    level: !isNum(ret)
      ? 'neutral'
      : ret >= 0.6
        ? 'good'
        : ret >= 0.35
          ? 'warn'
          : 'bad',
    referenceRange: '≥ 60% 稳健 · 35%~60% 观察 · < 35% 警报',
    plainHint: '剔除申万一级行业与市值暴露后，RankIC 仍留存的比例（越高说明越纯净）',
    reason: !isNum(ret)
      ? undefined
      : ret >= 0.6
        ? '剥离行业与市值后仍保留核心 Alpha'
        : ret < 0.35
          ? '中性化后信号大幅衰减，原始收益高度依赖行业或市值风格暴露'
          : '存在一定行业/市值暴露，建策略时建议保留双中性约束',
  };

  if (isNum(ret)) {
    if (ret >= 0.6) {
      highlights.push(`行业+市值双中性留存率 ${fmtPct(ret, 1)}（≥ 60%），Alpha 来源较纯净`);
    } else if (ret < 0.35) {
      warnings.push(`中性化留存仅 ${fmtPct(ret, 1)}（< 35%），原始收益高度依赖行业或市值暴露`);
      if (level === 'usable') {
        level = 'caution';
      }
    }
  }

  // 2. Universe Capacity Profile (HS300 vs ZZ500 vs ZZ1000)
  const grpMap = new Map(diag.groups.map((g) => [g.group_key, g]));
  const hs300 = grpMap.get('hs300_neutral');
  const zz1000 = grpMap.get('zz1000_neutral');
  const neutralGrp = grpMap.get('all_a_neutral');
  const rankGrp = grpMap.get('all_a_rank');

  const absHs300 = isNum(hs300?.rank_ic_mean) ? Math.abs(hs300!.rank_ic_mean!) : null;
  const absZz1000 = isNum(zz1000?.rank_ic_mean) ? Math.abs(zz1000!.rank_ic_mean!) : null;

  if (absHs300 != null && absHs300 >= 0.025) {
    highlights.push(`沪深 300 成分内 |RankIC| = ${absHs300.toFixed(4)}，大盘核心资产同样有效，资金容量良好`);
  } else if (absZz1000 != null && absZz1000 >= 0.025 && (absHs300 == null || absHs300 < 0.015)) {
    actionAdvice = `${actionAdvice} 跨池对照显示该因子偏中小盘容量型 Alpha（中证1000强于沪深300），建策略时建议限定中证500/1000并严控冲击成本。`;
  }

  // 3. Rank Robustness (5%-95% quantile winsor + rank vs baseline)
  const absNeu = isNum(neutralGrp?.rank_ic_mean) ? Math.abs(neutralGrp!.rank_ic_mean!) : null;
  const absRank = isNum(rankGrp?.rank_ic_mean) ? Math.abs(rankGrp!.rank_ic_mean!) : null;
  if (absNeu != null && absNeu >= 0.015 && absRank != null && absRank < absNeu * 0.5) {
    warnings.push(
      `5%–95% 截尾 Rank 稳健组 |RankIC| 降至 ${absRank.toFixed(4)}（相对基准衰减超 50%），信号可能受少数极端值拉动`,
    );
    if (level === 'usable') {
      level = 'caution';
    }
  }

  return {
    ...base,
    level,
    badgeText: badgeForLevel(level),
    actionAdvice,
    highlights,
    warnings,
    metrics,
  };
}

export interface TournamentRowVerdict {
  level: OverallVerdictLevel;
  badgeText: string;
  reason: string;
}

export function evaluateTournamentRowVerdict(
  row: QuantTournamentRow,
  isShortSample = false,
): TournamentRowVerdict {
  const absIc = isNum(row.abs_rank_ic_mean) ? row.abs_rank_ic_mean : null;
  const absIcir = isNum(row.abs_rank_icir) ? row.abs_rank_icir : null;
  const absT = isNum(row.rank_ic_nw_t) ? Math.abs(row.rank_ic_nw_t) : null;
  const mono = isNum(row.monotonicity_score) ? Math.abs(row.monotonicity_score) : null;
  const c20 = isNum(row.cost_20bps_ls_annualized_return) ? row.cost_20bps_ls_annualized_return : null;
  const shortCap = isShortSample || row.sample_adequacy === 'short_sample_prototype' || row.valid_days < 250;

  if (absIc == null || absIcir == null || row.valid_days < 5) {
    return { level: 'insufficient', badgeText: '数据不足', reason: '有效交易日或 IC 统计缺失' };
  }

  const rejectHit =
    absIc < 0.015 ||
    absIcir < 0.25 ||
    (absT != null && absT < 1.96) ||
    (row.suggested_direction > 0 && c20 != null && c20 <= 0);

  if (rejectHit) {
    const reasons: string[] = [];
    if (absIc < 0.015) reasons.push(`|RankIC|=${absIc.toFixed(4)}<0.015`);
    if (absIcir < 0.25) reasons.push(`|ICIR|=${absIcir.toFixed(2)}<0.25`);
    if (absT != null && absT < 1.96) reasons.push(`|t|=${absT.toFixed(2)}<1.96`);
    if (row.suggested_direction > 0 && c20 != null && c20 <= 0) reasons.push('20bps费后多空≤0%');
    return { level: 'reject', badgeText: '暂不建议', reason: reasons.join(' · ') };
  }

  const usableHit =
    absIc >= 0.03 &&
    absIcir >= 0.5 &&
    (absT == null || absT >= 2.5) &&
    (mono == null || mono >= 0.6);

  if (usableHit) {
    if (shortCap) {
      return {
        level: 'caution',
        badgeText: '短样本观察',
        reason: `核心指标达标但仅 ${row.valid_days} 日（ADR-19 < 250 日封顶）`,
      };
    }
    return {
      level: 'usable',
      badgeText: '建议可用',
      reason: `|RankIC|=${absIc.toFixed(4)} · |ICIR|=${absIcir.toFixed(2)}${row.suggested_direction < 0 ? '（反向因子，建策略设 -1）' : ''}`,
    };
  }

  return {
    level: 'caution',
    badgeText: '谨慎观察',
    reason: `临界区间（|RankIC|=${absIc.toFixed(4)} · |ICIR|=${absIcir.toFixed(2)}）`,
  };
}
