/**
 * Cloudflare Email Worker — ACCC register update watcher
 *
 * Bound (via Cloudflare Email Routing, see ../README.md) to a dedicated
 * inbox address subscribed to the ACCC's merger register update mailing
 * list. Every email received fires a `repository_dispatch` event so the
 * "Merger Pipeline" GitHub Actions workflow (.github/workflows/pipeline.yml)
 * runs immediately, instead of waiting for its next scheduled run.
 *
 * Required Worker secrets (set via `wrangler secret put`):
 *   GITHUB_TOKEN  — fine-grained PAT scoped to this repo only, with
 *                   "Contents: Read and write" permission (required by the
 *                   /dispatches endpoint).
 *
 * Required Worker vars (wrangler.toml):
 *   GITHUB_REPO      — "owner/repo" to dispatch to
 *   ALLOWED_SENDERS  — comma-separated allowlist of sender addresses/domains
 *                      for the ACCC mailing list (blank/unset = reject all
 *                      senders, logging a warning), checked against the
 *                      DMARC-authenticated From: address
 */

import PostalMime from "postal-mime";

const DISPATCH_EVENT_TYPE = "new_merger_detected";

// Matter IDs on the ACCC register look like "MN-12345" or "WA-12345" (see
// scripts/scrape/scrape.py's matter_number handling) - two letters, a dash, five
// digits. Kept as a loose pattern rather than a hardcoded MN|WA prefix list
// since the register has used other two-letter prefixes historically.
const MATTER_ID_RE = /\b[A-Z]{2}-\d{5}\b/g;

// The authserv-id Email Routing puts on the Authentication-Results it adds.
const AUTHSERV_ID = "mx.cloudflare.net";

// Drops RFC 5322 quoted strings and (nested) comments in a single left-to-right
// pass so quotes inside comments, parens inside quotes, and backslash escapes
// inside either can't desynchronise the parser. Returns "" (fail closed) on
// unbalanced quotes or parentheses.
function stripQuotedAndComments(value) {
  const input = String(value || "");
  let out = "";
  let inQuotes = false;
  let commentDepth = 0;

  for (let i = 0; i < input.length; i++) {
    const ch = input[i];
    if (inQuotes) {
      if (ch === "\\") {
        if (i + 1 >= input.length) return "";
        i += 1;
      } else if (ch === '"') {
        inQuotes = false;
        out += " ";
      }
      continue;
    }
    if (commentDepth > 0) {
      if (ch === "\\") {
        if (i + 1 >= input.length) return "";
        i += 1;
      } else if (ch === "(") {
        commentDepth += 1;
      } else if (ch === ")") {
        commentDepth -= 1;
        if (commentDepth === 0) out += " ";
      }
      continue;
    }
    if (ch === '"') {
      inQuotes = true;
    } else if (ch === "(") {
      commentDepth = 1;
    } else if (ch === ")") {
      return "";
    } else {
      out += ch;
    }
  }

  if (inQuotes || commentDepth !== 0) return "";
  return out.trim();
}

// Pulls the address out of a From: value, either a bare "user@domain" or a
// display-name form like "ACCC <user@domain>". Anything else (several
// addresses, a second <...>, trailing text) returns "" rather than a guess.
export function extractAddress(value) {
  const match = stripQuotedAndComments(value).match(
    /^(?:[^<>,;:()"]*<([^\s<>@,;:()"]+@[^\s<>@,;:()"]+)>|([^\s<>@,;:()"]+@[^\s<>@,;:()"]+))$/
  );
  return match ? (match[1] || match[2]).toLowerCase() : "";
}

// The From: address of a parsed email if Email Routing's DMARC check passed
// for it, else "". `headers` is postal-mime's ordered [{ key, value }] list.
//
// Only the first Authentication-Results field counts: Email Routing prepends
// its own, and any later one came with the message, so the sender may have
// written it. message.headers.get() can't be used for this, since it joins the
// repeated fields into one string. See
// https://developers.cloudflare.com/email-service/api/route-emails/email-handler/#authentication-results
//
// DMARC is the only result used because it is the only one tied to the From:
// address: an SPF or DKIM pass can be for the sender's own, unrelated domain.
export function authenticatedFrom(headers) {
  const fromHeaders = headers.filter((h) => h.key === "from");
  if (fromHeaders.length !== 1) return "";
  const address = extractAddress(fromHeaders[0].value);
  if (!address) return "";

  const results = headers.find((h) => h.key === "authentication-results");
  const [authservId, ...methods] = stripQuotedAndComments(results?.value)
    .toLowerCase()
    .split(";")
    .map((part) => part.trim());
  if (authservId.split(/\s+/)[0] !== AUTHSERV_ID) return "";

  const dmarc = methods.filter((method) => /^dmarc\s*=/.test(method));
  if (dmarc.length !== 1 || !/^dmarc\s*=\s*pass(?:\s|$)/.test(dmarc[0])) return "";

  // Where the result names the domain it checked, it must match the From:
  // domain. Fail closed if header.from= is duplicated or had a quoted/empty
  // value stripped away.
  const headerFromProps = [...dmarc[0].matchAll(/(?:^|\s)header\.from\s*=\s*([^\s;]*)/g)];
  if (headerFromProps.length > 1) return "";
  if (headerFromProps.length === 1 && headerFromProps[0][1] !== address.split("@")[1]) return "";

  return address;
}

// Extracts the distinct matter IDs mentioned in the email body, in the order
// they first appear, so a run can be spot-checked against the notification
// before the scraper even runs.
export function extractMatterIds(text) {
  return [...new Set((text || "").match(MATTER_ID_RE) || [])];
}

export function isAllowedSender(address, allowedSendersVar) {
  const allowed = (allowedSendersVar || "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);

  // No allowlist configured — reject rather than accept-any, so a blank
  // ALLOWED_SENDERS can't silently let spoofed mail trigger pipeline runs.
  if (allowed.length === 0) return false;
  // No authenticated address (authenticatedFrom gives "" then): never a match,
  // and a null/undefined address would otherwise throw on .endsWith.
  if (!address) return false;

  return allowed.some((entry) =>
    entry.startsWith("@") ? address.endsWith(entry) : address === entry
  );
}

export default {
  async email(message, env, ctx) {
    const from = message.headers.get("from") || message.from;
    const subject = message.headers.get("subject") || "(no subject)";

    // With no allowlist every sender is rejected anyway (see isAllowedSender),
    // so say so before buffering and parsing the whole MIME message.
    if (!(env.ALLOWED_SENDERS || "").trim()) {
      console.warn("Ignoring email — ALLOWED_SENDERS is not configured");
      return;
    }

    // message.raw is the full raw MIME stream - parse it for the ordered header
    // fields the sender check needs and the body the matter IDs come from.
    let email;
    try {
      email = await PostalMime.parse(message.raw);
    } catch (err) {
      console.warn(`Ignoring email — could not parse it to verify the sender: ${err}`);
      return;
    }

    // The envelope sender (message.from) is never checked: it is as forgeable
    // as the From: header, and DMARC doesn't vouch for it.
    const sender = authenticatedFrom(email.headers);
    if (!isAllowedSender(sender, env.ALLOWED_SENDERS)) {
      const authResults = email.headers.find((h) => h.key === "authentication-results");
      const reason = env.ALLOWED_SENDERS
        ? `unrecognised or unauthenticated sender (envelope: ${message.from}, header: ${from}, ` +
          `authentication-results: ${authResults?.value || "none"})`
        : "ALLOWED_SENDERS is not configured";
      console.warn(`Ignoring email — ${reason}`);
      return;
    }

    console.log(`ACCC register update email received from ${from}: ${subject}`);

    const matterIds = extractMatterIds(email.text || email.html || "");

    const resp = await fetch(
      `https://api.github.com/repos/${env.GITHUB_REPO}/dispatches`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "accc-register-watcher",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          event_type: DISPATCH_EVENT_TYPE,
          client_payload: {
            custom_title: `Merger pipeline (ACCC register update email)`,
            source: "accc-register-watcher",
            email_from: from,
            email_subject: subject,
            matter_ids: matterIds.join(", "),
            received_at: new Date().toISOString(),
          },
        }),
      }
    );

    if (!resp.ok) {
      const body = await resp.text().catch(() => "");
      console.error(
        `GitHub dispatch failed: ${resp.status} ${resp.statusText} — ${body}`
      );
    }
  },
};
