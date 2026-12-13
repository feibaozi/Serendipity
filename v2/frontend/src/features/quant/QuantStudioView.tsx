import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Cpu,
  Database,
  FlaskConical,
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
import { FluidTabs, toast } from '../../components/ui';
import { FactorRegistryTab } from './FactorRegistryTab';
import { SingleFactorLabTab } from './SingleFactorLabTab';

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

export default function QuantStudioView() {
  const [activeTab, setActiveTab] = useState<QuantTabKey>('factors');
  const [pitStatus, setPitStatus] = useState<QuantPitStatus | null>(null);
  const [pitLoading, setPitLoading] = useState(true);
  const [pitRefreshing, setPitRefreshing] = useState(false);
  const [seedingBarra, setSeedingBarra] = useState(false);
  const [universes, setUniverses] = useState<{ builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] }>({
    builtins: [],
    customs: [],
  });
  const [selectedFactorForEval, setSelectedFactorForEval] = useState<string>('style_value_bp');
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
    try {
      await refreshQuantPitPanels(undefined, true);
      toast.success('已基于只读 QDCData 重建 PIT 日频面板');
      await loadHeaderData();
      setRefreshTick((t) => t + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'PIT 面板刷新失败');
    } finally {
      setPitRefreshing(false);
    }
  };

  const handleSeedBarra = async () => {
    setSeedingBarra(true);
    try {
      await seedQuantLiteBarra();
      toast.success('已物化并刷新 8 大 Lite-Barra 风格因子缓存');
      setRefreshTick((t) => t + 1);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Lite-Barra 风格因子物化失败');
    } finally {
      setSeedingBarra(false);
    }
  };

  const handleOpenInSingleEval = (factorId: string) => {
    setSelectedFactorForEval(factorId);
    setActiveTab('single_eval');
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
          onChange={setActiveTab}
          ariaLabel="量化工作坊模块切换"
          layoutId="quant-studio-tabs"
          size="md"
        />
        <span style={{ fontSize: 12, color: 'var(--fg-muted)' }}>
          ADR-05 严守：量化指标独立研究，绝不反向修改主观研究总分 · 0 LLM 外发
        </span>
      </div>

      {/* Tab Content */}
      {activeTab === 'factors' && (
        <FactorRegistryTab
          refreshTick={refreshTick}
          onEvaluateFactor={handleOpenInSingleEval}
          onFactorChanged={() => setRefreshTick((t) => t + 1)}
        />
      )}

      {activeTab === 'single_eval' && (
        <SingleFactorLabTab
          initialFactorId={selectedFactorForEval}
          universes={universes}
          refreshTick={refreshTick}
          onUniversesChanged={loadHeaderData}
        />
      )}

      {activeTab === 'strategies' && (
        <section className="quant-roadmap-card">
          <div className="quant-card-title">
            <Cpu size={16} />
            <span>Tab 3 · 策略库与构建器（包 Q2A 后端 + 包 Q2D 前端点亮）</span>
          </div>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--fg-secondary)' }}>
            将承接多因子合成（等权 / 滚动 ICIR / 半衰期 / 对称与施密特正交）、声明式无代码策略配置（宇宙 → 因子 → 调仓周期与买卖 Rank Buffer → 规则权重 → 市场环境温度计仓位缩放器）与 <code>Data → Factor → Strategy → Run</code> 血缘图谱。
          </p>
        </section>
      )}

      {activeTab === 'backtest' && (
        <section className="quant-roadmap-card">
          <div className="quant-card-title">
            <LineChart size={16} />
            <span>Tab 4 · 双引擎回测实验室（包 Q2B–Q2D 点亮）</span>
          </div>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--fg-secondary)' }}>
            将提供极速向量化 + A 股高保真事件撮合双引擎（T+1 冻结、100 股整手、真实涨跌停与一字板拦截、停牌顺延、除权分红送转、参与率与平方根冲击成本、受阻委托审计穿透）及 2–5 次运行同图 SVG 对比。
          </p>
        </section>
      )}

      {activeTab === 'attribution' && (
        <section className="quant-roadmap-card">
          <div className="quant-card-title">
            <ShieldAlert size={16} />
            <span>Tab 5 · 防过拟合与深度归因（SOP 14 · Phase Q3）</span>
          </div>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--fg-secondary)' }}>
            将提供 Trial Counter / DSR、CPCV &amp; PBO、Walk-Forward、Lite-Barra 8 风格 + 申万行业 WLS 归因、Brinson 归因与资金容量衰减曲线。
          </p>
        </section>
      )}

      {activeTab === 'paper' && (
        <section className="quant-roadmap-card">
          <div className="quant-card-title">
            <FlaskConical size={16} />
            <span>Tab 6 · 盘后模拟盘 Paper Trading（SOP 14 · Phase Q3）</span>
          </div>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--fg-secondary)' }}>
            严守「非自动下单、自动调度默认关闭」，手动联动 <code>qdc_eod_update</code> 推进样本外记账、产出次日建议调仓清单与纯剪贴板 Obsidian 研报卡片导出。
          </p>
        </section>
      )}
    </div>
  );
}
