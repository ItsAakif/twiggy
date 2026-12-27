// HTTP layer for the Twiggy API. Two rules live here so no endpoint forgets them:
// the bearer token comes from the holder below (mirrored to localStorage so a
// page reload keeps the session, per the owner decision) and every non-2xx
// answer is mapped through the frozen error envelope
// {"error": {"code", "message", "details"}} into an ApiError.

import type { ErrorEnvelope } from '../types';

export const API_BASE: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || 'http://localhost:8000';

// The web token lives in module memory and is mirrored to localStorage, so a
// page reload restores the session instead of signing the user out. Storage
// access is guarded: in non-browser runtimes (tests) the holder falls back to
// memory only. localStorage is readable by any script on the page, so this
// trades the old memory-only hardening for the persistence the owner asked
// for; the token is still a short-lived bearer credential, never a password.
export const TOKEN_STORAGE_KEY = 'twiggy.token';

let memoryToken: string | null = null;

function readStoredToken(): string | null {
  try {
    if (typeof localStorage === 'undefined') {
      return null;
    }
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function getToken(): string | null {
  return memoryToken ?? readStoredToken();
}

export function setToken(token: string | null): void {
  memoryToken = token;
  try {
    if (typeof localStorage === 'undefined') {
      return;
    }
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Storage blocked or full: the session stays memory-only for this tab.
  }
}

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status: number,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  return new ApiError('unknown_error', 'Something went wrong. Retry the action.', 0);
}

export type QueryValue = string | number | boolean | null | undefined;
export type Query = Record<string, QueryValue>;

export function buildUrl(base: string, path: string, query?: Query): string {
  const url = new URL(base.replace(/\/+$/, '') + path);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') {
        continue;
      }
      url.searchParams.set(key, String(value));
    }
  }
  return url.toString();
}

// Reads the frozen error envelope off a failed response and throws an ApiError.
// A body that is not the envelope falls back to a status-only error, because the
// UI renders error.message and never a raw body.
export async function throwIfNotOk(response: Response): Promise<void> {
  if (response.ok) {
    return;
  }
  let envelope: ErrorEnvelope | null = null;
  try {
    envelope = (await response.json()) as ErrorEnvelope;
  } catch {
    envelope = null;
  }
  if (envelope && typeof envelope.error?.code === 'string') {
    throw new ApiError(
      envelope.error.code,
      envelope.error.message,
      response.status,
      envelope.error.details ?? {},
    );
  }
  throw new ApiError(
    'http_error',
    `The server answered with status ${response.status}. Retry the action.`,
    response.status,
  );
}

export interface ApiFetchOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  token?: string | null;
  body?: unknown;
  query?: Query;
  signal?: AbortSignal;
}

export async function apiFetch<T>(
  base: string,
  path: string,
  options: ApiFetchOptions = {},
): Promise<T> {
  const method = options.method ?? 'GET';
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const token = options.token !== undefined ? options.token : getToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(base, path, options.query), {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error;
    }
    throw new ApiError(
      'network_error',
      'Could not reach the server. Check the connection and retry.',
      0,
    );
  }

  await throwIfNotOk(response);
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
