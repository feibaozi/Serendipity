import React, { createContext, useContext, useEffect, useRef, useState } from 'react';

const KeepAliveVisibilityContext = createContext<boolean>(true);

export function usePaneActive(): boolean {
  return useContext(KeepAliveVisibilityContext);
}

export interface KeepAlivePaneProps {
  active: boolean;
  keepMounted?: boolean;
  paneId: string;
  className?: string;
  children: React.ReactNode;
}

/**
 * Lazy-mount + keep-alive container:
 * - Never mounts children until `active` becomes true for the first time.
 * - Once mounted, keeps DOM & React state alive while hidden (`hidden` + `display: none`) when `keepMounted` is true.
 * - Dispatches a double-rAF `window` resize event when transitioning from hidden -> visible so charts/panels reflow cleanly (T4).
 */
export function KeepAlivePane({
  active,
  keepMounted = true,
  paneId,
  className,
  children,
}: KeepAlivePaneProps) {
  const parentActive = useContext(KeepAliveVisibilityContext);
  const effectiveActive = parentActive && active;
  const [hasMounted, setHasMounted] = useState<boolean>(effectiveActive);
  const prevEffectiveActiveRef = useRef<boolean>(effectiveActive);

  useEffect(() => {
    if (effectiveActive && !hasMounted) {
      setHasMounted(true);
    }
  }, [effectiveActive, hasMounted]);

  useEffect(() => {
    const wasActive = prevEffectiveActiveRef.current;
    prevEffectiveActiveRef.current = effectiveActive;

    if (!wasActive && effectiveActive) {
      let frame1 = 0;
      let frame2 = 0;
      frame1 = window.requestAnimationFrame(() => {
        frame2 = window.requestAnimationFrame(() => {
          window.dispatchEvent(new Event('resize'));
        });
      });
      return () => {
        window.cancelAnimationFrame(frame1);
        window.cancelAnimationFrame(frame2);
      };
    }
    return undefined;
  }, [effectiveActive]);

  if (!keepMounted && !effectiveActive) {
    return null;
  }

  if (!hasMounted && !effectiveActive) {
    return null;
  }

  return (
    <KeepAliveVisibilityContext.Provider value={effectiveActive}>
      <div
        data-keep-alive-pane={paneId}
        data-pane-active={effectiveActive ? 'true' : 'false'}
        hidden={!effectiveActive}
        aria-hidden={!effectiveActive || undefined}
        className={className}
        style={effectiveActive ? undefined : { display: 'none' }}
      >
        {children}
      </div>
    </KeepAliveVisibilityContext.Provider>
  );
}
