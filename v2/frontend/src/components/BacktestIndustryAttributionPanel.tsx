import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import type { BacktestIndustryAttribution } from '../api/client';

function numberValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

function levelLabel(level: string) {
  return ({ l1: '一级行业', l2: '二级行业', l3: '三级行业' } as Record<string, string>)[level] || level;
}

export function BacktestIndustryAttributionPanel({
  attribution,
  loading,
  error,
  onRefresh,
}: {
  attribution: BacktestIndustryAttribution | null;
  loading: boolean;
  error: string | null;
  onRefresh: (level: string) => void;
}) {
  const level = attribution?.level || 'l3';
  const quality = attribution?.quality_gate || {};
  const rows = attribution?.rows || [];
  const maxContribution = Math.max(...rows.map((row) => Math.abs(Number(row.contribution_pct) || 0)), 0.0001);
  const missingSample = quality.missing_pairs_sample || quality.missing_positions_sample || [];

  return (
    <section className="backtest-industry-attribution">
      <div className="backtest-industry-head">
        <div>
          <strong>行业收益与贡献</strong>
          <small>按实际入场日的历史行业归属，将持仓收益聚合到行业层</small>
        </div>
        <div className="backtest-industry-actions">
          <div className="backtest-industry-levels" role="group" aria-label="行业层级">
            {(['l1', 'l2', 'l3'] as const).map((item) => (
              <button
                key={item}
                type="button"
                className={level === item ? 'active' : ''}
                onClick={() => onRefresh(item)}
                disabled={loading}
              >
                {levelLabel(item)}
              </button>
            ))}
          </div>
          <button type="button" className="quiet-button" onClick={() => onRefresh(level)} disabled={loading}>
            <RefreshCw size={14} />
            {loading ? '校验中' : attribution ? '重新校验' : '加载行业归因'}
          </button>
        </div>
      </div>

      {error && <p className="quality-error"><AlertTriangle size={14} />{error}</p>}
      {!attribution && !loading && !error && <p className="muted">点击“加载行业归因”后，系统会先校验整个回测区间的历史行业归属，再决定是否生成行业结果。</p>}
      {loading && <p className="muted">正在校验 {levelLabel(level)} 的历史行业归属，缺失或冲突时不会生成部分排名。</p>}

      {attribution?.status === 'blocked' && (
        <div className="backtest-industry-blocked">
          <div className="backtest-industry-status"><AlertTriangle size={15} /><strong>行业归因暂未生成</strong></div>
          <p>{attribution.reason || '历史行业归属证据未达到严格门槛。'}</p>
          <div className="backtest-industry-quality-grid">
            <span><small>证据覆盖</small><strong>{numberValue(quality.coverage_pct, 2)}%</strong></span>
            <span><small>应有配对</small><strong>{Number(quality.expected_pair_count || 0).toLocaleString()}</strong></span>
            <span><small>已验证</small><strong>{Number(quality.observed_pair_count || 0).toLocaleString()}</strong></span>
            <span><small>缺失</small><strong>{Number(quality.missing_pair_count || 0).toLocaleString()}</strong></span>
          </div>
          {missingSample.length > 0 && (
            <details className="backtest-industry-evidence-details">
              <summary>查看部分缺失配对（最多显示 {missingSample.length} 条）</summary>
              <div className="backtest-industry-missing-list">
                {missingSample.slice(0, 8).map((item) => <span key={`${item.stock_code}-${item.trade_date}`}>{item.stock_code} · {item.trade_date}</span>)}
              </div>
            </details>
          )}
          {(quality.missing_stock_summary || []).length > 0 && (
            <details className="backtest-industry-evidence-details">
              <summary>按股票汇总缺口</summary>
              <div className="backtest-industry-missing-list">
                {(quality.missing_stock_summary || []).slice(0, 8).map((item) => (
                  <span key={item.stock_code}>
                    {item.stock_code} · {item.missing_pair_count} 个交易日 · {item.first_missing_date} 至 {item.last_missing_date}
                  </span>
                ))}
              </div>
            </details>
          )}
          <small className="backtest-industry-source">来源：{(quality.source_ids || []).join('、') || '暂无通过的行业来源'}；当前标签不会被用作历史回退。</small>
        </div>
      )}

      {attribution?.status === 'ready' && (
        <>
          <div className="backtest-industry-ready"><CheckCircle2 size={15} /><strong>历史归属证据通过</strong><span>{rows.length} 个{levelLabel(level)} · {Number(quality.attributed_position_count || 0).toLocaleString()} 只持仓</span></div>
          <div className="backtest-industry-table-wrap">
            <table className="backtest-industry-table">
              <thead><tr><th>行业</th><th>持仓</th><th>权重</th><th>行业收益</th><th>收益贡献</th><th>来源</th></tr></thead>
              <tbody>
                {rows.slice(0, 20).map((row) => (
                  <tr key={`${row.sector_code}-${row.sector_name}`}>
                    <td><strong>{row.sector_name}</strong><small>{row.sector_code}</small></td>
                    <td>{row.position_count}</td>
                    <td>{numberValue(row.weight_pct)}%</td>
                    <td className={Number(row.industry_return_pct) >= 0 ? 'positive' : 'negative'}>{numberValue(row.industry_return_pct)}%</td>
                    <td>
                      <div className="backtest-industry-contribution-cell">
                        <span className={Number(row.contribution_pct) >= 0 ? 'positive' : 'negative'}>{numberValue(row.contribution_pct)}%</span>
                        <i style={{ width: `${Math.min(Math.abs(Number(row.contribution_pct) || 0) / maxContribution * 100, 100)}%` }} className={Number(row.contribution_pct) >= 0 ? 'positive-bar' : 'negative-bar'} />
                      </div>
                    </td>
                    <td>{(row.source_ids || []).join('、') || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <details className="backtest-industry-evidence-details">
            <summary>查看计算口径与证据链</summary>
            <div className="backtest-industry-formula-grid">
              <span><strong>归属表</strong>{attribution.provenance?.membership_table || 'sector_membership_interval_v2'}</span>
              <span><strong>时间规则</strong>{attribution.provenance?.membership_policy || 'in_date ≤ 入场日 &lt; out_date'}</span>
              <span><strong>行业收益</strong>{attribution.provenance?.formula?.industry_return_pct || '行业贡献 / 行业权重'}</span>
              <span><strong>收益贡献</strong>{attribution.provenance?.formula?.contribution_pct || 'sum(股票权重 × 股票收益)'}</span>
              <span><strong>来源</strong>{(quality.source_ids || []).join('、') || '-'}</span>
              <span><strong>当前标签回退</strong>{attribution.provenance?.current_label_fallback ? '允许' : '禁止'}</span>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
