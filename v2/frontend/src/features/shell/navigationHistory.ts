import type { SectionKey, ViewKey } from './navigation';

export const NAV_HISTORY_STORAGE_KEY = 'serendipity.nav.history.v1';
export const NAV_HISTORY_MAX_ENTRIES = 80;

export interface NavHistoryEntry {
  id: string;
  url: string;
  view: ViewKey;
  section: SectionKey;
  label: string;
  domainId?: string;
  symbol?: string;
  quantTab?: string;
  newsTab?: string;
  globalRefTab?: string;
  globalRefKey?: string;
  adminPage?: string;
  terminalDetail?: string;
  scrollY: number;
  timestamp: number;
}

export type NavHistoryEntryInput = Omit<NavHistoryEntry, 'id' | 'label' | 'scrollY' | 'timestamp'> & {
  id?: string;
  label?: string;
  scrollY?: number;
  timestamp?: number;
};

export interface NavHistoryStore {
  entries: NavHistoryEntry[];
  cursor: number;
}

const VIEW_LABEL_MAP: Record<ViewKey, string> = {
  workspace: '盘面总控',
  discovery: '板块发现雷达',
  domain: '产业图谱',
  stock: '个股尽调',
  news: '新闻情报',
  research: '假设账本',
  backtest: '题材快检',
  quant: '量化工作坊',
  global_ref: '外部参考',
  admin: '系统管理',
};

const SECTION_LABEL_MAP: Partial<Record<SectionKey, string>> = {
  overview: '今日驾驶舱',
  terminal: '行情与资金深度',
  sentiment: '情绪连板龙虎榜',
  market: '市场全览',
  domain: '领域简报',
  monitor: '领域作战图',
  themes: '题材列表',
  objects: '全局对象百科',
  config: '领域配置',
  projects: '研究项目',
  settlement: '结算处理',
  comparison: '横向比较',
  profile: '个股画像',
  signals: '信号追溯',
  radar: '异动雷达',
  candidates: '候选协同',
  run: '回测运行',
  result: '结果分析',
  attribution: '归因约束',
};

const QUANT_TAB_LABEL_MAP: Record<string, string> = {
  factors: '因子中心',
  single_eval: '单因子检验',
  strategies: '策略组合',
  backtest: '回测验证',
  attribution: '归因风控',
  paper: '盘后模拟盘',
};

const NEWS_TAB_LABEL_MAP: Record<string, string> = {
  inbox: '四桶收件箱',
  clues: '未入图线索',
  impacts: '传导影响',
  records: '历史记录',
};

const ADMIN_PAGE_LABEL_MAP: Record<string, string> = {
  operations: '盘后运维',
  routes: '任务路由与凭证',
  evidence: '文本证据',
  browser: '双库浏览器',
  sectors: '板块映射',
  crosswalk: '代码映射',
  overseas: '海外基准',
};

const GLOBAL_REF_TAB_LABEL_MAP: Record<string, string> = {
  commodity: '大宗商品',
  shipping_energy: '航运能源',
  us_equity: '美股13F',
  hk_ccass: '港股CCASS',
  tariff_sanction: '关税制裁',
  macro_rate: '宏观利率',
};

let seqCounter = 0;

function nextEntryId(now: number): string {
  seqCounter = (seqCounter + 1) % 100000;
  return `nav_${now.toString(36)}_${seqCounter.toString(36)}`;
}

export function formatHistoryLabel(entry: Pick<
  NavHistoryEntry,
  'view' | 'section' | 'domainId' | 'symbol' | 'quantTab' | 'newsTab' | 'globalRefTab' | 'globalRefKey' | 'adminPage' | 'terminalDetail'
>): string {
  if (entry.view === 'workspace') {
    const secLabel = SECTION_LABEL_MAP[entry.section] || '今日驾驶舱';
    if (entry.terminalDetail) {
      return `${secLabel} · ${entry.terminalDetail}`;
    }
    return secLabel;
  }
  if (entry.view === 'stock') {
    return entry.symbol ? `个股 · ${entry.symbol}` : '个股尽调';
  }
  if (entry.view === 'domain') {
    const secLabel = SECTION_LABEL_MAP[entry.section] || '领域作战图';
    return entry.domainId ? `${secLabel} · ${entry.domainId}` : secLabel;
  }
  if (entry.view === 'quant') {
    const tabLabel = entry.quantTab ? QUANT_TAB_LABEL_MAP[entry.quantTab] || entry.quantTab : '';
    return tabLabel ? `量化 · ${tabLabel}` : '量化工作坊';
  }
  if (entry.view === 'news') {
    const tabLabel = entry.newsTab ? NEWS_TAB_LABEL_MAP[entry.newsTab] || entry.newsTab : '';
    return tabLabel ? `新闻 · ${tabLabel}` : '新闻情报';
  }
  if (entry.view === 'global_ref') {
    const tabLabel = entry.globalRefTab ? GLOBAL_REF_TAB_LABEL_MAP[entry.globalRefTab] || entry.globalRefTab : '';
    if (entry.globalRefKey) return `外部参考 · ${entry.globalRefKey}`;
    return tabLabel ? `外部参考 · ${tabLabel}` : '外部参考';
  }
  if (entry.view === 'admin') {
    const pageLabel = entry.adminPage ? ADMIN_PAGE_LABEL_MAP[entry.adminPage] || entry.adminPage : '';
    return pageLabel ? `管理 · ${pageLabel}` : '系统管理';
  }
  const viewLabel = VIEW_LABEL_MAP[entry.view] || entry.view;
  const secLabel = SECTION_LABEL_MAP[entry.section];
  if (secLabel && entry.section !== 'overview' && entry.section !== 'radar' && entry.section !== 'projects' && entry.section !== 'run') {
    return `${viewLabel} · ${secLabel}`;
  }
  return viewLabel;
}

export function isSameHistoryNode(a: NavHistoryEntry, b: NavHistoryEntry): boolean {
  return (
    a.view === b.view &&
    a.section === b.section &&
    (a.domainId || '') === (b.domainId || '') &&
    (a.symbol || '') === (b.symbol || '') &&
    (a.quantTab || '') === (b.quantTab || '') &&
    (a.newsTab || '') === (b.newsTab || '') &&
    (a.globalRefTab || '') === (b.globalRefTab || '') &&
    (a.globalRefKey || '') === (b.globalRefKey || '') &&
    (a.adminPage || '') === (b.adminPage || '') &&
    (a.terminalDetail || '') === (b.terminalDetail || '') &&
    a.url === b.url
  );
}

function normalizeEntry(input: NavHistoryEntryInput): NavHistoryEntry {
  const timestamp = typeof input.timestamp === 'number' && Number.isFinite(input.timestamp) ? input.timestamp : Date.now();
  const base: NavHistoryEntry = {
    id: input.id || nextEntryId(timestamp),
    url: input.url,
    view: input.view,
    section: input.section,
    label: input.label?.trim() || '',
    domainId: input.domainId || undefined,
    symbol: input.symbol || undefined,
    quantTab: input.quantTab || undefined,
    newsTab: input.newsTab || undefined,
    globalRefTab: input.globalRefTab || undefined,
    globalRefKey: input.globalRefKey || undefined,
    adminPage: input.adminPage || undefined,
    terminalDetail: input.terminalDetail || undefined,
    scrollY: typeof input.scrollY === 'number' && Number.isFinite(input.scrollY) && input.scrollY >= 0 ? input.scrollY : 0,
    timestamp,
  };
  if (!base.label) {
    base.label = formatHistoryLabel(base);
  }
  return base;
}

export function createNavHistoryStore(initialEntry?: NavHistoryEntryInput): NavHistoryStore {
  if (!initialEntry) {
    return { entries: [], cursor: -1 };
  }
  return {
    entries: [normalizeEntry(initialEntry)],
    cursor: 0,
  };
}

export function pushHistoryEntry(
  store: NavHistoryStore,
  input: NavHistoryEntryInput,
  maxEntries: number = NAV_HISTORY_MAX_ENTRIES,
): NavHistoryStore {
  const nextEntry = normalizeEntry(input);
  const current = store.cursor >= 0 && store.cursor < store.entries.length ? store.entries[store.cursor] : null;

  // Deduplicate identical node: merge in place (update timestamp/label/scrollY) instead of adding ghost entry
  if (current && isSameHistoryNode(current, nextEntry)) {
    const merged: NavHistoryEntry = {
      ...current,
      label: nextEntry.label || current.label,
      scrollY: typeof input.scrollY === 'number' ? nextEntry.scrollY : current.scrollY,
      timestamp: nextEntry.timestamp,
    };
    const nextEntries = store.entries.slice();
    nextEntries[store.cursor] = merged;
    return { entries: nextEntries, cursor: store.cursor };
  }

  // Truncate forward branch when pushing from middle of stack
  const head = store.cursor >= 0 ? store.entries.slice(0, store.cursor + 1) : [];
  head.push(nextEntry);

  const safeLimit = Math.max(1, maxEntries);
  if (head.length > safeLimit) {
    const overflow = head.length - safeLimit;
    const trimmed = head.slice(overflow);
    return {
      entries: trimmed,
      cursor: trimmed.length - 1,
    };
  }

  return {
    entries: head,
    cursor: head.length - 1,
  };
}

export function replaceHistoryEntry(store: NavHistoryStore, input: NavHistoryEntryInput): NavHistoryStore {
  const nextEntry = normalizeEntry(input);
  if (store.cursor < 0 || store.cursor >= store.entries.length) {
    return { entries: [nextEntry], cursor: 0 };
  }
  const nextEntries = store.entries.slice();
  nextEntries[store.cursor] = {
    ...nextEntry,
    id: store.entries[store.cursor].id,
    scrollY: typeof input.scrollY === 'number' ? nextEntry.scrollY : store.entries[store.cursor].scrollY,
  };
  return {
    entries: nextEntries,
    cursor: store.cursor,
  };
}

export function goDeltaHistory(store: NavHistoryStore, delta: number): NavHistoryStore {
  if (!store.entries.length || !Number.isFinite(delta) || delta === 0) {
    return store;
  }
  const nextCursor = Math.max(0, Math.min(store.entries.length - 1, store.cursor + Math.trunc(delta)));
  if (nextCursor === store.cursor) {
    return store;
  }
  return {
    entries: store.entries,
    cursor: nextCursor,
  };
}

export function jumpToHistoryIndex(store: NavHistoryStore, index: number): NavHistoryStore {
  if (!store.entries.length || !Number.isFinite(index)) {
    return store;
  }
  const target = Math.max(0, Math.min(store.entries.length - 1, Math.trunc(index)));
  if (target === store.cursor) {
    return store;
  }
  return {
    entries: store.entries,
    cursor: target,
  };
}

export function updateHistoryScrollY(store: NavHistoryStore, scrollY: number, index?: number): NavHistoryStore {
  const targetIdx = typeof index === 'number' ? index : store.cursor;
  if (targetIdx < 0 || targetIdx >= store.entries.length) {
    return store;
  }
  const safeScroll = Number.isFinite(scrollY) && scrollY >= 0 ? Math.round(scrollY) : 0;
  if (store.entries[targetIdx].scrollY === safeScroll) {
    return store;
  }
  const nextEntries = store.entries.slice();
  nextEntries[targetIdx] = {
    ...nextEntries[targetIdx],
    scrollY: safeScroll,
  };
  return {
    entries: nextEntries,
    cursor: store.cursor,
  };
}

export function getCurrentHistoryEntry(store: NavHistoryStore): NavHistoryEntry | null {
  if (store.cursor < 0 || store.cursor >= store.entries.length) return null;
  return store.entries[store.cursor];
}

export function canGoBackHistory(store: NavHistoryStore): boolean {
  return store.cursor > 0 && store.entries.length > 1;
}

export function canGoForwardHistory(store: NavHistoryStore): boolean {
  return store.cursor >= 0 && store.cursor < store.entries.length - 1;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

function getDefaultSessionStorage(): StorageLike | null {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage;
    }
  } catch {
    return null;
  }
  return null;
}

function isValidStoredEntry(raw: unknown): raw is NavHistoryEntry {
  if (!raw || typeof raw !== 'object') return false;
  const obj = raw as Record<string, unknown>;
  return (
    typeof obj.id === 'string' &&
    typeof obj.url === 'string' &&
    typeof obj.view === 'string' &&
    obj.view in VIEW_LABEL_MAP &&
    typeof obj.section === 'string' &&
    typeof obj.label === 'string'
  );
}

export function loadNavHistoryFromStorage(
  fallbackEntry?: NavHistoryEntryInput,
  storage?: StorageLike | null,
): NavHistoryStore {
  const targetStorage = storage === undefined ? getDefaultSessionStorage() : storage;
  if (!targetStorage) {
    return createNavHistoryStore(fallbackEntry);
  }
  try {
    const raw = targetStorage.getItem(NAV_HISTORY_STORAGE_KEY);
    if (!raw) {
      return createNavHistoryStore(fallbackEntry);
    }
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== 'object') {
      return createNavHistoryStore(fallbackEntry);
    }
    const candidate = parsed as { entries?: unknown; cursor?: unknown };
    if (!Array.isArray(candidate.entries)) {
      return createNavHistoryStore(fallbackEntry);
    }
    const validEntries = candidate.entries
      .filter(isValidStoredEntry)
      .slice(-NAV_HISTORY_MAX_ENTRIES)
      .map((item) => ({
        ...item,
        scrollY: typeof item.scrollY === 'number' && Number.isFinite(item.scrollY) && item.scrollY >= 0 ? item.scrollY : 0,
        timestamp: typeof item.timestamp === 'number' && Number.isFinite(item.timestamp) ? item.timestamp : Date.now(),
      }));
    if (!validEntries.length) {
      return createNavHistoryStore(fallbackEntry);
    }
    const rawCursor = typeof candidate.cursor === 'number' && Number.isFinite(candidate.cursor)
      ? Math.trunc(candidate.cursor)
      : validEntries.length - 1;
    const clampedCursor = Math.max(0, Math.min(validEntries.length - 1, rawCursor));
    return {
      entries: validEntries,
      cursor: clampedCursor,
    };
  } catch {
    return createNavHistoryStore(fallbackEntry);
  }
}

export function saveNavHistoryToStorage(store: NavHistoryStore, storage?: StorageLike | null): void {
  const targetStorage = storage === undefined ? getDefaultSessionStorage() : storage;
  if (!targetStorage) return;
  try {
    const payload = JSON.stringify({
      entries: store.entries.slice(-NAV_HISTORY_MAX_ENTRIES),
      cursor: store.cursor,
    });
    targetStorage.setItem(NAV_HISTORY_STORAGE_KEY, payload);
  } catch {
    // Ignore storage quota or privacy mode errors gracefully
  }
}
