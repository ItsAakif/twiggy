// @vitest-environment jsdom
/* App-level shell wiring tests: with an authenticated session the header shows
   the redesign wordmark and the profile city, and the nav still switches views
   exactly as before the Shell extraction. Network calls fail offline on purpose;
   every view must still render its static frame. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

const PROFILE = vi.hoisted(() => ({
  email: 'a@example.com',
  source: 'password',
  display_name: 'Asha',
  phone: null,
  diet: 'veg',
  allergens: [],
  default_budget_inr: null,
  address_line: null,
  city: 'Delhi',
  lat: 28.61,
  lng: 77.21,
  city_resolution: 'manual',
}));

vi.mock('./state/auth', () => ({
  AuthProvider: ({ children }: { children: ReactNode }) => <>{children}</>,
  useAuth: () => ({
    status: 'authenticated',
    profile: PROFILE,
    login: vi.fn(),
    signup: vi.fn(),
    logout: vi.fn(),
    saveProfile: vi.fn(),
  }),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.reject(new Error('offline in test'))),
  );
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

async function renderApp(): Promise<void> {
  await act(async () => {
    root.render(<App />);
  });
}

describe('authenticated app shell', () => {
  it('renders the redesign wordmark and the profile city', async () => {
    await renderApp();
    const wordmark = container.querySelector('.shell-wordmark');
    expect(wordmark?.textContent).toContain('Twiggy');
    expect(wordmark?.className).toContain('text-[var(--brand-strong)]');
    expect(container.querySelector('.shell-city')?.textContent).toBe('Delhi');
  });

  it('still switches views from the nav', async () => {
    await renderApp();
    expect(container.textContent).toContain('Ask Genie');
    const browse = Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent === 'Browse',
    );
    expect(browse).toBeDefined();
    await act(async () => {
      browse?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(container.textContent).toContain('Browse restaurants');
  });

  it('keeps legacy classes working alongside foundation utilities', async () => {
    // The utility-pipeline and preflight pin lives on foundation-owned markup
    // (the Shell frame), not on AuthView, so slice A can rewrite the auth
    // screen without breaking a foundation test.
    await renderApp();
    const html = container.innerHTML;
    expect(html).toContain('nav-button');
    expect(html).toContain('btn btn-secondary');
    expect(html).toContain('text-[var(--brand-strong)]');
  });
});
