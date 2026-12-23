import { act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TrackingProvider } from '../TrackingContext';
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

// There's no "turn off" on the site: blocking notifications in the browser is
// how, and the next visit deletes the token so Google drops its topics.
describe('PushProvider', () => {
  beforeEach(() => {
    vi.clearAllMocks();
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
    expect(webPush.rotatePushToken).toHaveBeenCalledTimes(1);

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
});
