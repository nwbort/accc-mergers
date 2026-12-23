import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  disablePush,
  pushConfigured,
  pushToken,
  rotatePushToken,
  syncTopics,
  topicChanges,
  workerRegistration,
} from '../webPush';

const { getToken, deleteToken } = vi.hoisted(() => ({ getToken: vi.fn(), deleteToken: vi.fn() }));
vi.mock('@firebase/app', () => ({ getApps: () => [], initializeApp: () => ({}) }));
vi.mock('@firebase/messaging', () => ({ getMessaging: () => ({}), getToken, deleteToken }));

describe('pushConfigured', () => {
  it('needs the web app config and a VAPID key', () => {
    const config = { apiKey: 'k', appId: 'a', projectId: 'p' };
    expect(pushConfigured(config, 'v')).toBe(true);
    expect(pushConfigured(config, null)).toBe(false);
    expect(pushConfigured({ ...config, appId: null }, 'v')).toBe(false);
  });
});

describe('topicChanges', () => {
  it('adds and removes against what the same token has', () => {
    expect(topicChanges({ token: 't', topics: ['all', 'merger-MN-1'] }, 't', ['all', 'merger-MN-2'])).toEqual({
      add: ['merger-MN-2'],
      remove: ['merger-MN-1'],
    });
  });

  it('starts over for a new token', () => {
    expect(topicChanges({ token: 'old', topics: ['all'] }, 'new', ['all'])).toEqual({ add: ['all'], remove: [] });
  });
});

describe('workerRegistration', () => {
  const originalSW = navigator.serviceWorker;

  afterEach(() => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: originalSW,
      configurable: true,
    });
  });

  const makeWorker = (initialState) => {
    const listeners = new Set();
    return {
      state: initialState,
      addEventListener: vi.fn((event, fn) => {
        if (event === 'statechange') listeners.add(fn);
      }),
      removeEventListener: vi.fn((event, fn) => {
        if (event === 'statechange') listeners.delete(fn);
      }),
      transition(nextState) {
        this.state = nextState;
        for (const fn of [...listeners]) fn();
      },
    };
  };

  const mockRegister = (registration) => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { register: vi.fn(async () => registration) },
      configurable: true,
    });
  };

  it('resolves immediately when the installing worker is already activated', async () => {
    const worker = makeWorker('activated');
    const reg = { active: null, installing: worker, waiting: null };
    mockRegister(reg);
    await expect(workerRegistration()).resolves.toBe(reg);
    expect(worker.addEventListener).not.toHaveBeenCalled();
  });

  it('rejects immediately when the installing worker is already redundant', async () => {
    const worker = makeWorker('redundant');
    mockRegister({ active: null, installing: worker, waiting: null });
    await expect(workerRegistration()).rejects.toThrow(/redundant/i);
  });

  it('rejects and cleans up listener if the worker transitions to redundant', async () => {
    const worker = makeWorker('installing');
    mockRegister({ active: null, installing: worker, waiting: null });
    const promise = workerRegistration();
    await Promise.resolve();
    worker.transition('redundant');
    await expect(promise).rejects.toThrow(/redundant/i);
    expect(worker.removeEventListener).toHaveBeenCalledTimes(1);
  });

  it('resolves and cleans up listener when the worker activates', async () => {
    const worker = makeWorker('installing');
    const reg = { active: null, installing: worker, waiting: null };
    mockRegister(reg);
    const promise = workerRegistration();
    await Promise.resolve();
    worker.transition('activated');
    await expect(promise).resolves.toBe(reg);
    expect(worker.removeEventListener).toHaveBeenCalledTimes(1);
  });
});

describe('replacing a token Google has dropped', () => {
  const originalSW = navigator.serviceWorker;
  let subscription;
  let minted;

  // The SDK's getToken(): the cached token for as long as the push subscription
  // it was made for is still there, whatever Google thinks of it.
  const sdkGetToken = async () => {
    if (!subscription) {
      minted += 1;
      subscription = { unsubscribe: vi.fn(async () => { subscription = null; return true; }) };
    }
    return `token-${minted}`;
  };
  const refusal = (errorInfo) =>
    Object.assign(new Error('refresh failed'), { code: 'messaging/token-update-failed', customData: { errorInfo } });

  beforeEach(() => {
    subscription = null;
    minted = 0;
    getToken.mockReset().mockImplementation(sdkGetToken);
    const registration = { active: {}, pushManager: { getSubscription: async () => subscription } };
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { register: async () => registration },
      configurable: true,
    });
  });

  afterEach(() => {
    Object.defineProperty(navigator, 'serviceWorker', { value: originalSW, configurable: true });
  });

  it('gets a new token by renewing the push subscription', async () => {
    const stale = await pushToken();
    await expect(rotatePushToken(stale)).resolves.toBe('token-2');
  });

  it('uses the token another tab has already put in its place', async () => {
    const stale = await pushToken();
    await rotatePushToken(stale);
    await expect(rotatePushToken(stale)).resolves.toBe('token-2');
  });

  it('starts over when Google refuses the weekly refresh', async () => {
    await pushToken();
    getToken.mockRejectedValueOnce(refusal('Requested entity was not found.'));
    await expect(pushToken()).resolves.toBe('token-2');
  });

  it('keeps the subscription when the refresh only failed to get through', async () => {
    await pushToken();
    getToken.mockRejectedValueOnce(refusal('TypeError: Failed to fetch'));
    await expect(pushToken()).rejects.toThrow('refresh failed');
    expect(subscription.unsubscribe).not.toHaveBeenCalled();
  });
});

describe('syncTopics', () => {
  beforeEach(() => localStorage.clear());

  const ok = () => vi.fn(async () => ({ ok: true }));

  it('sends the changes and records them', async () => {
    const post = ok();
    await syncTopics('t', ['all', 'merger-MN-1'], { post });
    expect(JSON.parse(post.mock.calls[0][1].body)).toEqual({ token: 't', add: ['all', 'merger-MN-1'], remove: [] });
    await syncTopics('t', ['all'], { post });
    expect(JSON.parse(post.mock.calls[1][1].body)).toEqual({ token: 't', add: [], remove: ['merger-MN-1'] });
    await syncTopics('t', ['all'], { post });
    expect(post).toHaveBeenCalledTimes(2);
  });

  it('sends a long list in batches', async () => {
    const post = ok();
    const topics = Array.from({ length: 90 }, (_, i) => `merger-MN-${String(i).padStart(5, '0')}`);
    await syncTopics('t', topics, { post });
    expect(post).toHaveBeenCalledTimes(3);
  });

  it('keeps what got through when a request fails', async () => {
    const topics = Array.from({ length: 50 }, (_, i) => `merger-MN-${String(i).padStart(5, '0')}`);
    let calls = 0;
    const post = vi.fn(async () => ({ ok: ++calls === 1, status: 503 }));
    await expect(syncTopics('t', topics, { post })).rejects.toThrow('503');
    const retry = ok();
    await syncTopics('t', topics, { post: retry });
    expect(JSON.parse(retry.mock.calls[0][1].body).add).toHaveLength(10);
  });

  it('clears synced state and attaches status 410 when the Worker rejects an unknown token', async () => {
    await syncTopics('stale', ['all'], { post: ok() });
    expect(localStorage.getItem('merger_tracker_push_topics')).toContain('stale');

    const gone = vi.fn(async () => ({ ok: false, status: 410 }));
    await expect(syncTopics('stale', ['all', 'merger-MN-1'], { post: gone })).rejects.toMatchObject({
      status: 410,
    });
    expect(localStorage.getItem('merger_tracker_push_topics')).toBeNull();
  });

  it('leaves the record of a newer token alone when an older one is refused', async () => {
    await syncTopics('fresh', ['all'], { post: ok() });
    const gone = vi.fn(async () => ({ ok: false, status: 410 }));
    await expect(syncTopics('stale', ['all'], { post: gone })).rejects.toMatchObject({ status: 410 });
    expect(JSON.parse(localStorage.getItem('merger_tracker_push_topics')).token).toBe('fresh');
  });

  it('serialises overlapping calls so an earlier multi-batch sync cannot clobber a newer one', async () => {
    let releaseFirstBatch;
    let callNum = 0;
    const post = vi.fn(async () => {
      callNum += 1;
      if (callNum === 1) {
        await new Promise((resolve) => {
          releaseFirstBatch = resolve;
        });
      }
      return { ok: true };
    });

    const firstTopics = Array.from({ length: 50 }, (_, i) => `merger-MN-${String(i).padStart(5, '0')}`);
    const first = syncTopics('t', firstTopics, { post });
    const second = syncTopics('t', ['merger-MN-00000'], { post });

    // Only the first batch of the first call should be in flight so far.
    await Promise.resolve();
    expect(post).toHaveBeenCalledTimes(1);

    releaseFirstBatch();
    await Promise.all([first, second]);

    // Final stored topic list must reflect the second (latest) sync, not the first.
    expect(JSON.parse(localStorage.getItem('merger_tracker_push_topics'))).toEqual({
      token: 't',
      topics: ['merger-MN-00000'],
    });
  });
});

describe('disablePush', () => {
  const originalSW = navigator.serviceWorker;

  beforeEach(() => {
    localStorage.clear();
    deleteToken.mockReset().mockResolvedValue(true);
  });

  afterEach(() => {
    Object.defineProperty(navigator, 'serviceWorker', { value: originalSW, configurable: true });
  });

  it('attaches the /sw.js registration before deleting the token, clears state, and unregisters', async () => {
    localStorage.setItem('merger_tracker_push', 'true');
    localStorage.setItem('merger_tracker_push_topics', JSON.stringify({ token: 't', topics: ['all'] }));
    const registration = { unregister: vi.fn(async () => true) };
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { getRegistration: vi.fn(async () => registration) },
      configurable: true,
    });

    await disablePush();

    expect(localStorage.getItem('merger_tracker_push')).toBeNull();
    expect(localStorage.getItem('merger_tracker_push_topics')).toBeNull();
    expect(deleteToken).toHaveBeenCalledTimes(1);
    expect(deleteToken.mock.calls[0][0].swRegistration).toBe(registration);
    expect(registration.unregister).toHaveBeenCalledTimes(1);
  });

  it('still supplies a swRegistration stub to deleteToken when /sw.js is already unregistered', async () => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { getRegistration: vi.fn(async () => undefined) },
      configurable: true,
    });

    await disablePush();

    expect(deleteToken).toHaveBeenCalledTimes(1);
    const stub = deleteToken.mock.calls[0][0].swRegistration;
    expect(stub).toBeDefined();
    await expect(stub.pushManager.getSubscription()).resolves.toBeNull();
  });

  it('still deletes the token when looking up the registration fails', async () => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { getRegistration: vi.fn(async () => { throw new Error('lookup failed'); }) },
      configurable: true,
    });

    await disablePush();

    expect(deleteToken).toHaveBeenCalledTimes(1);
  });
});
