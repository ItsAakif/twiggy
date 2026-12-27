// @vitest-environment jsdom
/* First-load and routing pins for the three-route app. '/' renders the public
   landing page, '/auth' the auth form, '/app' the authenticated shell; an
   anonymous visitor at /app is redirected to /auth, an unknown path falls back
   to '/', a stored token shows the restoring state while /me runs, and a
   rejected /me clears the token and lands on /auth. fetch is stubbed in every
   test so nothing here ever touches the network, and motion is mocked the same
   way as the AuthView tests. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { TOKEN_STORAGE_KEY } from './api/http';

vi.mock('motion/react', () => ({
  motion: {
    div: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <div {...rest}>{children}</div>;
    },
    button: (props: Record<string, unknown>) => {
      const { children, whileHover, whileTap, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <button {...rest}>{children}</button>;
    },
  },
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  window.history.replaceState({}, '', '/');
  localStorage.clear();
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
  localStorage.clear();
  window.history.replaceState({}, '', '/');
});

async function renderAt(path: string): Promise<void> {
  window.history.replaceState({}, '', path);
  await act(async () => {
    root.render(<App />);
  });
  // Flush pending effects and promise chains (restore, redirects).
  await act(async () => {});
}

describe('routing', () => {
  it('renders the landing page at / for an anonymous visitor', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
    await renderAt('/');
    expect(container.textContent).toContain('Chat with Genie');
    expect(container.textContent).toContain('Things you can ask');
    expect(container.textContent).toContain('Practice mode');
    expect(container.textContent).toContain('Sign in');
    expect(container.textContent).not.toContain('Email');
  });

  it('renders the auth form at /auth for an anonymous visitor', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
    await renderAt('/auth');
    expect(container.textContent).toContain('Email');
    expect(container.textContent).toContain('Password');
    expect(container.textContent).toContain('Log in');
    expect(container.textContent).toContain('Create account');
  });

  it('redirects an anonymous visitor from /app to /auth', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
    await renderAt('/app');
    expect(window.location.pathname).toBe('/auth');
    expect(container.textContent).toContain('Email');
  });

  it('falls back to the landing page on an unknown path', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
    await renderAt('/no-such-page');
    expect(window.location.pathname).toBe('/');
    expect(container.textContent).toContain('Chat with Genie');
  });
});

describe('session restore', () => {
  it('shows the restoring state at /app while the stored token is checked', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-stored');
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));
    await renderAt('/app');
    expect(container.textContent).toContain('Restoring your session');
    expect(window.location.pathname).toBe('/app');
  });

  it('clears an expired stored token and lands on /auth', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-expired');
    // A genuine 401 rejection, not a network failure: only a rejected token
    // clears the session.
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              error: { code: 'identity_invalid', message: 'expired', details: {} },
            }),
            { status: 401, headers: { 'Content-Type': 'application/json' } },
          ),
        ),
      ),
    );
    await renderAt('/app');
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    expect(window.location.pathname).toBe('/auth');
    expect(container.textContent).toContain('Email');
  });

  it('keeps the session and offers a retry when the server is unreachable', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-1');
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
    await renderAt('/app');
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('jwt-1');
    expect(window.location.pathname).toBe('/app');
    expect(container.textContent).toContain('Cannot reach the server');
    expect(container.textContent).toContain('Retry');
  });
});
