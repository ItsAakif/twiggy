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
  it('renders the brand header and the profile pills', async () => {
    await renderApp();
    const header = container.querySelector('header');
    expect(header?.querySelector('svg')).not.toBeNull();
    const wordmark = Array.from(header?.querySelectorAll('span') ?? []).find(
      (span) => span.textContent === 'Twiggy',
    );
    expect(wordmark).toBeDefined();
    expect(wordmark?.getAttribute('style')).toContain('var(--brand-strong)');
    // PROFILE has diet veg, city Delhi, and a null budget: two pills, no
    // budget pill, and no literal null text anywhere in the header. The diet
    // pill is the single source now that the actions-slot hint span is gone;
    // the cart toggle and Log out stay in the slot.
    const headerText = header?.textContent ?? '';
    expect(headerText.split('Veg').length - 1).toBe(1);
    expect(header?.querySelector('span.hint')).toBeNull();
    expect(headerText).toContain('Delhi');
    expect(headerText).not.toContain('₹');
    expect(headerText).not.toContain('null');
    expect(headerText).toContain('Cart');
    expect(headerText).toContain('Log out');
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

  it('keeps the App actions slot working alongside the new pill nav', async () => {
    // The utility-pipeline and preflight pin lives on foundation-owned markup
    // (the Shell frame), not on AuthView, so slice A can rewrite the auth
    // screen without breaking a foundation test. The header nav is now pill
    // styled with Tailwind utilities; the App actions slot keeps its legacy
    // classes because App.tsx still owns that markup.
    await renderApp();
    const html = container.innerHTML;
    expect(html).toContain('btn btn-secondary');
    expect(html).toContain('rounded-[var(--radius-full)]');
    expect(html).toContain('aria-current="page"');
    expect(html).toContain('var(--brand-strong)');
  });
});
