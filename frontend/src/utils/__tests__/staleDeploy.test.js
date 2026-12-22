import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  installStaleDeployReload,
  nextReload,
  RELOAD_DELAYS_MS,
  STREAK_RESET_MS,
  withoutReload,
} from '../staleDeploy';

describe('nextReload', () => {
  it('reloads at once the first time', () => {
    expect(nextReload(1_000_000, null)).toEqual({
      delay: 0,
      streak: { startedAt: 1_000_000, count: 1 },
    });
  });

  it('backs off on each reload in a streak', () => {
    const now = 1_000_000;
    let streak = null;
    const delays = [];
    for (;;) {
      const next = nextReload(now, streak);
      if (!next) break;
      delays.push(next.delay);
      streak = next.streak;
    }
    expect(delays).toEqual(RELOAD_DELAYS_MS);
  });

  it('gives up once every reload in the streak is spent', () => {
    expect(nextReload(1_000_000, { startedAt: 999_000, count: RELOAD_DELAYS_MS.length })).toBeNull();
  });

  it('starts a fresh streak once the old one is stale', () => {
    const now = 1_000_000;
    const old = { startedAt: now - STREAK_RESET_MS, count: RELOAD_DELAYS_MS.length };
    expect(nextReload(now, old)).toEqual({ delay: 0, streak: { startedAt: now, count: 1 } });
  });
});

describe('installStaleDeployReload', () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  function page() {
    const target = new EventTarget();
    const reload = vi.fn();
    target.location = { reload };
    target.setTimeout = (fn, ms) => setTimeout(fn, ms);
    installStaleDeployReload(target);
    const fail = () => {
      const event = new Event('vite:preloadError', { cancelable: true });
      target.dispatchEvent(event);
      return event;
    };
    return { reload, fail };
  }

  it('reloads once per page load, however many chunks fail', () => {
    const { reload, fail } = page();
    expect(fail().defaultPrevented).toBe(true);
    expect(fail().defaultPrevented).toBe(true);
    vi.runAllTimers();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('leaves a background load that fails to reject, then reloads as before', async () => {
    const { reload, fail } = page();
    await expect(
      withoutReload(async () => {
        expect(fail().defaultPrevented).toBe(false);
        throw new Error('gone');
      }),
    ).rejects.toThrow('gone');
    vi.runAllTimers();
    expect(reload).not.toHaveBeenCalled();

    expect(fail().defaultPrevented).toBe(true);
    vi.runAllTimers();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('reloads during a background load once the reader is waiting on a chunk', async () => {
    const { reload, fail } = page();
    let waiting = false;
    await withoutReload(async () => {
      expect(fail().defaultPrevented).toBe(false);
      waiting = true; // clicked
      expect(fail().defaultPrevented).toBe(true);
    }, () => waiting);
    vi.runAllTimers();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('backs off across reloads, then lets the failure through', () => {
    for (const delay of RELOAD_DELAYS_MS) {
      const { reload, fail } = page(); // each reload is a fresh page load
      expect(fail().defaultPrevented).toBe(true);
      if (delay > 0) {
        vi.advanceTimersByTime(delay - 1);
        expect(reload).not.toHaveBeenCalled();
      }
      vi.advanceTimersByTime(1);
      expect(reload).toHaveBeenCalledTimes(1);
    }
    const { reload, fail } = page();
    expect(fail().defaultPrevented).toBe(false);
    vi.runAllTimers();
    expect(reload).not.toHaveBeenCalled();
  });
});
