// Auth state. The token lives in the holder in api/http.ts (mirrored to
// localStorage so a page reload keeps the session), and this provider mirrors
// the profile fetched from GET /api/auth/me so every view reads one source of
// truth. On mount, a stored token is exchanged for the profile before the app
// renders: the status starts as 'restoring' so the login screen never flashes,
// and a rejected /me (expired token) clears the token back to anonymous.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { authApi } from '../api/endpoints';
import { getToken, setToken, toApiError } from '../api/http';
import type {
  EvalTokenRequest,
  LoginRequest,
  ProfileResponse,
  ProfileUpdateRequest,
  SignupRequest,
} from '../types';

type AuthStatus = 'anonymous' | 'authenticated' | 'restoring' | 'unreachable';

interface AuthContextValue {
  status: AuthStatus;
  profile: ProfileResponse | null;
  /** Persona label for a one-click practice account, null for real signups. */
  demoName: string | null;
  login: (body: LoginRequest) => Promise<void>;
  signup: (body: SignupRequest) => Promise<void>;
  loginDemo: (body: EvalTokenRequest, label: string, signal?: AbortSignal) => Promise<void>;
  logout: () => void;
  saveProfile: (body: ProfileUpdateRequest) => Promise<void>;
  /** Re-run the session restore after an 'unreachable' answer. */
  retryRestore: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

// The persona label lives in sessionStorage so a reload keeps it, and dies
// with the tab like the account itself is meant to.
const DEMO_NAME_KEY = 'twiggy.demoName';

function storedDemoName(): string | null {
  try {
    return sessionStorage.getItem(DEMO_NAME_KEY);
  } catch {
    return null;
  }
}

function storeDemoName(label: string | null): void {
  try {
    if (label) {
      sessionStorage.setItem(DEMO_NAME_KEY, label);
    } else {
      sessionStorage.removeItem(DEMO_NAME_KEY);
    }
  } catch {
    // Storage blocked: the label is simply not kept across reloads.
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>(() =>
    getToken() ? 'restoring' : 'anonymous',
  );
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [demoName, setDemoName] = useState<string | null>(null);
  const [restoreNonce, setRestoreNonce] = useState(0);

  // Session restore: a stored token is validated against /me. A 401 or 403
  // means the token is genuinely rejected and the session clears; a network
  // failure, timeout or 5xx means the server is unreachable, so the token is
  // KEPT and the status becomes 'unreachable' with a manual retry. The old
  // behavior cleared the token on any failure, which logged the user out
  // whenever the backend restarted mid-session and took the transcript down
  // with it.
  useEffect(() => {
    if (status !== 'restoring') {
      return;
    }
    let cancelled = false;
    authApi
      .me(AbortSignal.timeout(10000))
      .then((me) => {
        if (!cancelled) {
          setProfile(me);
          // A practice account keeps its persona label across a reload; a real
          // account never shows one even if a stale label lingers in storage.
          setDemoName(me.source === 'eval' ? storedDemoName() : null);
          setStatus('authenticated');
        }
      })
      .catch((cause: unknown) => {
        if (cancelled) {
          return;
        }
        const httpStatus = toApiError(cause).status;
        if (httpStatus === 401 || httpStatus === 403) {
          setToken(null);
          setProfile(null);
          setDemoName(null);
          storeDemoName(null);
          setStatus('anonymous');
          return;
        }
        setStatus('unreachable');
      });
    return () => {
      cancelled = true;
    };
    // Re-runs when retryRestore bumps the nonce; status is read per run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restoreNonce]);

  const retryRestore = useCallback(() => {
    setStatus((current) => (current === 'unreachable' ? 'restoring' : current));
    setRestoreNonce((nonce) => nonce + 1);
  }, []);

  const login = useCallback(async (body: LoginRequest) => {
    const response = await authApi.login(body);
    setToken(response.token);
    setProfile(await authApi.me());
    setDemoName(null);
    storeDemoName(null);
    setStatus('authenticated');
  }, []);

  const signup = useCallback(async (body: SignupRequest) => {
    const response = await authApi.signup(body);
    setToken(response.token);
    setProfile(await authApi.me());
    setDemoName(null);
    storeDemoName(null);
    setStatus('authenticated');
  }, []);

  // One-click practice account: mint a fresh eval user with the persona's
  // profile, then enter the app exactly like a login would. The signal lets
  // the caller cancel a long cold-start wait; a half-finished login (token
  // minted but profile fetch failed or aborted) rolls the token back so no
  // orphaned session is left in storage.
  const loginDemo = useCallback(
    async (body: EvalTokenRequest, label: string, signal?: AbortSignal) => {
      const response = await authApi.evalToken(body, signal);
      setToken(response.token);
      try {
        const me = await authApi.me(signal);
        setProfile(me);
        setDemoName(me.source === 'eval' ? label : null);
        storeDemoName(me.source === 'eval' ? label : null);
        setStatus('authenticated');
      } catch (cause) {
        setToken(null);
        throw cause;
      }
    },
    [],
  );

  const logout = useCallback(() => {
    setToken(null);
    setProfile(null);
    setDemoName(null);
    storeDemoName(null);
    setStatus('anonymous');
  }, []);

  const saveProfile = useCallback(async (body: ProfileUpdateRequest) => {
    setProfile(await authApi.updateMe(body));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      profile,
      demoName,
      login,
      signup,
      loginDemo,
      logout,
      saveProfile,
      retryRestore,
    }),
    [status, profile, demoName, login, signup, loginDemo, logout, saveProfile, retryRestore],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return context;
}
