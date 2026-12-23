import { test } from "node:test";
import assert from "node:assert/strict";
import worker, {
  extractAddress,
  isAllowedSender,
  authenticatedFrom,
  extractMatterIds,
} from "./index.js";

test("rejects everything when ALLOWED_SENDERS is blank/unset", () => {
  assert.equal(isAllowedSender("someone@example.com", ""), false);
  assert.equal(isAllowedSender("someone@example.com", undefined), false);
});

test("allows an exact address match", () => {
  assert.equal(
    isAllowedSender("do-not-reply@accc.gov.au", "do-not-reply@accc.gov.au"),
    true
  );
});

test("allows a domain match via @domain entries", () => {
  assert.equal(
    isAllowedSender("bulk-mailer@accc.gov.au", "@accc.gov.au"),
    true
  );
});

test("rejects senders not in the allowlist", () => {
  assert.equal(
    isAllowedSender("attacker@evil.example", "do-not-reply@accc.gov.au"),
    false
  );
});

test("rejects an empty address", () => {
  assert.equal(isAllowedSender("", "do-not-reply@accc.gov.au, @accc.gov.au"), false);
});

const ACCC = "do-not-reply@accc.gov.au";

test("extractAddress reads the address, not text that looks like one", () => {
  for (const [value, expected] of [
    [`ACCC <${ACCC}>`, ACCC],
    [ACCC, ACCC],
    ["<Do-Not-Reply@ACCC.gov.au>", ACCC],
    [`"Update <${ACCC}>" <x@evil.example>`, "x@evil.example"],
    [`"a \\" <${ACCC}>" <x@evil.example>`, "x@evil.example"],
    [`(<${ACCC}> (nested)) x@evil.example`, "x@evil.example"],
    [`${ACCC} <x@evil.example>`, "x@evil.example"],
    [`(a"b) ") ${ACCC} (" <x@evil.example>`, "x@evil.example"],
    // Ambiguous or malformed: no address at all
    [`<${ACCC}> <x@evil.example>`, ""],
    [`<${ACCC}> x@evil.example`, ""],
    [`"ACCC" <${ACCC}>, <x@evil.example>`, ""],
    [`(unclosed <${ACCC}>`, ""],
    [`(foo \\) <${ACCC}> (bar))`, ""],
    [`(foo \\) <${ACCC}> (bar)`, ""],
    ["", ""],
    [null, ""],
  ]) {
    assert.equal(extractAddress(value), expected, String(value));
  }
});

const CF_PASS = "mx.cloudflare.net; dmarc=pass header.from=accc.gov.au policy.dmarc=reject";
const headerList = (...pairs) => pairs.map(([key, value]) => ({ key, value }));
const AR = "authentication-results";

test("authenticatedFrom accepts a From: address Cloudflare's DMARC check passed", () => {
  const from = ["from", `ACCC <${ACCC}>`];
  // The form Cloudflare documents, and a full set of results
  for (const value of [
    "mx.cloudflare.net; spf=pass; dkim=pass; dmarc=pass",
    "mx.cloudflare.net; dmarc=pass header.from = accc.gov.au",
    "mx.cloudflare.net; dkim=pass header.d=gmail.mcsv.net header.s=k2; dkim=pass header.d=accc.gov.au header.s=k3; " +
      "dmarc=pass header.from=accc.gov.au policy.dmarc=reject; " +
      "spf=pass (mx.cloudflare.net: domain of bounce@mcdlv.net designates 192.0.2.1 as permitted sender) smtp.mailfrom=bounce@mcdlv.net",
  ]) {
    assert.equal(authenticatedFrom(headerList([AR, value], from)), ACCC, value);
  }
});

test("authenticatedFrom rejects anything short of that", () => {
  const from = ["from", `ACCC <${ACCC}>`];
  for (const [name, headers] of [
    ["no results", [from]],
    ["dmarc=fail", [[AR, "mx.cloudflare.net; dmarc=fail"], from]],
    ["dmarc=none, unaligned DKIM", [[AR, "mx.cloudflare.net; dkim=pass header.d=evil.example; dmarc=none"], from]],
    ["DKIM pass for a public suffix", [[AR, "mx.cloudflare.net; dkim=pass header.d=au; dmarc=none"], from]],
    ["another server's results", [[AR, "mx.evil.example; dmarc=pass"], from]],
    ["a pass the sender added below", [[AR, "mx.cloudflare.net; dmarc=none"], [AR, CF_PASS], from]],
    ["a pass below another server's", [[AR, "mx.evil.example; dmarc=none"], [AR, CF_PASS], from]],
    ["a pass inside a comment", [[AR, "mx.cloudflare.net; dmarc=none (; dmarc=pass ;)"], from]],
    ["a pass after an escaped paren inside a comment", [[AR, "mx.cloudflare.net; spf=pass (note \\); dmarc=pass; (x))"], from]],
    ["a pass after a quote inside a comment", [[AR, 'mx.cloudflare.net; spf=pass (a"b) smtp.mailfrom="); dmarc=pass; ("@evil.example; dmarc=none'], from]],
    ["a pass inside a quoted string", [[AR, 'mx.cloudflare.net; dmarc=none; spf=pass smtp.mailfrom="; dmarc=pass ;"@evil.example'], from]],
    ["two DMARC results", [[AR, "mx.cloudflare.net; dmarc=pass; dmarc=none"], from]],
    ["a pass for another domain", [[AR, "mx.cloudflare.net; dmarc=pass header.from=evil.example"], from]],
    ["a pass for another domain with spaces around =", [[AR, "mx.cloudflare.net; dmarc=pass header.from = evil.example"], from]],
    ["a quoted header.from value", [[AR, 'mx.cloudflare.net; dmarc=pass header.from="evil.example"'], from]],
    ["duplicate header.from properties", [[AR, "mx.cloudflare.net; dmarc=pass header.from=accc.gov.au header.from=evil.example"], from]],
    ["two From: headers", [[AR, CF_PASS], ["from", "x@evil.example"], from]],
  ]) {
    assert.equal(authenticatedFrom(headerList(...headers)), "", name);
  }
});

// Runs the handler over a real raw message, returning the dispatch payloads.
async function deliver(envelopeFrom, headers) {
  const dispatched = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    dispatched.push(JSON.parse(init.body));
    return new Response(null, { status: 204 });
  };
  const lines = headers.map(([key, value]) => `${key}: ${value}`);
  const raw = [...lines, "Subject: Update", "", "Updates to MN-12345"].join("\r\n");
  try {
    await worker.email(
      {
        from: envelopeFrom,
        headers: new Headers([...headers, ["subject", "Update"]].map(([k, v]) => [k, v.replace(/\r\n/g, "")])),
        raw: new Response(raw).body,
      },
      { GITHUB_REPO: "o/r", GITHUB_TOKEN: "tok", ALLOWED_SENDERS: ACCC }
    );
  } finally {
    globalThis.fetch = origFetch;
  }
  return dispatched;
}

test("email handler dispatches an ACCC email sent through its bulk mailer", async () => {
  const dispatched = await deliver("bounce-mc.us10_1@mail36.usw2001.mcdlv.net", [
    // Folded, as it arrives
    ["Authentication-Results", CF_PASS.replace("; ", ";\r\n\t")],
    ["Authentication-Results", "relay.example; dmarc=none"],
    ["From", `ACCC <${ACCC}>`],
  ]);
  assert.equal(dispatched.length, 1);
  assert.equal(dispatched[0].event_type, "new_merger_detected");
  assert.equal(dispatched[0].client_payload.matter_ids, "MN-12345");
});

test("email handler ignores spoofed senders", async () => {
  const evilPass = "mx.cloudflare.net; dmarc=pass header.from=evil.example; spf=fail";
  for (const [name, envelope, headers] of [
    ["display name", "x@evil.example", [["Authentication-Results", evilPass], ["From", `"<${ACCC}>" <x@evil.example>`]]],
    // DMARC passes for the attacker's own From:, whatever the envelope claims
    ["envelope", ACCC, [["Authentication-Results", evilPass], ["From", "x@evil.example"]]],
    ["added results", "x@evil.example", [
      ["Authentication-Results", "mx.cloudflare.net; dmarc=none"],
      ["Authentication-Results", CF_PASS],
      ["From", ACCC],
    ]],
  ]) {
    assert.equal((await deliver(envelope, headers)).length, 0, name);
  }
});

test("extractMatterIds finds the ID from a real ACCC update email body", () => {
  const body = `
You have subscribed to receive email alerts when there's an update to
Acclime Corporate Services Australia – Polar 993 Group - WA-45025 in the
register.

Acclime Corporate Services Australia – Polar 993 Group
Acclime Corporate Services Australia Pty Ltd (Acclime), an indirect wholly
owned subsidiary of Acclime Holdings HK Limited and of Achronite Bidco Ltd,
proposes to acquire 100% of the shares in Polar 993 Limited.
`;
  assert.deepEqual(extractMatterIds(body), ["WA-45025"]);
});

test("extractMatterIds dedupes and preserves first-seen order across multiple matters", () => {
  const body = "Updates to MN-30022 and WA-05037, and again MN-30022 below.";
  assert.deepEqual(extractMatterIds(body), ["MN-30022", "WA-05037"]);
});

test("extractMatterIds returns an empty array when nothing matches", () => {
  assert.deepEqual(extractMatterIds("No matter references in this text."), []);
  assert.deepEqual(extractMatterIds(""), []);
  assert.deepEqual(extractMatterIds(undefined), []);
});

test("extractMatterIds ignores tokens embedded in tracking URLs", () => {
  const body =
    "https://accc.us10.list-manage.com/track/click?u=2d4af35bb8&id=fee568f528&e=471668ed0b";
  assert.deepEqual(extractMatterIds(body), []);
});
