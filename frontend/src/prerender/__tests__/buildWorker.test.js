// @vitest-environment node
import { describe, it, expect } from 'vitest';
import { startJob } from '../../../buildWorker.js';

// What the jobs produce is covered by the build itself (frontend-test.yml
// builds the site). These hold the part a good build never exercises: a job
// that fails has to say so, since a build that waits on it for ever hangs the
// deploy.
describe('startJob', () => {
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
});
