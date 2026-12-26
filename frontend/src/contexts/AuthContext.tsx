import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { AuthResponse, User, UserRole } from '../types';
import { authApi } from '../api';
import { setSelectedOrgHeaderStorage } from '../api/client';
import { getAuthProviderMode, isFirebaseConfigured } from '../lib/firebase';
import {
  consumeGoogleRedirectResult,
  firebaseRegisterWithEmail,
  firebaseSignInAndGetToken,
  firebaseSignInWithGoogle,
  firebaseSignOutClient,
  reloadAndRefreshFirebaseUserToken,
  sendFirebasePasswordReset,
  subscribeFirebaseIdTokenChanged,
} from '../services/firebaseAuth';

export interface FirebaseCustomerRegisterPayload {
  full_name: string;
  email: string;
  phone: string;
  password: string;
  company_name?: string;
  gst_number?: string;
  default_address?: string;
  accepted_terms: boolean;
}

export interface FirebaseProfileSyncPayload {
  full_name?: string;
  phone?: string;
  company_name?: string;
  gst_number?: string;
  default_pickup_address?: string;
  default_delivery_address?: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  loading: boolean;
  authMode: 'jwt' | 'firebase' | 'hybrid';
  firebaseEnabled: boolean;
  requiresEmailVerification: boolean;
  requiresProfileCompletion: boolean;
  login: (credentials: { email: string; password: string }) => Promise<{
    requiresEmailVerification: boolean;
    requiresProfileCompletion: boolean;
    user: User;
  } | void>;
  register: (data: any) => Promise<void>;
  registerCustomerWithFirebase: (data: FirebaseCustomerRegisterPayload) => Promise<{
    user: User;
    requiresEmailVerification: boolean;
    requiresProfileCompletion: boolean;
  }>;
  loginWithGoogle: () => Promise<{
    redirecting?: boolean;
    user?: User;
    requiresEmailVerification?: boolean;
    requiresProfileCompletion?: boolean;
  }>;
  syncCustomerProfile: (data: FirebaseProfileSyncPayload) => Promise<{
    user: User;
    requiresEmailVerification: boolean;
    requiresProfileCompletion: boolean;
  }>;
  migrateLegacyCustomer: (legacyPassword: string, idToken?: string) => Promise<{
    user: User;
    requiresEmailVerification: boolean;
    requiresProfileCompletion: boolean;
  }>;
  refreshSession: () => Promise<{
    emailVerified: boolean;
    user: User | null;
  }>;
  logout: () => void;
  sendPasswordReset: (email: string) => Promise<void>;
  hasRole: (roles: UserRole[]) => boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function computeUserFlags(u: User | null): { needsVerify: boolean; needsProfile: boolean } {
  if (!u || u.role !== 'CUSTOMER') return { needsVerify: false, needsProfile: false };
  const isFb = (u.auth_provider || 'jwt') === 'firebase';
  const verified = Boolean(u.email_verified || u.firebase_email_verified);
  const needsVerify = isFb && !verified;
  const needsProfile = !Boolean(u.phone && u.phone.trim());
  return { needsVerify, needsProfile };
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const authMode = getAuthProviderMode();
  const firebaseEnabled = authMode !== 'jwt' && isFirebaseConfigured();

  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('logiflows_token'));
  const [loading, setLoading] = useState<boolean>(true);
  const [requiresEmailVerification, setRequiresEmailVerification] = useState(false);
  const [requiresProfileCompletion, setRequiresProfileCompletion] = useState(false);

  const applyUserSessionState = useCallback(
    (u: User | null, overrideFlags?: { verify?: boolean; profile?: boolean }) => {
      setUser(u);
      if (!u) {
        setRequiresEmailVerification(false);
        setRequiresProfileCompletion(false);
        return;
      }
      const computed = computeUserFlags(u);
      setRequiresEmailVerification(overrideFlags?.verify ?? computed.needsVerify);
      setRequiresProfileCompletion(overrideFlags?.profile ?? computed.needsProfile);
    },
    [],
  );

  const logout = useCallback(() => {
    localStorage.removeItem('logiflows_token');
    localStorage.removeItem('logiflows_refresh_token');
    localStorage.removeItem('logiflows_offline_pending_ops_v1');
    setSelectedOrgHeaderStorage(null);
    applyUserSessionState(null);
    setToken(null);
    if (firebaseEnabled) {
      void firebaseSignOutClient();
    }
  }, [applyUserSessionState, firebaseEnabled]);

  useEffect(() => {
    let active = true;

    const initSession = async () => {
      try {
        // 1. Handle returning Google Sign-In redirect flow on mobile browsers if present
        if (firebaseEnabled) {
          const redirectRes = await consumeGoogleRedirectResult();
          if (redirectRes?.idToken && active) {
            localStorage.removeItem('logiflows_token');
            localStorage.removeItem('logiflows_refresh_token');
            const sessionRes = await authApi.firebaseLogin({
              firebase_id_token: redirectRes.idToken,
              full_name: redirectRes.user.displayName || undefined,
            });
            if (active) {
              setToken(null);
              applyUserSessionState(sessionRes.user, {
                verify: sessionRes.requires_email_verification,
                profile: sessionRes.requires_profile_completion,
              });
              setLoading(false);
              return;
            }
          }
        }

        // 2. Restore existing legacy staff/employee JWT session cleanly
        const storedToken = localStorage.getItem('logiflows_token');
        if (storedToken) {
          try {
            const profile = await authApi.getProfile({ _skipAuthRedirect: true });
            if (active) applyUserSessionState(profile);
          } catch (err) {
            console.error('JWT session expired or invalid', err);
            if (active) {
              localStorage.removeItem('logiflows_token');
              localStorage.removeItem('logiflows_refresh_token');
              setToken(null);
              applyUserSessionState(null);
            }
          }
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    void initSession();

    // 3. Observe Firebase SDK session & automatic ID token refresh without storing Firebase tokens in localStorage
    let unsubToken = () => {};
    if (firebaseEnabled) {
      unsubToken = subscribeFirebaseIdTokenChanged(async (fbUser) => {
        if (!active) return;
        // Preserve active staff JWT session if one exists
        if (localStorage.getItem('logiflows_token') && localStorage.getItem('logiflows_refresh_token')) {
          return;
        }
        if (fbUser) {
          try {
            await fbUser.getIdToken();
            const profile = await authApi.getProfile({ _skipAuthRedirect: true });
            if (active) {
              setToken(null);
              applyUserSessionState(profile);
            }
          } catch {
            // Do not crash background listener if customer hasn't finished PostgreSQL onboarding yet
          }
        }
      });
    }

    return () => {
      active = false;
      unsubToken();
    };
  }, [applyUserSessionState, firebaseEnabled]);

  const login = async (credentials: { email: string; password: string }) => {
    if (firebaseEnabled) {
      try {
        const fbToken = await firebaseSignInAndGetToken(credentials.email, credentials.password);
        localStorage.removeItem('logiflows_token');
        localStorage.removeItem('logiflows_refresh_token');
        setToken(null);
        const res = await authApi.firebaseLogin({ firebase_id_token: fbToken });
        applyUserSessionState(res.user, {
          verify: res.requires_email_verification,
          profile: res.requires_profile_completion,
        });
        return {
          user: res.user,
          requiresEmailVerification: res.requires_email_verification,
          requiresProfileCompletion: res.requires_profile_completion,
        };
      } catch (err: any) {
        // Propagate account-migration-required (409), disabled-account (403), or strict firebase-only errors
        const status = err?.response?.status;
        if (status === 409 || status === 403 || authMode === 'firebase') {
          throw err;
        }
        // In hybrid mode, fall back cleanly to staff/employee/legacy JWT login
      }
    }

    const res: AuthResponse = await authApi.login(credentials);
    if (firebaseEnabled) {
      await firebaseSignOutClient();
    }
    localStorage.setItem('logiflows_token', res.access_token);
    localStorage.setItem('logiflows_refresh_token', res.refresh_token);
    setToken(res.access_token);
    const profile = await authApi.getProfile({ _skipAuthRedirect: true });
    applyUserSessionState(profile);
    return {
      user: profile,
      requiresEmailVerification: false,
      requiresProfileCompletion: false,
    };
  };

  const registerCustomerWithFirebase = async (data: FirebaseCustomerRegisterPayload) => {
    const { idToken } = await firebaseRegisterWithEmail(data.email, data.password);
    localStorage.removeItem('logiflows_token');
    localStorage.removeItem('logiflows_refresh_token');
    setToken(null);
    const res = await authApi.firebaseRegister({
      firebase_id_token: idToken,
      full_name: data.full_name,
      phone: data.phone,
      company_name: data.company_name || undefined,
      default_address: data.default_address || undefined,
      accepted_terms: data.accepted_terms,
    });
    applyUserSessionState(res.user, {
      verify: res.requires_email_verification,
      profile: res.requires_profile_completion,
    });
    return {
      user: res.user,
      requiresEmailVerification: res.requires_email_verification,
      requiresProfileCompletion: res.requires_profile_completion,
    };
  };

  const register = async (data: any) => {
    if (firebaseEnabled) {
      await registerCustomerWithFirebase({
        full_name: data.full_name,
        email: data.email,
        phone: data.phone || '0000000000',
        password: data.password,
        company_name: data.company_name,
        default_address: data.default_address,
        accepted_terms: data.accepted_terms ?? true,
      });
      return;
    }
    await authApi.register(data);
    await login({ email: data.email, password: data.password });
  };

  const loginWithGoogle = async () => {
    const res = await firebaseSignInWithGoogle();
    if (res.redirecting) {
      return { redirecting: true };
    }
    localStorage.removeItem('logiflows_token');
    localStorage.removeItem('logiflows_refresh_token');
    setToken(null);
    const sessionRes = await authApi.firebaseLogin({
      firebase_id_token: res.idToken,
      full_name: res.user.displayName || undefined,
    });
    applyUserSessionState(sessionRes.user, {
      verify: sessionRes.requires_email_verification,
      profile: sessionRes.requires_profile_completion,
    });
    return {
      redirecting: false,
      user: sessionRes.user,
      requiresEmailVerification: sessionRes.requires_email_verification,
      requiresProfileCompletion: sessionRes.requires_profile_completion,
    };
  };

  const syncCustomerProfile = async (data: FirebaseProfileSyncPayload) => {
    const res = await authApi.firebaseSyncProfile(data);
    applyUserSessionState(res.user, {
      verify: res.requires_email_verification,
      profile: res.requires_profile_completion,
    });
    return {
      user: res.user,
      requiresEmailVerification: res.requires_email_verification,
      requiresProfileCompletion: res.requires_profile_completion,
    };
  };

  const migrateLegacyCustomer = async (legacyPassword: string, idToken?: string) => {
    const refreshed = idToken || (await reloadAndRefreshFirebaseUserToken()).idToken;
    if (!refreshed) {
      throw new Error('Active Firebase session required to complete customer migration.');
    }
    const res = await authApi.firebaseMigrateExisting({
      firebase_id_token: refreshed,
      legacy_password: legacyPassword,
    });
    applyUserSessionState(res.user, {
      verify: res.requires_email_verification,
      profile: res.requires_profile_completion,
    });
    return {
      user: res.user,
      requiresEmailVerification: res.requires_email_verification,
      requiresProfileCompletion: res.requires_profile_completion,
    };
  };

  const refreshSession = async () => {
    if (!firebaseEnabled) {
      const profile = await authApi.getProfile({ _skipAuthRedirect: true });
      applyUserSessionState(profile);
      return { emailVerified: Boolean(profile.email_verified), user: profile };
    }
    const { idToken, emailVerified } = await reloadAndRefreshFirebaseUserToken();
    if (!idToken) {
      return { emailVerified: false, user: null };
    }
    const res = await authApi.firebaseLogin({ firebase_id_token: idToken });
    applyUserSessionState(res.user, {
      verify: res.requires_email_verification,
      profile: res.requires_profile_completion,
    });
    return {
      emailVerified: emailVerified || !res.requires_email_verification,
      user: res.user,
    };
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
      value={{
        user,
        token,
        loading,
        authMode,
        firebaseEnabled,
        requiresEmailVerification,
        requiresProfileCompletion,
        login,
        register,
        registerCustomerWithFirebase,
        loginWithGoogle,
        syncCustomerProfile,
        migrateLegacyCustomer,
        refreshSession,
        logout,
        sendPasswordReset,
        hasRole,
      }}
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
