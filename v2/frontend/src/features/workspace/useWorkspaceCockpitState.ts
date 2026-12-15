import { useCallback, useEffect, useRef, useState } from 'react';
import {
  deleteWorkspaceWatchlistItem,
  fetchWorkspaceCommandStrip,
  fetchWorkspaceCrossDomainPulse,
  fetchWorkspaceMarketPulse,
  fetchWorkspaceQuantPulse,
  fetchWorkspaceWatchlist,
  upsertWorkspaceWatchlistItem,
  type CommandStripData,
  type CrossDomainPulseData,
  type MarketPulseData,
  type QuantPulseData,
  type WatchlistData,
  type WatchlistUpsertPayload,
} from '../../api/workspace';

export interface AsyncSlice<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

export interface UseWorkspaceCockpitParams {
  tradeDate?: string;
  selectedDomain?: string;
  watchlistGroup?: string;
  enabled?: boolean;
}

export interface WorkspaceCockpitState {
  commandStrip: AsyncSlice<CommandStripData>;
  marketPulse: AsyncSlice<MarketPulseData>;
  crossDomainPulse: AsyncSlice<CrossDomainPulseData>;
  quantPulse: AsyncSlice<QuantPulseData>;
  watchlist: AsyncSlice<WatchlistData>;
  watchlistMutating: boolean;
  watchlistMutationError: string | null;
  refreshAll: () => void;
  refreshWatchlist: (groupOverride?: string) => Promise<void>;
  upsertWatchlist: (payload: WatchlistUpsertPayload) => Promise<boolean>;
  removeWatchlist: (itemId: string) => Promise<boolean>;
}

function initialSlice<T>(): AsyncSlice<T> {
  return { data: null, loading: false, error: null };
}

export function useWorkspaceCockpitState({
  tradeDate,
  selectedDomain,
  watchlistGroup,
  enabled = true,
}: UseWorkspaceCockpitParams): WorkspaceCockpitState {
  const [commandStrip, setCommandStrip] = useState<AsyncSlice<CommandStripData>>(initialSlice);
  const [marketPulse, setMarketPulse] = useState<AsyncSlice<MarketPulseData>>(initialSlice);
  const [crossDomainPulse, setCrossDomainPulse] = useState<AsyncSlice<CrossDomainPulseData>>(initialSlice);
  const [quantPulse, setQuantPulse] = useState<AsyncSlice<QuantPulseData>>(initialSlice);
  const [watchlist, setWatchlist] = useState<AsyncSlice<WatchlistData>>(initialSlice);
  const [watchlistMutating, setWatchlistMutating] = useState(false);
  const [watchlistMutationError, setWatchlistMutationError] = useState<string | null>(null);

  const cmdSeq = useRef(0);
  const mktSeq = useRef(0);
  const domSeq = useRef(0);
  const quantSeq = useRef(0);
  const wlSeq = useRef(0);

  const cleanTradeDate = tradeDate?.trim() || undefined;
  const cleanGroup = watchlistGroup?.trim() || undefined;

  const loadCommandStrip = useCallback(() => {
    const seq = ++cmdSeq.current;
    setCommandStrip((prev) => ({ ...prev, loading: true, error: null }));
    fetchWorkspaceCommandStrip(cleanTradeDate)
      .then((res) => {
        if (seq !== cmdSeq.current) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '加载全站指挥条失败');
        }
        setCommandStrip({ data: res.data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (seq !== cmdSeq.current) return;
        const msg = err instanceof Error ? err.message : '加载全站指挥条失败';
        setCommandStrip((prev) => ({ ...prev, loading: false, error: msg }));
      });
  }, [cleanTradeDate]);

  const loadMarketPulse = useCallback(() => {
    const seq = ++mktSeq.current;
    setMarketPulse((prev) => ({ ...prev, loading: true, error: null }));
    fetchWorkspaceMarketPulse(cleanTradeDate)
      .then((res) => {
        if (seq !== mktSeq.current) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '加载市场脉搏失败');
        }
        setMarketPulse({ data: res.data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (seq !== mktSeq.current) return;
        const msg = err instanceof Error ? err.message : '加载市场脉搏失败';
        setMarketPulse((prev) => ({ ...prev, loading: false, error: msg }));
      });
  }, [cleanTradeDate]);

  const loadCrossDomainPulse = useCallback(() => {
    const seq = ++domSeq.current;
    setCrossDomainPulse((prev) => ({ ...prev, loading: true, error: null }));
    fetchWorkspaceCrossDomainPulse(cleanTradeDate)
      .then((res) => {
        if (seq !== domSeq.current) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '加载跨领域脉搏失败');
        }
        setCrossDomainPulse({ data: res.data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (seq !== domSeq.current) return;
        const msg = err instanceof Error ? err.message : '加载跨领域脉搏失败';
        setCrossDomainPulse((prev) => ({ ...prev, loading: false, error: msg }));
      });
  }, [cleanTradeDate]);

  const loadQuantPulse = useCallback(() => {
    const seq = ++quantSeq.current;
    setQuantPulse((prev) => ({ ...prev, loading: true, error: null }));
    fetchWorkspaceQuantPulse(cleanTradeDate)
      .then((res) => {
        if (seq !== quantSeq.current) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '加载量化印证脉搏失败');
        }
        setQuantPulse({ data: res.data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (seq !== quantSeq.current) return;
        const msg = err instanceof Error ? err.message : '加载量化印证脉搏失败';
        setQuantPulse((prev) => ({ ...prev, loading: false, error: msg }));
      });
  }, [cleanTradeDate]);

  const refreshWatchlist = useCallback(
    async (groupOverride?: string): Promise<void> => {
      const seq = ++wlSeq.current;
      const targetGroup = groupOverride !== undefined ? (groupOverride.trim() || undefined) : cleanGroup;
      setWatchlist((prev) => ({ ...prev, loading: true, error: null }));
      try {
        const res = await fetchWorkspaceWatchlist({
          groupName: targetGroup,
          tradeDate: cleanTradeDate,
        });
        if (seq !== wlSeq.current) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '加载个人自选池失败');
        }
        setWatchlist({ data: res.data, loading: false, error: null });
      } catch (err: unknown) {
        if (seq !== wlSeq.current) return;
        const msg = err instanceof Error ? err.message : '加载个人自选池失败';
        setWatchlist((prev) => ({ ...prev, loading: false, error: msg }));
      }
    },
    [cleanGroup, cleanTradeDate],
  );

  const refreshAll = useCallback(() => {
    loadCommandStrip();
    loadMarketPulse();
    loadCrossDomainPulse();
    loadQuantPulse();
    void refreshWatchlist();
  }, [loadCommandStrip, loadCrossDomainPulse, loadMarketPulse, loadQuantPulse, refreshWatchlist]);

  // Parallel read-only fetch on tradeDate / selectedDomain changes; each slice is fault-isolated
  useEffect(() => {
    if (!enabled) return;
    loadCommandStrip();
    loadMarketPulse();
    loadCrossDomainPulse();
    loadQuantPulse();
    return () => {
      cmdSeq.current++;
      mktSeq.current++;
      domSeq.current++;
      quantSeq.current++;
    };
  }, [enabled, loadCommandStrip, loadCrossDomainPulse, loadMarketPulse, loadQuantPulse, selectedDomain]);

  useEffect(() => {
    if (!enabled) return;
    void refreshWatchlist();
    return () => {
      wlSeq.current++;
    };
  }, [enabled, refreshWatchlist]);

  const upsertWatchlist = useCallback(
    async (payload: WatchlistUpsertPayload): Promise<boolean> => {
      setWatchlistMutating(true);
      setWatchlistMutationError(null);
      try {
        const res = await upsertWorkspaceWatchlistItem(payload);
        if (!res.ok || !res.data) {
          throw new Error(res.error || '保存自选标的失败');
        }
        await refreshWatchlist();
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : '保存自选标的失败';
        setWatchlistMutationError(msg);
        return false;
      } finally {
        setWatchlistMutating(false);
      }
    },
    [refreshWatchlist],
  );

  const removeWatchlist = useCallback(
    async (itemId: string): Promise<boolean> => {
      setWatchlistMutating(true);
      setWatchlistMutationError(null);
      try {
        const res = await deleteWorkspaceWatchlistItem(itemId);
        if (!res.ok || !res.data) {
          throw new Error(res.error || '删除自选标的失败');
        }
        await refreshWatchlist();
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : '删除自选标的失败';
        setWatchlistMutationError(msg);
        return false;
      } finally {
        setWatchlistMutating(false);
      }
    },
    [refreshWatchlist],
  );

  return {
    commandStrip,
    marketPulse,
    crossDomainPulse,
    quantPulse,
    watchlist,
    watchlistMutating,
    watchlistMutationError,
    refreshAll,
    refreshWatchlist,
    upsertWatchlist,
    removeWatchlist,
  };
}
