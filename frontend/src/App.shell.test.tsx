// @vitest-environment jsdom
/* App-level shell wiring tests: with an authenticated session at path /app the
   sidebar shows the brand wordmark and the profile pills, and the nav still
   switches views exactly as before. Network calls fail offline on purpose;
   every view must still render its static frame, and the usage meter must
   degrade to its caption-less state when the health call fails. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { setPendingAsk } from './utils/pendingAsk';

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
  window.history.replaceState({}, '', '/app');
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
  window.history.replaceState({}, '', '/');
  sessionStorage.clear();
});

async function renderApp(): Promise<void> {
  await act(async () => {
    root.render(<App />);
  });
}

describe('authenticated app shell', () => {
  it('renders the brand sidebar and the profile pills', async () => {
    await renderApp();
    const aside = container.querySelector('aside');
    expect(aside?.querySelector('svg')).not.toBeNull();
    const wordmark = Array.from(aside?.querySelectorAll('span') ?? []).find(
      (span) => span.textContent === 'Twiggy',
    );
    expect(wordmark).toBeDefined();
    expect(wordmark?.getAttribute('style')).toContain('var(--brand-strong)');
    // PROFILE has diet veg, city Delhi, and a null budget: two pills, no
    // budget pill, and no literal null text anywhere in the sidebar. The diet
    // pill is the single source now that the actions-slot hint span is gone;
    // the cart toggle and Log out stay in the slot.
    const asideText = aside?.textContent ?? '';
    expect(asideText.split('Veg').length - 1).toBe(1);
    expect(aside?.querySelector('span.hint')).toBeNull();
    expect(asideText).toContain('Delhi');
    expect(asideText).not.toContain('₹');
    expect(asideText).not.toContain('null');
    expect(asideText).toContain('Cart');
    expect(asideText).toContain('Log out');
    // The usage meter needs the health tally; offline it renders nothing
    // rather than an invented number.
    expect(asideText).not.toContain('Daily AI calls');
    expect(asideText).not.toContain('calls left');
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

  it('keeps the App actions slot working alongside the sidebar pill nav', async () => {
    // The utility-pipeline and preflight pin lives on foundation-owned markup
    // (the Shell frame), not on AuthView, so slice A can rewrite the auth
    // screen without breaking a foundation test. The sidebar nav is pill
    // styled with Tailwind utilities; the App actions slot keeps its legacy
    // classes because App.tsx still owns that markup.
    await renderApp();
    const html = container.innerHTML;
    expect(html).toContain('btn btn-secondary');
    expect(html).toContain('rounded-[var(--radius-full)]');
    expect(html).toContain('aria-current="page"');
    expect(html).toContain('var(--brand-strong)');
  });

  it('prefills the composer with a pending ask from a landing card', async () => {
    setPendingAsk('Surprise me');
    await renderApp();
    const input = container.querySelector<HTMLInputElement>('#chat-message');
    expect(input?.value).toBe('Surprise me');
    // Consumed on read: a later mount must not prefill again.
    expect(sessionStorage.getItem('twiggy.pendingAsk')).toBeNull();
  });

  it('wires both resize separators and the panel width variable', async () => {
    await renderApp();
    const separators = Array.from(
      container.querySelectorAll('[role="separator"]'),
    );
    const labels = separators.map((el) => el.getAttribute('aria-label'));
    expect(labels).toContain('Resize sidebar');
    expect(labels).toContain('Resize cart panel');
    const body = container.querySelector('.app-body') as HTMLElement;
    expect(body.style.getPropertyValue('--panel-width')).toBe('380px');
    const panel = separators.find(
      (el) => el.getAttribute('aria-label') === 'Resize cart panel',
    ) as HTMLElement;
    expect(panel.getAttribute('aria-valuenow')).toBe('380');
    expect(panel.getAttribute('aria-valuemin')).toBe('300');
    expect(panel.getAttribute('aria-valuemax')).toBe('560');
    expect(panel.style.left).toBe('calc(100% - min(var(--panel-width), 34vw) - 4px)');
  });

  it('links to the status page from the sidebar, carrying the origin', async () => {
    await renderApp();
    const statusButton = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Status',
    );
    expect(statusButton).toBeDefined();
    await act(async () => {
      statusButton?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(window.location.pathname).toBe('/status');
    expect((window.history.state as { from?: string } | null)?.from).toBe('/app');
  });
});
