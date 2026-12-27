// Minimal History-API router for the public routes: the landing page at '/',
// the auth form at '/auth', the authenticated app at '/app' and the status
// page at '/status'. No router dependency: pushState plus a popstate listener
// covers back/forward buttons and programmatic navigation. The production
// static host must rewrite unknown paths to index.html (the Vite dev server
// and vite preview already do).
//
// navigate accepts an optional state object ride along on the history entry:
// the status page uses it to know where the visitor came from, so its back
// button returns there instead of guessing.

import { useEffect, useState } from 'react';

export function currentPath(): string {
  return typeof window === 'undefined' ? '/' : window.location.pathname;
}

export function navigate(path: string, state: Record<string, unknown> = {}): void {
  if (typeof window === 'undefined') {
    return;
  }
  if (window.location.pathname !== path) {
    window.history.pushState(state, '', path);
  }
  window.dispatchEvent(new Event('popstate'));
}

// The state object of the current history entry, null when the entry was
// reached without one (a typed URL, a fresh tab).
export function readNavigationState(): Record<string, unknown> | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const state: unknown = window.history.state;
  return typeof state === 'object' && state !== null
    ? (state as Record<string, unknown>)
    : null;
}

export function usePath(): string {
  const [path, setPath] = useState<string>(currentPath);
  useEffect(() => {
    const onPopState = () => setPath(currentPath());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);
  return path;
}
