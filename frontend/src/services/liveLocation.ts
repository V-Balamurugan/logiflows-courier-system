import { off, onValue, ref } from 'firebase/database';
import { getFirebaseRealtimeDb } from '../lib/firebase';

export interface LiveGpsSample {
  session_key?: string;
  organization_id?: number;
  route_id?: number;
  tracking_number?: string;
  latitude?: number;
  longitude?: number;
  accuracy?: number;
  heading?: number;
  speed_kmh?: number;
  timestamp?: string;
  timestamp_ms?: number;
  status?: string;
  is_simulated?: boolean;
}

export function isLiveGpsStale(timestampIsoOrMs?: string | number | null, thresholdSeconds = 120): boolean {
  if (!timestampIsoOrMs) return true;
  const ms = typeof timestampIsoOrMs === 'number' ? timestampIsoOrMs : Date.parse(timestampIsoOrMs);
  if (!Number.isFinite(ms)) return true;
  return (Date.now() - ms) / 1000 > thresholdSeconds;
}

export function subscribeAuthorizedLiveSession(
  rtdbPath: string,
  onSample: (sample: LiveGpsSample | null) => void,
  onError?: (err: Error) => void,
): () => void {
  const db = getFirebaseRealtimeDb();
  if (!db || !rtdbPath) {
    return () => {};
  }
  const dbRef = ref(db, rtdbPath);
  const handler = onValue(
    dbRef,
    (snapshot) => {
      onSample((snapshot.val() as LiveGpsSample | null) || null);
    },
    (error) => {
      onError?.(error);
    },
  );
  return () => {
    off(dbRef, 'value', handler);
  };
}
