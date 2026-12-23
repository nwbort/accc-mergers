// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const readJson = (relative) => JSON.parse(fs.readFileSync(fileURLToPath(new URL(relative, import.meta.url)), 'utf8'));

describe('Firebase direct subpackages', () => {
  it('pins exact @firebase/app and @firebase/messaging versions without the umbrella package', () => {
    const pkg = readJson('../../../package.json');
    expect(pkg.dependencies).not.toHaveProperty('firebase');
    expect(pkg.dependencies['@firebase/app']).toMatch(/^\d+\.\d+\.\d+$/);
    expect(pkg.dependencies['@firebase/messaging']).toMatch(/^\d+\.\d+\.\d+$/);
  });

  it('resolves a single copy of every @firebase/* package in package-lock.json', () => {
    const lock = readJson('../../../package-lock.json');
    const paths = Object.keys(lock.packages);

    expect(paths).not.toContain('node_modules/firebase');

    const copiesByName = new Map();
    for (const pkgPath of paths) {
      const match = pkgPath.match(/(?:^|\/)node_modules\/(@firebase\/[^/]+)$/);
      if (!match) continue;
      const list = copiesByName.get(match[1]) || [];
      list.push(pkgPath);
      copiesByName.set(match[1], list);
    }

    expect(copiesByName.get('@firebase/app')).toEqual(['node_modules/@firebase/app']);
    expect(copiesByName.get('@firebase/messaging')).toEqual(['node_modules/@firebase/messaging']);
    for (const [name, copies] of copiesByName) {
      expect(copies, `${name} should not be duplicated`).toEqual([`node_modules/${name}`]);
    }
  });

  it('wires @firebase/messaging and @firebase/installations onto the single @firebase/app registry', async () => {
    const [appSdk, messagingSdk] = await Promise.all([
      import('@firebase/app'),
      import('@firebase/messaging'),
    ]);

    expect(typeof appSdk.getApps).toBe('function');
    expect(typeof appSdk.initializeApp).toBe('function');
    expect(typeof messagingSdk.getMessaging).toBe('function');
    expect(typeof messagingSdk.getToken).toBe('function');
    expect(typeof messagingSdk.deleteToken).toBe('function');

    // If @firebase/messaging and @firebase/app resolved to different copies of
    // @firebase/app, component registration would land in the other copy's map.
    expect(appSdk._components.has('messaging')).toBe(true);
    expect(appSdk._components.has('installations')).toBe(true);
  });

  // disablePush() sets messaging.swRegistration, an undocumented SDK field, to
  // stop deleteToken() registering a worker this site doesn't have. Run against
  // the real SDK, so an upgrade that renames the field fails here. There is no
  // IndexedDB in this environment, so both calls reject further on.
  it('deleteToken() registers its own worker only when messaging.swRegistration is unset', async () => {
    const { deleteToken } = await import('@firebase/messaging');
    const register = vi.fn(async () => {
      throw new Error('404');
    });
    vi.stubGlobal('navigator', { serviceWorker: { register } });
    try {
      await expect(deleteToken({ firebaseDependencies: {} })).rejects.toThrow(/failed-service-worker-registration/);
      expect(register).toHaveBeenCalledTimes(1);
      expect(register.mock.calls[0][0]).toBe('/firebase-messaging-sw.js');

      register.mockClear();
      await deleteToken({ firebaseDependencies: {}, swRegistration: {} }).catch(() => {});
      expect(register).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
