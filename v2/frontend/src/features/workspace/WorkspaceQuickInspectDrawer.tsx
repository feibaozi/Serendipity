import { ArrowUpRight, Newspaper, ShieldAlert } from 'lucide-react';
import type { QdcSectorRotationItem } from '../../api/market';
import type { WatchlistItem } from '../../api/workspace';
import { ResearchActionBar, SlideOverDrawer } from '../../components/ui';
import { compactNumber } from '../shell/navigation';

export type QuickInspectTarget =
  | { kind: 'stock'; item: WatchlistItem }
  | { kind: 'sector'; item: QdcSectorRotationItem; scopeNote?: string };

export interface WorkspaceQuickInspectDrawerProps {
  target: QuickInspectTarget | null;
  tradeDate?: string;
  onClose: () => void;
  onPickStock: (stockCode: string) => void;
  onOpenDiscovery: () => void;
}

function fmtSignedPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--';
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function pctColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return 'var(--fg-muted)';
  if (value > 0) return 'var(--up)';
  if (value < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

export function WorkspaceQuickInspectDrawer({
  target,
  tradeDate,
  onClose,
  onPickStock,
  onOpenDiscovery,
}: WorkspaceQuickInspectDrawerProps) {
  const title =
    target?.kind === 'stock'
      ? `${target.item.stock_name || target.item.stock_code}（${target.item.stock_code}）`
      : target?.kind === 'sector'
        ? `${target.item.name}（${target.item.board_code}）`
        : '标的 / 板块快查';

  const subtitle =
    target?.kind === 'stock'
      ? `个人自选分组：${target.item.group_name} · ${target.item.industry || '行业未标注'} · 交易日 ${target.item.trade_day || tradeDate || '-'}`
      : target?.kind === 'sector'
        ? `东财板块 · ${target.item.classification || '板块观察'} · 交易日 ${target.item.trade_date || tradeDate || '-'}`
        : undefined;

  return (
    <SlideOverDrawer
      open={target !== null}
      onClose={onClose}
      title={title}
      subtitle={subtitle}
      widthClassName="w-full max-w-[540px]"
      ariaLabel="工作台标的与板块快查抽屉"
    >
      {target?.kind === 'stock' && (
        <div className="space-y-4" data-panel="quick-inspect-stock">
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs tabular">
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>最新收盘</span>
              <strong className="text-base" style={{ color: 'var(--fg-primary)' }}>
                {target.item.close != null ? target.item.close.toFixed(2) : '--'}
              </strong>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>当日 / 5D 涨跌</span>
              <strong className="text-sm" style={{ color: pctColor(target.item.pct_1d) }}>
                {fmtSignedPct(target.item.pct_1d)}
              </strong>
              <span className="block text-[11px]" style={{ color: pctColor(target.item.pct_5d) }}>
                5D {fmtSignedPct(target.item.pct_5d)}
              </span>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>QDC 5域事实分 v3</span>
              <strong className="text-base" style={{ color: 'var(--accent)' }}>
                {target.item.fact_score != null ? `${target.item.fact_score.toFixed(1)} (${target.item.fact_rating || '-'})` : '--'}
              </strong>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>当日成交额</span>
              <strong style={{ color: 'var(--fg-primary)' }}>
                {target.item.amount_yuan != null ? compactNumber(target.item.amount_yuan) : '--'}
              </strong>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>当日主力净流入</span>
              <strong style={{ color: pctColor(target.item.main_net_amount) }}>
                {target.item.main_net_amount != null
                  ? `${target.item.main_net_amount > 0 ? '+' : ''}${compactNumber(target.item.main_net_amount)}`
                  : '--'}
              </strong>
              <span className="block text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                占比 {fmtSignedPct(target.item.main_net_ratio)}
              </span>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>交易风险状态</span>
              <strong style={{ color: 'var(--fg-primary)' }}>
                {target.item.risk_status || '未观测'}
              </strong>
            </div>
          </div>

          {target.item.note && (
            <div className="surface-2-card rounded-xl p-3 text-xs">
              <strong className="block mb-1" style={{ color: 'var(--fg-primary)' }}>跟踪备注</strong>
              <p className="m-0" style={{ color: 'var(--fg-secondary)' }}>{target.item.note}</p>
            </div>
          )}

          <div className="surface-2-card rounded-xl p-3 space-y-1.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-bold" style={{ color: 'var(--fg-primary)' }}>
                <Newspaper size={13} style={{ color: 'var(--gold)' }} />
                近 7 日冻结新闻命中
              </span>
              <strong className="tabular" style={{ color: 'var(--accent)' }}>
                {target.item.news_hit_count_7d} 篇
              </strong>
            </div>
            {target.item.latest_news_title ? (
              <p className="m-0" style={{ color: 'var(--fg-secondary)' }}>
                最新：{target.item.latest_news_title}
                {target.item.latest_news_date ? `（${target.item.latest_news_date}）` : ''}
              </p>
            ) : (
              <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                近 7 日暂无绑定该标的的冻结轻导航新闻（ADR-05：新闻不加减量化总分）。
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <button
              type="button"
              onClick={() => {
                onClose();
                onPickStock(target.item.stock_code);
              }}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer"
              style={{
                background: 'var(--accent-soft)',
                borderColor: 'var(--border-strong)',
                color: 'var(--accent)',
              }}
            >
              <span>打开个股 K 线与深度研究</span>
              <ArrowUpRight size={13} />
            </button>
          </div>

          <div className="pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <div className="text-xs font-semibold mb-2" style={{ color: 'var(--fg-muted)' }}>
              全站研究动作总线（仅预填 / 纯剪贴板，0 自动付费调用）
            </div>
            <ResearchActionBar
              payload={{
                kind: 'stock',
                title: `${target.item.stock_name || target.item.stock_code}（${target.item.stock_code}）`,
                sourceSurface: '今日工作台 · 自选快查抽屉',
                tradeDate: target.item.trade_day || tradeDate,
                symbols: [target.item.stock_code],
                summary: target.item.note || undefined,
                facts: [
                  { label: '收盘价', value: target.item.close != null ? target.item.close.toFixed(2) : '--' },
                  { label: '1D / 5D', value: `${fmtSignedPct(target.item.pct_1d)} / ${fmtSignedPct(target.item.pct_5d)}` },
                  {
                    label: 'QDC v3 评价',
                    value:
                      target.item.fact_score != null
                        ? `${target.item.fact_score.toFixed(1)} (${target.item.fact_rating || '-'})`
                        : '--',
                  },
                ],
                citations: target.item.latest_news_title ? [target.item.latest_news_title] : [],
              }}
            />
          </div>
        </div>
      )}

      {target?.kind === 'sector' && (
        <div className="space-y-4" data-panel="quick-inspect-sector">
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs tabular">
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>当日涨跌 / 超额</span>
              <strong className="text-base" style={{ color: pctColor(target.item.ret_1d) }}>
                {fmtSignedPct(target.item.ret_1d)}
              </strong>
              <span className="block text-[11px]" style={{ color: pctColor(target.item.excess_1d) }}>
                超额 {fmtSignedPct(target.item.excess_1d)}
              </span>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>5D / 20D 涨跌</span>
              <strong className="text-sm" style={{ color: pctColor(target.item.ret_5d) }}>
                {fmtSignedPct(target.item.ret_5d)}
              </strong>
              <span className="block text-[11px]" style={{ color: pctColor(target.item.ret_20d) }}>
                20D {fmtSignedPct(target.item.ret_20d)}
              </span>
            </div>
            <div className="surface-2-card rounded-xl p-3">
              <span className="block" style={{ color: 'var(--fg-muted)' }}>当日主力净流入</span>
              <strong style={{ color: pctColor(target.item.main_net_amount_1d) }}>
                {target.item.main_net_amount_1d != null
                  ? `${target.item.main_net_amount_1d > 0 ? '+' : ''}${compactNumber(target.item.main_net_amount_1d)}`
                  : '--'}
              </strong>
              <span className="block text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                5D {target.item.main_net_amount_5d != null ? compactNumber(target.item.main_net_amount_5d) : '--'}
              </span>
            </div>
          </div>

          <div
            className="rounded-xl px-3 py-2 text-xs flex items-start gap-2"
            style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
          >
            <ShieldAlert size={14} className="shrink-0 mt-0.5" />
            <span>
              {target.scopeNote ||
                'ADR-02 分母声明：东财板块仅基于已观测成分统计（expected_member_count=NULL, member_ranking_ready=False），不代表全体成分排名。'}
            </span>
          </div>

          <div className="surface-2-card rounded-xl p-3 space-y-2">
            <div className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
              已观测领涨成分股（观测 {target.item.observed_member_count} 只 · 上涨 {target.item.advance_count} / 下跌 {target.item.decline_count}）
            </div>
            {target.item.top_leaders.length > 0 ? (
              <div className="space-y-1.5">
                {target.item.top_leaders.map((leader) => (
                  <button
                    key={leader.symbol}
                    type="button"
                    onClick={() => {
                      onClose();
                      onPickStock(leader.symbol.split('.')[0]);
                    }}
                    className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer"
                    style={{
                      background: 'var(--surface-1)',
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--fg-primary)',
                    }}
                  >
                    <span>
                      <strong>{leader.name}</strong>{' '}
                      <small className="font-mono" style={{ color: 'var(--fg-muted)' }}>
                        {leader.symbol}
                      </small>
                    </span>
                    <span className="tabular font-bold" style={{ color: pctColor(leader.pct_chg) }}>
                      {fmtSignedPct(leader.pct_chg)}
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>暂无领涨股样本。</p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenDiscovery();
              }}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer"
              style={{
                background: 'var(--accent-soft)',
                borderColor: 'var(--border-strong)',
                color: 'var(--accent)',
              }}
            >
              <span>前往市场发现查看 1,094 板块矩阵</span>
              <ArrowUpRight size={13} />
            </button>
          </div>

          <div className="pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <ResearchActionBar
              payload={{
                kind: 'sector',
                title: `${target.item.name}（${target.item.board_code}）`,
                sourceSurface: '今日工作台 · 东财轮动快查抽屉',
                tradeDate: target.item.trade_date || tradeDate,
                boardCode: target.item.board_code,
                symbols: target.item.top_leaders.map((l) => l.symbol.split('.')[0]),
                facts: [
                  { label: '1D / 5D 涨跌', value: `${fmtSignedPct(target.item.ret_1d)} / ${fmtSignedPct(target.item.ret_5d)}` },
                  { label: '已观测成分', value: `${target.item.observed_member_count} 只（历史分母未知）` },
                ],
              }}
            />
          </div>
        </div>
      )}
    </SlideOverDrawer>
  );
}
