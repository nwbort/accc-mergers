// Browser notifications, the page's side: turning them on and off, and keeping
// the browser's Firebase Cloud Messaging topics in step with the follow list.
//
// Strictly optional. Following, the notification panel and everything else
// work the same without it: a browser that can't do push, or where
// notifications are blocked, is just never subscribed.
//
// The Firebase SDK is only loaded once someone turns notifications on (or
// comes back with them on), so it costs nothing otherwise.

import { FIREBASE_VAPID_KEY, FIREBASE_WEB_CONFIG, PUSH_TOPICS_ENDPOINT } from '../config.js';
import { clearPushState } from './store.js';

const ENABLED_KEY = 'merger_tracker_push';
// The topics this browser's token was last subscribed to: {token, topics}.
const SYNCED_KEY = 'merger_tracker_push_topics';

// The Worker makes one call to Google per topic, and a Worker request may
// make only so many, so a long list goes over in several requests.
const TOPICS_PER_REQUEST = 40;

const read = (key) => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
};
const write = (key, value) => {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Private mode and the like: notifications just won't survive a reload.
  }
};

/** Whether this build has the Firebase web config it needs. */
export function pushConfigured(config = FIREBASE_WEB_CONFIG, vapidKey = FIREBASE_VAPID_KEY) {
  return Boolean(config && config.apiKey && config.appId && config.projectId && vapidKey);
}

/** Whether this browser can take push at all. */
export function pushSupported() {
  return typeof window !== 'undefined'
    && 'serviceWorker' in navigator
    && 'PushManager' in window
    && 'Notification' in window
    && 'indexedDB' in window;
}

/**
 * An iPhone or iPad browsing in Safari: push is there, but only for a site
 * added to the Home Screen.
 */
export function needsHomeScreen() {
  if (typeof window === 'undefined') return false;
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent)
    || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = window.matchMedia?.('(display-mode: standalone)').matches || navigator.standalone === true;
  return ios && !standalone && !('PushManager' in window);
}

export const pushPermission = () => (pushSupported() ? Notification.permission : 'default');
export const pushEnabled = () => read(ENABLED_KEY) === 'true';

export async function workerRegistration() {
  const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
  const worker = registration.installing || registration.waiting;
  if (!registration.active && worker && worker.state !== 'activated') {
    if (worker.state === 'redundant') {
      throw new Error('Service worker installation became redundant');
    }
    await new Promise((resolve, reject) => {
      const onStateChange = () => {
        if (worker.state === 'activated') {
          worker.removeEventListener('statechange', onStateChange);
          resolve();
        } else if (worker.state === 'redundant') {
          worker.removeEventListener('statechange', onStateChange);
          reject(new Error('Service worker installation became redundant'));
        }
      };
      worker.addEventListener('statechange', onStateChange);
    });
  }
  return registration;
}

// Direct @firebase/* subpackages instead of the `firebase` umbrella (~180 MB
// of unused products). Bump @firebase/app and @firebase/messaging together to
// versions pinned by a single `firebase` release so they share one copy of
// @firebase/app, @firebase/component and @firebase/util.
async function firebase() {
  const [{ getApps, initializeApp }, messagingSdk] = await Promise.all([
    import('@firebase/app'),
    import('@firebase/messaging'),
  ]);
  const app = getApps()[0] || initializeApp(FIREBASE_WEB_CONFIG);
  return { sdk: messagingSdk, messaging: messagingSdk.getMessaging(app) };
}

// A new push subscription is the one thing that reliably makes the SDK mint a
// new token: getToken() compares the subscription with the one its cached token
// was made for, and replaces the token when they differ. Its deleteToken()
// won't do for a token Google has forgotten: it asks Google to delete the token
// first, and keeps the cached copy when that is refused.
async function dropSubscription(registration) {
  const subscription = await registration.pushManager.getSubscription();
  if (subscription) await subscription.unsubscribe();
}

// Whether getToken()'s weekly refresh was refused by Google, rather than the
// request not getting through, when the SDK reports the exception's own text.
const refreshRefused = (err) =>
  err?.code === 'messaging/token-update-failed' && !/^\w*Error\b/.test(err.customData?.errorInfo || '');

/** This browser's FCM token: registers the service worker, and renews the token when due. */
export async function pushToken() {
  const registration = await workerRegistration();
  const { sdk, messaging } = await firebase();
  const getToken = () =>
    sdk.getToken(messaging, { vapidKey: FIREBASE_VAPID_KEY, serviceWorkerRegistration: registration });
  try {
    return await getToken();
  } catch (err) {
    // A token that lapsed while the reader was away can't be refreshed, and
    // the SDK would go on trying to on every visit.
    if (!refreshRefused(err)) throw err;
    await dropSubscription(registration);
    return getToken();
  }
}

/**
 * A token to use in place of *stale*, which the Worker answered with HTTP 410:
 * Google no longer recognises it. Another tab may have replaced it already, in
 * which case that one is used, since replacing it again would end it.
 */
export async function rotatePushToken(stale) {
  const current = await pushToken();
  if (current !== stale) return current;
  await dropSubscription(await workerRegistration());
  return pushToken();
}

/**
 * Ask for permission (call it from a click) and get a token. Resolves to the
 * token, or null when the browser said no.
 */
export async function enablePush() {
  const permission = await Notification.requestPermission();
  if (permission !== 'granted') return null;
  const token = await pushToken();
  write(ENABLED_KEY, 'true');
  return token;
}

/** Turn notifications off: the token is deleted, which ends its topic subscriptions. */
export async function disablePush() {
  write(ENABLED_KEY, null);
  write(SYNCED_KEY, null);
  // A failed lookup mustn't cost the rest: the flags above are already gone, so
  // nothing would come back to delete the token on a later visit.
  const registration = await navigator.serviceWorker.getRegistration('/').catch(() => undefined);
  try {
    const { sdk, messaging } = await firebase();
    // deleteToken() takes no serviceWorkerRegistration option; on a fresh page
    // load after the user blocks notifications, messaging.swRegistration is
    // unset and the SDK tries to register /firebase-messaging-sw.js (which
    // doesn't exist here) and throws before revoking the token. Hand it our
    // existing /sw.js registration (or a no-op stub if already gone).
    if (!messaging.swRegistration) {
      messaging.swRegistration = registration || { pushManager: { getSubscription: async () => null } };
    }
    await sdk.deleteToken(messaging);
  } catch (err) {
    console.error('Failed to delete the notification token:', err);
  }
  await clearPushState().catch(() => {});
  if (registration) await registration.unregister();
}

/** What to add and remove to go from the topics last synced to *wanted*. */
export function topicChanges(synced, token, wanted) {
  const have = synced && synced.token === token ? synced.topics || [] : [];
  const want = new Set(wanted);
  const had = new Set(have);
  return {
    add: wanted.filter((topic) => !had.has(topic)),
    remove: have.filter((topic) => !want.has(topic)),
  };
}

// Serialise overlapping syncTopics calls so a slower multi-batch sync cannot
// overwrite SYNCED_KEY after a newer follow/unfollow finishes.
let syncQueue = Promise.resolve();

const readSynced = () => {
  try {
    return JSON.parse(read(SYNCED_KEY) || 'null');
  } catch {
    return null;
  }
};

async function runSyncTopics(token, wanted, { post = fetch } = {}) {
  const synced = readSynced();
  const { add, remove } = topicChanges(synced, token, wanted);
  const changes = [...add.map((t) => ['add', t]), ...remove.map((t) => ['remove', t])];
  const done = new Set(synced && synced.token === token ? synced.topics : []);
  for (let i = 0; i < changes.length; i += TOPICS_PER_REQUEST) {
    const batch = changes.slice(i, i + TOPICS_PER_REQUEST);
    const body = {
      token,
      add: batch.filter(([op]) => op === 'add').map(([, t]) => t),
      remove: batch.filter(([op]) => op === 'remove').map(([, t]) => t),
    };
    const response = await post(PUSH_TOPICS_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      // Forgotten, so the next visit syncs again and finds out if the token is
      // still refused. Read afresh: another tab may have synced a newer token.
      if (response.status === 410 && readSynced()?.token === token) write(SYNCED_KEY, null);
      const err = new Error(`Topic sync failed: HTTP ${response.status}`);
      err.status = response.status;
      throw err;
    }
    // Recorded batch by batch, so a failure part way only redoes the rest.
    body.add.forEach((t) => done.add(t));
    body.remove.forEach((t) => done.delete(t));
    write(SYNCED_KEY, JSON.stringify({ token, topics: [...done].sort() }));
  }
  if (!changes.length && (!synced || synced.token !== token)) {
    write(SYNCED_KEY, JSON.stringify({ token, topics: [] }));
  }
}

/** Subscribe *token* to exactly the topics in *wanted*, through the Worker. */
export function syncTopics(token, wanted, options = {}) {
  const run = syncQueue.then(() => runSyncTopics(token, wanted, options));
  syncQueue = run.catch(() => {});
  return run;
}
