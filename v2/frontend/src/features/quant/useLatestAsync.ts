/**
 * Lightweight zero-dependency stale-response race guard for async React effects & loaders (Package QH2).
 *
 * Usage:
 *   const guard = useRequestGuard();
 *   const load = useCallback(async () => {
 *     const token = guard.nextToken();
 *     setLoading(true);
 *     try {
 *       const res = await fetchSomething();
 *       if (!guard.isCurrent(token)) return;
 *       setData(res);
 *     } finally {
 *       if (guard.isCurrent(token)) setLoading(false);
 *     }
 *   }, [guard, ...]);
 */
import { useCallback, useEffect, useMemo, useRef } from 'react';

export interface RequestGuard {
  /** Increment sequence counter and return a token for the newly launched request. */
  nextToken: () => number;
  /** Return true iff ``token`` is still the latest active request and component is mounted. */
  isCurrent: (token: number) => boolean;
  /** Invalidate all in-flight requests immediately (also called automatically on unmount). */
  invalidate: () => void;
}

export function useRequestGuard(): RequestGuard {
  const seqRef = useRef<number>(0);
  const mountedRef = useRef<boolean>(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      seqRef.current += 1;
    };
  }, []);

  const nextToken = useCallback((): number => {
    seqRef.current += 1;
    return seqRef.current;
  }, []);

  const isCurrent = useCallback((token: number): boolean => {
    return mountedRef.current && seqRef.current === token;
  }, []);

  const invalidate = useCallback((): void => {
    seqRef.current += 1;
  }, []);

  return useMemo(
    () => ({ nextToken, isCurrent, invalidate }),
    [nextToken, isCurrent, invalidate],
  );
}
