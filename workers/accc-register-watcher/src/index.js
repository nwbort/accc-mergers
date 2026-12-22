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
 *                      senders, logging a warning), checked against both the
 *                      envelope sender and the From: header
 */

import PostalMime from "postal-mime";

const DISPATCH_EVENT_TYPE = "new_merger_detected";

// Matter IDs on the ACCC register look like "MN-12345" or "WA-12345" (see
// scripts/scrape/scrape.py's matter_number handling) - two letters, a dash, five
// digits. Kept as a loose pattern rather than a hardcoded MN|WA prefix list
// since the register has used other two-letter prefixes historically.
const MATTER_ID_RE = /\b[A-Z]{2}-\d{5}\b/g;

// Pulls the bare address out of either a plain "user@domain" string or a
// display-name form like "ACCC <user@domain>". Strips RFC 5322 quoted strings
// and comments first so a display name like `"<do-not-reply@accc.gov.au>"
// <attacker@example.com>` cannot spoof the extracted address, and rejects
// multi-address headers.
export function extractAddress(value) {
  if (!value) return "";
  // Strip quoted strings (honouring backslash escapes) and simple comments.
  const stripped = String(value)
    .replace(/"(?:\\.|[^"\\])*"/g, " ")
    .replace(/\([^()]*\)/g, " ")
    .trim();
  if (!stripped || stripped.includes(",")) return "";

  const angleMatches = [...stripped.matchAll(/<([^<>@\s]+@[^<>@\s]+)>/g)];
  if (angleMatches.length === 1) {
    return angleMatches[0][1].trim().toLowerCase();
  }
  if (angleMatches.length > 1) return "";

  const bare = stripped.match(/^([^\s<>@]+@[^\s<>@]+)$/);
  return bare ? bare[1].toLowerCase() : "";
}

// Whether Cloudflare Email Routing's Authentication-Results header confirms
// that `headerFrom` is authenticated (DMARC pass, or DKIM pass aligned with
// the headerFrom domain). Used so a spoofed From: header cannot satisfy
// ALLOWED_SENDERS when the envelope sender is not itself allowlisted.
export function isHeaderFromAuthenticated(authResults, headerFrom) {
  if (!authResults || !headerFrom) return false;
  const at = headerFrom.lastIndexOf("@");
  if (at === -1) return false;
  const domain = headerFrom.slice(at + 1).toLowerCase();
  const normalized = String(authResults).toLowerCase();

  // Any explicit DMARC failure in the Authentication-Results chain disqualifies
  // headerFrom (prevents an attacker-supplied earlier header from overriding
  // Cloudflare Email Routing's dmarc=fail verdict).
  if (/\bdmarc=fail\b/.test(normalized)) return false;

  // DMARC pass implies alignment with the RFC 5322 From: domain.
  if (/\bdmarc=pass\b/.test(normalized)) return true;

  // Fallback: explicit DKIM pass whose signing domain matches headerFrom's
  // domain (exact match or parent/child domain alignment).
  const dkimSegments = normalized.split(";").filter((seg) => /\bdkim=pass\b/.test(seg));
  return dkimSegments.some((seg) => {
    const match = seg.match(/\bheader\.d=([a-z0-9.-]+)/);
    if (!match) return false;
    const d = match[1].replace(/\.$/, "");
    return d === domain || domain.endsWith(`.${d}`);
  });
}

// Extracts the distinct matter IDs mentioned in the email body, in the order
// they first appear, so a run can be spot-checked against the notification
// before the scraper even runs.
export function extractMatterIds(text) {
  return [...new Set((text || "").match(MATTER_ID_RE) || [])];
}

export function isAllowedSender(candidates, allowedSendersVar) {
  const allowed = (allowedSendersVar || "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);

  // No allowlist configured — reject rather than accept-any, so a blank
  // ALLOWED_SENDERS can't silently let spoofed mail trigger pipeline runs.
  if (allowed.length === 0) return false;

  return candidates.filter(Boolean).some((candidate) =>
    allowed.some((entry) =>
      entry.startsWith("@") ? candidate.endsWith(entry) : candidate === entry
    )
  );
}

export default {
  async email(message, env, ctx) {
    // The envelope sender (message.from) and the From: header can differ for
    // bulk mail senders — accept envelopeFrom directly, or headerFrom when
    // Authentication-Results confirms DMARC/DKIM authentication for that domain.
    const envelopeFrom = extractAddress(message.from);
    const headerFrom = extractAddress(message.headers.get("from"));
    const authResults = message.headers.get("authentication-results") || "";
    const subject = message.headers.get("subject") || "(no subject)";

    const trustedCandidates = [envelopeFrom];
    if (headerFrom && isHeaderFromAuthenticated(authResults, headerFrom)) {
      trustedCandidates.push(headerFrom);
    }

    if (!isAllowedSender(trustedCandidates, env.ALLOWED_SENDERS)) {
      const reason = env.ALLOWED_SENDERS
        ? `unrecognised or unauthenticated sender (envelope: ${envelopeFrom}, header: ${headerFrom})`
        : "ALLOWED_SENDERS is not configured";
      console.warn(`Ignoring email — ${reason}`);
      return;
    }

    const from = message.headers.get("from") || message.from;

    console.log(`ACCC register update email received from ${from}: ${subject}`);

    // message.raw is the full raw MIME stream (headers not pre-parsed into a
    // body) - parse it to get the plain-text body so we can pull out which
    // matter(s) the email is actually about.
    let matterIds = [];
    try {
      const email = await PostalMime.parse(message.raw);
      matterIds = extractMatterIds(email.text || email.html || "");
    } catch (err) {
      console.warn(`Failed to parse email body for matter IDs: ${err}`);
    }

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
