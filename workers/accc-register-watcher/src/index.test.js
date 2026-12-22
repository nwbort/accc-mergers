import { test } from "node:test";
import assert from "node:assert/strict";
import worker, {
  extractAddress,
  isAllowedSender,
  isHeaderFromAuthenticated,
  extractMatterIds,
} from "./index.js";

test("rejects everything when ALLOWED_SENDERS is blank/unset", () => {
  assert.equal(isAllowedSender(["someone@example.com"], ""), false);
  assert.equal(isAllowedSender(["someone@example.com"], undefined), false);
});

test("allows an exact address match", () => {
  assert.equal(
    isAllowedSender(
      ["do-not-reply@accc.gov.au"],
      "do-not-reply@accc.gov.au"
    ),
    true
  );
});

test("allows a domain match via @domain entries", () => {
  assert.equal(
    isAllowedSender(["bulk-mailer@accc.gov.au"], "@accc.gov.au"),
    true
  );
});

test("rejects senders not in the allowlist", () => {
  assert.equal(
    isAllowedSender(["attacker@evil.example"], "do-not-reply@accc.gov.au"),
    false
  );
});

test("matches if any candidate (envelope or header from) is allowed", () => {
  assert.equal(
    isAllowedSender(
      ["bulk-mailer@example.com", "do-not-reply@accc.gov.au"],
      "do-not-reply@accc.gov.au"
    ),
    true
  );
});

test("extractAddress ignores angle-bracketed addresses inside quoted display names", () => {
  assert.equal(
    extractAddress('"Update <do-not-reply@accc.gov.au>" <sender@attacker.example>'),
    "sender@attacker.example"
  );
  assert.equal(
    extractAddress('ACCC <do-not-reply@accc.gov.au>'),
    "do-not-reply@accc.gov.au"
  );
  assert.equal(
    extractAddress("do-not-reply@accc.gov.au"),
    "do-not-reply@accc.gov.au"
  );
  assert.equal(
    extractAddress('"ACCC" <do-not-reply@accc.gov.au>, <other@attacker.example>'),
    ""
  );
});

test("isHeaderFromAuthenticated checks DMARC/DKIM alignment and rejects dmarc=fail", () => {
  assert.equal(
    isHeaderFromAuthenticated(
      "mx.cloudflare.net; spf=pass; dkim=pass header.d=accc.gov.au; dmarc=pass",
      "do-not-reply@accc.gov.au"
    ),
    true
  );
  assert.equal(
    isHeaderFromAuthenticated(
      "mx.cloudflare.net; spf=pass; dkim=pass header.d=attacker.example; dmarc=fail",
      "do-not-reply@accc.gov.au"
    ),
    false
  );
  assert.equal(
    isHeaderFromAuthenticated(
      "mx.cloudflare.net; dmarc=fail, forged.example; dmarc=pass",
      "do-not-reply@accc.gov.au"
    ),
    false
  );
  assert.equal(
    isHeaderFromAuthenticated("", "do-not-reply@accc.gov.au"),
    false
  );
});

test("email handler rejects display-name spoof and unauthenticated header From", async () => {
  let dispatched = 0;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    dispatched += 1;
    return new Response(null, { status: 204 });
  };

  try {
    const env = {
      GITHUB_REPO: "nwbort/accc-mergers",
      GITHUB_TOKEN: "tok",
      ALLOWED_SENDERS: "do-not-reply@accc.gov.au",
    };

    const makeMessage = (envelopeFrom, headers) => ({
      from: envelopeFrom,
      headers: new Headers(headers),
      raw: new TextEncoder().encode("Subject: Test\r\n\r\nMN-12345"),
    });

    // Display-name spoofing with attacker's own DMARC-passing domain
    await worker.email(
      makeMessage("sender@attacker.example", {
        from: '"Update <do-not-reply@accc.gov.au>" <sender@attacker.example>',
        "authentication-results": "mx.cloudflare.net; dmarc=pass; dkim=pass header.d=attacker.example",
      }),
      env
    );
    assert.equal(dispatched, 0);

    // Spoofed From: header with failed DMARC
    await worker.email(
      makeMessage("bounce@attacker.example", {
        from: "ACCC <do-not-reply@accc.gov.au>",
        "authentication-results": "mx.cloudflare.net; dmarc=fail",
      }),
      env
    );
    assert.equal(dispatched, 0);

    // Legitimate bulk-mail sender with DMARC pass on From: do-not-reply@accc.gov.au
    await worker.email(
      makeMessage("bounce-123@mail.us10.mcsignup.com", {
        from: "ACCC <do-not-reply@accc.gov.au>",
        "authentication-results": "mx.cloudflare.net; dkim=pass header.d=accc.gov.au; dmarc=pass",
      }),
      env
    );
    assert.equal(dispatched, 1);
  } finally {
    globalThis.fetch = origFetch;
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
