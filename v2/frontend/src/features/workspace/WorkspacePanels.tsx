import { Activity, BarChart3, Database, LineChart, RefreshCw, ShieldCheck, Target } from 'lucide-react';
import type {
  CatalystEvent,
  CatalystEventData,
  MarketEnvironmentData,
  MarketSnapshot,
  NewsPolicyFeed,
  ScoreEvidenceDetail,
  StockEvidenceData,
} from '../../api/client';
import { EvidencePanel } from '../../components/EvidencePanel';
import { MagicCard } from '../../components/ui';
import { numberValue, textValue } from '../../utils/display';
import { Metric, SourceBadges, compactNumber } from '../shell/navigation';

export function MarketSnapshotPanel({ snapshot, evidence, evidenceDetail, evidenceSaving, onPickStock, onPersistEvidence }: {
  snapshot: MarketSnapshot | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  onPickStock: (symbol: string) => void;
  onPersistEvidence: () => void;
}) {
  const breadth = snapshot?.market_breadth ?? {};
  const sectors = snapshot?.sector_leaders ?? [];
  const quotes = snapshot?.watch_quotes ?? [];
  const breadthSource = snapshot?.source_summary?.find((item) => item['label'] === 'market_breadth');
  const breadthSourceFlags = Array.isArray(breadthSource?.['quality_flags'])
    ? breadthSource['quality_flags'] as unknown[]
    : [];
  const sectorSourceId = snapshot?.sector_source_id === 'choice/sector' ? 'Choice 固定目录' : '系统默认口径';
  return (
    <section className="work-grid">
      <MagicCard as="article" className="panel hero-panel">
        <div className="panel-title split">
          <span>
            <BarChart3 size={18} />
            <h2>市场快照</h2>
            <span className={`state-chip state-${snapshot?.status ?? 'unknown'}`}>{snapshot?.status ?? '等待'}</span>
          </span>
        </div>
        <div className="metric-grid four">
          <Metric label="上涨家数" value={textValue(breadth.up_count)} />
          <Metric label="下跌家数" value={textValue(breadth.down_count)} />
          <Metric label="涨停家数" value={textValue(breadth.limit_up_count)} />
          <Metric label="成交额" value={compactNumber(breadth.amount)} />
        </div>
        <div className="market-breadth-meta">
          <span>口径日期 {textValue(breadth.trade_date)}</span>
          <span>板块口径 {sectorSourceId}</span>
          <span>成交额单位 {textValue(breadth.amount_unit, 'CNY')}</span>
          <span>来源 {textValue(breadthSource?.source_id)}</span>
          <span>{breadthSourceFlags.includes('historical_local') ? '已读取历史快照' : '实时来源'}</span>
        </div>
        <SourceBadges sources={snapshot?.source_summary} />
        <details className="rounded-xl border px-3 py-2 text-xs" style={{ borderColor: 'var(--border-subtle)', background: 'var(--surface-2)' }}>
          <summary className="cursor-pointer font-semibold" style={{ color: 'var(--fg-secondary)' }}>
            工程留痕与快照证据明细
          </summary>
          <div className="mt-2.5 space-y-2.5">
            <div className="action-row">
              <button type="button" disabled={!snapshot || evidenceSaving} onClick={onPersistEvidence}>
                <Database size={14} />
                {evidenceSaving ? '保存中' : '保存快照证据'}
              </button>
            </div>
            <EvidencePanel
              summary={evidence}
              detail={evidenceDetail}
              title="快照证据明细"
              emptyText="保存快照证据后可查看市场宽度、板块和行情来源。"
              maxRows={8}
              className="market-evidence-list"
              contributionMeta="provider"
            />
          </div>
        </details>
      </MagicCard>

      <MagicCard as="article" className="panel">
        <div className="panel-title">
          <LineChart size={18} />
          <h2>强势板块</h2>
        </div>
        <div className="rank-list tabular">
          {sectors.slice(0, 6).map((sector, index) => (
            <div className="rank-row" key={`${sector.sector_name}-${index}`}>
              <span>{index + 1}</span>
              <strong>{textValue(sector.sector_name)}</strong>
              <em>{numberValue(sector.pct_change)}%</em>
            </div>
          ))}
          {!sectors.length && <p className="muted">暂无板块快照</p>}
        </div>
      </MagicCard>

      <MagicCard as="article" className="panel">
        <div className="panel-title">
          <Target size={18} />
          <h2>关注标的</h2>
        </div>
        <div className="quote-list tabular">
          {quotes.map((quote, index) => (
            <button className="quote-row" key={`${quote.stock_code}-${index}`} type="button" onClick={() => onPickStock(textValue(quote.stock_code, ''))}>
              <span>{textValue(quote.stock_name)}</span>
              <strong>{textValue(quote.stock_code)}</strong>
              <em>{numberValue(quote.pct_change)}%</em>
            </button>
          ))}
          {!quotes.length && <p className="muted">暂无实时行情</p>}
        </div>
      </MagicCard>
    </section>
  );
}


export function NewsPolicyPanel({ feed, catalysts, evidence, evidenceDetail, loading, saving, onRefresh, onPersistEvidence }: {
  feed: NewsPolicyFeed | null;
  catalysts: CatalystEventData | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  loading: boolean;
  saving: boolean;
  onRefresh: () => void;
  onPersistEvidence: () => void;
}) {
  const articles = feed?.articles ?? [];
  const catalystEvents = catalysts?.events ?? [];
  const catalystTypeLabels: Record<string, string> = {
    policy: '政策',
    order: '订单',
    earnings: '业绩',
    supply_disruption: '供给',
    price: '价格',
    technology: '技术',
    capital: '资本',
    risk: '风险',
    unknown: '待分类',
  };
  return (
    <article className="panel news-policy-panel" id="workspace-news-policy-panel">
      <div className="panel-title split">
        <span>
          <Activity size={18} />
          <h2>新闻政策</h2>
          <span className="score-chip">{feed?.article_count ?? 0} 条</span>
          {feed?.domain_id && <small className="panel-context-label">当前领域：{feed.domain_id}</small>}
        </span>
        <div className="action-row">
          <button type="button" disabled={loading} onClick={onRefresh}>
            <RefreshCw size={15} />
            {loading ? '刷新中' : '刷新'}
          </button>
          <button type="button" disabled={!feed || saving} onClick={onPersistEvidence}>
            <Database size={15} />
            {saving ? '保存中' : '保存新闻证据'}
          </button>
        </div>
      </div>
      <SourceBadges sources={feed?.source_summary} />
      {!!feed?.raw_article_count && feed.raw_article_count > (feed.relevant_article_count ?? feed.article_count) && (
        <div className="news-relation-note">
          原始新闻源 {feed.raw_article_count} 条，当前领域匹配 {feed.relevant_article_count ?? feed.article_count} 条；未匹配公告不会作为领域催化展示。
        </div>
      )}
      <div className="news-list">
        {articles.slice(0, 6).map((article, index) => (
          <div className="news-row" key={`${article.title}-${index}`}>
            <strong>{article.title || '未命名新闻'}</strong>
            <span>{article.source} · {article.published_at ?? '-'}</span>
            <small>{article.summary || (article.content ? `${article.content.slice(0, 180)}${article.content.length > 180 ? '…' : ''}` : '暂无摘要')}</small>
            {article.content ? (
              <details className="news-row-body">
                <summary>查看原文正文</summary>
                <p>{article.content}</p>
              </details>
            ) : null}
            <em>{article.matched_terms?.length ? article.matched_terms.join(' / ') : '未匹配关键词'}</em>
          </div>
        ))}
        {!articles.length && feed?.raw_article_count ? (
          <p className="muted">当前领域暂无匹配的新闻政策，原始新闻源仍有 {feed.raw_article_count} 条。</p>
        ) : !articles.length ? <p className="muted">暂无新闻政策数据</p> : null}
      </div>
      <div className="catalyst-event-block">
        <div className="catalyst-event-head">
          <strong>结构化催化</strong>
          <small>{catalystEvents.length ? `已识别 ${catalystEvents.length} 条` : '尚未生成'}</small>
        </div>
        <div className="catalyst-event-list">
          {catalystEvents.slice(0, 5).map((event: CatalystEvent) => (
            <div className="catalyst-event-row" key={event.event_id}>
              <div>
                <span className={`catalyst-direction catalyst-${event.direction}`}>{event.direction === 'positive' ? '正向' : event.direction === 'negative' ? '负向' : event.direction === 'mixed' ? '混合' : '中性'}</span>
                <strong>{event.title || '未命名事件'}</strong>
              </div>
              <small>{catalystTypeLabels[event.event_type] || event.event_type} · {event.event_date} · 影响 {numberValue(event.impact_score, 1)}</small>
              <em>{event.theme_id || event.domain_id || '待关联'} · 置信度 {numberValue(event.confidence, 0)}%</em>
            </div>
          ))}
          {!catalystEvents.length && <p className="muted">点击“生成每日分析快照”后，这里显示事件类型、方向、影响分和关联对象。</p>}
        </div>
      </div>
      <EvidencePanel
        summary={evidence}
        detail={evidenceDetail}
        title="新闻政策证据明细"
        emptyText="保存新闻证据后可查看来源、发布时间、匹配关键词和领域关联。"
        maxRows={8}
      />
    </article>
  );
}



export function MarketEnvironmentPanel({ data }: { data: MarketEnvironmentData | null }) {
  const latest = data?.latest;
  const factors = latest?.factor_breakdown ?? [];
  const missingCount = factors.filter((factor) => factor.missing).length;
  return (
    <MagicCard as="article" className="panel market-environment-panel">
      <div className="panel-title split">
        <span>
          <ShieldCheck size={18} />
          <h2>市场环境判断</h2>
          <span className={`state-chip state-${latest?.quality_status ?? 'unknown'}`}>
            {latest?.quality_status === 'passed' ? '完整' : latest ? '部分数据' : '等待快照'}
          </span>
        </span>
        <div className="market-environment-head-meta">
          <span>{latest?.trade_date ?? '暂无日期'}</span>
          <span>{latest?.score_version ?? '未生成'}</span>
        </div>
      </div>
      {!latest ? (
        <p className="muted">完成一次每日分析快照后，这里会显示市场风险偏好、可交易环境和缺失数据。</p>
      ) : (
        <>
          <div className="market-environment-summary">
            <div>
              <small>当前环境</small>
              <strong>{latest.regime_label}</strong>
            </div>
            <div>
              <small>综合评分</small>
              <strong>{numberValue(latest.total_score, 1)}<em>/100</em></strong>
            </div>
            <div>
              <small>数据置信度</small>
              <strong>{numberValue(latest.confidence, 0)}<em>%</em></strong>
            </div>
            <div>
              <small>待补数据</small>
              <strong>{missingCount}<em> 个维度</em></strong>
            </div>
          </div>
          <div className="market-environment-factor-grid">
            {factors.map((factor) => (
              <details className={factor.missing ? 'market-environment-factor is-missing' : 'market-environment-factor'} key={factor.factor_id}>
                <summary>
                  <span>{factor.label ?? factor.factor_id}</span>
                  <strong>{numberValue(factor.score, 1)}</strong>
                </summary>
                <div>
                  <span>权重 {numberValue((factor.weight ?? 0) * 100, 0)}%</span>
                  <span>贡献 {numberValue(factor.contribution, 1)}</span>
                  <span>{factor.missing ? '当前缺少必要数据，暂按中性分记录' : '已纳入当前判断'}</span>
                </div>
              </details>
            ))}
          </div>
          <p className="market-environment-note">
            评分只用于研究排序和风险提示；指数趋势缺失时不会用其他数据冒充，后续信号生成会尊重该质量状态。
          </p>
        </>
      )}
    </MagicCard>
  );
}


