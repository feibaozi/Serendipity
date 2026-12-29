import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  Database,
  Layers,
  LineChart,
  RefreshCw,
  ShieldAlert,
  ShoppingBasket,
  Sparkles,
  Wallet,
  X,
} from 'lucide-react';
import type { CompareCarryContext } from '../../api/stocks';
import {
  fetchQuantPitStatus,
  fetchQuantUniverses,
  refreshQuantPitPanels,
  seedQuantLiteBarra,
  type QuantPitStatus,
  type QuantUniverseItem,
} from '../../api/quant';
import { FluidTabs, KeepAlivePane, toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import { AttributionAndOverfitTab } from './AttributionAndOverfitTab';
import { BacktestLabTab } from './BacktestLabTab';
import type { AiTuningDraftPayload } from './CopilotPostmortemCard';
import { FactorRegistryTab } from './FactorRegistryTab';
import { PaperTradingTab } from './PaperTradingTab';
import { getFactorDisplay } from './factorDisplay';
import { SingleFactorLabTab } from './SingleFactorLabTab';
import { StrategyBuilderTab } from './StrategyBuilderTab';
import { useRequestGuard } from './useLatestAsync';

type QuantTabKey =
  | 'factors'
  | 'single_eval'
  | 'strategies'
  | 'backtest'
  | 'attribution'
  | 'paper';

const TAB_OPTIONS: Array<{ id: QuantTabKey; label: string; icon: React.ReactNode }> = [
  { id: 'factors', label: '因子库与注册台', icon: <Layers size={14} /> },
  { id: 'single_eval', label: '单因子检验室', icon: <BarChart3 size={14} /> },
  { id: 'strategies', label: '策略库与构建器', icon: <Cpu size={14} /> },
  { id: 'backtest', label: '回测实验室', icon: <LineChart size={14} /> },
  { id: 'attribution', label: '防过拟合与归因', icon: <ShieldAlert size={14} /> },
  { id: 'paper', label: '盘后模拟盘', icon: <Wallet size={14} /> },
];

export interface QuantStudioViewProps {
  externalTab?: string;
  onTabChange?: (tab: QuantTabKey) => void;
  onOpenTerminal1m?: (symbol: string, tradeDate: string) => void;
  onOpenStock?: (symbol: string) => void;
  onCarryToCompare?: (ctx: CompareCarryContext) => void;
}

const FACTOR_CART_STORAGE_KEY = 'serendipity.quant.factorCart.v1';

function loadInitialFactorCart(): string[] {
  try {
    const raw = window.localStorage.getItem(FACTOR_CART_STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return parsed.filter((x): x is string => typeof x === 'string' && x.trim().length > 0);
    }
  } catch {
    // ignore storage errors
  }
  return [];
}

function normalizeQuantSymbol(code: string): string {
  const s = code.trim().toUpperCase();
  if (s.endsWith('.XSHE')) return `${s.slice(0, -5)}.SZ`;
  if (s.endsWith('.XSHG')) return `${s.slice(0, -5)}.SH`;
  if (s.endsWith('.XBSE') || s.endsWith('.XBEI') || s.endsWith('.BSE')) {
    return `${s.slice(0, s.lastIndexOf('.'))}.BJ`;
  }
  return s;
}

const VALID_QUANT_TABS: ReadonlySet<string> = new Set([
  'factors',
  'single_eval',
  'strategies',
  'backtest',
  'attribution',
  'paper',
]);

export default function QuantStudioView({
  externalTab,
  onTabChange,
  onOpenTerminal1m,
  onOpenStock,
  onCarryToCompare,
}: QuantStudioViewProps = {}) {
  const bgTasks = useBackgroundTasks();
  const [activeTab, setActiveTab] = useState<QuantTabKey>(() => {
    const fromUrl = new URLSearchParams(window.location.search).get('quant_tab');
    if (fromUrl && VALID_QUANT_TABS.has(fromUrl)) return fromUrl as QuantTabKey;
    return 'factors';
  });

  useEffect(() => {
    if (externalTab && VALID_QUANT_TABS.has(externalTab)) {
      setActiveTab(externalTab as QuantTabKey);
    }
  }, [externalTab]);

  const handleSelectTab = useCallback(
    (next: QuantTabKey) => {
      setActiveTab(next);
      onTabChange?.(next);
    },
    [onTabChange],
  );

  const handleOpenStockNormalized = useCallback(
    (symbol: string) => {
      onOpenStock?.(normalizeQuantSymbol(symbol));
    },
    [onOpenStock],
  );

  const handleCarryToCompareNormalized = useCallback(
    (ctx: CompareCarryContext) => {
      onCarryToCompare?.({
        ...ctx,
        symbols: ctx.symbols.map(normalizeQuantSymbol),
        benchmark: ctx.benchmark ? normalizeQuantSymbol(ctx.benchmark) : ctx.benchmark,
      });
    },
    [onCarryToCompare],
  );
  const [pitStatus, setPitStatus] = useState<QuantPitStatus | null>(null);
  const [pitLoading, setPitLoading] = useState(true);
  const [pitRefreshing, setPitRefreshing] = useState(false);
  const [seedingBarra, setSeedingBarra] = useState(false);
  const [universes, setUniverses] = useState<{ builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] }>({
    builtins: [],
    customs: [],
  });
  const [selectedFactorForEval, setSelectedFactorForEval] = useState<string>('style_value_bp');
  const [selectedStrategyForBacktest, setSelectedStrategyForBacktest] = useState<string>('');
  const [selectedRunForAttribution, setSelectedRunForAttribution] = useState<string>('');
  const [selectedStrategyForPaper, setSelectedStrategyForPaper] = useState<string>('');
  const [factorCart, setFactorCart] = useState<string[]>(() => loadInitialFactorCart());
  const [importCartSignal, setImportCartSignal] = useState(0);
  const [pendingAiTuningDraft, setPendingAiTuningDraft] = useState<AiTuningDraftPayload | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    try {
      window.localStorage.setItem(FACTOR_CART_STORAGE_KEY, JSON.stringify(factorCart));
    } catch {
      // ignore storage errors
    }
  }, [factorCart]);

  const handleAddToFactorCart = useCallback((factorId: string) => {
    const clean = factorId.trim();
    if (!clean) return;
    setFactorCart((prev) => {
      if (prev.includes(clean)) {
        toast.info(`因子 ${clean} 已在候选篮中`);
        return prev;
      }
      toast.success(`已将 ${clean} 加入策略候选篮（当前 ${prev.length + 1} 个）`);
      return [...prev, clean];
    });
  }, []);

  const handleRemoveFromFactorCart = useCallback((factorId: string) => {
    setFactorCart((prev) => prev.filter((x) => x !== factorId));
  }, []);

  const handleClearFactorCart = useCallback(() => {
    setFactorCart([]);
  }, []);

  const handleBuildStrategyFromCart = useCallback(
    (ensureFactorId?: string) => {
      if (ensureFactorId && ensureFactorId.trim()) {
        const clean = ensureFactorId.trim();
        setFactorCart((prev) => (prev.includes(clean) ? prev : [...prev, clean]));
      }
      setImportCartSignal((s) => s + 1);
      handleSelectTab('strategies');
    },
    [handleSelectTab],
  );

  const handleSendRunToAttribution = useCallback(
    (runId: string) => {
      if (!runId) return;
      setSelectedRunForAttribution(runId);
      handleSelectTab('attribution');
    },
    [handleSelectTab],
  );

  const handleDeployStrategyToPaper = useCallback(
    (strategyId: string) => {
      if (!strategyId) return;
      setSelectedStrategyForPaper(strategyId);
      handleSelectTab('paper');
    },
    [handleSelectTab],
  );

  const handleApplyAiPatchToBuilder = useCallback(
    (draft: AiTuningDraftPayload) => {
      setPendingAiTuningDraft(draft);
      handleSelectTab('strategies');
    },
    [handleSelectTab],
  );

  const headerGuard = useRequestGuard();

  const loadHeaderData = useCallback(async () => {
    const token = headerGuard.nextToken();
    setPitLoading(true);
    try {
      const [status, univ] = await Promise.all([
        fetchQuantPitStatus(),
        fetchQuantUniverses(),
      ]);
      if (!headerGuard.isCurrent(token)) return;
      setPitStatus(status);
      setUniverses(univ);
    } catch (err) {
      if (headerGuard.isCurrent(token)) {
        toast.error(err instanceof Error ? err.message : '加载量化工作坊 PIT 水位失败');
      }
    } finally {
      if (headerGuard.isCurrent(token)) setPitLoading(false);
    }
  }, [headerGuard]);

  useEffect(() => {
    void loadHeaderData();
  }, [loadHeaderData]);

  const handleRefreshPit = async () => {
    setPitRefreshing(true);
    const taskId = bgTasks.registerTask({
      id: `quant_pit:${Date.now()}`,
      kind: 'quant_job',
      title: '重建量化 PIT 日频面板',
      stageText: '基于只读 QDCData 刷新列式面板…',
      targetView: 'quant',
    });
    try {
      await refreshQuantPitPanels(undefined, true);
      bgTasks.completeTask(taskId, { stageText: 'PIT 面板重建完成' });
      toast.success('已基于只读 QDCData 重建 PIT 日频面板');
      await loadHeaderData();
      setRefreshTick((t) => t + 1);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'PIT 面板刷新失败';
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setPitRefreshing(false);
    }
  };

  const handleSeedBarra = async () => {
    setSeedingBarra(true);
    const taskId = bgTasks.registerTask({
      id: `quant_barra:${Date.now()}`,
      kind: 'quant_job',
      title: '物化 Lite-Barra 8 风格因子',
      stageText: '正在刷新风格因子缓存…',
      targetView: 'quant',
    });
    try {
      await seedQuantLiteBarra();
      bgTasks.completeTask(taskId, { stageText: '8 大 Lite-Barra 风格因子已物化' });
      toast.success('已物化并刷新 8 大 Lite-Barra 风格因子缓存');
      setRefreshTick((t) => t + 1);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Lite-Barra 风格因子物化失败';
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setSeedingBarra(false);
    }
  };

  const handleOpenInSingleEval = (factorId: string) => {
    setSelectedFactorForEval(factorId);
    handleSelectTab('single_eval');
  };

  const handleSendStrategyToBacktest = (strategyId: string) => {
    setSelectedStrategyForBacktest(strategyId);
    handleSelectTab('backtest');
  };

  const guard = pitStatus?.sample_adequacy;

  return (
    <div className="quant-studio-shell" data-testid="quant-studio-view">
      {/* Top PIT Watermark & Action Strip */}
      <section className="quant-status-strip" aria-label="量化 PIT 数据底座水位">
        <div className="quant-status-metrics">
          <span className="quant-status-pill">
            <Database size={13} />
            <strong>PIT 面板</strong>
            {pitLoading ? '检测中…' : pitStatus?.ready ? (
              <span className="quant-badge quant-badge-ok">
                <CheckCircle2 size={11} /> 就绪
              </span>
            ) : (
              <span className="quant-badge quant-badge-err">未构建</span>
            )}
          </span>
          {pitStatus?.ready && (
            <>
              <span className="quant-status-pill">
                区间：{pitStatus.min_trade_day} ~ {pitStatus.max_trade_day}（{pitStatus.trading_days} 交易日）
              </span>
              <span className="quant-status-pill">
                标的：{pitStatus.instrument_count.toLocaleString('zh-CN')} 只 A 股 · {pitStatus.row_count.toLocaleString('zh-CN')} 行
              </span>
              <span className="quant-status-pill">
                宽基成分口径：{pitStatus.index_cons_mode}
              </span>
              <span className="quant-status-pill">
                自定义股票池：{universes.customs.length} 个
              </span>
            </>
          )}
        </div>

        <div className="quant-toolbar">
          <button
            type="button"
            className="quant-btn"
            onClick={handleSeedBarra}
            disabled={seedingBarra || !pitStatus?.ready}
            title="计算并缓存 8 大 Lite-Barra 基础风格因子"
          >
            <Sparkles size={13} />
            <span>{seedingBarra ? '物化中…' : '刷新 8 风格缓存'}</span>
          </button>
          <button
            type="button"
            className="quant-btn"
            onClick={handleRefreshPit}
            disabled={pitRefreshing}
            title="从只读 D:/数据/QDCData 重建 PIT 日频面板"
          >
            <RefreshCw size={13} />
            <span>{pitRefreshing ? '重建中…' : '刷新 PIT 面板'}</span>
          </button>
        </div>
      </section>

      {/* ADR-19 Sample-Adequacy Guard Strip */}
      {guard && (
        <div
          className="quant-guard-banner"
          data-level={guard.level}
          role="status"
          data-testid="quant-sample-adequacy-banner"
        >
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-0.5">
              <span className="quant-guard-badge">{guard.badge}</span>
              <strong style={{ fontSize: 12.5 }}>ADR-19 样本跨度自感知门禁（{guard.trading_days} 日）</strong>
            </div>
            <div>{guard.warning || '样本跨度已满足跨周期统计检验要求。'}</div>
          </div>
        </div>
      )}

      {/* 6-Tab FluidTabs Navigation */}
      <div className="quant-tabs-bar">
        <FluidTabs<QuantTabKey>
          options={TAB_OPTIONS}
          value={activeTab}
          onChange={handleSelectTab}
          ariaLabel="量化工作坊模块切换"
          layoutId="quant-studio-tabs"
          size="md"
        />
        <span style={{ fontSize: 12, color: 'var(--fg-muted)' }}>
          ADR-05 严守：量化指标独立研究，绝不反向修改主观研究总分 · 0 LLM 外发
        </span>
      </div>

      {/* Factor Cart Compact Strip (shown whenever >= 1 factor is queued) */}
      {factorCart.length > 0 && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs"
          style={{
            borderColor: 'var(--accent)',
            background: 'var(--accent-soft, rgba(56, 189, 248, 0.08))',
            color: 'var(--fg-primary)',
          }}
          data-testid="quant-factor-cart-bar"
        >
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--accent)' }}>
              <ShoppingBasket size={13} />
              <span>因子候选篮 ({factorCart.length})</span>
            </span>
            {factorCart.map((fid) => {
              const disp = getFactorDisplay(fid);
              return (
                <span
                  key={fid}
                  title={`${disp.fullLabel} (${fid})`}
                  className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] border"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    background: 'var(--bg-surface, var(--surface-1))',
                  }}
                >
                  <span>{disp.fullLabel}</span>
                  <button
                    type="button"
                    aria-label={`移出 ${disp.fullLabel}`}
                    onClick={() => handleRemoveFromFactorCart(fid)}
                    className="border-0 bg-transparent p-0 cursor-pointer inline-flex items-center"
                    style={{ color: 'var(--fg-muted)' }}
                  >
                    <X size={11} />
                  </button>
                </span>
              );
            })}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              className="quant-btn"
              onClick={handleClearFactorCart}
              data-testid="quant-factor-cart-clear"
            >
              清空
            </button>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={() => handleBuildStrategyFromCart()}
              data-testid="quant-factor-cart-build-btn"
            >
              <span>带入策略构建器</span>
              <ArrowRight size={12} />
            </button>
          </div>
        </div>
      )}

      {/* Tab Content (Lazy-Mount + Keep-Alive) */}
      <KeepAlivePane active={activeTab === 'factors'} paneId="quant-factors">
        <FactorRegistryTab
          universes={universes}
          refreshTick={refreshTick}
          onEvaluateFactor={handleOpenInSingleEval}
          onFactorChanged={() => setRefreshTick((t) => t + 1)}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'single_eval'} paneId="quant-single-eval">
        <SingleFactorLabTab
          initialFactorId={selectedFactorForEval}
          universes={universes}
          refreshTick={refreshTick}
          onUniversesChanged={loadHeaderData}
          onOpenTerminal1m={onOpenTerminal1m}
          factorCart={factorCart}
          onAddToFactorCart={handleAddToFactorCart}
          onBuildStrategyFromCart={handleBuildStrategyFromCart}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'strategies'} paneId="quant-strategies">
        <StrategyBuilderTab
          universes={universes}
          refreshTick={refreshTick}
          onSendToBacktest={handleSendStrategyToBacktest}
          factorCart={factorCart}
          importCartSignal={importCartSignal}
          pendingAiTuningDraft={pendingAiTuningDraft}
          onConsumeAiTuningDraft={() => setPendingAiTuningDraft(null)}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'backtest'} paneId="quant-backtest">
        <BacktestLabTab
          initialStrategyId={selectedStrategyForBacktest}
          refreshTick={refreshTick}
          onSendRunToAttribution={handleSendRunToAttribution}
          onApplyAiPatchToBuilder={handleApplyAiPatchToBuilder}
          onOpenStock={onOpenStock ? handleOpenStockNormalized : undefined}
          onCarryToCompare={onCarryToCompare ? handleCarryToCompareNormalized : undefined}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'attribution'} paneId="quant-attribution">
        <AttributionAndOverfitTab
          refreshTick={refreshTick}
          initialRunId={selectedRunForAttribution}
          onDeployStrategyToPaper={handleDeployStrategyToPaper}
          onApplyAiPatchToBuilder={handleApplyAiPatchToBuilder}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'paper'} paneId="quant-paper">
        <PaperTradingTab
          refreshTick={refreshTick}
          initialStrategyId={selectedStrategyForPaper}
          onOpenStock={onOpenStock ? handleOpenStockNormalized : undefined}
          onCarryToCompare={onCarryToCompare ? handleCarryToCompareNormalized : undefined}
        />
      </KeepAlivePane>
    </div>
  );
}
