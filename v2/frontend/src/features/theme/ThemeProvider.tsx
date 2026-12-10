import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { SoundEngine } from '../../components/ui/SoundEngine';

export type ThemeMode = 'dark' | 'light';

export const THEME_CHANGE_EVENT = 'serendipity-theme-change';
const THEME_STORAGE_KEY = 'serendipity.v2.theme';
const REDUCED_MOTION_STORAGE_KEY = 'serendipity.v2.reducedMotion';
const SOUND_STORAGE_KEY = 'serendipity.v2.soundEnabled';

export interface ThemeChangeDetail {
  theme: ThemeMode;
  reducedMotion: boolean;
}

interface ThemeContextValue {
  theme: ThemeMode;
  setTheme: (next: ThemeMode) => void;
  toggleTheme: () => void;
  reducedMotion: boolean;
  setReducedMotion: (next: boolean) => void;
  toggleReducedMotion: () => void;
  soundEnabled: boolean;
  setSoundEnabled: (next: boolean) => void;
  toggleSound: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function readStoredTheme(): ThemeMode {
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === 'light' || raw === 'dark') return raw;
  } catch {
    // ignore storage failures
  }
  return 'dark';
}

function readInitialReducedMotion(): boolean {
  try {
    const raw = window.localStorage.getItem(REDUCED_MOTION_STORAGE_KEY);
    if (raw === 'true') return true;
    if (raw === 'false') return false;
  } catch {
    // ignore storage failures
  }
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }
  return false;
}

function readInitialSound(): boolean {
  try {
    return window.localStorage.getItem(SOUND_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>(readStoredTheme);
  const [reducedMotion, setReducedMotionState] = useState<boolean>(readInitialReducedMotion);
  const [soundEnabled, setSoundEnabledState] = useState<boolean>(readInitialSound);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = theme;
    root.dataset.reducedMotion = String(reducedMotion);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // ignore storage failures
    }
    window.dispatchEvent(
      new CustomEvent<ThemeChangeDetail>(THEME_CHANGE_EVENT, {
        detail: { theme, reducedMotion },
      }),
    );
  }, [theme, reducedMotion]);

  useEffect(() => {
    try {
      window.localStorage.setItem(REDUCED_MOTION_STORAGE_KEY, String(reducedMotion));
    } catch {
      // ignore storage failures
    }
  }, [reducedMotion]);

  useEffect(() => {
    SoundEngine.setEnabled(soundEnabled);
    try {
      window.localStorage.setItem(SOUND_STORAGE_KEY, String(soundEnabled));
    } catch {
      // ignore storage failures
    }
  }, [soundEnabled]);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return undefined;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = (event: MediaQueryListEvent) => {
      try {
        if (window.localStorage.getItem(REDUCED_MOTION_STORAGE_KEY) === null) {
          setReducedMotionState(event.matches);
        }
      } catch {
        setReducedMotionState(event.matches);
      }
    };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const setTheme = useCallback((next: ThemeMode) => {
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const setReducedMotion = useCallback((next: boolean) => {
    setReducedMotionState(next);
  }, []);

  const toggleReducedMotion = useCallback(() => {
    setReducedMotionState((prev) => !prev);
  }, []);

  const setSoundEnabled = useCallback((next: boolean) => {
    setSoundEnabledState(next);
    SoundEngine.setEnabled(next);
    if (next) SoundEngine.play('chime');
  }, []);

  const toggleSound = useCallback(() => {
    setSoundEnabledState((prev) => {
      const next = !prev;
      SoundEngine.setEnabled(next);
      if (next) SoundEngine.play('chime');
      return next;
    });
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      setTheme,
      toggleTheme,
      reducedMotion,
      setReducedMotion,
      toggleReducedMotion,
      soundEnabled,
      setSoundEnabled,
      toggleSound,
    }),
    [theme, setTheme, toggleTheme, reducedMotion, setReducedMotion, toggleReducedMotion, soundEnabled, setSoundEnabled, toggleSound],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useTheme must be used inside ThemeProvider');
  }
  return ctx;
}
