import {
  browserLocalPersistence,
  createUserWithEmailAndPassword,
  getRedirectResult,
  GoogleAuthProvider,
  onAuthStateChanged,
  onIdTokenChanged,
  sendEmailVerification,
  sendPasswordResetEmail,
  setPersistence,
  signInWithEmailAndPassword,
  signInWithPopup,
  signInWithRedirect,
  signOut,
  User as FirebaseUser,
} from 'firebase/auth';
import { getAuthProviderMode, getFirebaseAuth, isFirebaseConfigured } from '../lib/firebase';

let persistenceReady = false;

async function ensureFirebasePersistence() {
  const auth = getFirebaseAuth();
  if (!auth) return null;
  if (!persistenceReady) {
    persistenceReady = true;
    await setPersistence(auth, browserLocalPersistence).catch(() => {});
  }
  return auth;
}

export function formatFirebaseAuthError(err: any, fallback = 'Authentication failed. Please try again.'): string {
  const code = String(err?.code || '');
  switch (code) {
    case 'auth/invalid-credential':
    case 'auth/user-not-found':
    case 'auth/wrong-password':
    case 'auth/invalid-email':
      return 'Invalid email or password.';
    case 'auth/email-already-in-use':
      return 'An account with this email already exists.';
    case 'auth/weak-password':
      return 'Password must be at least 8 characters with letters and numbers.';
    case 'auth/too-many-requests':
      return 'Too many attempts. Please wait a few minutes and try again.';
    case 'auth/user-disabled':
      return 'This account has been disabled.';
    case 'auth/popup-closed-by-user':
      return 'Google sign-in popup was closed before completing.';
    case 'auth/network-request-failed':
      return 'Network error while connecting to authentication service.';
    default:
      return typeof err?.message === 'string' && err.message ? err.message : fallback;
  }
}

export async function firebaseSignInAndGetToken(email: string, password: string): Promise<string> {
  const auth = await ensureFirebasePersistence();
  if (!auth) {
    throw new Error('Firebase Authentication is not configured in environment.');
  }
  const cred = await signInWithEmailAndPassword(auth, email.trim(), password);
  return cred.user.getIdToken();
}

export async function firebaseRegisterWithEmail(
  email: string,
  password: string,
): Promise<{ idToken: string; user: FirebaseUser }> {
  const auth = await ensureFirebasePersistence();
  if (!auth) {
    throw new Error('Firebase Authentication is not configured in environment.');
  }
  const cred = await createUserWithEmailAndPassword(auth, email.trim(), password);
  await sendEmailVerification(cred.user).catch(() => {});
  const idToken = await cred.user.getIdToken(true);
  return { idToken, user: cred.user };
}

export async function firebaseSignInWithGoogle(): Promise<{
  idToken: string;
  user: FirebaseUser;
  redirecting?: boolean;
}> {
  const auth = await ensureFirebasePersistence();
  if (!auth) {
    throw new Error('Firebase Authentication is not configured in environment.');
  }
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });
  try {
    const cred = await signInWithPopup(auth, provider);
    const idToken = await cred.user.getIdToken(true);
    return { idToken, user: cred.user };
  } catch (err: any) {
    const code = String(err?.code || '');
    if (
      code === 'auth/popup-blocked' ||
      code === 'auth/operation-not-supported-in-this-environment'
    ) {
      await signInWithRedirect(auth, provider);
      return { idToken: '', user: auth.currentUser as FirebaseUser, redirecting: true };
    }
    throw err;
  }
}

export async function consumeGoogleRedirectResult(): Promise<{
  idToken: string;
  user: FirebaseUser;
} | null> {
  const auth = await ensureFirebasePersistence();
  if (!auth) return null;
  try {
    const res = await getRedirectResult(auth);
    if (!res?.user) return null;
    const idToken = await res.user.getIdToken(true);
    return { idToken, user: res.user };
  } catch {
    return null;
  }
}

export async function reloadAndRefreshFirebaseUserToken(): Promise<{
  idToken: string | null;
  emailVerified: boolean;
}> {
  const auth = getFirebaseAuth();
  const user = auth?.currentUser;
  if (!user) return { idToken: null, emailVerified: false };
  await user.reload();
  const idToken = await user.getIdToken(true);
  return { idToken, emailVerified: Boolean(auth?.currentUser?.emailVerified) };
}

export async function firebaseSignOutClient(): Promise<void> {
  const auth = getFirebaseAuth();
  if (auth) {
    await signOut(auth).catch(() => {});
  }
}

export function hasActiveFirebaseUser(): boolean {
  if (!isFirebaseConfigured()) return false;
  return Boolean(getFirebaseAuth()?.currentUser);
}

export async function getFreshFirebaseIdToken(forceRefresh = false): Promise<string | null> {
  const mode = getAuthProviderMode();
  if (mode === 'jwt' || !isFirebaseConfigured()) return null;
  const auth = getFirebaseAuth();
  const user = auth?.currentUser;
  if (!user) return null;
  try {
    return await user.getIdToken(forceRefresh);
  } catch {
    return null;
  }
}

export async function sendFirebasePasswordReset(email: string): Promise<void> {
  const auth = await ensureFirebasePersistence();
  if (!auth) {
    throw new Error('Firebase password reset is unavailable while AUTH_PROVIDER=jwt.');
  }
  try {
    await sendPasswordResetEmail(auth, email.trim());
  } catch (err: any) {
    // Prevent account enumeration: report generic success when email isn't found
    if (String(err?.code || '') === 'auth/user-not-found') {
      return;
    }
    throw err;
  }
}

export async function sendFirebaseEmailVerification(): Promise<void> {
  const auth = getFirebaseAuth();
  if (auth?.currentUser && !auth.currentUser.emailVerified) {
    await sendEmailVerification(auth.currentUser);
  }
}

export function subscribeFirebaseAuthState(cb: (user: FirebaseUser | null) => void): () => void {
  const auth = getFirebaseAuth();
  if (!auth) return () => {};
  return onAuthStateChanged(auth, cb);
}

export function subscribeFirebaseIdTokenChanged(cb: (user: FirebaseUser | null) => void): () => void {
  const auth = getFirebaseAuth();
  if (!auth) return () => {};
  return onIdTokenChanged(auth, cb);
}
