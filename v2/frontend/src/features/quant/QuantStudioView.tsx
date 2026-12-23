import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Cpu,
  Database,
  Layers,
  LineChart,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Wallet,
} from 'lucide-react';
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
import { FactorRegistryTab } from './FactorRegistryTab';
import { PaperTradingTab } from './PaperTradingTab';
import { SingleFactorLabTab } from './SingleFactorLabTab';
import { StrategyBuilderTab } from './StrategyBuilderTab';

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
  const [refreshTick, setRefreshTick] = useState(0);

  const loadHeaderData = useCallback(async () => {
    setPitLoading(true);
    try {
      const [status, univ] = await Promise.all([
        fetchQuantPitStatus(),
        fetchQuantUniverses(),
      ]);
      setPitStatus(status);
      setUniverses(univ);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载量化工作坊 PIT 水位失败');
    } finally {
      setPitLoading(false);
    }
  }, []);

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
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'strategies'} paneId="quant-strategies">
        <StrategyBuilderTab
          universes={universes}
          refreshTick={refreshTick}
          onSendToBacktest={handleSendStrategyToBacktest}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'backtest'} paneId="quant-backtest">
        <BacktestLabTab
          initialStrategyId={selectedStrategyForBacktest}
          refreshTick={refreshTick}
        />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'attribution'} paneId="quant-attribution">
        <AttributionAndOverfitTab refreshTick={refreshTick} />
      </KeepAlivePane>

      <KeepAlivePane active={activeTab === 'paper'} paneId="quant-paper">
        <PaperTradingTab refreshTick={refreshTick} />
      </KeepAlivePane>
    </div>
  );
}
