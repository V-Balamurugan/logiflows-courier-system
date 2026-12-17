import {
  User as FirebaseUser,
  onAuthStateChanged,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signOut,
} from 'firebase/auth';
import { getAuthProviderMode, getFirebaseAuth, isFirebaseConfigured } from '../lib/firebase';

export async function firebaseSignInAndGetToken(email: string, password: string): Promise<string> {
  const auth = getFirebaseAuth();
  if (!auth) {
    throw new Error('Firebase Authentication is not configured in environment.');
  }
  const cred = await signInWithEmailAndPassword(auth, email.trim(), password);
  return cred.user.getIdToken();
}

export async function firebaseSignOutClient(): Promise<void> {
  const auth = getFirebaseAuth();
  if (auth) {
    await signOut(auth).catch(() => {});
  }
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
  const auth = getFirebaseAuth();
  if (!auth) {
    throw new Error('Firebase password reset is unavailable while AUTH_PROVIDER=jwt.');
  }
  await sendPasswordResetEmail(auth, email.trim());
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
