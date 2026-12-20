import { useMemo, useState } from 'react';
import { AlertTriangle, LineChart, RefreshCw } from 'lucide-react';
import { BacktestBasketForm } from './backtest/BacktestBasketForm';
import { BacktestOrdersTable } from './backtest/BacktestOrdersTable';
import { BacktestResultSummary } from './backtest/BacktestResultSummary';
import { dateLabel, type BacktestPanelProps } from './backtest/BacktestTypes';

export type { BacktestPanelProps };

export function BacktestPanel({
  readiness,
  benchmarkCoverage,
  benchmarkCoverageLoading,
  benchmarkCoverageError,
  orderFacts,
  orderFactLoading,
  orderFactError,
  orderSourceProbe,
  orderSourceProbeLoading,
  orderSourceProbeError,
  run,
  historicalSignalReplayRun,
  historicalScoringLinkageReplay,
  historicalResearchEventLinkage,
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
  onRefreshOrderFacts,
  onEvaluateOrderFacts,
  onRefreshOrderSourceProbe,
  onRefreshIndustryAttribution,
  onRefreshIndustryCurve,
  onSelectHistoricalRun,
  onRun,
  section,
}: BacktestPanelProps) {
  const [resolvedContext, setResolvedContext] = useState<{
    domainId: string | null;
    minExposureWeight: number | null;
  }>({ domainId: null, minExposureWeight: null });

  const visibleHistoricalRuns = useMemo(() => historicalRuns, [historicalRuns]);
  const blocked = Boolean(readiness && readiness.strict_ready !== true);

  return (
    <section className="panel backtest-panel" data-section={section}>
      <div className="panel-title split">
        <span>
          <LineChart size={18} />
          <h2>题材快检与回测复盘</h2>
        </span>
        <span
          className={
            'coverage-status coverage-status-' +
            (run
              ? run.equity_curve.some((point) => point.quality_status === 'partial')
                ? 'warning'
                : 'passed'
              : 'pending_calendar')
          }
        >
          {run
            ? run.equity_curve.some((point) => point.quality_status === 'partial')
              ? '估值部分缺口'
              : '结果可用'
            : '等待执行'}
        </span>
      </div>

      <div className="backtest-scope-strip">
        <div className="backtest-history-selector">
          <label className="backtest-snapshot-selector">
            <strong>历史回测结果（{visibleHistoricalRuns.length}）</strong>
            <select
              value={selectedRunId}
              onChange={(event) => onSelectHistoricalRun(event.target.value)}
              disabled={historicalRunsLoading}
            >
              <option value="">{historicalRunsLoading ? '正在读取历史回测…' : '请选择已保存的回测'}</option>
              {visibleHistoricalRuns.map((historyRun) => {
                const grossReturn = Number(historyRun.summary?.gross_return_pct);
                const returnLabel = Number.isFinite(grossReturn) ? ` · ${grossReturn.toFixed(2)}%` : '';
                return (
                  <option key={historyRun.run_id} value={historyRun.run_id}>
                    {historyRun.entry_date} → {historyRun.exit_date} · {historyRun.position_count.toLocaleString()} 只{returnLabel} · {historyRun.run_id}
                  </option>
                );
              })}
            </select>
          </label>
          <button
            type="button"
            className="quiet-button backtest-history-refresh"
            aria-label="刷新历史回测列表"
            title="刷新历史回测列表"
            onClick={onRefreshHistoricalRuns}
            disabled={historicalRunsLoading}
          >
            <RefreshCw size={14} />
          </button>
        </div>
        <span><strong>作用域</strong> qdc_native_all_a</span>
        <span><strong>入口日</strong> {dateLabel(entryDate)}</span>
        <span><strong>估值口径</strong> carry_forward_last_close</span>
      </div>
      {historicalRunsError && (
        <p className="quality-coverage-note">
          <AlertTriangle size={14} />
          历史回测列表读取失败：{historicalRunsError}
        </p>
      )}

      {section === 'run' && (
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
      )}

      {run && (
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
        />
      )}

      <BacktestOrdersTable
        run={run}
        section={section}
        orderFacts={orderFacts}
        orderFactLoading={orderFactLoading}
        orderFactError={orderFactError}
        onRefreshOrderFacts={onRefreshOrderFacts}
        onEvaluateOrderFacts={onEvaluateOrderFacts}
        orderSourceProbe={orderSourceProbe}
        orderSourceProbeLoading={orderSourceProbeLoading}
        orderSourceProbeError={orderSourceProbeError}
        onRefreshOrderSourceProbe={onRefreshOrderSourceProbe}
        historicalSignalReplayRun={historicalSignalReplayRun}
        historicalScoringLinkageReplay={historicalScoringLinkageReplay}
        historicalResearchEventLinkage={historicalResearchEventLinkage}
      />

      {!run && !blocked && !loading && entryDate && (
        <p className="muted">通过准入检查后，点击“执行新回测”生成可审计结果。</p>
      )}
    </section>
  );
}
