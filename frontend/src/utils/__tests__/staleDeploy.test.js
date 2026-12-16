import { describe, expect, it, vi } from 'vitest';
import { installStaleDeployReload, RETRY_WINDOW_MS, shouldReload } from '../staleDeploy';

describe('shouldReload', () => {
  it('reloads the first time', () => {
    expect(shouldReload(1_000_000, 0)).toBe(true);
  });
  it('does not reload again straight after a reload', () => {
    expect(shouldReload(1_000_000, 1_000_000 - RETRY_WINDOW_MS + 1)).toBe(false);
  });
  it('reloads again once the window has passed', () => {
    expect(shouldReload(1_000_000, 1_000_000 - RETRY_WINDOW_MS)).toBe(true);
  });
});

describe('installStaleDeployReload', () => {
  it('reloads once on a failed chunk import, then lets the next failure through', () => {
    sessionStorage.clear();
    const target = new EventTarget();
    const reload = vi.fn();
    target.location = { reload };
    installStaleDeployReload(target);

    const first = new Event('vite:preloadError', { cancelable: true });
    target.dispatchEvent(first);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(first.defaultPrevented).toBe(true);

    const second = new Event('vite:preloadError', { cancelable: true });
    target.dispatchEvent(second);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(second.defaultPrevented).toBe(false);
  });
});
