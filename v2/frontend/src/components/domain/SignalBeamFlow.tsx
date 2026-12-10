import { useMemo, useState } from 'react';
import { Clock, ShieldAlert, ShieldCheck, Sparkles, Target } from 'lucide-react';
import type { NavigationObjectView, ThemeSummary } from '../../api/client';
import { useTheme } from '../../features/theme/ThemeProvider';
import { MagicCard, SpringSwitch } from '../ui';

interface SignalBeamFlowProps {
  domainId?: string;
  objects: NavigationObjectView[];
  themes?: ThemeSummary[];
  hasEodOnly?: boolean;
  timeScopeNotice?: string | null;
  onPickStock?: (stockCode: string) => void;
}

interface NewsSourceNode {
  newsId: string;
  title: string;
  availableDate: string;
  intradayUsable: boolean;
  timeScopeNotice: string | null;
  excerpt: string;
  direction: 'positive' | 'negative' | 'neutral' | 'mixed';
  pathsByObject: Record<string, string>;
  objectIds: string[];
}

interface ObjectHubNode {
  objectId: string;
  objectName: string;
  itemCount: number;
  isSharedHub: boolean;
  newsIds: string[];
  positiveCount: number;
  negativeCount: number;
}

interface TickerTargetNode {
  code: string;
  name: string;
  themeName: string;
  linkedObjectIds: string[];
}

export function SignalBeamFlow({
  domainId,
  objects,
  themes = [],
  hasEodOnly,
  timeScopeNotice,
  onPickStock,
}: SignalBeamFlowProps) {
  const { reducedMotion } = useTheme();
  const [strictIntraday, setStrictIntraday] = useState(false);
  const [selectedObjId, setSelectedObjId] = useState<string>('');

  const filteredObjects = useMemo(() => {
    if (!strictIntraday) return objects;
    return objects
      .map((obj) => ({
        ...obj,
        items: obj.items.filter((item) => item.intraday_usable !== false),
      }))
      .filter((obj) => obj.items.length > 0);
  }, [objects, strictIntraday]);

  const { newsNodes, objectNodes, tickerNodes } = useMemo(() => {
    // 1. Build Object Hubs (prioritize objects with most news & shared across multi-group paths)
    const objRaw = [...filteredObjects]
      .filter((obj) => obj.items.length > 0)
      .sort((a, b) => b.items.length - a.items.length);

    const pickedObjs = objRaw.slice(0, 4);
    const pickedObjIds = new Set(pickedObjs.map((o) => o.object_id));

    // 2. Build News Source Nodes connected to picked objects
    const newsMap = new Map<string, NewsSourceNode>();
    for (const obj of pickedObjs) {
      for (const item of obj.items) {
        const dirs = Array.from(new Set(item.groups.map((g) => g.direction)));
        const dir: NewsSourceNode['direction'] =
          dirs.length === 1 && (dirs[0] === 'positive' || dirs[0] === 'negative')
            ? dirs[0]
            : dirs.includes('positive') && dirs.includes('negative')
              ? 'mixed'
              : 'neutral';
        const existing = newsMap.get(item.news_id);
        const path = item.groups[0]?.path || '';
        if (existing) {
          if (!existing.objectIds.includes(obj.object_id)) existing.objectIds.push(obj.object_id);
          if (path) existing.pathsByObject[obj.object_id] = path;
        } else {
          const rawText = (item.source?.text || '').trim();
          newsMap.set(item.news_id, {
            newsId: item.news_id,
            title: item.title || item.news_id,
            availableDate: item.available_date || item.published_at?.slice(0, 10) || '-',
            intradayUsable: item.intraday_usable !== false,
            timeScopeNotice: item.time_scope_notice ?? null,
            excerpt: rawText.length > 150 ? `${rawText.slice(0, 150)}…` : rawText || '暂无原文摘要',
            direction: dir,
            pathsByObject: path ? { [obj.object_id]: path } : {},
            objectIds: [obj.object_id],
          });
        }
      }
    }
    const topNews = Array.from(newsMap.values())
      .sort((a, b) => b.objectIds.length - a.objectIds.length)
      .slice(0, 3);

    const objHubs: ObjectHubNode[] = pickedObjs.map((obj) => {
      let pos = 0;
      let neg = 0;
      const connectedNewsIds: string[] = [];
      for (const item of obj.items) {
        if (topNews.some((n) => n.newsId === item.news_id)) {
          connectedNewsIds.push(item.news_id);
        }
        for (const g of item.groups) {
          if (g.direction === 'positive') pos++;
          if (g.direction === 'negative') neg++;
        }
      }
      const name = obj.object_name || obj.object_id;
      const isSharedHub =
        name.includes('AI服务器整机') ||
        name.includes('算力') ||
        connectedNewsIds.length >= 2 ||
        obj.items.some((item) => item.groups.some((g) => g.objects.length >= 3));
      return {
        objectId: obj.object_id,
        objectName: name,
        itemCount: obj.items.length,
        isSharedHub,
        newsIds: connectedNewsIds,
        positiveCount: pos,
        negativeCount: neg,
      };
    });

    // 3. Build Real Mapped A-Share Tickers from domain themes
    const tickerMap = new Map<string, TickerTargetNode>();
    for (const theme of themes) {
      const themeName = theme.theme_name || theme.theme_id;
      const matchingObjs = objHubs.filter(
        (hub) =>
          themeName.includes(hub.objectName) ||
          hub.objectName.includes(themeName) ||
          themeName.slice(0, 2) === hub.objectName.slice(0, 2),
      );
      const linkedIds =
        matchingObjs.length > 0
          ? matchingObjs.map((o) => o.objectId)
          : objHubs.slice(0, 2).map((o) => o.objectId);

      for (const st of theme.stocks ?? []) {
        const cleanCode = String(st.stock_code || '').trim();
        if (!cleanCode) continue;
        const existing = tickerMap.get(cleanCode);
        if (existing) {
          for (const oid of linkedIds) {
            if (!existing.linkedObjectIds.includes(oid)) existing.linkedObjectIds.push(oid);
          }
        } else {
          tickerMap.set(cleanCode, {
            code: cleanCode,
            name: st.stock_name || cleanCode,
            themeName,
            linkedObjectIds: [...linkedIds],
          });
        }
      }
    }
    const topTickers = Array.from(tickerMap.values())
      .filter((t) => t.linkedObjectIds.some((id) => pickedObjIds.has(id)))
      .slice(0, 4);

    return { newsNodes: topNews, objectNodes: objHubs, tickerNodes: topTickers };
  }, [filteredObjects, themes]);

  const activeObjId =
    selectedObjId && objectNodes.some((o) => o.objectId === selectedObjId)
      ? selectedObjId
      : objectNodes[0]?.objectId ?? '';

  const activeObj = objectNodes.find((o) => o.objectId === activeObjId) ?? null;

  // Compute SVG beam paths connecting Col1 (x=245) -> Col2 (x=420..580) -> Col3 (x=755)
  const yPositions = (count: number, height = 270): number[] => {
    if (count <= 1) return [height / 2];
    const pad = 48;
    const step = (height - pad * 2) / (count - 1);
    return Array.from({ length: count }, (_, i) => pad + i * step);
  };

  const newsYs = yPositions(newsNodes.length);
  const objYs = yPositions(objectNodes.length);
  const tickerYs = yPositions(Math.max(1, tickerNodes.length));

  const edges = useMemo(() => {
    const list: Array<{
      id: string;
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      active: boolean;
      positive: boolean;
    }> = [];

    newsNodes.forEach((n, ni) => {
      objectNodes.forEach((o, oi) => {
        if (!n.objectIds.includes(o.objectId)) return;
        list.push({
          id: `n-${n.newsId}-o-${o.objectId}`,
          x1: 252,
          y1: newsYs[ni],
          x2: 404,
          y2: objYs[oi],
          active: o.objectId === activeObjId,
          positive: n.direction !== 'negative',
        });
      });
    });

    objectNodes.forEach((o, oi) => {
      tickerNodes.forEach((t, ti) => {
        if (!t.linkedObjectIds.includes(o.objectId)) return;
        list.push({
          id: `o-${o.objectId}-t-${t.code}`,
          x1: 596,
          y1: objYs[oi],
          x2: 748,
          y2: tickerYs[ti],
          active: o.objectId === activeObjId,
          positive: o.positiveCount >= o.negativeCount,
        });
      });
    });

    return list;
  }, [newsNodes, objectNodes, tickerNodes, newsYs, objYs, tickerYs, activeObjId]);

  const anyEod = hasEodOnly || newsNodes.some((n) => !n.intradayUsable);

  return (
    <MagicCard className="p-4 space-y-4 overflow-visible" aria-label="产业链信号传导光束图">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Sparkles size={15} style={{ color: 'var(--accent)' }} />
            <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
              新闻轻导航 · 产业链信号传导光束（AnimatedBeam）
            </strong>
            {domainId && (
              <span
                className="text-[11px] font-mono px-2 py-0.5 rounded-md"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                {domainId}
              </span>
            )}
          </div>
          <p className="text-xs m-0 mt-1" style={{ color: 'var(--fg-muted)' }}>
            点击中间标准对象节点高亮上下游传导光束 · 悬停左侧事件角标查看原文溯源浮窗（不计入量化评分）
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span
            className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-full"
            style={{
              background: anyEod ? 'var(--gold-bg)' : 'var(--accent-soft)',
              color: anyEod ? 'var(--gold)' : 'var(--accent)',
            }}
          >
            {anyEod ? <ShieldAlert size={12} /> : <ShieldCheck size={12} />}
            {anyEod
              ? timeScopeNotice || '仅日级/盘后研究口径 · intraday_usable=False'
              : 'ADR-14 时间口径守卫就绪 · intraday_usable=False 自动标黄隔离'}
          </span>
          <div className="flex items-center gap-2 text-xs">
            <span style={{ color: 'var(--fg-muted)' }}>严格盘中守卫（ADR-14）</span>
            <SpringSwitch
              checked={strictIntraday}
              onChange={setStrictIntraday}
              ariaLabel="严格盘中守卫开关"
            />
          </div>
        </div>
      </div>

      {strictIntraday && objectNodes.length === 0 ? (
        <div
          className="surface-2-card rounded-xl p-6 text-center space-y-1.5"
          role="status"
        >
          <div className="inline-flex items-center gap-1.5 text-sm font-bold" style={{ color: 'var(--accent)' }}>
            <ShieldCheck size={16} />
            严格盘中守卫已启用 · 0 条日级/盘后新闻泄漏
          </div>
          <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
            当前域内引用新闻均属 <code>intraday_usable=False</code>（仅日级/盘后研究口径），已按 ADR-14 从盘中传导链路自动屏蔽。
          </div>
        </div>
      ) : objectNodes.length === 0 ? (
        <div className="surface-2-card rounded-xl p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          截至当前观察日，该领域暂无可绘制光束的标准对象新闻传导记录。
        </div>
      ) : (
        <div className="surface-2-card rounded-xl p-4 relative overflow-visible">
          {/* SVG Animated Beams Layer (Desktop) */}
          <svg
            viewBox="0 0 1000 270"
            className="hidden lg:block w-full h-[270px] pointer-events-none"
            aria-hidden="true"
          >
            <defs>
              <filter id="serendipity-beam-glow">
                <feGaussianBlur stdDeviation="2.4" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>
            {edges.map((e) => {
              const midX = (e.x1 + e.x2) / 2;
              const path = `M ${e.x1} ${e.y1} C ${midX} ${e.y1}, ${midX} ${e.y2}, ${e.x2} ${e.y2}`;
              const beamCol = e.positive ? 'var(--up)' : 'var(--down)';
              return (
                <g key={e.id}>
                  <path
                    d={path}
                    fill="none"
                    stroke="var(--border-subtle)"
                    strokeWidth={e.active ? 2 : 1.1}
                    opacity={e.active ? 0.72 : 0.32}
                  />
                  {e.active && (
                    <path
                      d={path}
                      fill="none"
                      stroke={beamCol}
                      strokeWidth="2.6"
                      className={
                        reducedMotion ? '' : e.positive ? 'beam-flow' : 'beam-flow-neg'
                      }
                      filter={reducedMotion ? undefined : 'url(#serendipity-beam-glow)'}
                    />
                  )}
                </g>
              );
            })}
          </svg>

          {/* 3-Column Interactive Nodes Overlay */}
          <div className="lg:absolute lg:inset-0 lg:p-4 grid grid-cols-1 lg:grid-cols-3 gap-4 items-center">
            {/* Column 1: News Events with beUI Citations Hover Popover */}
            <div className="space-y-2.5 lg:justify-self-start w-full lg:w-[240px]">
              <div className="text-[11px] font-bold uppercase tracking-wider lg:hidden" style={{ color: 'var(--fg-muted)' }}>
                1. 新闻事件源
              </div>
              {newsNodes.map((news, idx) => {
                const isLinked = activeObj ? news.objectIds.includes(activeObj.objectId) : false;
                const borderCol =
                  news.direction === 'positive'
                    ? 'var(--up)'
                    : news.direction === 'negative'
                      ? 'var(--down)'
                      : 'var(--gold)';
                return (
                  <div className="citation-wrap w-full" key={news.newsId}>
                    <div
                      tabIndex={0}
                      className="w-full rounded-xl p-2.5 border text-xs transition cursor-pointer"
                      style={{
                        background: 'var(--surface-1-solid)',
                        borderColor: isLinked ? borderCol : 'var(--border-subtle)',
                        borderLeftWidth: 4,
                        borderLeftColor: borderCol,
                        opacity: isLinked ? 1 : 0.65,
                      }}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-1">
                        <span className="font-mono font-bold text-[11px]" style={{ color: borderCol }}>
                          [{idx + 1}] {news.direction === 'positive' ? '▲ 正向催化' : news.direction === 'negative' ? '▼ 负向风险' : '◆ 复合/中性'}
                        </span>
                        <span className="font-mono text-[10px] tabular" style={{ color: 'var(--fg-muted)' }}>
                          {news.availableDate}
                        </span>
                      </div>
                      <div className="font-semibold line-clamp-2 leading-snug" style={{ color: 'var(--fg-primary)' }}>
                        {news.title}
                      </div>
                    </div>

                    {/* beUI Citations Hover Popover */}
                    <div
                      role="tooltip"
                      className="citation-popover magic-card rounded-xl p-3.5 text-left space-y-2"
                      style={{ background: 'var(--surface-1-solid)' }}
                    >
                      <div className="text-xs font-bold leading-snug" style={{ color: 'var(--fg-primary)' }}>
                        {news.title}
                      </div>
                      <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
                        {news.excerpt}
                      </p>
                      {activeObj && news.pathsByObject[activeObj.objectId] && (
                        <div
                          className="text-[11px] px-2 py-1 rounded-md"
                          style={{ background: 'var(--surface-2)', color: 'var(--fg-muted)' }}
                        >
                          传导路径：{news.pathsByObject[activeObj.objectId]}
                        </div>
                      )}
                      <div className="flex items-center justify-between text-[11px] font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                        <span className="inline-flex items-center gap-1">
                          <Clock size={11} />
                          available_date: {news.availableDate}
                        </span>
                        <span>{news.newsId}</span>
                      </div>
                      <div
                        className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-md"
                        style={{
                          background: !news.intradayUsable ? 'var(--gold-bg)' : 'var(--accent-soft)',
                          color: !news.intradayUsable ? 'var(--gold)' : 'var(--accent)',
                        }}
                      >
                        {!news.intradayUsable
                          ? news.timeScopeNotice || '仅日级/盘后研究口径 · intraday_usable=False'
                          : '时间口径已核验 · intraday_usable=True（不改量化评分）'}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Column 2: Clickable Standard Object Hubs */}
            <div className="space-y-2.5 lg:justify-self-center w-full lg:w-[205px]">
              <div className="text-[11px] font-bold uppercase tracking-wider lg:hidden" style={{ color: 'var(--fg-muted)' }}>
                2. 标准对象枢纽（点击切换光束）
              </div>
              {objectNodes.map((hub) => {
                const selected = hub.objectId === activeObjId;
                return (
                  <button
                    key={hub.objectId}
                    type="button"
                    onClick={() => setSelectedObjId(hub.objectId)}
                    aria-pressed={selected}
                    className="w-full text-left px-3 py-2 rounded-xl border text-xs transition"
                    style={{
                      background: selected ? 'var(--accent-soft)' : 'var(--surface-1-solid)',
                      borderColor: selected ? 'var(--accent)' : 'var(--border-subtle)',
                      color: 'var(--fg-primary)',
                    }}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="font-bold truncate">{hub.objectName}</span>
                      {hub.isSharedHub && (
                        <span
                          className="text-[10px] font-bold px-1.5 py-0.5 rounded shrink-0"
                          style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                        >
                          共享枢纽
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] mt-0.5 font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                      {hub.itemCount} 篇文本 · +{hub.positiveCount} / -{hub.negativeCount}
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Column 3: Bound A-Share Tickers */}
            <div className="space-y-2.5 lg:justify-self-end w-full lg:w-[220px]">
              <div className="text-[11px] font-bold uppercase tracking-wider lg:hidden" style={{ color: 'var(--fg-muted)' }}>
                3. 绑定 A 股标的
              </div>
              {tickerNodes.length > 0 ? (
                tickerNodes.map((ticker) => {
                  const isLinked = activeObj ? ticker.linkedObjectIds.includes(activeObj.objectId) : false;
                  return (
                    <button
                      key={ticker.code}
                      type="button"
                      onClick={() => onPickStock?.(ticker.code)}
                      className="w-full px-3 py-2 rounded-xl border text-xs flex items-center justify-between gap-2 transition text-left"
                      style={{
                        background: 'var(--surface-1-solid)',
                        borderColor: isLinked ? 'var(--accent)' : 'var(--border-subtle)',
                        opacity: isLinked ? 1 : 0.62,
                        color: 'var(--fg-primary)',
                      }}
                    >
                      <div className="min-w-0">
                        <div className="font-bold truncate">{ticker.name}</div>
                        <div className="text-[11px] font-mono truncate" style={{ color: 'var(--fg-muted)' }}>
                          {ticker.code} · {ticker.themeName}
                        </div>
                      </div>
                      <Target size={14} style={{ color: isLinked ? 'var(--accent)' : 'var(--fg-muted)', flexShrink: 0 }} />
                    </button>
                  );
                })
              ) : (
                <div
                  className="rounded-xl p-3 border text-xs"
                  style={{
                    background: 'var(--surface-1-solid)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-muted)',
                  }}
                >
                  当前域对象已就绪；切至「题材详情」查看具体映射 A 股标的。
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </MagicCard>
  );
}
