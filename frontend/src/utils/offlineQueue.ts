import { useCallback, useEffect, useState } from 'react';
import api from '../api/client';

export interface QueuedOperation {
  id: string;
  label: string;
  method: 'POST' | 'PATCH' | 'PUT';
  url: string;
  payload: Record<string, unknown>;
  idempotencyKey: string;
  createdAt: string;
  attempts: number;
  lastError?: string;
}

const STORAGE_KEY = 'logiflows_offline_pending_ops_v1';

const SENSITIVE_KEYS = new Set(['otp_code', 'otp', 'password', 'signature_data', 'token', 'secret']);

function sanitizePayloadForQueue(payload: Record<string, unknown>): Record<string, unknown> {
  const safe: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(payload || {})) {
    if (!SENSITIVE_KEYS.has(k.toLowerCase())) {
      safe[k] = v;
    }
  }
  return safe;
}

export function loadPendingOps(): QueuedOperation[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function savePendingOps(items: QueuedOperation[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, 50)));
  } catch {
    // ignore storage quota errors gracefully
  }
}

export function clearOfflineCache(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

export function generateIdempotencyKey(scope: string): string {
  const rand = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `lf-idem-${scope}-${rand}`;
}

export function useNetworkResilience() {
  const [isOnline, setIsOnline] = useState<boolean>(
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  );
  const [pendingOps, setPendingOps] = useState<QueuedOperation[]>(() => loadPendingOps());
  const [syncing, setSyncing] = useState(false);

  const flushQueue = useCallback(async () => {
    const current = loadPendingOps();
    if (current.length === 0 || (typeof navigator !== 'undefined' && !navigator.onLine)) {
      return { synced: 0, remaining: current.length };
    }
    setSyncing(true);
    const remaining: QueuedOperation[] = [];
    let synced = 0;

    for (const op of current) {
      try {
        await api.request({
          method: op.method,
          url: op.url,
          data: op.payload,
          headers: { 'Idempotency-Key': op.idempotencyKey },
          timeout: 10000,
        });
        synced += 1;
      } catch (err: any) {
        const status = err?.response?.status;
        if (status && status >= 400 && status < 500 && status !== 408 && status !== 429) {
          // Definitive server rejection / already finalized; drop rather than looping indefinitely
          continue;
        }
        remaining.push({
          ...op,
          attempts: op.attempts + 1,
          lastError: err?.message || 'Network timeout',
        });
      }
    }

    savePendingOps(remaining);
    setPendingOps(remaining);
    setSyncing(false);
    return { synced, remaining: remaining.length };
  }, []);

  useEffect(() => {
    const onOnline = () => {
      setIsOnline(true);
      flushQueue().catch(() => {});
    };
    const onOffline = () => setIsOnline(false);

    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [flushQueue]);

  const queueNonSensitiveAction = useCallback(
    (label: string, method: 'POST' | 'PATCH' | 'PUT', url: string, payload: Record<string, unknown>) => {
      const next: QueuedOperation = {
        id: generateIdempotencyKey('op'),
        label,
        method,
        url,
        payload: sanitizePayloadForQueue(payload),
        idempotencyKey: generateIdempotencyKey('req'),
        createdAt: new Date().toISOString(),
        attempts: 0,
      };
      const updated = [...loadPendingOps(), next];
      savePendingOps(updated);
      setPendingOps(updated);
      return next;
    },
    [],
  );

  return {
    isOnline,
    pendingOps,
    syncing,
    flushQueue,
    queueNonSensitiveAction,
    clearOfflineCache,
  };
}
