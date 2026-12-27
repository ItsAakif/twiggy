// @vitest-environment jsdom
// Token persistence pins for the http holder: the bearer token is mirrored to
// localStorage so a page reload keeps the session, and logout clears both the
// memory holder and the stored copy. The node-env http.test.ts pins the
// memory-only fallback when storage is unavailable.

import { afterEach, describe, expect, it } from 'vitest';
import { getToken, setToken, TOKEN_STORAGE_KEY } from './http';

afterEach(() => {
  setToken(null);
  localStorage.clear();
});

describe('token persistence', () => {
  it('writes the token to localStorage when set', () => {
    setToken('jwt-1');
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('jwt-1');
    expect(getToken()).toBe('jwt-1');
  });

  it('reads a stored token when memory is empty, as after a page reload', () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-2');
    expect(getToken()).toBe('jwt-2');
  });

  it('clears the stored token and the memory holder on logout', () => {
    setToken('jwt-3');
    setToken(null);
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    expect(getToken()).toBeNull();
  });
});
