import { useMemo, useState } from 'react';
import { AlertTriangle, BookOpenCheck, LineChart, RefreshCw, SlidersHorizontal } from 'lucide-react';
import type { HypothesisReviewItem } from '../api/backtests';
import { FluidTabs, KeepAlivePane } from './ui';
import { BacktestBasketForm } from './backtest/BacktestBasketForm';
import { BacktestResultSummary } from './backtest/BacktestResultSummary';
import { type BacktestPanelProps } from './backtest/BacktestTypes';
import { HypothesisReviewTab } from '../features/backtest/HypothesisReviewTab';

export type { BacktestPanelProps };

type ValidationSubMode = 'scenario' | 'hypothesis';

export function BacktestPanel({
  readiness,
  benchmarkCoverage,
  benchmarkCoverageLoading,
  benchmarkCoverageError,
  run,
  analytics,
  analyticsLoading,
  analyticsError,
  industryAttribution,
  industryAttributionLoading,
  industryAttributionError,
  industryCurve,
  industryCurveLoading,
  industryCurveError,
  historicalRuns,
  selectedRunId,
  historicalRunsLoading,
  historicalRunsError,
  onRefreshHistoricalRuns,
  onCostModelChange,
  onBuyCostBpsChange,
  onSellCostBpsChange,
  onSlippageBpsChange,
  onExecutionConstraintModelChange,
  entryDate,
  onEntryDateChange,
  pricingMode = 'hfq',
  onPricingModeChange,
  onQuickSwitchPricingMode,
  benchmarkCode = '000300.XSHG',
  onBenchmarkCodeChange,
  symbolsText = '',
  onSymbolsTextChange,
  rebalanceFrequency = 'buy_and_hold',
  onRebalanceFrequencyChange,
  weightMode = 'equal',
  onWeightModeChange,
  customWeights = {},
  onCustomWeightsChange,
  onApplyScenarioPreset,
  stockNamesMap = {},
  onPickStock,
  endDate,
  costModel,
  buyCostBps,
  sellCostBps,
  slippageBps,
  executionConstraintModel,
  loading,
  readinessLoading,
  error,
  onEndDateChange,
  onRefreshReadiness,
  onRefreshBenchmarkCoverage,
  onRefreshIndustryAttribution,
  onRefreshIndustryCurve,
  onSelectHistoricalRun,
  onRun,
  section,
}: BacktestPanelProps) {
  const [subMode, setSubMode] = useState<ValidationSubMode>('scenario');
  const [resolvedContext, setResolvedContext] = useState<{
    domainId: string | null;
    minExposureWeight: number | null;
  }>({ domainId: null, minExposureWeight: null });

  const visibleHistoricalRuns = useMemo(() => historicalRuns, [historicalRuns]);

  function handleCarryHypothesisToScenario(item: HypothesisReviewItem) {
    const names: Record<string, string> = {};
    item.stocks.forEach((s) => {
      names[s.stock_code] = s.stock_name || s.stock_code;
    });
    const pctWeights: Record<string, number> = {};
    Object.entries(item.weights || {}).forEach(([k, v]) => {
      pctWeights[k] = Number((Number(v) * 100).toFixed(2));
    });
    if (onApplyScenarioPreset) {
      onApplyScenarioPreset({
        symbols: item.symbols,
        entryDate: item.entry_date || undefined,
        weights: Object.keys(pctWeights).length ? pctWeights : null,
        weightMode: Object.keys(pctWeights).length ? 'custom' : 'equal',
        stockNames: names,
      });
    } else {
      if (item.symbols.length) onSymbolsTextChange?.(item.symbols.join(','));
      if (item.entry_date) onEntryDateChange?.(item.entry_date);
    }
    setSubMode('scenario');
  }

  return (
    <section className="panel backtest-panel space-y-4" data-section={section} data-page="investment-validation">
      {/* Clean Header + Dual Sub-Mode FluidTabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
            INVESTMENT VALIDATION · 主观个股验证
          </span>
          <h2 className="text-lg font-bold m-0 mt-0.5 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
            <LineChart size={18} style={{ color: 'var(--accent)' }} />
            投资检验
          </h2>
          <p className="text-xs m-0 mt-0.5" style={{ color: 'var(--fg-muted)' }}>
            主观组合情景验算（自选/假设/主题 + 自定义仓位贡献拆解）与历史假设账本 T+5/20/60 兑现复盘
          </p>
        </div>

        <FluidTabs<ValidationSubMode>
          layoutId="investment-validation-submode"
          ariaLabel="投资检验子模式切换"
          size="sm"
          value={subMode}
          onChange={setSubMode}
          options={[
            {
              id: 'scenario',
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <SlidersHorizontal size={14} />
                  主观组合情景验算
                </span>
              ),
            },
            {
              id: 'hypothesis',
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <BookOpenCheck size={14} />
                  假设账本兑现复盘
                </span>
              ),
            },
          ]}
        />
      </div>

      {/* Mode 1: Subjective Portfolio Scenario Validation */}
      <KeepAlivePane active={subMode === 'scenario'} paneId="validation-scenario">
        <div className="space-y-4" data-mode-panel="scenario">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 flex-wrap">
              <label className="inline-flex items-center gap-2">
                <strong style={{ color: 'var(--fg-secondary)' }}>
                  已保存验算记录（{visibleHistoricalRuns.length}）
                </strong>
                <select
                  value={selectedRunId}
                  onChange={(event) => onSelectHistoricalRun(event.target.value)}
                  disabled={historicalRunsLoading}
                  className="rounded-lg border px-2 py-1 text-xs"
                >
                  <option value="">{historicalRunsLoading ? '读取中…' : '选择历史验算记录（可选）'}</option>
                  {visibleHistoricalRuns.map((historyRun) => {
                    const grossReturn = Number(historyRun.summary?.net_return_pct ?? historyRun.summary?.gross_return_pct);
                    const returnLabel = Number.isFinite(grossReturn)
                      ? ` · ${grossReturn > 0 ? '+' : ''}${grossReturn.toFixed(2)}%`
                      : '';
                    return (
                      <option key={historyRun.run_id} value={historyRun.run_id}>
                        {historyRun.entry_date} → {historyRun.exit_date} · {historyRun.position_count} 只{returnLabel}
                      </option>
                    );
                  })}
                </select>
              </label>
              <button
                type="button"
                className="quiet-button compact"
                aria-label="刷新历史验算记录"
                onClick={onRefreshHistoricalRuns}
                disabled={historicalRunsLoading}
              >
                <RefreshCw size={13} className={historicalRunsLoading ? 'animate-spin' : ''} />
              </button>
            </div>
            {historicalRunsError && (
              <span className="inline-flex items-center gap-1" style={{ color: 'var(--gold)' }}>
                <AlertTriangle size={13} />
                {historicalRunsError}
              </span>
            )}
          </div>

          <BacktestBasketForm
            entryDate={entryDate}
            onEntryDateChange={onEntryDateChange}
            endDate={endDate}
            onEndDateChange={onEndDateChange}
            pricingMode={pricingMode}
            onPricingModeChange={onPricingModeChange}
            benchmarkCode={benchmarkCode}
            onBenchmarkCodeChange={onBenchmarkCodeChange}
            symbolsText={symbolsText}
            onSymbolsTextChange={onSymbolsTextChange}
            rebalanceFrequency={rebalanceFrequency}
            onRebalanceFrequencyChange={onRebalanceFrequencyChange}
            weightMode={weightMode}
            onWeightModeChange={onWeightModeChange ?? (() => undefined)}
            customWeights={customWeights}
            onCustomWeightsChange={onCustomWeightsChange ?? (() => undefined)}
            onApplyScenarioPreset={onApplyScenarioPreset}
            stockNamesMap={stockNamesMap}
            costModel={costModel}
            onCostModelChange={onCostModelChange}
            buyCostBps={buyCostBps}
            onBuyCostBpsChange={onBuyCostBpsChange}
            sellCostBps={sellCostBps}
            onSellCostBpsChange={onSellCostBpsChange}
            slippageBps={slippageBps}
            onSlippageBpsChange={onSlippageBpsChange}
            executionConstraintModel={executionConstraintModel}
            onExecutionConstraintModelChange={onExecutionConstraintModelChange}
            readiness={readiness}
            readinessLoading={readinessLoading}
            onRefreshReadiness={onRefreshReadiness}
            benchmarkCoverage={benchmarkCoverage}
            benchmarkCoverageLoading={benchmarkCoverageLoading}
            benchmarkCoverageError={benchmarkCoverageError}
            onRefreshBenchmarkCoverage={onRefreshBenchmarkCoverage}
            loading={loading}
            error={error}
            run={run}
            onRun={onRun}
            onResolvedContextChange={setResolvedContext}
          />

          {run ? (
            <BacktestResultSummary
              run={run}
              analytics={analytics}
              analyticsLoading={analyticsLoading}
              analyticsError={analyticsError}
              industryAttribution={industryAttribution}
              industryAttributionLoading={industryAttributionLoading}
              industryAttributionError={industryAttributionError}
              onRefreshIndustryAttribution={onRefreshIndustryAttribution}
              industryCurve={industryCurve}
              industryCurveLoading={industryCurveLoading}
              industryCurveError={industryCurveError}
              onRefreshIndustryCurve={onRefreshIndustryCurve}
              pricingMode={pricingMode}
              onPricingModeSelect={onQuickSwitchPricingMode || onPricingModeChange}
              benchmarkCode={benchmarkCode}
              rebalanceFrequency={rebalanceFrequency}
              loading={loading}
              section={section}
              resolvedDomainId={resolvedContext.domainId}
              resolvedMinWeight={resolvedContext.minExposureWeight}
              onPickStock={onPickStock}
            />
          ) : (
            !loading && (
              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                导入自选池分组、历史假设或手动填写标的并选择权重后，点击「运行情景验算」即可查看净值对比曲线与单票贡献拆解。
              </p>
            )
          )}
        </div>
      </KeepAlivePane>

      {/* Mode 2: Hypothesis Ledger T+5/20/60 Realization Review */}
      <KeepAlivePane active={subMode === 'hypothesis'} paneId="validation-hypothesis">
        <HypothesisReviewTab
          benchmarkCode={benchmarkCode}
          onCarryToScenario={handleCarryHypothesisToScenario}
          onPickStock={onPickStock}
        />
      </KeepAlivePane>
    </section>
  );
}
