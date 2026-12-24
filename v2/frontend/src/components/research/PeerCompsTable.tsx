import { useEffect, useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Columns3, Copy, RefreshCw, ShieldAlert } from 'lucide-react';
import {
  fetchStockPeerComps,
  type PeerCompRow,
  type PeerCompsData,
  type PeerCompsMedianRow,
} from '../../api/stocks';
import { DataAuditBadge, toast } from '../ui';

export interface PeerCompsTableProps {
  domainId?: string;
  nodeId?: string;
  boardCode?: string;
  symbols?: string[];
  asOfDate?: string;
  compact?: boolean;
  onPickStock?: (code6: string) => void;
}

type SortKey =
  | 'exposure_weight'
  | 'market_cap_yuan'
  | 'pe_ttm'
  | 'pe_3y_percentile'
  | 'pb'
  | 'consensus_pe_fy1'
  | 'revenue_yoy_pct'
  | 'netprofit_yoy_pct'
  | 'gross_margin_pct'
  | 'roe_pct'
  | 'pct_1d'
  | 'pct_5d'
  | 'pct_20d'
  | 'main_net_5d_yuan'
  | 'etf_passive_5d_yuan'
  | 'inst_survey_90d_count';

interface ColSpec {
  key: SortKey;
  label: string;
  align?: 'right' | 'left';
  betterWhen?: 'lower' | 'higher';
  format: (v: number | null | undefined) => string;
}

function fmtYi(v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${sign}${(v / 1e8).toFixed(1)}亿`;
  if (abs >= 1e4) return `${sign}${(v / 1e4).toFixed(0)}万`;
  return `${sign}${v.toFixed(0)}`;
}

function fmtNum(v: number | null | undefined, digits = 1, suffix = '', signed = false): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const sign = signed && v > 0 ? '+' : '';
  return `${sign}${v.toFixed(digits)}${suffix}`;
}

function tierBadge(tier: string | null): string | null {
  if (tier === 'core') return '核心';
  if (tier === 'related') return '相关';
  if (tier === 'concept') return '概念';
  return null;
}

const COLUMNS: ColSpec[] = [
  { key: 'market_cap_yuan', label: '总市值', format: (v) => fmtYi(v, false) },
  { key: 'pe_ttm', label: 'PE-TTM', betterWhen: 'lower', format: (v) => fmtNum(v, 1, 'x') },
  { key: 'pe_3y_percentile', label: '3Y分位', betterWhen: 'lower', format: (v) => fmtNum(v, 0, '%') },
  { key: 'pb', label: 'PB', betterWhen: 'lower', format: (v) => fmtNum(v, 2, 'x') },
  { key: 'consensus_pe_fy1', label: '预期PE', betterWhen: 'lower', format: (v) => fmtNum(v, 1, 'x') },
  { key: 'revenue_yoy_pct', label: '营收同比', betterWhen: 'higher', format: (v) => fmtNum(v, 1, '%', true) },
  { key: 'netprofit_yoy_pct', label: '净利同比', betterWhen: 'higher', format: (v) => fmtNum(v, 1, '%', true) },
  { key: 'gross_margin_pct', label: '毛利率', betterWhen: 'higher', format: (v) => fmtNum(v, 1, '%') },
  { key: 'roe_pct', label: 'ROE', betterWhen: 'higher', format: (v) => fmtNum(v, 1, '%') },
  { key: 'pct_1d', label: '1D涨跌', format: (v) => fmtNum(v, 2, '%', true) },
  { key: 'pct_5d', label: '5D涨跌', format: (v) => fmtNum(v, 2, '%', true) },
  { key: 'pct_20d', label: '20D涨跌', format: (v) => fmtNum(v, 2, '%', true) },
  { key: 'main_net_5d_yuan', label: '5D主力', betterWhen: 'higher', format: (v) => fmtYi(v, true) },
  { key: 'etf_passive_5d_yuan', label: '5D ETF流', betterWhen: 'higher', format: (v) => fmtYi(v, true) },
  { key: 'inst_survey_90d_count', label: '90D调研', betterWhen: 'higher', format: (v) => fmtNum(v, 0) },
];

export default function PeerCompsTable({
  domainId,
  nodeId,
  boardCode,
  symbols,
  asOfDate,
  compact = false,
  onPickStock,
}: PeerCompsTableProps) {
  const [data, setData] = useState<PeerCompsData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>(domainId && nodeId ? 'exposure_weight' : 'market_cap_yuan');
  const [sortDesc, setSortDesc] = useState<boolean>(true);
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);

  const symbolsKey = (symbols ?? []).join(',');

  useEffect(() => {
    if (!domainId && !boardCode && !symbolsKey) return undefined;
    let active = true;
    setLoading(true);
    setError(null);
    setSelectedCodes([]);
    fetchStockPeerComps({
      domain_id: domainId || undefined,
      node_id: nodeId || undefined,
      board_code: boardCode || undefined,
      symbols: symbols && symbols.length > 0 ? symbols : undefined,
      as_of_date: asOfDate || undefined,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setError(res.error || '加载同行可比横向对比表失败');
          setData(null);
          return;
        }
        setData(res.data);
        setSortKey(res.data.has_exposure_weight ? 'exposure_weight' : 'market_cap_yuan');
        setSortDesc(true);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载同行对比表失败');
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [domainId, nodeId, boardCode, symbolsKey, asOfDate]);

  const sortedRows = useMemo<PeerCompRow[]>(() => {
    const rows = [...(data?.rows ?? [])];
    rows.sort((a, b) => {
      const va = a[sortKey] as number | null | undefined;
      const vb = b[sortKey] as number | null | undefined;
      const aValid = va != null && Number.isFinite(Number(va));
      const bValid = vb != null && Number.isFinite(Number(vb));
      if (!aValid && !bValid) return 0;
      if (!aValid) return 1;
      if (!bValid) return -1;
      const diff = Number(va) - Number(vb);
      return sortDesc ? -diff : diff;
    });
    return rows;
  }, [data, sortKey, sortDesc]);

  function handleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDesc((d) => !d);
    } else {
      setSortKey(key);
      setSortDesc(key !== 'pe_ttm' && key !== 'pe_3y_percentile' && key !== 'pb' && key !== 'consensus_pe_fy1');
    }
  }

  function toggleSelect(code6: string) {
    setSelectedCodes((prev) => {
      if (prev.includes(code6)) return prev.filter((c) => c !== code6);
      if (prev.length >= 4) {
        toast.info('同屏对比最多勾选 4 只标的');
        return prev;
      }
      return [...prev, code6];
    });
  }

  async function handleCopyMarkdown() {
    if (!data || !sortedRows.length) return;
    const cols = COLUMNS;
    const headers = [
      '代码',
      '名称',
      ...(data.has_exposure_weight ? ['纯度'] : []),
      ...cols.map((c) => c.label),
    ];
    const sep = headers.map(() => '---');
    const medCells = [
      '中位数',
      '同行基准',
      ...(data.has_exposure_weight ? ['—'] : []),
      ...cols.map((c) => c.format(data.median[c.key as keyof PeerCompsMedianRow])),
    ];
    const bodyLines = sortedRows.map((row) => [
      row.code6,
      row.name,
      ...(data.has_exposure_weight ? [row.exposure_weight != null ? row.exposure_weight.toFixed(2) : '—'] : []),
      ...cols.map((c) => c.format(row[c.key] as number | null | undefined)),
    ]);
    const md = [
      `### ${data.scope_label} · 同行可比横向对比（${data.as_of_date || '最新'}）`,
      '',
      `| ${headers.join(' | ')} |`,
      `| ${sep.join(' | ')} |`,
      `| ${medCells.join(' | ')} |`,
      ...bodyLines.map((cells) => `| ${cells.join(' | ')} |`),
    ].join('\n');
    try {
      await navigator.clipboard.writeText(md);
      toast.success(`已复制 ${sortedRows.length} 只标的同行对比 Markdown 表格`);
    } catch {
      toast.error('剪贴板写入受限，请手动复制');
    }
  }

  function handleOpenCompare() {
    if (selectedCodes.length < 2) {
      toast.info('请先勾选 2–4 只标的再进入同屏对比');
      return;
    }
    const qs = encodeURIComponent(selectedCodes.join(','));
    window.location.assign(`/?view=stock&symbol=${encodeURIComponent(selectedCodes[0])}&compare=${qs}`);
  }

  function cellHighlightStyle(col: ColSpec, val: number | null, med: number | null): React.CSSProperties {
    if (col.key === 'pct_1d' || col.key === 'pct_5d' || col.key === 'pct_20d' || col.key === 'main_net_5d_yuan' || col.key === 'etf_passive_5d_yuan') {
      if (val == null) return { color: 'var(--fg-muted)' };
      return { color: val > 0 ? 'var(--up)' : val < 0 ? 'var(--down)' : 'var(--fg-secondary)' };
    }
    if (val == null || med == null || !col.betterWhen) {
      return { color: val == null ? 'var(--fg-muted)' : 'var(--fg-primary)' };
    }
    if (col.betterWhen === 'lower') {
      if (val > 0 && val < med) return { color: 'var(--down)', fontWeight: 700 };
      if (val > med * 1.25) return { color: 'var(--up)' };
      return { color: 'var(--fg-primary)' };
    }
    // higher is better
    if (val > med) return { color: 'var(--up)', fontWeight: 700 };
    return { color: 'var(--fg-primary)' };
  }

  if (loading) {
    return (
      <div className="p-4 rounded-xl border text-xs flex items-center gap-2" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
        <RefreshCw size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />
        <span>正在批量聚合同行估值分位、财报增速、资金与机构调研…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-3 rounded-xl border text-xs" style={{ borderColor: 'rgba(239,68,68,0.35)', background: 'rgba(239,68,68,0.08)', color: 'var(--up)' }}>
        {error}
      </div>
    );
  }

  if (!data || !sortedRows.length) {
    return (
      <div className="p-4 rounded-xl border text-xs text-center" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
        当前范围暂无可对比的 A 股标的。
      </div>
    );
  }

  const median = data.median;

  return (
    <div className="space-y-2.5" data-testid="peer-comps-matrix">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <strong style={{ color: 'var(--fg-primary)' }}>
            {data.scope_label}（{data.count} 只）
          </strong>
          <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            截至 {data.as_of_date || '最新'} · 绿/红微标相对同行中位数
          </span>
          <DataAuditBadge
            source={data.contract.sources.join(' / ') || 'qdc_market.sqlite (?mode=ro)'}
            timeMode="最新交易日行情 + 公告披露口径（ADR-01）"
            missingPolicy={
              data.source_mode === 'board_code'
                ? '东财板块 expected_member_count=NULL, member_ranking_ready=False，仅已观测成员对比；缺失项保持 — 不补零'
                : '缺失字段严格保持 — 不补零（ADR-02）'
            }
          />
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
            disabled={selectedCodes.length < 2}
            onClick={handleOpenCompare}
            data-action="peer-comps-compare"
            title="勾选 2–4 只标的进入多股同屏对比（联动 R3）"
          >
            <Columns3 size={13} />
            <span>同屏对比 ({selectedCodes.length}/4)</span>
          </button>
          <button
            type="button"
            className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
            onClick={() => void handleCopyMarkdown()}
            data-action="peer-comps-copy-md"
          >
            <Copy size={13} />
            <span>复制 Markdown</span>
          </button>
        </div>
      </div>

      {data.source_mode === 'board_code' && (
        <div
          className="rounded-lg px-2.5 py-1.5 text-[11px] flex items-center gap-1.5"
          style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
        >
          <ShieldAlert size={13} className="shrink-0" />
          <span>
            东财板块已观测成员横向对比（ADR-02：<code>expected_member_count=NULL</code>，不代表全体历史成分排名；缺项保持 <code>—</code> 不补零）。
          </span>
        </div>
      )}

      {/* Horizontal Scrollable Comps Matrix */}
      <div
        className="rounded-xl border overflow-auto"
        style={{
          borderColor: 'var(--border-subtle)',
          maxHeight: compact ? 420 : 540,
          background: 'var(--surface-1)',
        }}
      >
        <table className="w-full border-collapse text-left text-xs tabular whitespace-nowrap">
          <thead
            className="sticky top-0 z-20"
            style={{
              background: 'var(--surface-2-solid)',
              borderBottom: '1px solid var(--border-subtle)',
            }}
          >
            <tr>
              <th className="px-2 py-2 w-7 text-center">选</th>
              <th
                className="px-2.5 py-2 font-bold sticky left-0 z-20"
                style={{ background: 'var(--surface-2-solid)' }}
              >
                标的 / 行业
              </th>
              <th className="px-2 py-2 font-bold text-left">异常信号</th>
              {data.has_exposure_weight && (
                <th className="px-2 py-2 font-bold text-right">
                  <button
                    type="button"
                    className="inline-flex items-center gap-0.5 cursor-pointer bg-transparent border-0 p-0 text-inherit font-bold"
                    onClick={() => handleSort('exposure_weight')}
                  >
                    <span>纯度</span>
                    {sortKey === 'exposure_weight' ? (sortDesc ? <ArrowDown size={11} /> : <ArrowUp size={11} />) : <ArrowUpDown size={11} />}
                  </button>
                </th>
              )}
              {COLUMNS.map((col) => {
                const active = sortKey === col.key;
                return (
                  <th key={col.key} className="px-2 py-2 font-bold text-right">
                    <button
                      type="button"
                      className="inline-flex items-center gap-0.5 cursor-pointer bg-transparent border-0 p-0 text-inherit font-bold"
                      onClick={() => handleSort(col.key)}
                      data-sort-col={col.key}
                    >
                      <span>{col.label}</span>
                      {active ? (sortDesc ? <ArrowDown size={11} /> : <ArrowUp size={11} />) : <ArrowUpDown size={11} className="opacity-50" />}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {/* Peer Median Benchmark Row */}
            <tr
              data-testid="peer-comps-median-row"
              style={{
                background: 'var(--accent-soft)',
                borderBottom: '2px solid var(--accent)',
              }}
            >
              <td className="px-2 py-2 text-center text-[10px] font-bold" style={{ color: 'var(--accent)' }}>
                基准
              </td>
              <td
                className="px-2.5 py-2 font-extrabold sticky left-0 z-10"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                同行中位数 (Peer Median)
              </td>
              <td className="px-2 py-2 text-left text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                —
              </td>
              {data.has_exposure_weight && (
                <td className="px-2 py-2 text-right font-mono" style={{ color: 'var(--fg-muted)' }}>
                  —
                </td>
              )}
              {COLUMNS.map((col) => (
                <td
                  key={`med-${col.key}`}
                  className="px-2 py-2 text-right font-mono font-bold"
                  style={{ color: 'var(--fg-primary)' }}
                >
                  {col.format(median[col.key as keyof PeerCompsMedianRow])}
                </td>
              ))}
            </tr>

            {/* Peer Stock Rows */}
            {sortedRows.map((row) => {
              const checked = selectedCodes.includes(row.code6);
              const tLabel = tierBadge(row.exposure_tier);
              return (
                <tr
                  key={row.code6}
                  style={{ borderBottom: '1px solid var(--border-subtle)' }}
                  className="hover:bg-[var(--surface-2)]/60 transition-colors"
                >
                  <td className="px-2 py-1.5 text-center">
                    <input
                      type="checkbox"
                      aria-label={`选择 ${row.name} 进行同屏对比`}
                      checked={checked}
                      onChange={() => toggleSelect(row.code6)}
                    />
                  </td>
                  <td
                    className="px-2.5 py-1.5 sticky left-0 z-10"
                    style={{ background: 'var(--surface-1)' }}
                  >
                    <button
                      type="button"
                      className="text-left bg-transparent border-0 p-0 cursor-pointer group"
                      onClick={() => {
                        if (onPickStock) {
                          onPickStock(row.code6);
                        } else {
                          window.location.assign(`/?view=stock&symbol=${encodeURIComponent(row.code6)}`);
                        }
                      }}
                    >
                      <div className="font-bold group-hover:underline" style={{ color: 'var(--fg-primary)' }}>
                        {row.name}
                      </div>
                      <div className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                        {row.code6}
                        {row.industry ? ` · ${row.industry}` : ''}
                      </div>
                    </button>
                  </td>
                  <td className="px-2 py-1.5">
                    {(row.anomaly_signals?.length ?? 0) > 0 ? (
                      <div className="flex flex-wrap gap-1 max-w-[160px]">
                        {row.anomaly_signals!.slice(0, 2).map((sig) => (
                          <span
                            key={sig.code}
                            title={sig.evidence}
                            data-testid="peer-anomaly-signal-tag"
                            className="px-1.5 py-0.5 rounded text-[10px] font-semibold"
                            style={{
                              background:
                                sig.tone === 'risk'
                                  ? 'rgba(244,63,94,0.16)'
                                  : sig.tone === 'warning'
                                    ? 'rgba(245,158,11,0.16)'
                                    : 'rgba(16,185,129,0.16)',
                              color:
                                sig.tone === 'risk'
                                  ? 'var(--up)'
                                  : sig.tone === 'warning'
                                    ? '#f59e0b'
                                    : 'var(--down)',
                            }}
                          >
                            {sig.label}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span style={{ color: 'var(--fg-muted)' }}>—</span>
                    )}
                  </td>
                  {data.has_exposure_weight && (
                    <td className="px-2 py-1.5 text-right font-mono">
                      {tLabel ? (
                        <span
                          className="px-1.5 py-0.5 rounded text-[10px] font-semibold"
                          style={{ background: 'var(--surface-2)', color: 'var(--fg-primary)' }}
                        >
                          {tLabel} {row.exposure_weight != null ? row.exposure_weight.toFixed(2) : ''}
                        </span>
                      ) : row.exposure_weight != null ? (
                        row.exposure_weight.toFixed(2)
                      ) : (
                        '—'
                      )}
                    </td>
                  )}
                  {COLUMNS.map((col) => {
                    const val = (row[col.key] as number | null | undefined) ?? null;
                    const medVal = median[col.key as keyof PeerCompsMedianRow];
                    return (
                      <td
                        key={`${row.code6}-${col.key}`}
                        className="px-2 py-1.5 text-right font-mono"
                        style={cellHighlightStyle(col, val, medVal)}
                      >
                        {col.format(val)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
