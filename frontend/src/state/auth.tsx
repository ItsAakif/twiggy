// Auth state. The token lives in the module-level holder in api/http.ts (memory
// only, never localStorage or cookies), and this provider mirrors the profile
// fetched from GET /api/auth/me so every view reads one source of truth.

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { authApi } from '../api/endpoints';
import { setToken } from '../api/http';
import type {
  LoginRequest,
  ProfileResponse,
  ProfileUpdateRequest,
  SignupRequest,
} from '../types';

interface AuthContextValue {
  status: 'anonymous' | 'authenticated';
  profile: ProfileResponse | null;
  login: (body: LoginRequest) => Promise<void>;
  signup: (body: SignupRequest) => Promise<void>;
  logout: () => void;
  saveProfile: (body: ProfileUpdateRequest) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<ProfileResponse | null>(null);

  const login = useCallback(async (body: LoginRequest) => {
    const response = await authApi.login(body);
    setToken(response.token);
    setProfile(await authApi.me());
  }, []);

  const signup = useCallback(async (body: SignupRequest) => {
    const response = await authApi.signup(body);
    setToken(response.token);
    setProfile(await authApi.me());
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setProfile(null);
  }, []);

  const saveProfile = useCallback(async (body: ProfileUpdateRequest) => {
    setProfile(await authApi.updateMe(body));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status: profile ? 'authenticated' : 'anonymous',
      profile,
      login,
      signup,
      logout,
      saveProfile,
    }),
    [profile, login, signup, logout, saveProfile],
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
