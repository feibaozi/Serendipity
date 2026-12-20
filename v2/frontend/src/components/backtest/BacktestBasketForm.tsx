import { useState } from 'react';
import { AlertTriangle, CheckCircle2, Cpu, Filter, Play, RefreshCw } from 'lucide-react';
import {
  createQuantUniverse,
  resolveBacktestBasket,
  type BacktestBenchmarkCoverage,
  type BacktestReadiness,
  type BacktestRebalanceFrequency,
  type BacktestRun,
  type ResolveBasketResult,
} from '../../api/client';
import { ShimmerButton, toast } from '../ui';
import { numberValue } from './BacktestTypes';

const PURITY_TIER_BADGE: Record<string, { label: string; bg: string; color: string }> = {
  core: { label: '核心', bg: 'rgba(16, 185, 129, 0.16)', color: 'var(--up)' },
  partial: { label: '兼营', bg: 'rgba(245, 158, 11, 0.16)', color: 'var(--gold)' },
  concept: { label: '概念', bg: 'rgba(148, 163, 184, 0.16)', color: 'var(--fg-secondary)' },
};

export interface BacktestBasketFormProps {
  entryDate?: string;
  onEntryDateChange?: (value: string) => void;
  endDate: string;
  onEndDateChange: (value: string) => void;
  pricingMode: 'hfq' | 'raw';
  onPricingModeChange?: (value: 'hfq' | 'raw') => void;
  benchmarkCode: string;
  onBenchmarkCodeChange?: (value: string) => void;
  symbolsText: string;
  onSymbolsTextChange?: (value: string) => void;
  rebalanceFrequency: BacktestRebalanceFrequency;
  onRebalanceFrequencyChange?: (value: BacktestRebalanceFrequency) => void;
  costModel: 'zero' | 'simple_bps_v1';
  onCostModelChange: (value: 'zero' | 'simple_bps_v1') => void;
  buyCostBps: number;
  onBuyCostBpsChange: (value: number) => void;
  sellCostBps: number;
  onSellCostBpsChange: (value: number) => void;
  slippageBps: number;
  onSlippageBpsChange: (value: number) => void;
  executionConstraintModel: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
  onExecutionConstraintModelChange: (value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2') => void;
  readiness: BacktestReadiness | null;
  readinessLoading: boolean;
  onRefreshReadiness: () => void;
  benchmarkCoverage: BacktestBenchmarkCoverage | null;
  benchmarkCoverageLoading: boolean;
  benchmarkCoverageError: string | null;
  onRefreshBenchmarkCoverage: () => void;
  loading: boolean;
  error: string | null;
  run: BacktestRun | null;
  onRun: () => void;
  onResolvedContextChange?: (ctx: { domainId: string | null; minExposureWeight: number | null }) => void;
}

export function BacktestBasketForm({
  entryDate,
  onEntryDateChange,
  endDate,
  onEndDateChange,
  pricingMode,
  onPricingModeChange,
  benchmarkCode,
  onBenchmarkCodeChange,
  symbolsText,
  onSymbolsTextChange,
  rebalanceFrequency,
  onRebalanceFrequencyChange,
  costModel,
  onCostModelChange,
  buyCostBps,
  onBuyCostBpsChange,
  sellCostBps,
  onSellCostBpsChange,
  slippageBps,
  onSlippageBpsChange,
  executionConstraintModel,
  onExecutionConstraintModelChange,
  readiness,
  readinessLoading,
  onRefreshReadiness,
  benchmarkCoverage,
  benchmarkCoverageLoading,
  benchmarkCoverageError,
  onRefreshBenchmarkCoverage,
  loading,
  error,
  run,
  onRun,
  onResolvedContextChange,
}: BacktestBasketFormProps) {
  const initialQuery = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const [basketSourceType, setBasketSourceType] = useState<'eastmoney_board' | 'domain_theme'>(() => {
    const src = initialQuery?.get('source_type');
    if (src === 'domain_theme' || initialQuery?.get('domain_id')) return 'domain_theme';
    return 'eastmoney_board';
  });
  const [basketBoardCode, setBasketBoardCode] = useState(
    () => initialQuery?.get('board_code')?.trim() || 'BK0145.DC',
  );
  const [basketDomainId, setBasketDomainId] = useState(
    () => initialQuery?.get('domain_id')?.trim() || 'ai_server',
  );
  const [minExposureWeight, setMinExposureWeight] = useState<string>('');
  const [basketExcludeSt, setBasketExcludeSt] = useState(true);
  const [basketPeMax, setBasketPeMax] = useState('');
  const [basketRoeMin, setBasketRoeMin] = useState('');
  const [basketMaxSymbols, setBasketMaxSymbols] = useState(15);
  const [basketResolving, setBasketResolving] = useState(false);
  const [basketResult, setBasketResult] = useState<ResolveBasketResult | null>(null);
  const [basketError, setBasketError] = useState<string | null>(null);

  const ready = readiness?.strict_ready === true;
  const viewingHistoricalRun = Boolean(run && !loading && !ready);
  const readinessTitle = ready
    ? '新回测准入通过，可以执行'
    : viewingHistoricalRun
      ? '历史结果可查看；新回测暂不可执行'
      : '准入未通过，暂不执行';
  const readinessDetail = ready
    ? 'QDC 原生作用域（qdc_native_all_a）与停牌估值规则就绪。'
    : viewingHistoricalRun
      ? `${readiness?.blocking_reasons.join(' / ') || '当前数据覆盖不足'}。这不影响已保存结果和行业曲线分析。`
      : (readiness?.blocking_reasons.join(' / ') || '请先点击“检查准入”或检查区间覆盖。');

  async function handleResolveBasket() {
    setBasketResolving(true);
    setBasketError(null);
    const parsedMinWeight = basketSourceType === 'domain_theme' && minExposureWeight !== ''
      ? Number(minExposureWeight)
      : null;
    try {
      const resp = await resolveBacktestBasket({
        source_type: basketSourceType,
        entry_date: entryDate || undefined,
        board_code: basketSourceType === 'eastmoney_board' ? basketBoardCode.trim() : undefined,
        domain_id: basketSourceType === 'domain_theme' ? basketDomainId.trim() : undefined,
        exclude_st: basketExcludeSt,
        pe_ttm_max: basketPeMax.trim() ? Number(basketPeMax) : undefined,
        roe_min: basketRoeMin.trim() ? Number(basketRoeMin) : undefined,
        min_exposure_weight: parsedMinWeight,
        max_symbols: basketMaxSymbols,
      });
      if (!resp.ok || !resp.data) {
        throw new Error(resp.error || '篮子解析失败');
      }
      setBasketResult(resp.data);
      onResolvedContextChange?.({
        domainId: basketSourceType === 'domain_theme' ? basketDomainId.trim() || null : null,
        minExposureWeight: parsedMinWeight,
      });
      if (resp.data.symbols.length && onSymbolsTextChange) {
        onSymbolsTextChange(resp.data.symbols.join(','));
        toast.success(`已从 QDC 导入 ${resp.data.symbols.length} 只标的至回测篮子`);
      } else {
        toast.info('当前筛选条件下未命中标的，请适当放宽纯度或财务门槛');
      }
    } catch (err) {
      setBasketError(err instanceof Error ? err.message : String(err));
    } finally {
      setBasketResolving(false);
    }
  }

  return (
    <div className="space-y-3" data-panel="backtest-basket-form">
      <div className="backtest-controls">
        {onEntryDateChange && (
          <label>
            <span>开始日</span>
            <input
              type="date"
              aria-label="回测开始日"
              value={entryDate || ''}
              onChange={(event) => onEntryDateChange(event.target.value)}
            />
          </label>
        )}
        <label>
          <span>结束日</span>
          <input
            type="date"
            aria-label="回测结束日"
            min={entryDate || undefined}
            value={endDate}
            onChange={(event) => onEndDateChange(event.target.value)}
          />
        </label>
        {onPricingModeChange && (
          <label>
            <span>复权口径</span>
            <select
              aria-label="复权口径"
              value={pricingMode}
              onChange={(event) => onPricingModeChange(event.target.value as 'hfq' | 'raw')}
            >
              <option value="hfq">后复权 (hfq)</option>
              <option value="raw">原始价 (raw)</option>
            </select>
          </label>
        )}
        {onBenchmarkCodeChange && (
          <label>
            <span>基准指数</span>
            <select
              aria-label="基准指数"
              value={benchmarkCode}
              onChange={(event) => onBenchmarkCodeChange(event.target.value)}
            >
              <option value="000300.XSHG">000300.XSHG 沪深300</option>
              <option value="000001.XSHG">000001.XSHG 上证指数</option>
              <option value="399006.XSHE">399006.XSHE 创业板指</option>
            </select>
          </label>
        )}
        <label>
          <span>成本模型</span>
          <select
            value={costModel}
            onChange={(event) => onCostModelChange(event.target.value as 'zero' | 'simple_bps_v1')}
          >
            <option value="zero">零成本模型</option>
            <option value="simple_bps_v1">简单 BPS 成本</option>
          </select>
        </label>
        <label>
          <span>执行约束</span>
          <select
            aria-label="执行约束"
            value={executionConstraintModel === 'a_share_fact_check_v1' ? 'a_share_fact_check_v2' : executionConstraintModel}
            onChange={(event) =>
              onExecutionConstraintModelChange(event.target.value as 'valuation_only' | 'a_share_fact_check_v2')
            }
          >
            <option value="a_share_fact_check_v2">A 股约束检查 v2 (QDC真实事实)</option>
            <option value="valuation_only">估值口径</option>
          </select>
        </label>
        {onRebalanceFrequencyChange && (
          <label>
            <span>调仓频率</span>
            <select
              aria-label="调仓频率"
              value={rebalanceFrequency}
              onChange={(event) => onRebalanceFrequencyChange(event.target.value as BacktestRebalanceFrequency)}
            >
              <option value="buy_and_hold">买入持有（默认）</option>
              <option value="weekly">每周等权再平衡</option>
              <option value="monthly">每月等权再平衡</option>
            </select>
          </label>
        )}
        {onSymbolsTextChange && (
          <label>
            <span>组合标的（逗号分隔，留空全市场）</span>
            <input
              type="text"
              aria-label="组合标的"
              placeholder="如 600519,000001"
              value={symbolsText}
              onChange={(event) => onSymbolsTextChange(event.target.value)}
            />
          </label>
        )}
        <button
          type="button"
          className="quiet-button"
          data-action="check-backtest-readiness"
          disabled={!entryDate || readinessLoading}
          onClick={onRefreshReadiness}
        >
          <RefreshCw size={14} />
          {readinessLoading ? '检查中' : '检查准入'}
        </button>
        <ShimmerButton
          type="button"
          data-action="execute-static-backtest"
          disabled={!entryDate || !ready || loading}
          onClick={onRun}
        >
          <Play size={14} />
          {loading ? '执行中' : '执行新回测'}
        </ShimmerButton>
        <button
          type="button"
          className="quiet-button"
          data-action="import-basket-to-quant"
          onClick={async () => {
            const parsedSymbols = (symbolsText || '')
              .split(/[\s,，;；]+/)
              .map((s) => s.trim())
              .filter(Boolean);
            const fallbackSymbols = (run?.positions ?? [])
              .map((p) => String(p.stock_code || '').trim())
              .filter(Boolean);
            const targetSymbols = parsedSymbols.length ? parsedSymbols : fallbackSymbols;
            if (!targetSymbols.length) {
              toast.info('请先填写组合标的或解析板块/领域篮子后再导入量化工作坊');
              return;
            }
            try {
              const created = await createQuantUniverse({
                name: `题材快检导入池 (${entryDate || '最新'})`,
                source_type: 'custom_list',
                symbols: targetSymbols,
                source_ref: { from: 'backtest_quick_check', entry_date: entryDate || null },
              });
              toast.success(`已导入量化工作坊股票池「${created.name}」（${created.symbol_count ?? targetSymbols.length} 只 A 股）`);
            } catch (err) {
              toast.error(err instanceof Error ? err.message : '导入量化股票池失败');
            }
          }}
          title="将当前题材快检篮子一键导入量化工作坊自定义股票池（0 LLM / 0 外部抓取）"
        >
          <Cpu size={14} />
          <span>导入量化股票池</span>
        </button>
      </div>

      {/* QDC Basket Resolver with M2 Exposure Purity Weight Filter */}
      <details
        className="surface-2-card rounded-xl p-3"
        data-panel="backtest-basket-resolver"
        open={basketSourceType === 'domain_theme'}
      >
        <summary className="cursor-pointer text-xs font-semibold flex items-center gap-1.5" style={{ color: 'var(--accent)' }}>
          <Filter size={13} />
          快速导入篮子（按东财板块 / 领域题材 + M2 业务纯度门槛与 QDC 规则过滤，只读 0 外部抓取）
        </summary>
        <div className="mt-3 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-end gap-2.5">
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>篮子来源</span>
              <select
                data-control="basket-source-type"
                value={basketSourceType}
                onChange={(e) => setBasketSourceType(e.target.value as 'eastmoney_board' | 'domain_theme')}
                className="rounded-lg border px-2 py-1"
              >
                <option value="eastmoney_board">东财板块（qdc_market）</option>
                <option value="domain_theme">领域配置成分（M2 纯度联动）</option>
              </select>
            </label>
            {basketSourceType === 'eastmoney_board' ? (
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>东财板块代码</span>
                <input
                  type="text"
                  value={basketBoardCode}
                  onChange={(e) => setBasketBoardCode(e.target.value)}
                  placeholder="如 BK0145.DC"
                  className="rounded-lg border px-2 py-1 w-32"
                />
              </label>
            ) : (
              <>
                <label className="flex flex-col gap-1">
                  <span style={{ color: 'var(--fg-muted)' }}>领域 ID</span>
                  <input
                    type="text"
                    data-control="basket-domain-id"
                    value={basketDomainId}
                    onChange={(e) => setBasketDomainId(e.target.value)}
                    placeholder="如 ai_server"
                    className="rounded-lg border px-2 py-1 w-36"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span style={{ color: 'var(--fg-muted)' }}>最低业务纯度门槛</span>
                  <select
                    data-control="min-exposure-weight"
                    value={minExposureWeight}
                    onChange={(e) => setMinExposureWeight(e.target.value)}
                    className="rounded-lg border px-2 py-1"
                  >
                    <option value="">全部（不限纯度）</option>
                    <option value="0.5">兼营及以上（≥ 0.50）</option>
                    <option value="0.8">仅核心龙头（≥ 0.80）</option>
                  </select>
                </label>
              </>
            )}
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>PE_TTM 上限</span>
              <input
                type="number"
                min="1"
                step="1"
                value={basketPeMax}
                onChange={(e) => setBasketPeMax(e.target.value)}
                placeholder="不限"
                className="rounded-lg border px-2 py-1 w-24"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>ROE 下限 (%)</span>
              <input
                type="number"
                step="1"
                value={basketRoeMin}
                onChange={(e) => setBasketRoeMin(e.target.value)}
                placeholder="不限"
                className="rounded-lg border px-2 py-1 w-24"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>最多标的数</span>
              <input
                type="number"
                min="1"
                max="100"
                value={basketMaxSymbols}
                onChange={(e) => setBasketMaxSymbols(Number(e.target.value) || 15)}
                className="rounded-lg border px-2 py-1 w-20"
              />
            </label>
            <label className="inline-flex items-center gap-1.5 pb-1 cursor-pointer">
              <input
                type="checkbox"
                checked={basketExcludeSt}
                onChange={(e) => setBasketExcludeSt(e.target.checked)}
              />
              <span>剔除 ST</span>
            </label>
            <button
              type="button"
              className="quiet-button"
              data-action="resolve-basket"
              disabled={basketResolving}
              onClick={() => void handleResolveBasket()}
            >
              <RefreshCw size={13} className={basketResolving ? 'animate-spin' : ''} />
              <span>{basketResolving ? '解析中…' : '解析并填入标的'}</span>
            </button>
          </div>
          {basketError && <p className="quality-error m-0">{basketError}</p>}
          {basketResult && (
            <div className="space-y-2">
              <p className="m-0 tabular" style={{ color: 'var(--fg-secondary)' }}>
                候选 {basketResult.candidate_count} 只 → 入选 <strong>{basketResult.selected_count}</strong> 只（剔除 {basketResult.excluded_count} 只）· {basketResult.revision_boundary}
              </p>
              {basketResult.selected_items.length > 0 && (
                <div className="flex flex-wrap gap-1.5" data-panel="basket-resolved-badges">
                  {basketResult.selected_items.slice(0, 24).map((item) => {
                    const tierMeta = item.exposure_tier ? PURITY_TIER_BADGE[item.exposure_tier] : null;
                    return (
                      <span
                        key={item.stock_code}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] tabular"
                        style={{
                          background: 'var(--surface-1)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--fg-primary)',
                        }}
                      >
                        <span>{item.stock_code} {item.name}</span>
                        {tierMeta && item.exposure_weight != null && (
                          <span
                            className="px-1.5 py-0.2 rounded-full text-[10px] font-semibold"
                            style={{ background: tierMeta.bg, color: tierMeta.color }}
                          >
                            {tierMeta.label} {(item.exposure_weight * 100).toFixed(0)}%
                          </span>
                        )}
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      </details>

      {costModel === 'simple_bps_v1' ? (
        <div className="backtest-cost-controls">
          <label>
            <span>买入成本（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={buyCostBps} onChange={(event) => onBuyCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>卖出成本（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={sellCostBps} onChange={(event) => onSellCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>滑点（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={slippageBps} onChange={(event) => onSlippageBpsChange(Number(event.target.value))} />
          </label>
          <small>BPS 为万分之一；这是可调假设模型，不代表法定费率。参数只影响新执行的回测。</small>
        </div>
      ) : (
        <p className="backtest-cost-note">当前为零成本口径；不会扣除交易费用或滑点。</p>
      )}

      {viewingHistoricalRun && (
        <div className="backtest-history-note">
          <strong>当前正在查看已保存的历史回测</strong>
          <small>下方“部分可用”只用于行业日度曲线分析，不会放宽新回测的准入规则，也不会重新写入这条历史结果。</small>
        </div>
      )}

      {error && <p className="quality-error">{error}</p>}
      {readiness && (
        <div className={'backtest-entry-gate ' + (ready ? 'backtest-entry-gate-ready' : 'backtest-entry-gate-blocked')}>
          {ready ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
          <div>
            <strong>{readinessTitle}</strong>
            <small>{readinessDetail}</small>
          </div>
        </div>
      )}

      <div className={'backtest-benchmark-gate ' + (benchmarkCoverage?.strict_ready ? 'backtest-benchmark-ready' : 'backtest-benchmark-pending')}>
        <div>
          <strong>Benchmark coverage</strong>
          <small>
            {benchmarkCoverage
              ? `${benchmarkCoverage.benchmark_code}: ${numberValue(benchmarkCoverage.coverage_pct)}% strict coverage, ${benchmarkCoverage.missing_date_count} missing trading dates`
              : 'Not checked for the selected backtest interval.'}
          </small>
        </div>
        <button type="button" className="quiet-button" disabled={!entryDate || benchmarkCoverageLoading} onClick={onRefreshBenchmarkCoverage}>
          <RefreshCw size={14} />
          {benchmarkCoverageLoading ? 'Checking' : 'Check benchmark'}
        </button>
      </div>
      {benchmarkCoverageError && <p className="quality-coverage-note"><AlertTriangle size={14} />{benchmarkCoverageError}</p>}
    </div>
  );
}
