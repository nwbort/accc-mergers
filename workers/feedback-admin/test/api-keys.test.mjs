import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';

import {
  KEY_PREFIX,
  checkLabel,
  createSql,
  generateKey,
  hashKey,
  keyHint,
  parseArgs,
  revokeSql,
  run,
  usageSql,
} from '../scripts/api-keys.mjs';

test('keys are prefixed, long and unique', () => {
  const a = generateKey();
  const b = generateKey();
  assert.ok(a.startsWith(KEY_PREFIX));
  assert.equal(a.length, KEY_PREFIX.length + 40);
  assert.notEqual(a, b);
});

test('the stored hash is the hex SHA-256 the Pages Function computes', () => {
  const key = 'mfyi_live_abc';
  assert.equal(hashKey(key), createHash('sha256').update(key).digest('hex'));
});

test('the hint is the prefix plus six characters, never the whole key', () => {
  const key = generateKey();
  assert.equal(keyHint(key), key.slice(0, KEY_PREFIX.length + 6));
});

test('create stores the hash and hint, never the key', () => {
  const key = generateKey();
  const sql = createSql('smith-legal', key);
  assert.ok(sql.includes(hashKey(key)));
  assert.ok(sql.includes(keyHint(key)));
  assert.ok(!sql.includes(key));
});

test('labels that could break out of the SQL are refused', () => {
  for (const bad of ["x'; DROP TABLE api_keys; --", 'Smith', '', '-x', 'a b', undefined]) {
    assert.throws(() => checkLabel(bad));
  }
  assert.equal(checkLabel('smith-legal-2'), 'smith-legal-2');
});

test('revoke targets one key only with a well-formed hint', () => {
  assert.match(revokeSql('smith-legal'), /label = 'smith-legal' AND revoked_at IS NULL RETURNING key_hint$/);
  assert.match(revokeSql('smith-legal', 'mfyi_live_3f9a1c'), /key_hint = 'mfyi_live_3f9a1c' RETURNING key_hint$/);
  assert.throws(() => revokeSql('smith-legal', "mfyi_live_3f9a1c' OR 1=1 --"));
  assert.throws(() => revokeSql('smith-legal', ''));
});

test('usage takes only a sane number of days', () => {
  assert.match(usageSql(30), /-30 days/);
  assert.throws(() => usageSql('30; DROP TABLE api_usage'));
  assert.throws(() => usageSql(0));
});

test('parseArgs accepts both --flag value and --flag=value and rejects malformed flags', () => {
  assert.deepEqual(parseArgs(['revoke', 'smith-legal', '--key', 'mfyi_live_3f9a1c']), {
    command: 'revoke',
    label: 'smith-legal',
    local: false,
    all: false,
    key: 'mfyi_live_3f9a1c',
    days: undefined,
  });
  assert.deepEqual(parseArgs(['revoke', 'smith-legal', '--key=mfyi_live_3f9a1c', '--local']), {
    command: 'revoke',
    label: 'smith-legal',
    local: true,
    all: false,
    key: 'mfyi_live_3f9a1c',
    days: undefined,
  });
  assert.deepEqual(parseArgs(['usage', '--days=90']), {
    command: 'usage',
    label: undefined,
    local: false,
    all: false,
    key: undefined,
    days: '90',
  });

  // Malformed flags must throw rather than silently revoking every key.
  assert.throws(() => parseArgs(['revoke', 'smith-legal', '--key']));
  assert.throws(() => parseArgs(['revoke', 'smith-legal', '--key=']));
  assert.throws(() => parseArgs(['revoke', 'smith-legal', '--key', '--local']));
  assert.throws(() => parseArgs(['revoke', 'smith-legal', '--keys', 'mfyi_live_3f9a1c']));
  assert.throws(() => parseArgs(['usage', '--days']));
  assert.throws(() => parseArgs(['list', '--key', 'mfyi_live_3f9a1c']));
});

test('revoking every key has to be asked for', () => {
  // What the script receives when npm swallows `--key <hint>` for want of a `--`.
  assert.throws(() => parseArgs(['revoke', 'smith-legal']), /--key <hint>.*--all/);
  assert.throws(() => parseArgs(['revoke', 'smith-legal', '--all', '--key', 'mfyi_live_3f9a1c']));
  assert.throws(() => parseArgs(['list', '--all']));
  const { label, all, key } = parseArgs(['revoke', 'smith-legal', '--all']);
  assert.deepEqual({ label, all, key }, { label: 'smith-legal', all: true, key: undefined });
});

test('stray arguments and repeated flags are refused, not ignored', () => {
  assert.throws(() => parseArgs(['usage', '90']), /Unexpected argument/);
  assert.throws(() => parseArgs(['list', 'smith-legal']), /Unexpected argument/);
  assert.throws(() => parseArgs(['create', 'smith', 'legal']), /Unexpected argument/);
  assert.throws(
    () => parseArgs(['revoke', 'smith-legal', '--key', 'mfyi_live_3f9a1c', '--key', 'mfyi_live_aaaaaa']),
    /more than once/,
  );
  assert.equal(parseArgs([]).command, undefined);
});

function runWithFakeD1(argv, results = []) {
  const logs = [];
  const tables = [];
  const errors = [];
  const calls = [];
  const ok = run(argv, {
    execD1: (sql, opts) => {
      calls.push({ sql, ...opts });
      return { results };
    },
    log: (msg) => logs.push(msg),
    table: (rows) => tables.push(rows),
    error: (msg) => errors.push(msg),
    makeKey: () => 'mfyi_live_123456' + '0'.repeat(34),
  });
  return { ok, logs, tables, errors, calls };
}

test('create states whether the key was created in production or local', () => {
  const prod = runWithFakeD1(['create', 'smith-legal']);
  assert.equal(prod.ok, true);
  assert.equal(prod.calls[0].local, false);
  const prodOutput = prod.logs.join('\n');
  assert.match(prodOutput, /API key for smith-legal, created in the production database/);
  assert.match(prodOutput, /^ {2}mfyi_live_1234560{34}$/m);
  assert.match(prodOutput, /https:\/\/mergers\.fyi\/data\/api\/v1\/mergers/);

  const local = runWithFakeD1(['create', 'smith-legal', '--local']);
  assert.equal(local.ok, true);
  assert.equal(local.calls[0].local, true);
  const localOutput = local.logs.join('\n');
  assert.match(localOutput, /API key for smith-legal, created in the local database/);
  assert.match(localOutput, /^ {2}mfyi_live_1234560{34}$/m);
  // The live site can't see a local key, so nothing should say to send it out.
  assert.match(localOutput, /will not work on mergers\.fyi/);
  assert.doesNotMatch(localOutput, /Send it to the client|curl/);
});

test('revoke states which database was updated, whether keys matched or not', () => {
  const revokedProd = runWithFakeD1(['revoke', 'smith-legal', '--key', 'mfyi_live_3f9a1c'], [
    { key_hint: 'mfyi_live_3f9a1c' },
  ]);
  assert.equal(revokedProd.calls[0].local, false);
  assert.match(revokedProd.logs[0], /Revoked mfyi_live_3f9a1c for smith-legal in the production database\./);

  const missedLocal = runWithFakeD1(['revoke', 'smith-legal', '--all', '--local'], []);
  assert.equal(missedLocal.calls[0].local, true);
  assert.match(missedLocal.logs[0], /No active key for smith-legal in the local database\./);
});

test('list and usage state which database they read, whether empty or populated', () => {
  const emptyListProd = runWithFakeD1(['list'], []);
  assert.match(emptyListProd.logs[0], /No API keys yet in the production database\./);
  assert.equal(emptyListProd.tables.length, 0);

  const rows = [{ label: 'smith-legal', key_hint: 'mfyi_live_3f9a1c' }];
  const listLocal = runWithFakeD1(['list', '--local'], rows);
  assert.match(listLocal.logs[0], /API keys in the local database:/);
  assert.deepEqual(listLocal.tables, [rows]);

  const emptyUsageLocal = runWithFakeD1(['usage', '--local'], []);
  assert.match(emptyUsageLocal.logs[0], /No API requests in that period in the local database\./);

  const usageRows = [{ label: 'smith-legal', day: '2026-12-22', count: 5 }];
  const usageProd = runWithFakeD1(['usage', '--days', '1'], usageRows);
  assert.match(usageProd.logs[0], /API usage for the last 1 day in the production database:/);
  assert.deepEqual(usageProd.tables, [usageRows]);
});

test('unknown command prints usage and signals failure without calling D1', () => {
  const res = runWithFakeD1([]);
  assert.equal(res.ok, false);
  assert.equal(res.calls.length, 0);
  assert.match(res.errors[0], /^Usage: api-keys\.mjs/);
});
