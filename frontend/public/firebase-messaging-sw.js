/* LogiFlows Firebase Cloud Messaging Background Service Worker (No secrets or PII logged) */
self.addEventListener('push', function (event) {
  if (!event.data) return;
  let payload = {};
  try {
    payload = event.data.json();
  } catch {
    payload = { notification: { title: 'LogiFlows Update', body: event.data.text() } };
  }
  const notif = payload.notification || {};
  const data = payload.data || {};
  const title = notif.title || 'LogiFlows Dispatch Update';
  const options = {
    body: notif.body || 'Shipment status updated.',
    icon: '/icons.svg',
    badge: '/favicon.svg',
    tag: data.category || 'logiflows-notification',
    data: {
      action_url: data.action_url || '/notifications',
      tracking_number: data.tracking_number || '',
    },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.action_url) || '/notifications';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (clientList) {
      for (let i = 0; i < clientList.length; i += 1) {
        const client = clientList[i];
        if ('focus' in client) {
          client.navigate(targetUrl);
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
      return undefined;
    }),
  );
});
