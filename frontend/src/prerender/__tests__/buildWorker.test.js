// @vitest-environment node
import { Worker } from 'node:worker_threads';
import { afterEach, describe, it, expect, vi } from 'vitest';
import { startJob } from '../../../buildWorker.js';

// What the jobs produce is covered by the build itself (frontend-test.yml
// builds the site). These hold the part a good build never exercises: a job
// that fails has to say so, since a build that waits on it for ever hangs the
// deploy.
describe('startJob', () => {
  afterEach(() => vi.restoreAllMocks());

  it('rejects when the job throws', async () => {
    const job = startJob('renderComponents', { root: '/does/not/exist', dataDir: '/does/not/exist' });
    await expect(job.result()).rejects.toThrow();
  });

  it('rejects rather than hanging when the thread ends without an answer', async () => {
    await expect(startJob('noSuchJob').result()).rejects.toThrow(/thread exited/);
  });

  it('can be cancelled without raising an unhandled rejection', async () => {
    const job = startJob('buildServiceWorker');
    job.cancel();
    await expect(job.result()).rejects.toThrow(/thread exited/);
  });

  // A referenced thread keeps the build's process alive, so one that has
  // answered but left something open would hang it.
  it('holds the process open for a job only until it is over', async () => {
    const ref = vi.spyOn(Worker.prototype, 'ref');
    const unref = vi.spyOn(Worker.prototype, 'unref');
    const job = startJob('noSuchJob');
    await expect(job.result()).rejects.toThrow(/thread exited/);
    expect(ref).toHaveBeenCalledTimes(1);
    expect(unref.mock.invocationCallOrder.at(-1)).toBeGreaterThan(ref.mock.invocationCallOrder[0]);

    await expect(job.result()).rejects.toThrow(/thread exited/);
    expect(ref).toHaveBeenCalledTimes(1);
  });
});
