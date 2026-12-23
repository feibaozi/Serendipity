import { useCallback, useEffect, useRef, useState } from 'react';
import type { StockResearchContext } from '../research/useStockResearchState';
import {
  buildResearchUrl,
  defaultSections,
  normalizeSection,
  readSectionFromUrl,
  researchViewFromUrl,
  type ResearchFilterState,
  type SectionKey,
  type ViewKey,
} from './navigation';
import {
  canGoBackHistory,
  canGoForwardHistory,
  formatHistoryLabel,
  getCurrentHistoryEntry,
  goDeltaHistory,
  jumpToHistoryIndex,
  loadNavHistoryFromStorage,
  pushHistoryEntry,
  replaceHistoryEntry,
  saveNavHistoryToStorage,
  updateHistoryScrollY,
  type NavHistoryEntry,
  type NavHistoryEntryInput,
  type NavHistoryStore,
} from './navigationHistory';

export interface NavigationCommitTarget {
  view: ViewKey;
  section?: SectionKey;
  filters?: ResearchFilterState;
  context?: StockResearchContext;
  domainId?: string;
  symbol?: string;
  quantTab?: string;
  newsTab?: string;
  globalRefTab?: string;
  globalRefKey?: string;
  adminPage?: string;
  terminalDetail?: string;
  terminalSymbol?: string;
  terminalMode?: string;
  terminalIntradayDate?: string;
  label?: string;
}

export interface UseAppNavigationHistoryOptions {
  initialView: ViewKey;
  initialSection: SectionKey;
  initialFilters: ResearchFilterState;
  onApplyEntry: (entry: NavHistoryEntry) => void;
}

export interface AppNavigationHistoryApi {
  entries: NavHistoryEntry[];
  cursor: number;
  canGoBack: boolean;
  canGoForward: boolean;
  prevEntry: NavHistoryEntry | null;
  nextEntry: NavHistoryEntry | null;
  currentEntry: NavHistoryEntry | null;
  commitNavigation: (target: NavigationCommitTarget, mode?: 'push' | 'replace') => void;
  goBack: () => void;
  goForward: () => void;
  jumpTo: (index: number) => void;
}

function readInitialEntryFromLocation(view: ViewKey, section: SectionKey): NavHistoryEntryInput {
  const params = new URLSearchParams(window.location.search);
  const tSym = params.get('t_sym') || undefined;
  const tMode = params.get('t_mode') || undefined;
  const tDay = params.get('t_day') || undefined;
  const terminalDetail =
    view === 'workspace' && section === 'terminal' && tSym
      ? tDay && (tMode === '1m' || tMode === '5m')
        ? `${tSym} · ${tDay} 分时`
        : `${tSym}${tMode ? ` · ${tMode}` : ''}`
      : undefined;
  return {
    url: `${window.location.pathname}${window.location.search}${window.location.hash}`,
    view,
    section,
    domainId: params.get('domain_id') || undefined,
    symbol: params.get('symbol') || undefined,
    quantTab: params.get('quant_tab') || undefined,
    newsTab: params.get('news_tab') || undefined,
    globalRefTab: params.get('global_ref_tab') || undefined,
    globalRefKey: params.get('global_ref_key') || undefined,
    adminPage: params.get('admin_page') || undefined,
    terminalDetail,
    scrollY: window.scrollY || 0,
  };
}

function restoreScrollPosition(scrollY: number) {
  const target = Number.isFinite(scrollY) && scrollY >= 0 ? scrollY : 0;
  window.requestAnimationFrame(() => {
    window.requestAnimationFrame(() => {
      window.scrollTo({ top: target, behavior: 'auto' });
    });
  });
}

function isEditableElement(el: Element | null): boolean {
  if (!el) return false;
  const tag = el.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  return (el as HTMLElement).isContentEditable === true;
}

export function useAppNavigationHistory({
  initialView,
  initialSection,
  initialFilters,
  onApplyEntry,
}: UseAppNavigationHistoryOptions): AppNavigationHistoryApi {
  const [store, setStore] = useState<NavHistoryStore>(() => {
    const initialInput = readInitialEntryFromLocation(initialView, initialSection);
    const loaded = loadNavHistoryFromStorage(initialInput);
    const current = getCurrentHistoryEntry(loaded);
    if (!current || current.url !== initialInput.url) {
      return pushHistoryEntry(loaded, initialInput);
    }
    return loaded;
  });

  const storeRef = useRef<NavHistoryStore>(store);
  const filtersRef = useRef<ResearchFilterState>(initialFilters);
  const onApplyEntryRef = useRef(onApplyEntry);
  // Track the range of indices that correspond to actual browser history entries in this page load
  const browserMinIdxRef = useRef<number>(store.cursor);
  const browserMaxIdxRef = useRef<number>(store.cursor);

  useEffect(() => {
    storeRef.current = store;
    saveNavHistoryToStorage(store);
  }, [store]);

  useEffect(() => {
    filtersRef.current = initialFilters;
  }, [initialFilters]);

  useEffect(() => {
    onApplyEntryRef.current = onApplyEntry;
  }, [onApplyEntry]);

  // Stamp initial browser history state with navIndex (using replaceState to preserve T5)
  useEffect(() => {
    const current = getCurrentHistoryEntry(storeRef.current);
    if (!current) return;
    const existingState = (window.history.state && typeof window.history.state === 'object'
      ? (window.history.state as Record<string, unknown>)
      : {});
    if (existingState.navIndex !== storeRef.current.cursor) {
      window.history.replaceState(
        { ...existingState, navIndex: storeRef.current.cursor, navEntryId: current.id },
        '',
        `${window.location.pathname}${window.location.search}${window.location.hash}`,
      );
    }
  }, []);

  const commitNavigation = useCallback(
    (target: NavigationCommitTarget, mode: 'push' | 'replace' = 'push') => {
      const prevStore = updateHistoryScrollY(storeRef.current, window.scrollY || 0);
      const effectiveSection = normalizeSection(target.view, target.section ?? defaultSections[target.view]);
      const effectiveFilters = target.filters ?? filtersRef.current;

      const nextUrl = buildResearchUrl(
        target.view,
        effectiveFilters,
        target.context,
        effectiveSection,
        {
          symbol: target.symbol,
          quantTab: target.quantTab,
          newsTab: target.newsTab,
          globalRefTab: target.globalRefTab,
          globalRefKey: target.globalRefKey,
          adminPage: target.adminPage,
          terminalSymbol: target.terminalSymbol,
          terminalMode: target.terminalMode,
          terminalIntradayDate: target.terminalIntradayDate,
        },
      );

      const entryInput: NavHistoryEntryInput = {
        url: nextUrl,
        view: target.view,
        section: effectiveSection,
        domainId: target.domainId ?? (effectiveFilters.domainId || undefined),
        symbol: target.symbol,
        quantTab: target.quantTab,
        newsTab: target.newsTab,
        globalRefTab: target.globalRefTab,
        globalRefKey: target.globalRefKey,
        adminPage: target.adminPage,
        terminalDetail: target.terminalDetail,
        label:
          target.label ||
          formatHistoryLabel({
            view: target.view,
            section: effectiveSection,
            domainId: target.domainId ?? (effectiveFilters.domainId || undefined),
            symbol: target.symbol,
            quantTab: target.quantTab,
            newsTab: target.newsTab,
            globalRefTab: target.globalRefTab,
            globalRefKey: target.globalRefKey,
            adminPage: target.adminPage,
            terminalDetail: target.terminalDetail,
          }),
        scrollY: 0,
      };

      const nextStore =
        mode === 'push'
          ? pushHistoryEntry(prevStore, entryInput)
          : replaceHistoryEntry(prevStore, entryInput);

      const didAdvance = mode === 'push' && nextStore.cursor > prevStore.cursor;
      const activeEntry = getCurrentHistoryEntry(nextStore);
      const nextState = {
        navIndex: nextStore.cursor,
        navEntryId: activeEntry?.id,
      };

      if (didAdvance) {
        window.history.pushState(nextState, '', nextUrl);
        browserMaxIdxRef.current = nextStore.cursor;
        if (browserMinIdxRef.current > nextStore.cursor) {
          browserMinIdxRef.current = nextStore.cursor;
        }
      } else {
        window.history.replaceState(nextState, '', nextUrl);
        if (mode === 'push') {
          // Branch was truncated or capped
          browserMaxIdxRef.current = nextStore.cursor;
          browserMinIdxRef.current = Math.min(browserMinIdxRef.current, nextStore.cursor);
        }
      }

      storeRef.current = nextStore;
      setStore(nextStore);
    },
    [],
  );

  const jumpTo = useCallback((index: number) => {
    const currentStore = updateHistoryScrollY(storeRef.current, window.scrollY || 0);
    if (index < 0 || index >= currentStore.entries.length || index === currentStore.cursor) {
      return;
    }

    // If target index is inside the live browser history stack, use history.go(delta)
    if (index >= browserMinIdxRef.current && index <= browserMaxIdxRef.current) {
      storeRef.current = currentStore;
      setStore(currentStore);
      window.history.go(index - currentStore.cursor);
      return;
    }

    // Otherwise (e.g. entries restored from sessionStorage before F5), jump in-app and replaceState
    const nextStore = jumpToHistoryIndex(currentStore, index);
    const targetEntry = getCurrentHistoryEntry(nextStore);
    if (!targetEntry) return;

    window.history.replaceState(
      { navIndex: nextStore.cursor, navEntryId: targetEntry.id },
      '',
      targetEntry.url,
    );
    browserMinIdxRef.current = nextStore.cursor;
    browserMaxIdxRef.current = nextStore.cursor;
    storeRef.current = nextStore;
    setStore(nextStore);
    onApplyEntryRef.current(targetEntry);
    restoreScrollPosition(targetEntry.scrollY);
  }, []);

  const goBack = useCallback(() => {
    const cur = storeRef.current;
    if (!canGoBackHistory(cur)) return;
    jumpTo(cur.cursor - 1);
  }, [jumpTo]);

  const goForward = useCallback(() => {
    const cur = storeRef.current;
    if (!canGoForwardHistory(cur)) return;
    jumpTo(cur.cursor + 1);
  }, [jumpTo]);

  // Listen to browser back/forward (popstate)
  useEffect(() => {
    const handlePopState = (event: PopStateEvent) => {
      const savedStore = updateHistoryScrollY(storeRef.current, window.scrollY || 0);
      const stateObj = (event.state && typeof event.state === 'object'
        ? (event.state as Record<string, unknown>)
        : null);
      const navIndex = typeof stateObj?.navIndex === 'number' ? stateObj.navIndex : null;

      if (navIndex !== null && navIndex >= 0 && navIndex < savedStore.entries.length) {
        const nextStore = jumpToHistoryIndex(savedStore, navIndex);
        const targetEntry = getCurrentHistoryEntry(nextStore);
        storeRef.current = nextStore;
        setStore(nextStore);
        if (targetEntry) {
          onApplyEntryRef.current(targetEntry);
          restoreScrollPosition(targetEntry.scrollY);
        }
        return;
      }

      // Fallback: match URL in existing entries or reconstruct from URL without pushing a ghost entry
      const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
      const matchIdx = savedStore.entries.findIndex((item) => item.url === currentUrl);
      if (matchIdx >= 0) {
        const nextStore = jumpToHistoryIndex(savedStore, matchIdx);
        const targetEntry = getCurrentHistoryEntry(nextStore);
        storeRef.current = nextStore;
        setStore(nextStore);
        if (targetEntry) {
          onApplyEntryRef.current(targetEntry);
          restoreScrollPosition(targetEntry.scrollY);
        }
        return;
      }

      const nextView = researchViewFromUrl();
      const nextSection = readSectionFromUrl(nextView);
      const fallbackInput = readInitialEntryFromLocation(nextView, nextSection);
      const nextStore = replaceHistoryEntry(savedStore, fallbackInput);
      const targetEntry = getCurrentHistoryEntry(nextStore);
      storeRef.current = nextStore;
      setStore(nextStore);
      if (targetEntry) {
        onApplyEntryRef.current(targetEntry);
        restoreScrollPosition(targetEntry.scrollY);
      }
    };

    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  // Global Alt + ArrowLeft / Alt + ArrowRight shortcuts
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      if (isEditableElement(document.activeElement)) return;

      if (event.key === 'ArrowLeft') {
        if (canGoBackHistory(storeRef.current)) {
          event.preventDefault();
          goBack();
        }
      } else if (event.key === 'ArrowRight') {
        if (canGoForwardHistory(storeRef.current)) {
          event.preventDefault();
          goForward();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [goBack, goForward]);

  const canGoBack = canGoBackHistory(store);
  const canGoForward = canGoForwardHistory(store);
  const prevEntry = canGoBack ? store.entries[store.cursor - 1] : null;
  const nextEntry = canGoForward ? store.entries[store.cursor + 1] : null;
  const currentEntry = getCurrentHistoryEntry(store);

  // Keep unused import warning away while preserving delta helper for future use
  void goDeltaHistory;

  return {
    entries: store.entries,
    cursor: store.cursor,
    canGoBack,
    canGoForward,
    prevEntry,
    nextEntry,
    currentEntry,
    commitNavigation,
    goBack,
    goForward,
    jumpTo,
  };
}
