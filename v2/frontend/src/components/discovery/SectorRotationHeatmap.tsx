import { useMemo, useState } from 'react';
import { Flame, Search, ShieldAlert, Sparkles } from 'lucide-react';
import type { QdcRotationSortKey, QdcSectorRotationData, QdcSectorRotationItem } from '../../api/client';

interface SectorRotationHeatmapProps {
  data: QdcSectorRotationData | null;
  loading: boolean;
  error: string | null;
  sortBy: QdcRotationSortKey;
  onSortByChange: (next: QdcRotationSortKey) => void;
  selectedBoardCodes: string[];
  onToggleBoardCode: (boardCode: string) => void;
  onCreateCandidate: () => void;
  creatingCandidate: boolean;
  onSelectBoardForDetail?: (boardCode: string) => void;
}

const SORT_OPTIONS: Array<{ id: QdcRotationSortKey; label: string }> = [
  { id: 'ret_1d', label: '1日涨幅' },
  { id: 'ret_5d', label: '5日涨幅' },
  { id: 'ret_10d', label: '10日涨幅' },
  { id: 'ret_20d', label: '20日涨幅' },
  { id: 'main_net_amount_1d', label: '当日主力净流入' },
  { id: 'main_net_amount_5d', label: '5日主力净流入' },
  { id: 'advance_ratio_pct', label: '上涨扩散度' },
];

function formatPct(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

function formatYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(0)}万`;
  return `${sign}${val.toFixed(0)}`;
}

function heatCellStyle(val: number | null | undefined): React.CSSProperties {
  if (val == null || !Number.isFinite(val)) {
    return { color: 'var(--fg-muted)', background: 'transparent' };
  }
  const intensity = Math.min(1, Math.abs(val) / 8);
  const alpha = (0.08 + intensity * 0.24).toFixed(2);
  if (val >= 0) {
    return {
      color: 'var(--up)',
      background: `color-mix(in srgb, var(--up) ${Math.round(Number(alpha) * 100)}%, transparent)`,
    };
  }
  return {
    color: 'var(--down)',
    background: `color-mix(in srgb, var(--down) ${Math.round(Number(alpha) * 100)}%, transparent)`,
  };
}

export function SectorRotationHeatmap({
  data,
  loading,
  error,
  sortBy,
  onSortByChange,
  selectedBoardCodes,
  onToggleBoardCode,
  onCreateCandidate,
  creatingCandidate,
  onSelectBoardForDetail,
}: SectorRotationHeatmapProps) {
  const [search, setSearch] = useState('');
  const [showExcess, setShowExcess] = useState(false);

  const filteredItems = useMemo<QdcSectorRotationItem[]>(() => {
    const list = data?.items ?? [];
    const q = search.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (item) =>
        item.board_code.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q) ||
        item.top_leaders.some((l) => l.name.toLowerCase().includes(q) || l.symbol.toLowerCase().includes(q)),
    );
  }, [data?.items, search]);

  const bench = data?.benchmark_returns;

  return (
    <div className="space-y-3">
      {/* Top toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex items-center min-w-[200px]">
            <Search size={13} className="absolute left-2.5 pointer-events-none" style={{ color: 'var(--fg-muted)' }} />
            <input
              type="search"
              aria-label="筛选轮动矩阵板块"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索板块 / 代码 / 领涨股"
              className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs"
            />
          </div>

          <label className="inline-flex items-center gap-1.5 text-xs" style={{ color: 'var(--fg-secondary)' }}>
            <span>排序</span>
            <select
              aria-label="轮动矩阵排序指标"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as QdcRotationSortKey)}
              className="px-2 py-1.5 rounded-lg border text-xs"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer select-none px-2.5 py-1.5 rounded-lg border">
            <input
              type="checkbox"
              checked={showExcess}
              onChange={(e) => setShowExcess(e.target.checked)}
            />
            <span>显示相对沪深300超额</span>
          </label>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
            已选 <strong style={{ color: 'var(--fg-primary)' }}>{selectedBoardCodes.length}</strong> / 3 板块
          </span>
          <button
            type="button"
            className="primary-button compact inline-flex items-center gap-1.5"
            disabled={selectedBoardCodes.length === 0 || creatingCandidate}
            onClick={onCreateCandidate}
          >
            <Sparkles size={13} />
            {creatingCandidate
              ? '生成中…'
              : selectedBoardCodes.length > 1
                ? `生成联合候选 (${selectedBoardCodes.length})`
                : '生成反向发现候选'}
          </button>
        </div>
      </div>

      {/* Benchmark + ADR-02 honesty strip */}
      <div
        className="rounded-lg px-3 py-2 text-[11px] flex flex-wrap items-center justify-between gap-2"
        style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center gap-3 font-mono tabular">
          <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--accent)' }}>
            <Flame size={13} />
            沪深300 ({data?.benchmark_code ?? '000300.XSHG'})
          </span>
          <span>1D {formatPct(bench?.ret_1d)}</span>
          <span>5D {formatPct(bench?.ret_5d)}</span>
          <span>10D {formatPct(bench?.ret_10d)}</span>
          <span>20D {formatPct(bench?.ret_20d)}</span>
        </div>
        <span className="inline-flex items-center gap-1" style={{ color: 'var(--gold)' }}>
          <ShieldAlert size={12} />
          ADR-02：仅已观测成分统计 · expected_member_count=NULL · 缺失留空不补零
        </span>
      </div>

      {error && <div className="error-banner"><ShieldAlert size={15} />{error}</div>}

      {/* Rotation Matrix Table */}
      <div
        className="rounded-xl border overflow-auto"
        style={{
          borderColor: 'var(--border-subtle)',
          maxHeight: 540,
          background: 'var(--surface-1)',
        }}
      >
        {loading && !data ? (
          <div className="p-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在只读计算 QDC 东财 1,094 板块多周期资金轮动矩阵…
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs tabular">
            <thead
              className="sticky top-0 z-10"
              style={{
                background: 'var(--surface-2-solid)',
                borderBottom: '1px solid var(--border-subtle)',
              }}
            >
              <tr>
                <th className="px-2.5 py-2 font-bold w-10 text-center">选</th>
                <th className="px-2.5 py-2 font-bold">东财板块</th>
                <th className="px-2 py-2 font-bold text-right">{showExcess ? '1D超额' : '1D涨幅'}</th>
                <th className="px-2 py-2 font-bold text-right">{showExcess ? '5D超额' : '5D涨幅'}</th>
                <th className="px-2 py-2 font-bold text-right">{showExcess ? '10D超额' : '10D涨幅'}</th>
                <th className="px-2 py-2 font-bold text-right">{showExcess ? '20D超额' : '20D涨幅'}</th>
                <th className="px-2.5 py-2 font-bold text-right">上涨扩散</th>
                <th className="px-2.5 py-2 font-bold text-right">当日主力净流</th>
                <th className="px-2.5 py-2 font-bold text-right">5日主力净流</th>
                <th className="px-2.5 py-2 font-bold">Top 3 领涨观测股</th>
              </tr>
            </thead>
            <tbody>
              {filteredItems.map((row) => {
                const checked = selectedBoardCodes.includes(row.board_code);
                const disabled = !checked && selectedBoardCodes.length >= 3;
                const v1 = showExcess ? row.excess_1d : row.ret_1d;
                const v5 = showExcess ? row.excess_5d : row.ret_5d;
                const v10 = showExcess ? row.excess_10d : row.ret_10d;
                const v20 = showExcess ? row.excess_20d : row.ret_20d;
                return (
                  <tr
                    key={row.board_code}
                    style={{
                      borderBottom: '1px solid var(--border-subtle)',
                      background: checked ? 'var(--accent-soft)' : 'transparent',
                    }}
                  >
                    <td className="px-2.5 py-2 text-center">
                      <input
                        type="checkbox"
                        aria-label={`选择板块 ${row.name}`}
                        checked={checked}
                        disabled={disabled}
                        onChange={() => onToggleBoardCode(row.board_code)}
                      />
                    </td>
                    <td className="px-2.5 py-2">
                      <button
                        type="button"
                        onClick={() => onSelectBoardForDetail?.(row.board_code)}
                        className="text-left hover:underline"
                        style={{ background: 'transparent', border: 'none', padding: 0, cursor: 'pointer' }}
                      >
                        <div className="font-bold text-xs" style={{ color: 'var(--fg-primary)' }}>
                          {row.name}
                        </div>
                        <div className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                          {row.board_code} · {row.classification || '板块'} · 观测 {row.observed_member_count} 只
                        </div>
                      </button>
                    </td>
                    <td className="px-2 py-2 text-right font-mono font-bold rounded-sm" style={heatCellStyle(v1)}>
                      {formatPct(v1)}
                    </td>
                    <td className="px-2 py-2 text-right font-mono font-semibold" style={heatCellStyle(v5)}>
                      {formatPct(v5)}
                    </td>
                    <td className="px-2 py-2 text-right font-mono" style={heatCellStyle(v10)}>
                      {formatPct(v10)}
                    </td>
                    <td className="px-2 py-2 text-right font-mono" style={heatCellStyle(v20)}>
                      {formatPct(v20)}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {row.advance_ratio_pct != null ? (
                        <div>
                          <strong style={{ color: row.advance_ratio_pct >= 60 ? 'var(--up)' : row.advance_ratio_pct <= 40 ? 'var(--down)' : 'var(--fg-primary)' }}>
                            {row.advance_ratio_pct.toFixed(1)}%
                          </strong>
                          <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                            {row.advance_count}涨/{row.decline_count}跌
                          </div>
                        </div>
                      ) : (
                        <span style={{ color: 'var(--fg-muted)' }}>—</span>
                      )}
                    </td>
                    <td
                      className="px-2.5 py-2 text-right font-mono font-bold"
                      style={{
                        color:
                          row.main_net_amount_1d == null
                            ? 'var(--fg-muted)'
                            : row.main_net_amount_1d >= 0
                              ? 'var(--up)'
                              : 'var(--down)',
                      }}
                    >
                      <div>{formatYuan(row.main_net_amount_1d)}</div>
                      {row.main_net_ratio_1d != null && (
                        <div className="text-[10px] font-normal" style={{ color: 'var(--fg-muted)' }}>
                          占比 {formatPct(row.main_net_ratio_1d)}
                        </div>
                      )}
                    </td>
                    <td
                      className="px-2.5 py-2 text-right font-mono"
                      style={{
                        color:
                          row.main_net_amount_5d == null
                            ? 'var(--fg-muted)'
                            : row.main_net_amount_5d >= 0
                              ? 'var(--up)'
                              : 'var(--down)',
                      }}
                    >
                      {formatYuan(row.main_net_amount_5d)}
                    </td>
                    <td className="px-2.5 py-2">
                      {row.top_leaders.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {row.top_leaders.map((leader) => (
                            <span
                              key={leader.symbol}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono"
                              style={{
                                background: 'var(--surface-2)',
                                borderColor: 'var(--border-subtle)',
                              }}
                            >
                              <strong style={{ color: 'var(--fg-primary)' }}>{leader.name}</strong>
                              <span style={{ color: (leader.pct_chg ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>
                                {formatPct(leader.pct_chg)}
                              </span>
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span style={{ color: 'var(--fg-muted)' }}>—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
              {filteredItems.length === 0 && (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
                    当前日期或筛选条件下暂无东财板块轮动数据。
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>

      <div className="flex items-center justify-between text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
        <span>
          显示 {filteredItems.length} / 共 {data?.total_boards ?? 0} 个 QDC 东财板块（{data?.trade_date ?? '—'}）
        </span>
        <span>0 外部行情请求 · 纯读 qdc_market.sqlite</span>
      </div>
    </div>
  );
}
