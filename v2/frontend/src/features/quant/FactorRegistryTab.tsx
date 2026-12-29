import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  Bot,
  CheckCircle2,
  Code2,
  Cpu,
  Database,
  FileSpreadsheet,
  FlaskConical,
  Layers,
  Lock,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  deleteQuantFactor,
  dryRunQuantFactor,
  fetchQuantCopilotStatus,
  fetchQuantDslOperators,
  fetchQuantFactors,
  fetchQuantQdcCatalog,
  fetchQuantSerendipityTemplates,
  generateQuantFactorDossierMemos,
  promoteQuantFactor,
  refreshQuantFactorDossiers,
  registerQuantFactor,
  seedQuantLiteBarra,
  updateQuantFactorRole,
  type FactorUsageRole,
  type QuantAuditReport,
  type QuantComputeMode,
  type QuantCopilotStatusResponse,
  type QuantDslOperator,
  type QuantFactorDryRunResponse,
  type QuantFactorListItem,
  type QuantQdcCatalogEntry,
  type QuantSerendipityTemplate,
  type QuantSourceKind,
  type QuantUniverseItem,
} from '../../api/quant';
import { FluidTabs, SlideOverDrawer, toast } from '../../components/ui';
import { GpCandidatesPanel } from './GpCandidatesPanel';
import { CopilotPaperFactorDrawer, type CompiledFactorPrefill } from './CopilotPaperFactorDrawer';
import { AlphaEvolvePanel } from './AlphaEvolvePanel';
import { NlpAlphaPanel } from './NlpAlphaPanel';
import {
  FACTOR_ROLE_OPTIONS,
  getCategoryChineseLabel,
  getDossierVerdictBadge,
  getFactorDisplay,
  getFactorRoleMeta,
  getSourceChineseLabel,
  getUniverseShortLabel,
} from './factorDisplay';
import { SerendipityBuiltinFactorsCard } from './SerendipityBuiltinFactorsCard';
import { useRequestGuard } from './useLatestAsync';

interface FactorRegistryTabProps {
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  refreshTick: number;
  onEvaluateFactor: (factorId: string) => void;
  onFactorChanged: () => void;
}

type RegistrySubView = 'registered' | 'qdc_catalog' | 'gp_candidates' | 'alpha_evolve' | 'nlp_alpha';
type DrawerIntakeMode = 'dsl' | 'python_code' | 'external_parquet' | 'serendipity_template';

const DEFAULT_PYTHON_SNIPPET = `import polars as pl

def compute_factor(data_api, params):
    """在独立子进程中只读消费 DataAPI，严禁使用未来数据或写盘。"""
    win = int(params.get("window", 10))
    df = data_api.get_panel(columns=["hfq_close"]).sort(["instrument_id", "trade_day"])
    return df.with_columns(
        (-(pl.col("hfq_close") / pl.col("hfq_close").shift(win).over("instrument_id") - 1.0)).alias("raw_value")
    ).select(["trade_day", "instrument_id", "raw_value"])
`;

function fmtNum(v: number | null | undefined, digits = 4): string {
  return v != null && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  return v != null && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—';
}

function AuditPanel({ audit }: { audit: QuantAuditReport }) {
  const statusClass =
    audit.audit_status === 'passed'
      ? 'quant-badge-ok'
      : audit.audit_status === 'warning'
        ? 'quant-badge-warn'
        : 'quant-badge-err';

  return (
    <div className="quant-card" style={{ marginTop: 12 }} data-testid="quant-audit-panel">
      <div className="quant-card-header" style={{ marginBottom: 8 }}>
        <div className="quant-card-title" style={{ fontSize: 13.5 }}>
          {audit.lookahead_passed ? <ShieldCheck size={15} /> : <ShieldAlert size={15} />}
          <span>四项入库安检门结果</span>
          <span className={`quant-badge ${statusClass}`}>
            {audit.audit_status === 'passed'
              ? '通过'
              : audit.audit_status === 'warning'
                ? '通过（含提示）'
                : '红牌拦截'}
          </span>
        </div>
        <span style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
          计算 {audit.performance.compute_elapsed_seconds}s · 安检 {audit.performance.audit_elapsed_seconds}s
          {audit.performance.peak_memory_mb != null ? ` · 峰值 ${audit.performance.peak_memory_mb} MB` : ''}
        </span>
      </div>

      {/* Gate 1: Lookahead */}
      <div style={{ fontSize: 12.5, marginBottom: 8 }}>
        <strong>① 截断微扰未来函数检测：</strong>
        {audit.lookahead_passed ? (
          <span className="quant-badge quant-badge-ok" style={{ marginLeft: 6 }}>
            <CheckCircle2 size={11} /> 零泄漏通过
          </span>
        ) : (
          <span className="quant-badge quant-badge-err" style={{ marginLeft: 6 }}>
            <AlertTriangle size={11} /> 检测到未来函数泄漏（硬拦截）
          </span>
        )}
        {audit.lookahead.reason && (
          <div style={{ color: '#ef4444', marginTop: 4, fontSize: 12 }}>{audit.lookahead.reason}</div>
        )}
        {audit.lookahead.warning && (
          <div style={{ color: 'var(--fg-muted)', marginTop: 4, fontSize: 12 }}>{audit.lookahead.warning}</div>
        )}
        {audit.lookahead.cutoffs.length > 0 && (
          <div className="quant-table-wrap" style={{ marginTop: 6 }}>
            <table className="quant-table">
              <thead>
                <tr>
                  <th>截断点 T</th>
                  <th>对比股数</th>
                  <th>有限值错配</th>
                  <th>max_abs_diff</th>
                  <th>判定</th>
                </tr>
              </thead>
              <tbody>
                {audit.lookahead.cutoffs.map((c) => (
                  <tr key={c.cutoff_day}>
                    <td className="font-mono">{c.cutoff_day}</td>
                    <td>{c.compared_instruments}</td>
                    <td>{c.finite_mismatch_count}</td>
                    <td className="font-mono">{c.max_abs_diff.toExponential(2)}</td>
                    <td>
                      <span className={`quant-badge ${c.passed ? 'quant-badge-ok' : 'quant-badge-err'}`}>
                        {c.passed ? '通过' : '拦截'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Gate 2 & 3: Distribution & Redundancy */}
      <div className="quant-kpi-grid" style={{ marginTop: 8 }}>
        <div className="quant-kpi-card">
          <span>有效覆盖率</span>
          <strong>{fmtPct(audit.distribution.coverage_rate)}</strong>
          <small>缺失率 {fmtPct(audit.distribution.null_rate)}</small>
        </div>
        <div className="quant-kpi-card">
          <span>偏度 / 峰度</span>
          <strong>{fmtNum(audit.distribution.skewness, 2)}</strong>
          <small>峰度 {fmtNum(audit.distribution.kurtosis, 2)}</small>
        </div>
        <div className="quant-kpi-card">
          <span>最高库内相关性</span>
          <strong>{fmtNum(audit.redundancy.max_abs_corr, 3)}</strong>
          <small>{audit.redundancy.most_similar_factor || '无相似因子'}</small>
        </div>
      </div>

      {audit.warnings.length > 0 && (
        <ul style={{ margin: '8px 0 0 18px', padding: 0, fontSize: 12, color: '#d97706' }}>
          {audit.warnings.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function FactorRegistryTab({
  universes,
  refreshTick,
  onEvaluateFactor,
  onFactorChanged,
}: FactorRegistryTabProps) {
  const [subView, setSubView] = useState<RegistrySubView>('registered');
  const [factors, setFactors] = useState<QuantFactorListItem[]>([]);
  const [loading, setLoading] = useState(false);

  // Registered filters
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<'all' | FactorUsageRole>('all');
  const [catFilter, setCatFilter] = useState('');
  const [sourceFilter, setSourceFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  // Package QF4: Dossier batch refresh, inline role override, & AI Factor Archivist state
  const [refreshingDossiers, setRefreshingDossiers] = useState(false);
  const [updatingRoleId, setUpdatingRoleId] = useState<string | null>(null);
  const [selectedMemoIds, setSelectedMemoIds] = useState<string[]>([]);
  const [expandedMemoId, setExpandedMemoId] = useState<string | null>(null);
  const [memoDrawerOpen, setMemoDrawerOpen] = useState(false);
  const [memoProvider, setMemoProvider] = useState<'deepseek' | 'qwen'>('deepseek');
  const [memoConfirmPaid, setMemoConfirmPaid] = useState(false);
  const [memoForceRegen, setMemoForceRegen] = useState(false);
  const [generatingMemos, setGeneratingMemos] = useState(false);
  const [copilotStatus, setCopilotStatus] = useState<QuantCopilotStatusResponse | null>(null);

  // QDC Native catalog
  const [qdcItems, setQdcItems] = useState<QuantQdcCatalogEntry[]>([]);
  const [qdcTotal, setQdcTotal] = useState(0);
  const [qdcSku, setQdcSku] = useState('');
  const [qdcQuery, setQdcQuery] = useState('');
  const [qdcLoading, setQdcLoading] = useState(false);
  const [registeringQdcId, setRegisteringQdcId] = useState<string | null>(null);
  const [seedingClassic, setSeedingClassic] = useState(false);

  const handleSeedClassicFactors = async () => {
    setSeedingClassic(true);
    try {
      const res = await seedQuantLiteBarra('classic');
      const cnt = typeof res.count === 'number' ? res.count : 12;
      toast.success(`已物化并注册 ${cnt} 个经典预置 PIT 因子（全部正向化，可直接去 Tab 2 赛马）`);
      onFactorChanged();
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '经典预置因子构建失败');
    } finally {
      setSeedingClassic(false);
    }
  };

  // Registration drawer state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [paperCopilotOpen, setPaperCopilotOpen] = useState(false);
  const [intakeMode, setIntakeMode] = useState<DrawerIntakeMode>('dsl');
  const [dslOperators, setDslOperators] = useState<QuantDslOperator[]>([]);
  const [serTemplates, setSerTemplates] = useState<QuantSerendipityTemplate[]>([]);

  const [factorId, setFactorId] = useState('alpha_rev_5d');
  const [factorName, setFactorName] = useState('5日短期反转因子');
  const [category, setCategory] = useState('momentum');
  const [sourceKind, setSourceKind] = useState<QuantSourceKind>('in_house');
  const [sourceRef, setSourceRef] = useState('');
  const [hypothesis, setHypothesis] = useState('A 股短期超涨超跌具有显著均值回归效应');
  const [direction, setDirection] = useState<number>(1);
  const [dslExpr, setDslExpr] = useState('-Ts_PctChange(hfq_close, 5)');
  const [pyCode, setPyCode] = useState(DEFAULT_PYTHON_SNIPPET);
  const [extPath, setExtPath] = useState('');
  const [selectedTemplateId, setSelectedTemplateId] = useState('graph_upstream_momentum');
  const [autoPromote, setAutoPromote] = useState(true);

  const [dryRunning, setDryRunning] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [dryRunResult, setDryRunResult] = useState<QuantFactorDryRunResponse | null>(null);
  const [lastAudit, setLastAudit] = useState<QuantAuditReport | null>(null);
  const [drawerError, setDrawerError] = useState<string | null>(null);
  const regGuard = useRequestGuard();
  const qdcGuard = useRequestGuard();
  const copilotGuard = useRequestGuard();

  const loadRegistered = useCallback(async () => {
    const token = regGuard.nextToken();
    setLoading(true);
    try {
      const resp = await fetchQuantFactors({
        category: catFilter || undefined,
        source_kind: sourceFilter || undefined,
        status: statusFilter || undefined,
      });
      if (!regGuard.isCurrent(token)) return;
      setFactors(resp.items);
    } catch (err) {
      if (!regGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载因子库失败');
    } finally {
      if (regGuard.isCurrent(token)) setLoading(false);
    }
  }, [catFilter, sourceFilter, statusFilter, regGuard]);

  useEffect(() => {
    void loadRegistered();
  }, [loadRegistered, refreshTick]);

  const loadQdcCatalog = useCallback(async () => {
    const token = qdcGuard.nextToken();
    setQdcLoading(true);
    try {
      const resp = await fetchQuantQdcCatalog({
        sku: qdcSku || undefined,
        q: qdcQuery || undefined,
        limit: 120,
      });
      if (!qdcGuard.isCurrent(token)) return;
      setQdcItems(resp.items);
      setQdcTotal(resp.total);
    } catch (err) {
      if (!qdcGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载 QDC 原生基准目录失败');
    } finally {
      if (qdcGuard.isCurrent(token)) setQdcLoading(false);
    }
  }, [qdcSku, qdcQuery, qdcGuard]);

  useEffect(() => {
    if (subView === 'qdc_catalog') {
      void loadQdcCatalog();
    }
  }, [subView, loadQdcCatalog]);

  useEffect(() => {
    if (!drawerOpen) return;
    if (dslOperators.length === 0) {
      fetchQuantDslOperators()
        .then((r) => setDslOperators(r.operators))
        .catch((err: unknown) => toast.error(err instanceof Error ? err.message : '加载 DSL 算子表失败'));
    }
    if (serTemplates.length === 0) {
      fetchQuantSerendipityTemplates()
        .then((r) => setSerTemplates(r.templates))
        .catch((err: unknown) => toast.error(err instanceof Error ? err.message : '加载预置因子模板失败'));
    }
  }, [drawerOpen, dslOperators.length, serTemplates.length]);

  const roleCounts = useMemo(() => {
    const counts: Record<FactorUsageRole, number> = {
      ranking_alpha: 0,
      screening_filter: 0,
      risk_style: 0,
      thematic_overlay: 0,
    };
    for (const f of factors) {
      const r: FactorUsageRole = f.usage_role ?? 'ranking_alpha';
      if (r in counts) counts[r] += 1;
    }
    return counts;
  }, [factors]);

  const staleCount = useMemo(
    () => factors.filter((f) => Boolean(f.parquet_rel_path) && (f.dossier_stale || !f.intake_dossier)).length,
    [factors],
  );

  const visibleFactors = useMemo(() => {
    const q = search.trim().toLowerCase();
    return factors.filter((f) => {
      if (roleFilter !== 'all' && (f.usage_role ?? 'ranking_alpha') !== roleFilter) {
        return false;
      }
      if (!q) return true;
      return (
        f.factor_id.toLowerCase().includes(q) ||
        f.name.toLowerCase().includes(q) ||
        f.category.toLowerCase().includes(q)
      );
    });
  }, [factors, search, roleFilter]);

  useEffect(() => {
    if (!memoDrawerOpen) return;
    const token = copilotGuard.nextToken();
    fetchQuantCopilotStatus()
      .then((s) => {
        if (copilotGuard.isCurrent(token)) setCopilotStatus(s);
      })
      .catch((err: unknown) => {
        if (copilotGuard.isCurrent(token)) {
          toast.error(err instanceof Error ? err.message : '加载 AI 副驾状态失败');
        }
      });
  }, [memoDrawerOpen, copilotGuard]);

  const handleRefreshDossiers = async (forceAll: boolean) => {
    setRefreshingDossiers(true);
    try {
      const res = await refreshQuantFactorDossiers({
        include_orthogonality: true,
        force: forceAll,
      });
      toast.success(
        `0-LLM 体检档案刷新完成：更新 ${res.refreshed_count} 条，跳过已最新 ${res.skipped_count} 条（${res.elapsed_seconds}s）`,
      );
      onFactorChanged();
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '刷新固化体检档案失败');
    } finally {
      setRefreshingDossiers(false);
    }
  };

  const handleRoleChange = async (fid: string, nextRole: FactorUsageRole) => {
    setUpdatingRoleId(fid);
    try {
      const res = await updateQuantFactorRole(fid, { usage_role: nextRole });
      setFactors((prev) =>
        prev.map((item) =>
          item.factor_id === fid
            ? {
                ...item,
                usage_role: res.usage_role,
                usage_role_source: res.usage_role_source,
                usage_role_reason: res.usage_role_reason,
              }
            : item,
        ),
      );
      toast.success(`已人工改标 ${fid} → ${getFactorRoleMeta(nextRole).label}（刷新不覆盖）`);
      onFactorChanged();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '修改因子角色失败');
    } finally {
      setUpdatingRoleId(null);
    }
  };

  const toggleSelectForMemo = (fid: string) => {
    setSelectedMemoIds((prev) => {
      if (prev.includes(fid)) return prev.filter((x) => x !== fid);
      if (prev.length >= 10) {
        toast.info('单次 AI 打包最多支持 10 个因子（单次 Prompt 省 Token）');
        return prev;
      }
      return [...prev, fid];
    });
  };

  const openBatchMemoDrawer = (presetIds?: string[]) => {
    if (presetIds && presetIds.length > 0) {
      setSelectedMemoIds(presetIds.slice(0, 10));
    } else if (selectedMemoIds.length === 0) {
      const withoutMemo = visibleFactors.filter((f) => !f.ai_memo).slice(0, 6).map((f) => f.factor_id);
      const fallback = visibleFactors.slice(0, 5).map((f) => f.factor_id);
      setSelectedMemoIds(withoutMemo.length > 0 ? withoutMemo : fallback);
    }
    setMemoConfirmPaid(false);
    setMemoDrawerOpen(true);
  };

  const handleGenerateAiMemos = async () => {
    if (selectedMemoIds.length === 0) {
      toast.error('请至少勾选 1 个因子');
      return;
    }
    if (!memoConfirmPaid) {
      toast.error('请先勾选付费 LLM 外发授权（ADR-20 强制门禁）');
      return;
    }
    setGeneratingMemos(true);
    try {
      const res = await generateQuantFactorDossierMemos({
        factor_ids: selectedMemoIds,
        provider: memoProvider,
        confirm_paid_llm: true,
        force_regenerate: memoForceRegen,
        auto_build_missing_dossier: true,
      });
      toast.success(
        `AI 因子档案师完成：新生成 ${res.generated_count} 份，命中永久缓存 ${res.cached_count} 份（本次调用 ${res.llm_calls_made} 次）`,
      );
      if (selectedMemoIds.length === 1) {
        setExpandedMemoId(selectedMemoIds[0]);
      }
      setMemoDrawerOpen(false);
      onFactorChanged();
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'AI 因子说明书生成失败');
    } finally {
      setGeneratingMemos(false);
    }
  };

  const currentCodeOrExpr = (): { mode: QuantComputeMode; codeOrExpr: string; params: Record<string, unknown> } => {
    if (intakeMode === 'dsl') {
      return { mode: 'dsl', codeOrExpr: dslExpr.trim(), params: {} };
    }
    if (intakeMode === 'python_code') {
      return { mode: 'python_code', codeOrExpr: pyCode, params: {} };
    }
    if (intakeMode === 'external_parquet') {
      return { mode: 'external_parquet', codeOrExpr: extPath.trim(), params: { file_path: extPath.trim() } };
    }
    return {
      mode: 'serendipity_template',
      codeOrExpr: selectedTemplateId,
      params: { template_id: selectedTemplateId },
    };
  };

  const handleDryRun = async () => {
    setDryRunning(true);
    setDrawerError(null);
    try {
      const { mode, codeOrExpr, params } = currentCodeOrExpr();
      const resp = await dryRunQuantFactor({
        compute_mode: mode,
        code_or_expr: codeOrExpr,
        params,
        run_audit: true,
      });
      setDryRunResult(resp);
      setLastAudit(resp.audit);
      if (resp.audit && !resp.audit.lookahead_passed) {
        toast.error('未来函数安检门红牌拦截！请检查前视泄漏');
      } else {
        toast.success(`试算完成：${resp.valid_rows.toLocaleString('zh-CN')} 条有效观测`);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setDrawerError(msg);
      toast.error(msg);
    } finally {
      setDryRunning(false);
    }
  };

  const handleRegister = async () => {
    setRegistering(true);
    setDrawerError(null);
    try {
      const { mode, codeOrExpr, params } = currentCodeOrExpr();
      const resp = await registerQuantFactor({
        factor_id: factorId.trim(),
        name: factorName.trim(),
        compute_mode: mode,
        code_or_expr: codeOrExpr,
        category,
        source_kind: sourceKind,
        source_metadata: sourceRef.trim() ? { reference: sourceRef.trim() } : {},
        hypothesis: hypothesis.trim(),
        params,
        direction,
        auto_promote_if_passed: autoPromote,
      });
      setLastAudit(resp.audit);
      if (resp.audit.lookahead_passed) {
        toast.success(`因子 ${resp.factor_id} (${resp.version}) 已冻结入库并落盘缓存`);
        onFactorChanged();
        void loadRegistered();
      } else {
        toast.error(`因子 ${resp.factor_id} 未通过未来函数安检门（状态已阻断为 draft）`);
        void loadRegistered();
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setDrawerError(msg);
      toast.error(msg);
    } finally {
      setRegistering(false);
    }
  };

  const handleQuickRegisterQdc = async (entry: QuantQdcCatalogEntry) => {
    setRegisteringQdcId(entry.factor_id);
    try {
      const resp = await registerQuantFactor({
        factor_id: entry.factor_id,
        name: entry.name,
        compute_mode: 'qdc_native',
        code_or_expr: `${entry.sku}.${entry.column}`,
        category: entry.category,
        source_kind: 'qdc_native',
        source_metadata: { sku: entry.sku, column: entry.column, pit_mode: entry.pit_mode },
        hypothesis: entry.description,
        params: { sku: entry.sku, column: entry.column },
        auto_promote_if_passed: true,
      });
      toast.success(`已纳管 QDC 基准因子：${resp.factor_id} (${resp.status})`);
      onFactorChanged();
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'QDC 因子纳管失败');
    } finally {
      setRegisteringQdcId(null);
    }
  };

  const handlePromote = async (fid: string) => {
    try {
      await promoteQuantFactor(fid, 'validated');
      toast.success(`因子 ${fid} 已晋级为 validated`);
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '晋级失败');
    }
  };

  const handleDeleteFactor = async (item: QuantFactorListItem) => {
    const label = getFactorDisplay(item.factor_id, item.name, item.category, item.direction).fullLabel;
    if (
      !window.confirm(
        `确认物理删除因子「${label}」(${item.factor_id}) 及其缓存 Parquet 吗？\n\n注：不可删防过拟合账本不受影响；若该因子正被现存策略引用将被安全拦截。`,
      )
    ) {
      return;
    }
    try {
      const res = await deleteQuantFactor(item.factor_id);
      toast.success(
        `已删除因子 ${res.factor_id}${res.cache_removed ? '（并清理本地缓存）' : ''}`,
      );
      if (expandedMemoId === item.factor_id) setExpandedMemoId(null);
      void loadRegistered();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '删除因子失败');
    }
  };

  return (
    <section className="quant-card" data-testid="quant-factor-registry-tab">
      <div className="quant-card-header">
        <div className="quant-toolbar">
          <FluidTabs<RegistrySubView>
            options={[
              { id: 'registered', label: `已注册因子库 (${factors.length})`, icon: <Layers size={13} /> },
              { id: 'qdc_catalog', label: `QDC 原生基准目录 (${qdcTotal || '414+'})`, icon: <Database size={13} /> },
              { id: 'gp_candidates', label: 'GP 符号挖掘', icon: <Sparkles size={13} /> },
              { id: 'alpha_evolve', label: 'Alpha-Evolve 假设演进', icon: <Bot size={13} /> },
              { id: 'nlp_alpha', label: '本地 GPU NLP 因子', icon: <Cpu size={13} /> },
            ]}
            value={subView}
            onChange={setSubView}
            ariaLabel="因子视图切换"
            layoutId="quant-factor-subview"
            size="sm"
          />
        </div>

        <div className="quant-toolbar">
          <button
            type="button"
            className="quant-btn"
            onClick={() => void handleRefreshDossiers(staleCount === 0)}
            disabled={refreshingDossiers}
            data-testid="quant-refresh-dossiers-btn"
            title="0-LLM 共享读取 PIT 面板批量刷新因子固化体检档案（保留已有 AI 说明书与人工改标）"
          >
            <RefreshCw size={13} className={refreshingDossiers ? 'animate-spin' : undefined} />
            <span>
              {refreshingDossiers
                ? '0-LLM 刷新档案中…'
                : staleCount > 0
                  ? `刷新过期 0-LLM 档案 (${staleCount})`
                  : '刷新全部 0-LLM 档案'}
            </span>
          </button>
          <button
            type="button"
            className="quant-btn"
            onClick={() => openBatchMemoDrawer()}
            data-testid="quant-open-ai-memo-batch-btn"
            title="按 5–10 因子打包单次 Prompt 省 Token 生成并永久缓存白话说明书"
          >
            <BookOpen size={13} />
            <span>
              AI 打包写说明书{selectedMemoIds.length > 0 ? ` (${selectedMemoIds.length})` : ''}
            </span>
          </button>
          <button
            type="button"
            className="quant-btn"
            onClick={() => void handleSeedClassicFactors()}
            disabled={seedingClassic}
            data-testid="quant-seed-classic-factors-btn"
            title="一键基于现有 PIT 面板物化并注册 12 个正向化经典原子因子（ROIC/毛利率/扣非ROE/低负债/高股息/低PS/120日低波/缩量低换手/20日反转/分析师预期上修与增速/筹码CGO）"
          >
            <Sparkles size={14} />
            <span>{seedingClassic ? '构建 12 经典因子中…' : '一键构建 12 经典因子'}</span>
          </button>
          <button
            type="button"
            className="quant-btn"
            onClick={() => setPaperCopilotOpen(true)}
            data-testid="quant-open-paper-copilot-btn"
          >
            <Bot size={14} />
            <span>Paper-to-Factor 副驾</span>
          </button>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            onClick={() => {
              setDrawerError(null);
              setDrawerOpen(true);
            }}
            data-testid="quant-open-register-drawer"
          >
            <Plus size={14} />
            <span>注册新因子</span>
          </button>
        </div>
      </div>

      {subView === 'registered' ? (
        <div className="sp-bento-12" data-testid="quant-registry-bento">
          {/* Left 8 cols: Search/Filter + Registered Factor Catalog Wide Table */}
          <div className="sp-col-8 quant-canvas-stack" data-testid="quant-registry-main-col">
            {/* Package QF4: Four-Role Filter Capsules */}
            <div
              className="quant-toolbar"
              style={{ flexWrap: 'wrap', gap: 6 }}
              data-testid="quant-role-filter-bar"
            >
              <button
                type="button"
                className={`quant-btn ${roleFilter === 'all' ? 'quant-btn-primary' : ''}`}
                style={{ fontSize: 12, padding: '4px 10px' }}
                onClick={() => setRoleFilter('all')}
                data-testid="quant-role-filter-all"
              >
                全部 ({factors.length})
              </button>
              {FACTOR_ROLE_OPTIONS.map((opt) => {
                const active = roleFilter === opt.role;
                return (
                  <button
                    key={opt.role}
                    type="button"
                    className="quant-btn"
                    title={opt.description}
                    onClick={() => setRoleFilter(opt.role)}
                    data-testid={`quant-role-filter-${opt.role}`}
                    style={{
                      fontSize: 12,
                      padding: '4px 10px',
                      background: active ? opt.badgeStyle.bg : undefined,
                      color: active ? opt.badgeStyle.fg : undefined,
                      borderColor: active ? opt.badgeStyle.border : undefined,
                      fontWeight: active ? 700 : 500,
                    }}
                  >
                    {opt.shortLabel} ({roleCounts[opt.role]})
                  </button>
                );
              })}
            </div>

            <div className="quant-toolbar">
              <div style={{ position: 'relative', display: 'inline-flex', alignItems: 'center' }}>
                <Search size={13} style={{ position: 'absolute', left: 9, color: 'var(--fg-muted)' }} />
                <input
                  className="quant-input"
                  style={{ paddingLeft: 28, width: 210 }}
                  placeholder="搜索因子 ID / 名称…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <select className="quant-select" value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
                <option value="">全部分类</option>
                <option value="style_barra">风格基准</option>
                <option value="quality">质量/稳健</option>
                <option value="valuation">估值</option>
                <option value="dividend">高股息红利</option>
                <option value="low_vol">低波动</option>
                <option value="volume_price">量价/拥挤度</option>
                <option value="reversal">反转</option>
                <option value="analyst">分析师景气</option>
                <option value="chips">筹码结构</option>
                <option value="serendipity_graph">独门·产业链</option>
                <option value="serendipity_event">独门·事件</option>
                <option value="serendipity_news">独门·新闻</option>
                <option value="serendipity_flow">独门·ETF流</option>
                <option value="custom">自定义</option>
              </select>
              <select className="quant-select" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
                <option value="">全部来源</option>
                <option value="qdc_native">QDC 原生</option>
                <option value="in_house">自研</option>
                <option value="academic_paper">学术论文</option>
                <option value="paid_vendor">付费因子库</option>
                <option value="broker_report">券商金工</option>
              </select>
              <select className="quant-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="">全部状态</option>
                <option value="validated">validated</option>
                <option value="testing">testing</option>
                <option value="draft">draft</option>
                <option value="production_paper">production_paper</option>
              </select>
            </div>

            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th style={{ width: 28 }} title="勾选 1–10 个因子打包生成 AI 白话说明书">选</th>
                    <th>因子（维度 · 短名 · 方向）</th>
                    <th>角色定位（可改标）</th>
                    <th>固化体检档案（0-LLM 秒读）</th>
                    <th>状态 / 安检</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', color: 'var(--fg-muted)' }}>
                        加载因子库…
                      </td>
                    </tr>
                  )}
                  {!loading && visibleFactors.length === 0 && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', color: 'var(--fg-muted)' }}>
                        暂无匹配因子，可点击「一键构建 12 经典因子」或「注册新因子」。
                      </td>
                    </tr>
                  )}
                  {visibleFactors.map((item) => {
                    const laOk = Boolean(item.lookahead_passed);
                    const disp = getFactorDisplay(item.factor_id, item.name, item.category, item.direction);
                    const curRole: FactorUsageRole = item.usage_role ?? 'ranking_alpha';
                    const roleMeta = getFactorRoleMeta(curRole);
                    const dossier = item.intake_dossier ?? null;
                    const verdictBadge = getDossierVerdictBadge(dossier?.verdict_level);
                    const isExpanded = expandedMemoId === item.factor_id;
                    const isChecked = selectedMemoIds.includes(item.factor_id);
                    const icMean = dossier?.primary_kpis?.rank_ic_mean ?? item.latest_rank_ic_mean;
                    const icirVal = dossier?.primary_kpis?.rank_icir ?? item.latest_rank_icir;
                    return (
                      <React.Fragment key={item.factor_id}>
                        <tr>
                          <td>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSelectForMemo(item.factor_id)}
                              aria-label={`选择 ${item.factor_id}`}
                            />
                          </td>
                          <td>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                              <span
                                style={{
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  padding: '1px 6px',
                                  borderRadius: 999,
                                  fontSize: 10.5,
                                  fontWeight: 700,
                                  background: disp.badgeStyle.bg,
                                  color: disp.badgeStyle.fg,
                                  border: `1px solid ${disp.badgeStyle.border}`,
                                }}
                              >
                                {disp.dimension}
                              </span>
                              <strong style={{ fontSize: 12.5 }}>{disp.shortName}</strong>
                              <span
                                title={disp.directionHint}
                                style={{
                                  fontSize: 10,
                                  padding: '1px 5px',
                                  borderRadius: 4,
                                  background: disp.direction > 0 ? 'rgba(16,185,129,0.10)' : 'rgba(245,158,11,0.12)',
                                  color: disp.direction > 0 ? '#10b981' : '#d97706',
                                  fontWeight: 600,
                                }}
                              >
                                {disp.directionTag}
                              </span>
                            </div>
                            <div
                              className="font-mono"
                              style={{ fontSize: 10.5, color: 'var(--fg-muted)', marginTop: 2 }}
                              title={item.hypothesis || item.factor_id}
                            >
                              {item.factor_id}
                              {item.active_version ? ` · ${item.active_version}` : ''} · {getCategoryChineseLabel(item.category)} · {getSourceChineseLabel(item.source_kind)}
                            </div>
                          </td>
                          <td>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                              <select
                                className="quant-select"
                                value={curRole}
                                disabled={updatingRoleId === item.factor_id}
                                onChange={(e) => void handleRoleChange(item.factor_id, e.target.value as FactorUsageRole)}
                                data-testid={`quant-role-select-${item.factor_id}`}
                                title={item.usage_role_reason || roleMeta.description}
                                style={{
                                  fontSize: 11.5,
                                  padding: '3px 6px',
                                  background: roleMeta.badgeStyle.bg,
                                  color: roleMeta.badgeStyle.fg,
                                  borderColor: roleMeta.badgeStyle.border,
                                  fontWeight: 600,
                                }}
                              >
                                {FACTOR_ROLE_OPTIONS.map((opt) => (
                                  <option key={opt.role} value={opt.role}>
                                    {opt.shortLabel}
                                  </option>
                                ))}
                              </select>
                              <span style={{ fontSize: 10, color: 'var(--fg-muted)' }}>
                                {item.usage_role_source === 'manual' ? '人工锁定' : '自动判定'}
                              </span>
                            </div>
                          </td>
                          <td data-testid={`quant-dossier-cell-${item.factor_id}`}>
                            {dossier ? (
                              <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                  <span
                                    style={{
                                      fontSize: 10.5,
                                      fontWeight: 700,
                                      padding: '1px 6px',
                                      borderRadius: 999,
                                      color: verdictBadge.color,
                                      background: verdictBadge.bg,
                                    }}
                                  >
                                    {verdictBadge.label}
                                  </span>
                                  <span className="font-mono" style={{ fontSize: 11, fontWeight: 600 }}>
                                    T+{dossier.best_horizon}
                                  </span>
                                  <span style={{ fontSize: 11, color: 'var(--fg-secondary)' }}>
                                    {getUniverseShortLabel(dossier.best_universe_key)}
                                  </span>
                                  <span style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>
                                    实测{dossier.empirical_direction > 0 ? '+1' : '-1'}
                                  </span>
                                  {item.dossier_stale && (
                                    <span
                                      className="quant-badge quant-badge-warn"
                                      style={{ fontSize: 10, padding: '0 5px' }}
                                      data-testid={`quant-dossier-stale-${item.factor_id}`}
                                      title={`PIT 水印已更新至 ${item.pit_watermark ?? '最新'}，可点顶部刷新`}
                                    >
                                      可刷新
                                    </span>
                                  )}
                                </div>
                                <div className="font-mono" style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>
                                  IC {fmtNum(icMean, 4)} · ICIR {fmtNum(icirVal, 2)} · 覆盖 {fmtPct(dossier.coverage_ratio, 0)}
                                </div>
                              </div>
                            ) : (
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span className="quant-badge quant-badge-neutral">待固化</span>
                                <span className="font-mono" style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>
                                  {fmtNum(icMean, 4)} / {fmtNum(icirVal, 2)}
                                </span>
                              </div>
                            )}
                          </td>
                          <td>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 3, alignItems: 'flex-start' }}>
                              <span
                                className={`quant-badge ${
                                  item.status === 'validated' || item.status === 'production_paper'
                                    ? 'quant-badge-ok'
                                    : item.status === 'testing'
                                      ? 'quant-badge-warn'
                                      : 'quant-badge-neutral'
                                }`}
                              >
                                {item.status}
                              </span>
                              {laOk ? (
                                <span className="quant-badge quant-badge-ok">
                                  <ShieldCheck size={10} /> 通过
                                </span>
                              ) : (
                                <span className="quant-badge quant-badge-err">
                                  <ShieldAlert size={10} /> 拦截
                                </span>
                              )}
                            </div>
                          </td>
                          <td>
                            <div className="quant-toolbar" style={{ flexWrap: 'wrap', gap: 4 }}>
                              <button
                                type="button"
                                className="quant-btn"
                                disabled={!item.parquet_rel_path}
                                onClick={() => onEvaluateFactor(item.factor_id)}
                                title="送入单因子检验室"
                              >
                                <ArrowUpRight size={12} />
                                <span>检验</span>
                              </button>
                              <button
                                type="button"
                                className="quant-btn"
                                onClick={() => setExpandedMemoId(isExpanded ? null : item.factor_id)}
                                data-testid={`quant-memo-toggle-${item.factor_id}`}
                                title={item.ai_memo ? '展开已缓存 AI 白话说明书' : '查看或生成 AI 白话说明书'}
                                style={
                                  item.ai_memo
                                    ? {
                                        borderColor: 'rgba(99, 102, 241, 0.35)',
                                        color: '#6366f1',
                                      }
                                    : undefined
                                }
                              >
                                <BookOpen size={12} />
                                <span>{item.ai_memo ? '说明书' : '写说明'}</span>
                              </button>
                              {item.status !== 'validated' && laOk && (
                                <button
                                  type="button"
                                  className="quant-btn"
                                  onClick={() => handlePromote(item.factor_id)}
                                >
                                  晋级
                                </button>
                              )}
                              {item.deletable === false ? (
                                <span
                                  className="quant-badge quant-badge-neutral"
                                  title="Lite-Barra 8 大风格底座因子受风险归因依赖保护，禁止删除"
                                  style={{ display: 'inline-flex', alignItems: 'center', gap: 3, fontSize: 10.5 }}
                                >
                                  <Lock size={10} />
                                  <span>底座</span>
                                </span>
                              ) : (
                                <button
                                  type="button"
                                  className="quant-btn"
                                  onClick={() => void handleDeleteFactor(item)}
                                  data-testid={`quant-delete-factor-${item.factor_id}`}
                                  title="物理删除因子与本地缓存（被策略引用时自动拦截）"
                                  style={{ color: 'var(--color-danger, #ef4444)' }}
                                >
                                  <Trash2 size={12} />
                                  <span>删除</span>
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr data-testid={`quant-memo-card-${item.factor_id}`}>
                            <td colSpan={6} style={{ background: 'var(--bg-subtle)', padding: 12 }}>
                              {item.ai_memo ? (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
                                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                      <BookOpen size={14} style={{ color: '#6366f1' }} />
                                      <strong>AI 因子白话说明书（永久缓存复用）</strong>
                                      <span className="quant-badge quant-badge-neutral">
                                        AI 建议角色：{getFactorRoleMeta(item.ai_memo.recommended_usage_role).shortLabel}
                                      </span>
                                      {item.ai_memo.model && (
                                        <span className="font-mono" style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>
                                          {item.ai_memo.model} · 水印 {item.ai_memo.pit_panel_end_date || '—'}
                                        </span>
                                      )}
                                    </div>
                                    <button
                                      type="button"
                                      className="quant-btn"
                                      style={{ fontSize: 11.5 }}
                                      onClick={() => {
                                        setMemoForceRegen(true);
                                        openBatchMemoDrawer([item.factor_id]);
                                      }}
                                    >
                                      <RefreshCw size={11} />
                                      <span>重生成</span>
                                    </button>
                                  </div>
                                  <div style={{ lineHeight: 1.6 }}>{item.ai_memo.plain_summary}</div>
                                  {item.ai_memo.best_scenarios && (
                                    <div style={{ color: 'var(--fg-secondary)' }}>
                                      <strong>最佳适用场景：</strong>
                                      {item.ai_memo.best_scenarios}
                                    </div>
                                  )}
                                  {item.ai_memo.pairing_suggestions.length > 0 && (
                                    <div style={{ color: 'var(--fg-secondary)' }}>
                                      <strong>互补搭配建议：</strong>
                                      {item.ai_memo.pairing_suggestions.join('；')}
                                    </div>
                                  )}
                                  {item.ai_memo.pitfalls.length > 0 && (
                                    <div style={{ color: '#d97706' }}>
                                      <strong>主要风险陷阱：</strong>
                                      {item.ai_memo.pitfalls.join('；')}
                                    </div>
                                  )}
                                </div>
                              ) : (
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, fontSize: 12 }}>
                                  <span style={{ color: 'var(--fg-muted)' }}>
                                    该因子尚未缓存 AI 白话说明书（生成后永久落库复用，后续零 Token 成本）。
                                  </span>
                                  <button
                                    type="button"
                                    className="quant-btn quant-btn-primary"
                                    onClick={() => {
                                      setMemoForceRegen(false);
                                      openBatchMemoDrawer([item.factor_id]);
                                    }}
                                  >
                                    <Sparkles size={12} />
                                    <span>立即生成说明书（1 次调用）</span>
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right 4 cols: Sticky Aside Rail — Serendipity Builtin Factors + AI Copilot / GP / NLP Entry */}
          <aside className="sp-col-4 sp-sticky-rail quant-aside-stack" data-testid="quant-registry-aside-rail">
            <div className="quant-section-card quant-rail-card">
              <div className="quant-card-header" style={{ marginBottom: 2 }}>
                <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                  <Bot size={15} />
                  <span>AI 因子掘金与多模态入口</span>
                </div>
              </div>
              <div className="quant-rail-row-2">
                <button
                  type="button"
                  className="quant-btn quant-btn-primary"
                  style={{ justifyContent: 'center' }}
                  onClick={() => {
                    setDrawerError(null);
                    setDrawerOpen(true);
                  }}
                >
                  <Plus size={13} />
                  <span>DSL/Py 注册</span>
                </button>
                <button
                  type="button"
                  className="quant-btn"
                  style={{ justifyContent: 'center' }}
                  onClick={() => setPaperCopilotOpen(true)}
                >
                  <Bot size={13} />
                  <span>Paper 副驾</span>
                </button>
                <button
                  type="button"
                  className="quant-btn"
                  style={{ justifyContent: 'center' }}
                  onClick={() => setSubView('gp_candidates')}
                >
                  <Sparkles size={13} />
                  <span>GP 符号挖掘</span>
                </button>
                <button
                  type="button"
                  className="quant-btn"
                  style={{ justifyContent: 'center' }}
                  onClick={() => setSubView('nlp_alpha')}
                >
                  <Cpu size={13} />
                  <span>GPU NLP 因子</span>
                </button>
              </div>
              <button
                type="button"
                className="quant-btn quant-btn-block"
                onClick={() => setSubView('alpha_evolve')}
              >
                <Sparkles size={13} />
                <span>Alpha-Evolve 假设演进引擎</span>
              </button>
            </div>

            <SerendipityBuiltinFactorsCard
              compact
              onRegistered={() => {
                onFactorChanged();
                void loadRegistered();
              }}
            />
          </aside>
        </div>
      ) : subView === 'gp_candidates' ? (
        <GpCandidatesPanel
          universes={universes}
          onAdopted={() => {
            onFactorChanged();
            void loadRegistered();
          }}
        />
      ) : subView === 'alpha_evolve' ? (
        <AlphaEvolvePanel
          universes={universes}
          onAdopted={() => {
            onFactorChanged();
            void loadRegistered();
          }}
        />
      ) : subView === 'nlp_alpha' ? (
        <NlpAlphaPanel
          onBuilt={() => {
            onFactorChanged();
            void loadRegistered();
          }}
        />
      ) : (
        <>
          <div className="quant-toolbar" style={{ marginBottom: 12 }}>
            <input
              className="quant-input"
              style={{ width: 220 }}
              placeholder="搜索 QDC 原生列名（如 rsi / macd / pb）…"
              value={qdcQuery}
              onChange={(e) => setQdcQuery(e.target.value)}
            />
            <select className="quant-select" value={qdcSku} onChange={(e) => setQdcSku(e.target.value)}>
              <option value="">全部 8 个 QDC SKU（{qdcTotal} 列）</option>
              <option value="cn_factor_daily">cn_factor_daily (技术量价 181)</option>
              <option value="cn_valuation_1d">cn_valuation_1d (估值 41)</option>
              <option value="cn_financial_indicator">cn_financial_indicator (PIT财报 127)</option>
              <option value="cn_estimates_consensus">cn_estimates_consensus (一致预期 18)</option>
              <option value="cn_mainflow_1d">cn_mainflow_1d (主力资金 12)</option>
              <option value="cn_chips_perf">cn_chips_perf (筹码胜率 15)</option>
              <option value="cn_auction_1d">cn_auction_1d (集合竞价 12)</option>
              <option value="cn_margin_detail">cn_margin_detail (两融 8)</option>
            </select>
          </div>
          <div className="quant-table-wrap">
            <table className="quant-table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>原生列名</th>
                  <th>分类</th>
                  <th>PIT 对齐模式</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {qdcLoading && (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', color: 'var(--fg-muted)' }}>
                      扫描 QDCData Parquet 目录…
                    </td>
                  </tr>
                )}
                {!qdcLoading &&
                  qdcItems.map((entry) => (
                    <tr key={entry.factor_id}>
                      <td className="font-mono">{entry.sku}</td>
                      <td className="font-mono" style={{ fontWeight: 600 }}>{entry.column}</td>
                      <td><span className="quant-badge quant-badge-neutral">{entry.category}</span></td>
                      <td className="font-mono" style={{ fontSize: 11.5 }}>{entry.pit_mode}</td>
                      <td>
                        <button
                          type="button"
                          className="quant-btn"
                          disabled={registeringQdcId === entry.factor_id}
                          onClick={() => handleQuickRegisterQdc(entry)}
                        >
                          <Plus size={12} />
                          <span>{registeringQdcId === entry.factor_id ? '纳管中…' : '一键纳管'}</span>
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Multi-Modal Factor Registration SlideOverDrawer */}
      <SlideOverDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="注册新因子 · 5 入口工厂 + 未来函数安检门"
        subtitle="支持 DSL 零 eval 表达式、Python 独立子进程沙箱、外部 Parquet/CSV 与 Serendipity 特色模板"
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <FluidTabs<DrawerIntakeMode>
            options={[
              { id: 'dsl', label: 'DSL 表达式', icon: <Sparkles size={13} /> },
              { id: 'python_code', label: 'Python 子进程', icon: <Code2 size={13} /> },
              { id: 'external_parquet', label: 'Parquet/CSV', icon: <FileSpreadsheet size={13} /> },
              { id: 'serendipity_template', label: '特色模板', icon: <FlaskConical size={13} /> },
            ]}
            value={intakeMode}
            onChange={(next) => {
              setIntakeMode(next);
              setDrawerError(null);
            }}
            ariaLabel="因子接入模式"
            layoutId="quant-drawer-intake-mode"
            size="sm"
          />

          <div className="quant-form-grid">
            <div className="quant-field">
              <label>因子 ID（唯一标识）</label>
              <input className="quant-input font-mono" value={factorId} onChange={(e) => setFactorId(e.target.value)} />
            </div>
            <div className="quant-field">
              <label>因子名称</label>
              <input className="quant-input" value={factorName} onChange={(e) => setFactorName(e.target.value)} />
            </div>
            <div className="quant-field">
              <label>分类</label>
              <select className="quant-select" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="momentum">momentum（动量/反转）</option>
                <option value="technical">technical（技术量价）</option>
                <option value="valuation">valuation（估值）</option>
                <option value="fundamental">fundamental（基本面）</option>
                <option value="serendipity_alt">serendipity_alt（特色另类）</option>
                <option value="custom">custom（自定义）</option>
              </select>
            </div>
            <div className="quant-field">
              <label>预期方向</label>
              <select className="quant-select" value={String(direction)} onChange={(e) => setDirection(Number(e.target.value))}>
                <option value="1">+1 正向（值越大收益越高）</option>
                <option value="-1">-1 负向（值越小收益越高）</option>
              </select>
            </div>
          </div>

          {/* Mode-Specific Editor */}
          {intakeMode === 'dsl' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="quant-field">
                <label>DSL 表达式（零 eval 安全 AST 解析）</label>
                <textarea
                  className="quant-textarea"
                  rows={3}
                  value={dslExpr}
                  onChange={(e) => setDslExpr(e.target.value)}
                  data-testid="quant-dsl-input"
                />
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
                点击算子插入（已加载 {dslOperators.length} 个向量化算子）：
              </div>
              <div className="quant-op-chips">
                {dslOperators.slice(0, 42).map((op) => (
                  <button
                    key={op.name}
                    type="button"
                    className="quant-op-chip"
                    title={`${op.sig} — ${op.desc}`}
                    onClick={() => setDslExpr((prev) => `${prev ? `${prev} ` : ''}${op.sig}`)}
                  >
                    {op.name}
                  </button>
                ))}
              </div>
            </div>
          )}

          {intakeMode === 'python_code' && (
            <div className="quant-field">
              <label>Python 因子代码（ADR-18：独立子进程隔离 + AST 预检 + 只读 DataAPI + 60s/2GB 熔断）</label>
              <textarea
                className="quant-textarea"
                rows={10}
                value={pyCode}
                onChange={(e) => setPyCode(e.target.value)}
              />
            </div>
          )}

          {intakeMode === 'external_parquet' && (
            <div className="quant-field">
              <label>本地 Parquet / CSV 文件绝对路径（自动归一化 A 股代码并剔除 B 股/.NQ）</label>
              <input
                className="quant-input font-mono"
                placeholder="例如 D:\数据\vendor_factors\alpha_001.parquet"
                value={extPath}
                onChange={(e) => setExtPath(e.target.value)}
              />
            </div>
          )}

          {intakeMode === 'serendipity_template' && (
            <div className="quant-field">
              <label>Serendipity 特色衍生模板（严守 ADR-02 / ADR-05 / ADR-14）</label>
              <select
                className="quant-select"
                value={selectedTemplateId}
                onChange={(e) => setSelectedTemplateId(e.target.value)}
              >
                {(serTemplates.length > 0
                  ? serTemplates
                  : [
                      { template_id: 'graph_upstream_momentum', name: '产业链上游动量溢出', description: '', adr_notes: '' },
                      { template_id: 'news_positive_catalyst_density', name: '近 K 日冻结正向新闻催化密度', description: '', adr_notes: '' },
                      { template_id: 'board_leader_diffusion', name: '东财板块龙头领涨扩散分', description: '', adr_notes: '' },
                    ]
                ).map((t) => (
                  <option key={t.template_id} value={t.template_id}>
                    {t.name} ({t.template_id})
                  </option>
                ))}
              </select>
              {serTemplates.find((t) => t.template_id === selectedTemplateId) && (
                <div style={{ fontSize: 12, color: 'var(--fg-muted)', marginTop: 4 }}>
                  {serTemplates.find((t) => t.template_id === selectedTemplateId)?.adr_notes}
                </div>
              )}
            </div>
          )}

          {/* Paper / Paid Vendor Provenance Card */}
          <div className="quant-card" style={{ padding: 12 }}>
            <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 8 }}>论文 / 付费因子库溯源卡</div>
            <div className="quant-form-grid">
              <div className="quant-field">
                <label>来源类型</label>
                <select
                  className="quant-select"
                  value={sourceKind}
                  onChange={(e) => setSourceKind(e.target.value as QuantSourceKind)}
                >
                  <option value="in_house">in_house（自研）</option>
                  <option value="academic_paper">academic_paper（学术论文）</option>
                  <option value="paid_vendor">paid_vendor（付费因子库）</option>
                  <option value="broker_report">broker_report（券商研报）</option>
                  <option value="qdc_native">qdc_native（QDC 原生）</option>
                </select>
              </div>
              <div className="quant-field">
                <label>论文 DOI / 供应商 / 研报编号</label>
                <input
                  className="quant-input"
                  placeholder="可选，例如 WorldQuant 101 #006"
                  value={sourceRef}
                  onChange={(e) => setSourceRef(e.target.value)}
                />
              </div>
            </div>
            <div className="quant-field" style={{ marginTop: 8 }}>
              <label>经济学逻辑与失效边界假设</label>
              <input className="quant-input" value={hypothesis} onChange={(e) => setHypothesis(e.target.value)} />
            </div>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginTop: 8, fontSize: 12 }}>
              <input type="checkbox" checked={autoPromote} onChange={(e) => setAutoPromote(e.target.checked)} />
              <span>通过未来函数安检门后自动晋级为 validated</span>
            </label>
          </div>

          {drawerError && (
            <div className="quant-badge quant-badge-err" style={{ padding: '8px 10px', borderRadius: 8, whiteSpace: 'normal' }}>
              {drawerError}
            </div>
          )}

          <div className="quant-toolbar">
            <button
              type="button"
              className="quant-btn"
              onClick={handleDryRun}
              disabled={dryRunning || registering}
              data-testid="quant-dry-run-btn"
            >
              <Play size={13} />
              <span>{dryRunning ? '试算与安检中…' : '即时试算与安检'}</span>
            </button>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={handleRegister}
              disabled={registering || dryRunning}
              data-testid="quant-register-submit-btn"
            >
              <ShieldCheck size={13} />
              <span>{registering ? '冻结注册中…' : '冻结注册入库'}</span>
            </button>
          </div>

          {dryRunResult && (
            <div style={{ fontSize: 12, color: 'var(--fg-muted)' }}>
              试算快照：共 {dryRunResult.row_count.toLocaleString('zh-CN')} 行，有效 {dryRunResult.valid_rows.toLocaleString('zh-CN')} 行，SHA-256 <code>{dryRunResult.code_sha256.slice(0, 12)}</code>
            </div>
          )}

          {lastAudit && <AuditPanel audit={lastAudit} />}
        </div>
      </SlideOverDrawer>

      <CopilotPaperFactorDrawer
        open={paperCopilotOpen}
        onClose={() => setPaperCopilotOpen(false)}
        onOneStopRegistered={() => {
          onFactorChanged();
          void loadRegistered();
        }}
        onLoadDraftToRegistry={(prefill: CompiledFactorPrefill) => {
          setFactorId(`paper_${Date.now().toString(36).slice(-5)}`);
          setFactorName(prefill.name);
          setCategory(prefill.category);
          setHypothesis(prefill.hypothesis);
          setDirection(prefill.direction);
          setSourceKind(prefill.source_kind);
          setSourceRef(prefill.source_ref);
          setIntakeMode(prefill.compute_mode);
          if (prefill.compute_mode === 'dsl') {
            setDslExpr(prefill.code_or_expr);
          } else {
            setPyCode(prefill.code_or_expr);
          }
          setDrawerError(null);
          setDrawerOpen(true);
          toast.success('已将编译草案预填至注册抽屉，请人工复核后试算入库');
        }}
      />

      {/* Package QF4: AI Factor Dossier Archivist Batch Drawer */}
      <SlideOverDrawer
        open={memoDrawerOpen}
        onClose={() => setMemoDrawerOpen(false)}
        title="AI 因子档案师 · 打包写白话说明书（省 Token）"
        subtitle="将 1–10 个因子的 <1 KB 固化统计摘要合并为单次 Prompt，生成后永久缓存至本地数据库"
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-ai-memo-batch-drawer">
          <div className="quant-card" style={{ padding: 10, fontSize: 12 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
              <strong>调用预算与模型通道</strong>
              {copilotStatus?.mock_transport_active && (
                <span className="quant-badge quant-badge-ok">隔离 Mock 态（llm_calls=0）</span>
              )}
            </div>
            <div style={{ color: 'var(--fg-secondary)', marginBottom: 8 }}>
              已选 <strong>{selectedMemoIds.length}</strong> / 10 个因子，预计最多调用{' '}
              <strong>1 次</strong> 付费 LLM（已缓存且未强制重生的因子自动跳过零费用）。
            </div>
            <div className="quant-form-grid">
              <label className="quant-field">
                <span>模型通道</span>
                <select
                  className="quant-select"
                  value={memoProvider}
                  onChange={(e) => setMemoProvider(e.target.value as 'deepseek' | 'qwen')}
                >
                  <option value="deepseek">DeepSeek（绑定默认通道）</option>
                  <option value="qwen">百炼 Qwen</option>
                </select>
              </label>
              <label
                className="quant-field"
                style={{ justifyContent: 'flex-end', flexDirection: 'row', alignItems: 'center', gap: 6 }}
              >
                <input
                  type="checkbox"
                  checked={memoForceRegen}
                  onChange={(e) => setMemoForceRegen(e.target.checked)}
                />
                <span>强制重生成已缓存说明书</span>
              </label>
            </div>
          </div>

          <div className="quant-card" style={{ padding: 10 }}>
            <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>
              勾选待生成说明书的因子（最多 10 个）
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 220, overflowY: 'auto' }}>
              {factors.map((f) => {
                const checked = selectedMemoIds.includes(f.factor_id);
                const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                return (
                  <label
                    key={f.factor_id}
                    className="quant-op-chip"
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 5,
                      borderColor: checked ? '#6366f1' : undefined,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleSelectForMemo(f.factor_id)}
                    />
                    <span>{disp.shortName}</span>
                    {f.ai_memo && <span style={{ fontSize: 10, color: '#10b981' }}>已缓存</span>}
                  </label>
                );
              })}
            </div>
          </div>

          <label
            className="quant-card"
            style={{ padding: '8px 10px', display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 12 }}
          >
            <input
              type="checkbox"
              checked={memoConfirmPaid}
              onChange={(e) => setMemoConfirmPaid(e.target.checked)}
              data-testid="quant-ai-memo-confirm-paid"
            />
            <span>
              <strong>显式授权付费 LLM 外发（confirm_paid_llm=true）</strong>：仅发送 &lt;8 KB 确定性统计摘要，绝不预测个股涨跌。
            </span>
          </label>

          <div className="quant-toolbar">
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={generatingMemos || !memoConfirmPaid || selectedMemoIds.length === 0}
              onClick={() => void handleGenerateAiMemos()}
              data-testid="quant-ai-memo-submit-btn"
            >
              <Sparkles size={13} />
              <span>
                {generatingMemos
                  ? '打包生成并缓存说明书中…'
                  : `生成并永久缓存说明书（${selectedMemoIds.length} 因子 · 1 次调用）`}
              </span>
            </button>
          </div>
        </div>
      </SlideOverDrawer>
    </section>
  );
}
