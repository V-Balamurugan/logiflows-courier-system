import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { AuthResponse, User, UserRole } from '../types';
import { authApi } from '../api';
import { setSelectedOrgHeaderStorage } from '../api/client';
import { getAuthProviderMode, isFirebaseConfigured } from '../lib/firebase';
import {
  firebaseSignInAndGetToken,
  firebaseSignOutClient,
  sendFirebasePasswordReset,
  subscribeFirebaseAuthState,
} from '../services/firebaseAuth';

interface AuthContextType {
  user: User | null;
  token: string | null;
  loading: boolean;
  authMode: 'jwt' | 'firebase' | 'hybrid';
  login: (credentials: { email: string; password: string }) => Promise<void>;
  register: (data: any) => Promise<void>;
  logout: () => void;
  sendPasswordReset: (email: string) => Promise<void>;
  hasRole: (roles: UserRole[]) => boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const authMode = getAuthProviderMode();
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('logiflows_token'));
  const [loading, setLoading] = useState<boolean>(true);

  const logout = useCallback(() => {
    localStorage.removeItem('logiflows_token');
    localStorage.removeItem('logiflows_refresh_token');
    setSelectedOrgHeaderStorage(null);
    setUser(null);
    setToken(null);
    if (authMode !== 'jwt' && isFirebaseConfigured()) {
      void firebaseSignOutClient();
    }
  }, [authMode]);

  useEffect(() => {
    let active = true;
    const fetchUser = async () => {
      const storedToken = localStorage.getItem('logiflows_token');
      if (storedToken) {
        try {
          const profile = await authApi.getProfile();
          if (active) setUser(profile);
        } catch (err) {
          console.error('Session expired or invalid', err);
          if (active) logout();
        }
      }
      if (active) setLoading(false);
    };

    fetchUser();

    let unsubFirebase = () => {};
    if (authMode !== 'jwt' && isFirebaseConfigured()) {
      unsubFirebase = subscribeFirebaseAuthState(async (fbUser) => {
        if (!active) return;
        // Preserve active PostgreSQL JWT session if user signed in via JWT fallback
        if (localStorage.getItem('logiflows_token') && localStorage.getItem('logiflows_refresh_token')) {
          return;
        }
        if (fbUser) {
          try {
            const idTok = await fbUser.getIdToken();
            localStorage.setItem('logiflows_token', idTok);
            if (active) setToken(idTok);
            const profile = await authApi.getProfile({ _skipAuthRedirect: true });
            if (active) setUser(profile);
          } catch {
            // Keep existing state or let explicit login fall back cleanly to JWT
            localStorage.removeItem('logiflows_token');
          }
        }
      });
    }

    return () => {
      active = false;
      unsubFirebase();
    };
  }, [authMode, logout]);

  const login = async (credentials: { email: string; password: string }) => {
    if (authMode === 'firebase' && isFirebaseConfigured()) {
      const fbToken = await firebaseSignInAndGetToken(credentials.email, credentials.password);
      localStorage.setItem('logiflows_token', fbToken);
      localStorage.removeItem('logiflows_refresh_token');
      setToken(fbToken);
      const profile = await authApi.getProfile();
      setUser(profile);
      return;
    }

    if (authMode === 'hybrid' && isFirebaseConfigured()) {
      try {
        const fbToken = await firebaseSignInAndGetToken(credentials.email, credentials.password);
        localStorage.setItem('logiflows_token', fbToken);
        localStorage.removeItem('logiflows_refresh_token');
        setToken(fbToken);
        const profile = await authApi.getProfile({ _skipAuthRedirect: true });
        setUser(profile);
        return;
      } catch {
        // Clear partial Firebase token cleanly and fall back to PostgreSQL JWT auth
        localStorage.removeItem('logiflows_token');
        setToken(null);
      }
    }

    const res: AuthResponse = await authApi.login(credentials);
    localStorage.setItem('logiflows_token', res.access_token);
    localStorage.setItem('logiflows_refresh_token', res.refresh_token);
    setToken(res.access_token);
    const profile = await authApi.getProfile({ _skipAuthRedirect: true });
    setUser(profile);
  };

  const register = async (data: any) => {
    await authApi.register(data);
    await login({ email: data.email, password: data.password });
  };

  const sendPasswordReset = async (email: string) => {
    await sendFirebasePasswordReset(email);
  };

  const hasRole = (roles: UserRole[]): boolean => {
    if (!user) return false;
    return roles.includes(user.role);
  };

  return (
    <AuthContext.Provider
      value={{ user, token, loading, authMode, login, register, logout, sendPasswordReset, hasRole }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
