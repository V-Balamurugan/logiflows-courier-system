import { getMessaging, getToken, isSupported, onMessage } from 'firebase/messaging';
import api from '../api/client';
import { getFirebaseClientApp, getFirebaseVapidKey, isFirebaseConfigured } from '../lib/firebase';

export async function requestAndRegisterPushToken(deviceLabel = 'Web Browser'): Promise<{
  supported: boolean;
  permission: NotificationPermission | 'unsupported';
  token?: string;
  error?: string;
}> {
  if (typeof window === 'undefined' || !('Notification' in window)) {
    return { supported: false, permission: 'unsupported', error: 'Browser Notifications API unsupported.' };
  }
  if (!isFirebaseConfigured()) {
    return { supported: false, permission: Notification.permission, error: 'Firebase Web Messaging config not set.' };
  }
  const messagingSupported = await isSupported().catch(() => false);
  if (!messagingSupported) {
    return { supported: false, permission: Notification.permission, error: 'FCM web push unsupported in this browser.' };
  }

  const permission = await Notification.requestPermission();
  if (permission !== 'granted') {
    return { supported: true, permission, error: 'Push permission was not granted by user.' };
  }

  const app = getFirebaseClientApp();
  if (!app) {
    return { supported: false, permission, error: 'Firebase client app unavailable.' };
  }

  const vapidKey = getFirebaseVapidKey();
  const messaging = getMessaging(app);
  let swReg: ServiceWorkerRegistration | undefined;
  if ('serviceWorker' in navigator) {
    try {
      swReg = await navigator.serviceWorker.register('/firebase-messaging-sw.js');
    } catch {
      swReg = undefined;
    }
  }
  const fcmToken = await getToken(messaging, {
    ...(vapidKey ? { vapidKey } : {}),
    ...(swReg ? { serviceWorkerRegistration: swReg } : {}),
  });
  if (!fcmToken) {
    return { supported: true, permission, error: 'Unable to retrieve FCM registration token.' };
  }

  await api.post('/notifications/devices/register', {
    token: fcmToken,
    device_platform: 'WEB',
    device_label: deviceLabel,
  });

  return { supported: true, permission, token: fcmToken };
}

export async function revokeRegisteredPushToken(token: string): Promise<void> {
  if (!token) return;
  await api.post('/notifications/devices/revoke', { token }).catch(() => {});
}

export async function subscribeForegroundPushMessages(
  onPayload: (payload: { title?: string; body?: string; data?: Record<string, string> }) => void,
): Promise<() => void> {
  if (!isFirebaseConfigured()) return () => {};
  const supported = await isSupported().catch(() => false);
  const app = getFirebaseClientApp();
  if (!supported || !app) return () => {};

  const messaging = getMessaging(app);
  return onMessage(messaging, (msg) => {
    onPayload({
      title: msg.notification?.title,
      body: msg.notification?.body,
      data: msg.data,
    });
  });
}
