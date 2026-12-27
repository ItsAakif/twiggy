// Minimal History-API router for the three public routes: the landing page at
// '/', the auth form at '/auth' and the authenticated app at '/app'. No router
// dependency: pushState plus a popstate listener covers back/forward buttons
// and programmatic navigation. The production static host must rewrite unknown
// paths to index.html (the Vite dev server and vite preview already do).

import { useEffect, useState } from 'react';

export function currentPath(): string {
  return typeof window === 'undefined' ? '/' : window.location.pathname;
}

export function navigate(path: string): void {
  if (typeof window === 'undefined') {
    return;
  }
  if (window.location.pathname !== path) {
    window.history.pushState({}, '', path);
  }
  window.dispatchEvent(new Event('popstate'));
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
