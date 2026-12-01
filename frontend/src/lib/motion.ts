import { useEffect, useState } from 'react';

/** Standardized logistics UI motion durations (ms) aligned with §14. */
export const MOTION_DURATION = {
  buttonMs: 120,
  hoverMs: 180,
  sidebarMs: 220,
  modalMs: 250,
  pageMs: 250,
  routeRevealMs: 420,
} as const;

export const MOTION_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';

/** Observe user OS prefers-reduced-motion setting safely in browser & SSR/Vitest. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const listener = (e: MediaQueryListEvent) => setReduced(e.matches);
    mq.addEventListener?.('change', listener);
    return () => mq.removeEventListener?.('change', listener);
  }, []);

  return reduced;
}
