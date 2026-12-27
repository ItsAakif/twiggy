// @vitest-environment jsdom
// Session restore pins for the AuthProvider: a stored token is exchanged for
// the profile through GET /api/auth/me on mount (status 'restoring' until it
// resolves), a rejected /me clears the token back to anonymous, and with no
// stored token the provider stays anonymous without calling the network. Only
// the endpoints module is mocked; the token holder is the real one.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { authApi } from '../api/endpoints';
import { ApiError, getToken, setToken, TOKEN_STORAGE_KEY } from '../api/http';
import type { ProfileResponse } from '../types';
import { AuthProvider, useAuth } from './auth';

vi.mock('../api/endpoints', () => ({
  authApi: {
    me: vi.fn(),
    login: vi.fn(),
    signup: vi.fn(),
    updateMe: vi.fn(),
    evalToken: vi.fn(),
  },
}));

const meMock = vi.mocked(authApi.me);
const evalTokenMock = vi.mocked(authApi.evalToken);

const PROFILE: ProfileResponse = {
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
};

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function Probe() {
  const { status, profile } = useAuth();
  return <p>{`${status}:${profile?.display_name ?? 'none'}`}</p>;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  setToken(null);
  localStorage.clear();
  sessionStorage.clear();
  vi.clearAllMocks();
});

async function renderProvider(): Promise<void> {
  await act(async () => {
    root.render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
  });
}

describe('session restore on mount', () => {
  it('restores the profile from a stored token', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-1');
    meMock.mockResolvedValue(PROFILE);
    await renderProvider();
    expect(container.textContent).toBe('authenticated:Asha');
    expect(meMock).toHaveBeenCalledTimes(1);
  });

  it('clears an expired stored token back to anonymous', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-expired');
    meMock.mockRejectedValue(new ApiError('identity_invalid', 'expired', 401));
    await renderProvider();
    expect(container.textContent).toBe('anonymous:none');
    expect(getToken()).toBeNull();
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
  });

  it('keeps the token and reports unreachable when the server cannot be reached', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-1');
    meMock.mockRejectedValue(new ApiError('network_error', 'server down', 0));
    await renderProvider();
    expect(container.textContent).toBe('unreachable:none');
    expect(getToken()).toBe('jwt-1');
  });

  it('retries the restore on demand and recovers when the server is back', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-1');
    meMock.mockRejectedValueOnce(new ApiError('network_error', 'server down', 0));
    meMock.mockResolvedValue(PROFILE);

    function RetryProbe() {
      const { status, retryRestore } = useAuth();
      return (
        <div>
          <p>{status}</p>
          <button type="button" onClick={retryRestore}>
            retry
          </button>
        </div>
      );
    }

    await act(async () => {
      root.render(
        <AuthProvider>
          <RetryProbe />
        </AuthProvider>,
      );
    });
    expect(container.textContent).toContain('unreachable');

    const retry = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'retry',
    );
    await act(async () => {
      retry?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(container.textContent).toContain('authenticated');
    expect(meMock).toHaveBeenCalledTimes(2);
  });

  it('stays anonymous without a stored token and never calls me', async () => {
    await renderProvider();
    expect(container.textContent).toBe('anonymous:none');
    expect(meMock).not.toHaveBeenCalled();
  });
});

describe('one-click practice accounts', () => {
  const EVAL_PROFILE: ProfileResponse = {
    ...PROFILE,
    email: null,
    source: 'eval',
    display_name: null,
    diet: 'jain',
    city: 'Delhi',
    default_budget_inr: 600,
  };

  function DemoProbe() {
    const { status, demoName, loginDemo, logout } = useAuth();
    return (
      <div>
        <p>{`${status}:${demoName ?? 'no-demo'}`}</p>
        <button
          type="button"
          onClick={() => {
            // The harness swallows rejections; the rollback test asserts the
            // state left behind, and LandingView catches errors in the app.
            void loginDemo(
              { diet: 'jain', allergens: [], city: 'Delhi', budget: 600 },
              'Kabir',
            ).catch(() => {});
          }}
        >
          try
        </button>
        <button type="button" onClick={logout}>
          out
        </button>
      </div>
    );
  }

  async function renderDemoProbe(): Promise<void> {
    await act(async () => {
      root.render(
        <AuthProvider>
          <DemoProbe />
        </AuthProvider>,
      );
    });
  }

  async function click(label: string): Promise<void> {
    const button = Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent === label,
    );
    if (!button) {
      throw new Error(`missing button ${label}`);
    }
    await act(async () => {
      button.click();
    });
  }

  it('mints a fresh token, enters the app and keeps the persona label', async () => {
    evalTokenMock.mockResolvedValue({ token: 'eval-jwt-1' });
    meMock.mockResolvedValue(EVAL_PROFILE);
    await renderDemoProbe();
    await click('try');

    expect(evalTokenMock).toHaveBeenCalledWith(
      {
        diet: 'jain',
        allergens: [],
        city: 'Delhi',
        budget: 600,
      },
      undefined,
    );
    expect(getToken()).toBe('eval-jwt-1');
    expect(container.textContent).toContain('authenticated:Kabir');
    expect(sessionStorage.getItem('twiggy.demoName')).toBe('Kabir');
  });

  it('restores the persona label on reload only for eval accounts', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'eval-jwt-1');
    sessionStorage.setItem('twiggy.demoName', 'Kabir');
    meMock.mockResolvedValue(EVAL_PROFILE);
    await renderDemoProbe();
    expect(container.textContent).toContain('authenticated:Kabir');
  });

  it('never shows a persona label on a real account', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-1');
    sessionStorage.setItem('twiggy.demoName', 'Kabir');
    meMock.mockResolvedValue(PROFILE);
    await renderDemoProbe();
    expect(container.textContent).toContain('authenticated:no-demo');
  });

  it('clears the label and the token on logout', async () => {
    evalTokenMock.mockResolvedValue({ token: 'eval-jwt-1' });
    meMock.mockResolvedValue(EVAL_PROFILE);
    await renderDemoProbe();
    await click('try');
    await click('out');

    expect(container.textContent).toContain('anonymous:no-demo');
    expect(getToken()).toBeNull();
    expect(sessionStorage.getItem('twiggy.demoName')).toBeNull();
  });

  it('rolls the token back when the profile fetch fails mid-login', async () => {
    evalTokenMock.mockResolvedValue({ token: 'eval-jwt-1' });
    meMock.mockRejectedValue(new ApiError('network_error', 'server down', 0));
    await renderDemoProbe();
    await click('try');

    expect(container.textContent).toContain('anonymous:no-demo');
    expect(getToken()).toBeNull();
    expect(sessionStorage.getItem('twiggy.demoName')).toBeNull();
  });
});
