import axios from 'axios';
import { getApiV1BaseUrl, getAuthProviderMode } from '../lib/firebase';
import { getFreshFirebaseIdToken, hasActiveFirebaseUser } from '../services/firebaseAuth';

const api = axios.create({
  baseURL: getApiV1BaseUrl(),
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json',
  },
});

function shouldBypassAuthRefreshOrRedirect(config: any): boolean {
  if (!config) return true;
  if (config._skipAuthRedirect) return true;
  const reqUrl = String(config.url || '');
  if (/\/auth\/(login|refresh|register)(\?|$)/i.test(reqUrl)) return true;
  return false;
}

function redirectToLoginIfNeeded(): void {
  if (typeof window === 'undefined') return;
  const p = window.location.pathname || '';
  if (p.startsWith('/login') || p.startsWith('/register') || p.startsWith('/track')) {
    return;
  }
  window.location.href = '/login';
}

export const BACKEND_STATUS_EVENT = 'logiflows:backend-status';

export type BackendWakeStatus = 'waking' | 'ready' | 'unavailable';

export function emitBackendStatus(status: BackendWakeStatus, detail?: Record<string, unknown>): void {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(BACKEND_STATUS_EVENT, { detail: { status, ...(detail || {}) } }));
  }
}

export function isIdempotentRequestConfig(config: any): boolean {
  const method = String(config?.method || 'get').toLowerCase();
  if (method === 'get' || method === 'head' || method === 'options') {
    return true;
  }
  const headers = config?.headers || {};
  const idempKey = headers['Idempotency-Key'] ?? headers['idempotency-key'];
  return typeof idempKey === 'string' && idempKey.trim().length > 0;
}

function isColdStartTransientError(error: any): boolean {
  const status = error?.response?.status;
  if (status === 502 || status === 503 || status === 504) return true;
  if (
    import.meta.env?.MODE !== 'test' &&
    !error?.response &&
    (error?.code === 'ECONNABORTED' || error?.code === 'ERR_NETWORK' || error?.message === 'Network Error')
  ) {
    return true;
  }
  return false;
}

const SELECTED_ORG_STORAGE_KEY = 'logiflows_selected_org_id';

export function setSelectedOrgHeaderStorage(orgId: number | null): void {
  if (orgId != null && Number.isFinite(orgId)) {
    localStorage.setItem(SELECTED_ORG_STORAGE_KEY, String(orgId));
  } else {
    localStorage.removeItem(SELECTED_ORG_STORAGE_KEY);
  }
}

export function getSelectedOrgHeaderStorage(): number | null {
  const raw = localStorage.getItem(SELECTED_ORG_STORAGE_KEY);
  if (!raw) return null;
  const n = Number(raw);
  return Number.isFinite(n) && n > 0 ? n : null;
}

// Interceptor for attaching Access Token (Firebase ID token or JWT) & active company header
api.interceptors.request.use(async (config) => {
  const mode = getAuthProviderMode();
  let token: string | null = null;
  if (mode === 'firebase') {
    token = (await getFreshFirebaseIdToken(false)) || localStorage.getItem('logiflows_token');
  } else if (mode === 'hybrid') {
    // Firebase customers rely on Firebase SDK persistence; staff/employees use local JWT storage
    if (hasActiveFirebaseUser()) {
      token = await getFreshFirebaseIdToken(false);
    } else {
      token = localStorage.getItem('logiflows_token') || (await getFreshFirebaseIdToken(false));
    }
  } else {
    token = localStorage.getItem('logiflows_token');
  }
  if (token && config.headers && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  const orgId = localStorage.getItem(SELECTED_ORG_STORAGE_KEY);
  if (orgId && config.headers) {
    config.headers['X-Organization-Id'] = orgId;
  }
  return config;
});

// Concurrency-safe Token Refresh Queue
let isRefreshing = false;
let failedQueue: Array<{
  resolve: (token: string) => void;
  reject: (error: any) => void;
}> = [];

const processQueue = (error: any, token: string | null = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else if (token) {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

api.interceptors.response.use(
  (response) => {
    emitBackendStatus('ready');
    return response;
  },
  async (error) => {
    const originalRequest = error.config;
    if (originalRequest && isColdStartTransientError(error)) {
      const retries = originalRequest._coldStartRetryCount || 0;
      const isAuthLoginPost = String(originalRequest.url || '').includes('/auth/login');
      const canRetry =
        retries < 2 &&
        (isIdempotentRequestConfig(originalRequest) ||
          (isAuthLoginPost && Boolean(error?.response?.status) && [502, 503, 504].includes(error.response.status)));
      if (canRetry) {
        originalRequest._coldStartRetryCount = retries + 1;
        emitBackendStatus('waking', {
          method: originalRequest.method,
          attempt: originalRequest._coldStartRetryCount,
        });
        await new Promise((resolve) => setTimeout(resolve, 1500 * originalRequest._coldStartRetryCount));
        return api(originalRequest);
      }
      emitBackendStatus('unavailable', {
        method: originalRequest.method,
        reason: retries >= 2 ? 'retries_exhausted' : 'non_idempotent_mutation',
      });
    }
    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !shouldBypassAuthRefreshOrRedirect(originalRequest)
    ) {
      const mode = getAuthProviderMode();
      if (mode === 'firebase' || (mode === 'hybrid' && hasActiveFirebaseUser())) {
        originalRequest._retry = true;
        const freshFbToken = await getFreshFirebaseIdToken(true);
        if (freshFbToken) {
          originalRequest.headers.Authorization = `Bearer ${freshFbToken}`;
          return api(originalRequest);
        }
        localStorage.removeItem('logiflows_token');
        localStorage.removeItem('logiflows_user');
        redirectToLoginIfNeeded();
        return Promise.reject(error);
      }

      if (isRefreshing) {
        // Queue concurrent requests while refresh is in flight
        return new Promise<string>((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            originalRequest.headers.Authorization = `Bearer ${token}`;
            return api(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refreshToken = localStorage.getItem('logiflows_refresh_token');
      if (!refreshToken) {
        isRefreshing = false;
        localStorage.removeItem('logiflows_token');
        localStorage.removeItem('logiflows_refresh_token');
        localStorage.removeItem('logiflows_user');
        redirectToLoginIfNeeded();
        return Promise.reject(error);
      }

      try {
        const refreshUrl = `${getApiV1BaseUrl()}/auth/refresh`;
        const res = await axios.post(refreshUrl, { refresh_token: refreshToken });
        const newToken = res.data.access_token;
        const newRefreshToken = res.data.refresh_token;

        localStorage.setItem('logiflows_token', newToken);
        localStorage.setItem('logiflows_refresh_token', newRefreshToken);

        api.defaults.headers.common.Authorization = `Bearer ${newToken}`;
        originalRequest.headers.Authorization = `Bearer ${newToken}`;

        processQueue(null, newToken);
        return api(originalRequest);
      } catch (refreshErr) {
        processQueue(refreshErr, null);
        localStorage.removeItem('logiflows_token');
        localStorage.removeItem('logiflows_refresh_token');
        localStorage.removeItem('logiflows_user');
        redirectToLoginIfNeeded();
        return Promise.reject(refreshErr);
      } finally {
        isRefreshing = false;
      }
    }
    return Promise.reject(error);
  }
);

export { formatApiError, getApiErrorCode } from './errors';

export default api;
