import { act, render, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TrackingProvider, useTracking } from '../TrackingContext';
import { PushProvider } from '../PushContext';
import * as webPush from '../../push/webPush';

vi.mock('../../push/webPush', () => ({
  disablePush: vi.fn(async () => {}),
  enablePush: vi.fn(),
  needsHomeScreen: vi.fn(() => false),
  pushConfigured: vi.fn(() => true),
  pushEnabled: vi.fn(),
  pushPermission: vi.fn(),
  pushSupported: vi.fn(() => true),
  pushToken: vi.fn(async () => 'token'),
  rotatePushToken: vi.fn(async () => 'fresh-token'),
  syncTopics: vi.fn(async () => {}),
}));

const mount = () =>
  render(
    <TrackingProvider>
      <PushProvider>
        <div />
      </PushProvider>
    </TrackingProvider>,
  );

const wrapper = ({ children }) => (
  <TrackingProvider>
    <PushProvider>{children}</PushProvider>
  </TrackingProvider>
);

// A visit with notifications on and a token Google refuses, as far as the
// token being in hand; the first topic sync is a second away.
const mountWithStaleToken = async () => {
  vi.useFakeTimers();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  webPush.pushEnabled.mockReturnValue(true);
  webPush.pushPermission.mockReturnValue('granted');
  webPush.pushToken.mockResolvedValue('stale-token');
  webPush.syncTopics.mockImplementation(async (token) => {
    if (token === 'stale-token') throw Object.assign(new Error('Topic sync failed: HTTP 410'), { status: 410 });
  });
  const { result } = renderHook(() => useTracking(), { wrapper });
  await act(async () => {});
  return result;
};

// There's no "turn off" on the site: blocking notifications in the browser is
// how, and the next visit deletes the token so Google drops its topics.
describe('PushProvider', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    globalThis.fetch = vi.fn(async () => ({ ok: false, json: async () => null }));
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('deletes the token of a browser that had notifications on and now blocks them', () => {
    webPush.pushEnabled.mockReturnValue(true);
    webPush.pushPermission.mockReturnValue('denied');
    mount();
    expect(webPush.disablePush).toHaveBeenCalledTimes(1);
  });

  it('leaves a browser alone that still allows them, or never had them on', () => {
    webPush.pushEnabled.mockReturnValue(true);
    webPush.pushPermission.mockReturnValue('granted');
    mount();
    webPush.pushEnabled.mockReturnValue(false);
    webPush.pushPermission.mockReturnValue('denied');
    mount();
    expect(webPush.disablePush).not.toHaveBeenCalled();
  });

  it('rotates the token and resyncs when syncTopics gets HTTP 410', async () => {
    vi.useFakeTimers();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    webPush.pushEnabled.mockReturnValue(true);
    webPush.pushPermission.mockReturnValue('granted');
    webPush.pushToken.mockResolvedValue('stale-token');
    webPush.rotatePushToken.mockResolvedValue('fresh-token');
    const gone = Object.assign(new Error('Topic sync failed: HTTP 410'), { status: 410 });
    webPush.syncTopics.mockRejectedValueOnce(gone).mockResolvedValueOnce(undefined);

    mount();
    await act(async () => {
      await Promise.resolve();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(webPush.rotatePushToken).toHaveBeenCalledExactlyOnceWith('stale-token');

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(webPush.syncTopics).toHaveBeenCalledTimes(2);
    expect(webPush.syncTopics.mock.calls[0][0]).toBe('stale-token');
    expect(webPush.syncTopics.mock.calls[1][0]).toBe('fresh-token');
  });

  it('does not loop token rotation if the fresh token also fails with HTTP 410', async () => {
    vi.useFakeTimers();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    webPush.pushEnabled.mockReturnValue(true);
    webPush.pushPermission.mockReturnValue('granted');
    webPush.pushToken.mockResolvedValue('stale-token');
    webPush.rotatePushToken.mockResolvedValue('still-rejected-token');
    const gone = Object.assign(new Error('Topic sync failed: HTTP 410'), { status: 410 });
    webPush.syncTopics.mockRejectedValue(gone);

    mount();
    await act(async () => {
      await Promise.resolve();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(webPush.rotatePushToken).toHaveBeenCalledTimes(1);
    expect(webPush.syncTopics).toHaveBeenCalledTimes(2);
  });

  it('keeps the fresh token when the follow list changes while it is being fetched', async () => {
    let finishRotation;
    webPush.rotatePushToken.mockReturnValue(new Promise((resolve) => { finishRotation = resolve; }));
    const tracking = await mountWithStaleToken();
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(webPush.rotatePushToken).toHaveBeenCalledTimes(1);

    act(() => tracking.current.trackMerger('MN-01016'));
    await act(async () => finishRotation('fresh-token'));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(webPush.syncTopics).toHaveBeenLastCalledWith('fresh-token', ['all', 'merger-MN-01016']);
  });

  it('tries again on the next change when replacing the token failed', async () => {
    webPush.rotatePushToken.mockRejectedValueOnce(new Error('offline')).mockResolvedValue('fresh-token');
    const tracking = await mountWithStaleToken();
    await act(() => vi.advanceTimersByTimeAsync(1000));
    act(() => tracking.current.trackMerger('MN-01016'));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(webPush.rotatePushToken).toHaveBeenCalledTimes(2);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(webPush.syncTopics).toHaveBeenLastCalledWith('fresh-token', ['all', 'merger-MN-01016']);
  });
});
