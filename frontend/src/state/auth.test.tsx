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
import { getToken, setToken, TOKEN_STORAGE_KEY } from '../api/http';
import type { ProfileResponse } from '../types';
import { AuthProvider, useAuth } from './auth';

vi.mock('../api/endpoints', () => ({
  authApi: {
    me: vi.fn(),
    login: vi.fn(),
    signup: vi.fn(),
    updateMe: vi.fn(),
  },
}));

const meMock = vi.mocked(authApi.me);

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
    meMock.mockRejectedValue(new Error('unauthorized'));
    await renderProvider();
    expect(container.textContent).toBe('anonymous:none');
    expect(getToken()).toBeNull();
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
  });

  it('stays anonymous without a stored token and never calls me', async () => {
    await renderProvider();
    expect(container.textContent).toBe('anonymous:none');
    expect(meMock).not.toHaveBeenCalled();
  });
});
