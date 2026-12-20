import { FirebaseApp, getApp, getApps, initializeApp } from 'firebase/app';
import { Auth, connectAuthEmulator, getAuth } from 'firebase/auth';
import { Database, connectDatabaseEmulator, getDatabase } from 'firebase/database';

export type AuthProviderMode = 'jwt' | 'firebase' | 'hybrid';

export function getAuthProviderMode(): AuthProviderMode {
  const raw = String(import.meta.env.VITE_AUTH_PROVIDER || 'jwt')
    .trim()
    .toLowerCase();
  if (raw === 'firebase' || raw === 'hybrid') return raw;
  return 'jwt';
}

export function getApiBaseOrigin(): string {
  const raw = String(import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL || '').trim();
  if (raw) {
    return raw.replace(/\/+$/, '').replace(/\/api\/v1$/i, '');
  }
  // Default to same-origin relative `/api/v1` so localhost Vite proxy, Docker Nginx,
  // and Vercel rewrites all work without hardcoding external cloud URLs.
  return '';
}

export function getApiV1BaseUrl(): string {
  const origin = getApiBaseOrigin();
  return origin ? `${origin}/api/v1` : '/api/v1';
}

export function resolveApiEndpointUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  const origin = getApiBaseOrigin();
  if (path.startsWith('/api')) {
    return origin ? `${origin}${path}` : path;
  }
  const baseUrl = getApiV1BaseUrl();
  return `${baseUrl}${path.startsWith('/') ? '' : '/'}${path}`;
}

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || '',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || '',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || '',
  databaseURL: import.meta.env.VITE_FIREBASE_DATABASE_URL || '',
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || '',
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '',
  measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID || '',
};

export function isFirebaseConfigured(): boolean {
  return Boolean(firebaseConfig.apiKey && firebaseConfig.projectId && firebaseConfig.appId);
}

let cachedApp: FirebaseApp | null = null;
let authEmulatorConnected = false;
let dbEmulatorConnected = false;

export function getFirebaseClientApp(): FirebaseApp | null {
  if (!isFirebaseConfigured()) return null;
  if (cachedApp) return cachedApp;
  cachedApp = getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);
  return cachedApp;
}

export function getFirebaseAuth(): Auth | null {
  const app = getFirebaseClientApp();
  if (!app) return null;
  const auth = getAuth(app);
  const emuHost = String(import.meta.env.VITE_FIREBASE_AUTH_EMULATOR_HOST || '').trim();
  if (emuHost && !authEmulatorConnected) {
    const url = /^https?:\/\//i.test(emuHost) ? emuHost : `http://${emuHost}`;
    connectAuthEmulator(auth, url, { disableWarnings: true });
    authEmulatorConnected = true;
  }
  return auth;
}

export function getFirebaseRealtimeDb(): Database | null {
  const app = getFirebaseClientApp();
  if (!app || !firebaseConfig.databaseURL) return null;
  const db = getDatabase(app);
  const dbEmuHost = String(import.meta.env.VITE_FIREBASE_DATABASE_EMULATOR_HOST || '').trim();
  if (dbEmuHost && !dbEmulatorConnected) {
    const [host, portStr] = dbEmuHost.replace(/^https?:\/\//i, '').split(':');
    const port = Number(portStr) || 9000;
    connectDatabaseEmulator(db, host || '127.0.0.1', port);
    dbEmulatorConnected = true;
  }
  return db;
}

export function getFirebaseVapidKey(): string {
  return String(import.meta.env.VITE_FIREBASE_VAPID_KEY || '').trim();
}
