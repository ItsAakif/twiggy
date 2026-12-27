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
import { getToken, setToken } from '../api/http';
import type {
  LoginRequest,
  ProfileResponse,
  ProfileUpdateRequest,
  SignupRequest,
} from '../types';

type AuthStatus = 'anonymous' | 'authenticated' | 'restoring';

interface AuthContextValue {
  status: AuthStatus;
  profile: ProfileResponse | null;
  login: (body: LoginRequest) => Promise<void>;
  signup: (body: SignupRequest) => Promise<void>;
  logout: () => void;
  saveProfile: (body: ProfileUpdateRequest) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>(() =>
    getToken() ? 'restoring' : 'anonymous',
  );
  const [profile, setProfile] = useState<ProfileResponse | null>(null);

  // Session restore, mount only: a stored token is validated against /me.
  useEffect(() => {
    if (status !== 'restoring') {
      return;
    }
    let cancelled = false;
    authApi
      .me()
      .then((me) => {
        if (!cancelled) {
          setProfile(me);
          setStatus('authenticated');
        }
      })
      .catch(() => {
        if (!cancelled) {
          setToken(null);
          setProfile(null);
          setStatus('anonymous');
        }
      });
    return () => {
      cancelled = true;
    };
    // Mount-only restore; later status changes come from login/logout.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = useCallback(async (body: LoginRequest) => {
    const response = await authApi.login(body);
    setToken(response.token);
    setProfile(await authApi.me());
    setStatus('authenticated');
  }, []);

  const signup = useCallback(async (body: SignupRequest) => {
    const response = await authApi.signup(body);
    setToken(response.token);
    setProfile(await authApi.me());
    setStatus('authenticated');
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setProfile(null);
    setStatus('anonymous');
  }, []);

  const saveProfile = useCallback(async (body: ProfileUpdateRequest) => {
    setProfile(await authApi.updateMe(body));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      profile,
      login,
      signup,
      logout,
      saveProfile,
    }),
    [status, profile, login, signup, logout, saveProfile],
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
