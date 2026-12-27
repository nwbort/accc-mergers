import { pdfFromBucket } from '../../_lib/pdf-bucket.js';
import { renderNotFound, renderViewer } from '../../_lib/pdf-viewer.js';

// Link-preview and crawler User-Agents. Match the fetcher's own token, never a
// bare app name: an app's in-app browser can carry that name in an ordinary
// browser UA, and its reader would get the preview stub instead of the page.
// So "Slackbot" / "Slack-ImgProxy", "FlipboardProxy" / "FlipboardRSS", and the
// WhatsApp and Tumblr fetchers, whose UAs start with the app's name.
const BOT_UA_RE = /LinkedInBot|facebookexternalhit|Twitterbot|Slackbot|Slack-ImgProxy|Discordbot|TelegramBot|^WhatsApp\/|bingbot|Pinterestbot|Applebot|Iframely|rogerbot|embedly|outbrain|quora link preview|vkShare|W3C_Validator|redditbot|FlipboardProxy|FlipboardRSS|^Tumblr\/|bitlybot|SkypeUriPreview|nuzzel|Disqus|Qwantify|Baiduspider/i;

function isBotRequest(request) {
  const ua = request.headers.get('User-Agent') || '';
  return BOT_UA_RE.test(ua);
}

// Build the readable slug for a merger name. MUST stay in sync with
// frontend/src/utils/slug.js and scripts/slug.py so the OG
// canonical matches the SPA's <link rel="canonical"> and the sitemap entry.
// slugify/mergerPath are exported solely so the sync test in
// frontend/src/utils/__tests__/slug.test.js can assert this copy
// hasn't drifted; Cloudflare Pages only invokes `onRequest`, so the extra named
// exports are inert at runtime.
const MAX_SLUG_LENGTH = 80;
export function slugify(name) {
  if (!name) return '';
  return String(name)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, MAX_SLUG_LENGTH)
    .replace(/-+$/g, '');
}

export function mergerPath(id, name) {
  const slug = slugify(name);
  return slug ? `/mergers/${id}/${slug}` : `/mergers/${id}`;
}

// The merger's link-preview card. MUST stay in sync with mergerOgImage in
// frontend/src/utils/pageMeta.js (pageMeta.test.js checks the two agree): this is
// the copy LinkedIn and the other preview bots actually see, since they never
// reach the prerendered page. `og_card` is chosen by
// scripts/generate/og_cards.py; anything not shaped like one of its file names
// falls back to the shared image.
const DEFAULT_OG_IMAGE = 'https://mergers.fyi/og-image.png';
const OG_CARD_RE = /^[a-z0-9-]+\.png$/;
// The cards are drawn at 2x (scripts/atproto/card_image.py STATUS_CARD_SCALE);
// the shared image is still 1200x630. Same aspect ratio either way.
function ogImageSize(image) {
  return image === DEFAULT_OG_IMAGE ? [1200, 630] : [2400, 1260];
}
export function mergerOgImage(merger) {
  const card = merger?.og_card;
  return typeof card === 'string' && OG_CARD_RE.test(card)
    ? `https://mergers.fyi/og/${card}`
    : DEFAULT_OG_IMAGE;
}

function escapeHtml(str) {
  return String(str ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// A concluded Tribunal review's outcome, as the link card under this text
// announces it: without it a refusal the Tribunal set aside would still read
// "ACCC decision: Not approved" beneath a card saying it was cleared. Labels
// mirror APPEAL_OUTCOME_LABELS in frontend/src/constants/appeal.js.
const APPEAL_OUTCOME_LABELS = {
  affirmed: 'ACCC decision affirmed',
  dismissed: 'appeal dismissed',
  set_aside: 'ACCC decision set aside',
  varied: 'ACCC decision varied',
  withdrawn: 'appeal withdrawn',
};

function tribunalClause(appeal) {
  if (appeal?.status !== 'concluded') return '';
  const label = APPEAL_OUTCOME_LABELS[appeal.outcome];
  if (!label) return '';
  // What now stands, where the Tribunal changed it.
  const changed = appeal.outcome === 'set_aside' || appeal.outcome === 'varied';
  const stands = changed && appeal.effective_determination
    ? `; now ${appeal.effective_determination}${appeal.effective_has_conditions ? ' with conditions' : ''}`
    : '';
  return ` Competition Tribunal: ${label}${stands}.`;
}

// The description the preview bots see. Exported for its test only (see the
// note on slugify above); escaped, since it goes straight into attributes.
export function ogDescription(merger) {
  const statusLabel = merger.accc_determination
    ? `ACCC decision: ${merger.accc_determination}`
    : (merger.status ?? '');
  const stage = merger.stage ? ` - ${merger.stage}` : '';
  const status = escapeHtml(`Status: ${statusLabel}${stage}.${tribunalClause(merger.appeal)}`);
  return `${status}&#10;Find merger analysis, commentary, decisions and more. Track ACCC merger reviews on mergers.fyi`;
}

function buildOgHtml(merger, canonicalUrl) {
  const title = `${escapeHtml(merger.merger_name)} | Australian Merger Tracker`;
  const description = ogDescription(merger);
  const publishDate = merger.effective_notification_datetime ?? merger.original_notification_datetime ?? '';
  const rawImage = mergerOgImage(merger);
  const image = escapeHtml(rawImage);
  const [imageWidth, imageHeight] = ogImageSize(rawImage);

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>${title}</title>
<meta name="description" content="${description}" />
<meta name="author" content="Nick Twort" />
<meta property="og:type" content="article" />
<meta property="og:title" content="${title}" />
<meta property="og:description" content="${description}" />
<meta property="og:url" content="${escapeHtml(canonicalUrl)}" />
<meta property="og:site_name" content="Australian Merger Tracker" />
<meta property="og:image" content="${image}" />
<meta property="og:image:width" content="${imageWidth}" />
<meta property="og:image:height" content="${imageHeight}" />
${publishDate ? `<meta property="article:published_time" content="${escapeHtml(publishDate)}" />` : ''}
<meta property="article:author" content="Nick Twort" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="${title}" />
<meta name="twitter:description" content="${description}" />
<meta name="twitter:image" content="${image}" />
<link rel="canonical" href="${escapeHtml(canonicalUrl)}" />
</head>
<body>
<p><a href="${escapeHtml(canonicalUrl)}">${title}</a></p>
</body>
</html>`;
}

// The matter's generated detail file, or null if there isn't one.
async function loadMerger(matterId, origin, env) {
  try {
    const dataUrl = new URL(`/data/mergers/${matterId}.json`, origin);
    const resp = await env.ASSETS.fetch(new Request(dataUrl.toString()));
    if (!resp.ok) return null;
    return await resp.json();
  } catch {
    return null;
  }
}

function ogResponse(matterId, merger, origin) {
  // Canonical URL includes the readable slug derived from the merger name, so
  // it matches what the SPA renders and what the sitemap lists.
  const canonicalUrl = `${origin}${mergerPath(matterId, merger.merger_name)}`;
  return new Response(buildOgHtml(merger, canonicalUrl), {
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      // UA-branched response: keep out of shared/edge caches so a bot stub is
      // never served to a human visitor at the same URL.
      'Cache-Control': 'private, max-age=3600',
      Vary: 'User-Agent',
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    },
  });
}

function safeDecode(str) {
  try {
    return decodeURIComponent(str);
  } catch {
    return str;
  }
}

// Normalise the matter ID to uppercase: the static data files and SPA routes
// are uppercase, so a hand-typed lowercase URL would otherwise produce a viewer
// whose PDF fetch and back-link 404.
function canonicalisePath(path) {
  const match = path.match(/^\/mergers\/((MN|WA)-\d+)\//i);
  if (!match) return path;
  return path.replace(/^\/mergers\/(?:MN|WA)-\d+\//i, `/mergers/${match[1].toUpperCase()}/`);
}

// The source URL on the ACCC/Tribunal site that this document was scraped from,
// or null if we don't have one. Each event in the matter's JSON carries both the
// upstream `url` and the `url_gh` path we serve it under.
function sourceUrlForDocument(path, merger) {
  // url_gh is stored unencoded ("/mergers/MN-01068/NOCC - March 2026.pdf") while
  // the request path arrives percent-encoded, so compare both sides decoded.
  const wanted = safeDecode(canonicalisePath(path));
  const event = (merger.events || []).find(
    (e) => e.url_gh && e.url && safeDecode(canonicalisePath(e.url_gh)) === wanted,
  );
  if (!event) return null;

  // Only ever bounce to http(s) — the events are scraped from accc.gov.au and
  // competitiontribunal.gov.au, but this is a redirect built from data, so it
  // shouldn't be able to emit anything but a web URL.
  try {
    const parsed = new URL(event.url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

// Where a retired copy of a document now lives, or null. The ACCC often
// re-uploads a document unchanged under a new "_N" filename; the pipeline
// keeps the newest and deletes byte-identical older copies
// (scripts/document_versions.py), listing their old paths on the surviving
// event as `retired_url_gh`. Only ever a same-matter /mergers/ path, so the
// redirect stays on this site. Sent as a 302, not a 301: the mapping is data,
// and the ACCC can reuse an old "_N" name for a new document, which a
// browser-cached permanent redirect would hide.
function retiredDocumentTarget(path, matterId, merger) {
  const wanted = safeDecode(canonicalisePath(path));
  const event = (merger.events || []).find(
    (e) => e.url_gh && (e.retired_url_gh || []).some(
      (old) => safeDecode(canonicalisePath(old)) === wanted,
    ),
  );
  if (!event) return null;
  const target = canonicalisePath(event.url_gh);
  return target.startsWith(`/mergers/${matterId}/`) ? target : null;
}

// Find the PDF behind a document path, as one of:
//   { asset }         the file, from the PDF bucket or the deployment
//   { retiredTarget } a deleted duplicate; the path of the copy that replaced it
//   { sourceUrl }     not held here, but we know where it was scraped from
//   { merger }        none of these — merger is the matter's detail file, or null
//
// With an R2 bucket bound as PDFS, the documents live there and the deployment
// carries none; without it they are all files in the deployment. The deployment
// is checked second either way, so a document missing from the bucket is still
// served by a deployment that has it.
//
// Documents over Cloudflare Pages' 25 MiB per-asset limit are left out of the
// deployment by scripts/build.sh (the whole deploy is rejected otherwise), so
// for those the asset lookup misses and Pages answers with the SPA shell rather
// than a 404. Treat "didn't come back as a PDF" as the miss, and fall back to
// the document's source URL so the link still resolves for the reader.
//
// `ifNoneMatch` is the ETag of a copy the caller already holds; the asset is
// then a 304 with no body if that copy is still current. `bodyWanted` is false
// for a HEAD request, or a caller that only needs to know the document exists.
async function locatePdf(path, matterId, origin, env, { bodyWanted, ifNoneMatch = null, rangeHeaders = null }) {
  let bucketError = false;
  if (env.PDFS) {
    const asset = await pdfFromBucket(env.PDFS, safeDecode(path), {
      bodyWanted,
      ifNoneMatch,
      rangeHeaders,
      onError: () => { bucketError = true; },
    });
    if (asset) return { asset };
  }

  const assetUrl = new URL(path, origin);
  // Don't forward wildcard `If-None-Match: *` to env.ASSETS: for a missing PDF,
  // Pages answers with the SPA's index.html, which would match `*` and return a
  // 304 that looks like a valid PDF hit below.
  const singleEtag = ifNoneMatch && /^(?:W\/)?"[^"]+"$/.test(ifNoneMatch.trim()) ? ifNoneMatch.trim() : null;
  const headers = singleEtag ? { 'If-None-Match': singleEtag } : {};
  const asset = await env.ASSETS.fetch(
    new Request(assetUrl.toString(), { method: bodyWanted ? 'GET' : 'HEAD', headers }),
  );

  const contentType = (asset.headers.get('Content-Type') || '').toLowerCase();
  if ((asset.status === 304 && !contentType.includes('text/html')) || (asset.ok && contentType.includes('application/pdf'))) {
    return { asset };
  }
  await asset.body?.cancel();

  const merger = await loadMerger(matterId, origin, env);
  const retiredTarget = merger && retiredDocumentTarget(path, matterId, merger);
  if (retiredTarget) return { retiredTarget, bucketError };
  const sourceUrl = merger && sourceUrlForDocument(path, merger);
  return sourceUrl ? { sourceUrl, bucketError } : { merger, bucketError };
}

// Security headers — Pages Functions override the top-level _headers file for
// any response they produce, so we repeat the baseline set here. The CSP
// mirrors public/_headers with the additions needed by this inline viewer:
//   • style-src 'unsafe-inline' for the <style> block rendered in the HTML
//   • object-src 'self' for the <object data="...pdf"> preview
const VIEWER_CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'self'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "upgrade-insecure-requests",
].join('; ');

function viewerResponse(
  html,
  { status = 200, cacheControl = 'private, max-age=3600', varyUserAgent = true } = {},
) {
  return new Response(html, {
    status,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': cacheControl,
      ...(varyUserAgent ? { Vary: 'User-Agent' } : {}),
      'Content-Security-Policy': VIEWER_CSP,
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    },
  });
}

// A document path that resolves to nothing. Served as a real 404 in the
// viewer's chrome, rather than letting the SPA shell turn the filename into a
// slug and drop the reader on the matter page without saying why. Cached
// briefly, since the pipeline may publish the document soon after.
function notFoundResponse(matterId, displayName, merger) {
  const html = renderNotFound({
    matterId,
    displayName,
    mergerPageUrl: merger ? mergerPath(matterId, merger.merger_name) : '/mergers',
    backLabel: merger ? 'Back to merger' : 'Browse all mergers',
  });
  return viewerResponse(html, { status: 404, cacheControl: 'public, max-age=300', varyUserAgent: false });
}

const SLUG_PATH_RE = /^\/mergers\/((?:MN|WA)-\d+)\/([A-Za-z0-9-]+)\/?$/;

// The 301 for a detail URL carrying a slug that isn't the matter's current
// one, or null. Only `/mergers/{id}/{slug}` is considered, with a segment
// shaped like something slugify() makes (letters, digits, hyphens), so a
// document path — which always has an extension — never costs a data fetch.
// The bare `/mergers/{id}` form is left alone: it is a route of its own, and
// the URL shared by links that predate slugs. A matter with no detail file
// passes through, to the SPA's own not-found handling.
//
// The redirect is cached for a day rather than for good: a matter's name can
// change again, even back, and a browser that kept an old 301 forever would
// then loop between the two slugs.
function redirectStaleSlug(path, url, merger) {
  const match = path.match(SLUG_PATH_RE);
  if (!match || !merger?.merger_name) return null;
  const canonicalPath = mergerPath(match[1], merger.merger_name);
  if (path === canonicalPath) return null;
  return new Response(null, {
    status: 301,
    headers: {
      Location: new URL(canonicalPath + url.search, url.origin).toString(),
      'Cache-Control': 'public, max-age=86400',
    },
  });
}

// Room to spare: the longest prerendered <head> is about 27,000 characters, its
// canonical link nearly 20,000 in (MN-10007's, with a long description).
const MAX_HEAD_LENGTH = 65536;

// Whether `page`, the static response for `path`, is this deployment's own
// prerendered page for it. frontend/prerender.js writes a page only at each
// matter's current slug, so if so the slug is right and the detail file needn't
// be read to check it. Anything unproven returns false, which costs that read
// and never a wrong answer:
//   - the SPA shell, which Pages serves for a URL with no file, has no
//     canonical link;
//   - a page from an earlier deployment, which Pages keeps and replays for up
//     to a week at a URL that has since lost its file (a renamed matter's old
//     slug), carries its own canonical link, but Pages marks it noindex. So
//     are all pages on a *.pages.dev preview, which just take the slower path;
//   - a 304 or a HEAD response has no body to tell by, and Pages answers 304
//     for the shell and a replayed page too.
async function isCurrentPage(page, path) {
  if (page.status !== 200 || !page.body || page.headers.has('X-Robots-Tag')) return false;
  if (!(page.headers.get('Content-Type') || '').toLowerCase().includes('text/html')) return false;

  const canonical = `rel="canonical" href="https://mergers.fyi${path}"`;
  // Read a copy, and only as far as the end of the <head>. The cap bounds a
  // body that has none.
  const reader = page.clone().body.getReader();
  const decoder = new TextDecoder();
  let head = '';
  try {
    while (head.length < MAX_HEAD_LENGTH && !head.includes('</head>')) {
      const { done, value } = await reader.read();
      if (done) break;
      head += decoder.decode(value, { stream: true });
    }
  } finally {
    // Not awaited: cancelling one copy settles only once the other is done.
    reader.cancel().catch(() => {});
  }
  return head.includes(canonical);
}

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname;

  // A hand-typed or pasted lowercase matter ID (e.g. /mergers/mn-01016, or
  // with a slug/PDF filename after it) would otherwise 404 against the
  // uppercase-named static data and SPA routes. Redirect to the canonical
  // uppercase form before any other handling — only the ID segment is
  // case-normalised, so a slug or filename after it is left untouched.
  const idCaseMatch = path.match(/^(\/mergers\/)((?:MN|WA)-\d+)((?:\/.*)?)$/i);
  if (idCaseMatch) {
    const [, prefix, matterId, rest] = idCaseMatch;
    const upperMatterId = matterId.toUpperCase();
    if (matterId !== upperMatterId) {
      url.pathname = `${prefix}${upperMatterId}${rest}`;
      return Response.redirect(url.toString(), 301);
    }
  }

  // A detail URL whose slug is not the matter's current one — most often the
  // slug of a name the ACCC has since changed (MN-25063 was retitled hours
  // after it was listed) — is sent permanently to the current URL, so search
  // engines and old links settle on one address instead of the SPA rewriting
  // it client-side. Nearly every request has the right slug, so a reader's page
  // is fetched first and the matter's data only if that doesn't settle it. A
  // bot's isn't (below): its preview page needs the data anyway.
  const slugMatch = path.match(SLUG_PATH_RE);
  if (slugMatch && !isBotRequest(request)) {
    const page = await context.next();
    if (await isCurrentPage(page, path)) return page;
    const redirect = redirectStaleSlug(path, url, await loadMerger(slugMatch[1], url.origin, env));
    if (!redirect) return page;
    await page.body?.cancel();
    return redirect;
  }

  // For social/crawler bots hitting a merger detail page, serve a minimal
  // HTML response with specific OG meta tags — bots don't run JS so they would
  // otherwise see only the generic tags in the SPA's index.html. This matches
  // both the bare `/mergers/{id}` form and the readable `/mergers/{id}/{slug}`
  // form, but never the `/mergers/{id}/{file}.pdf` document paths (handled
  // below as PDF requests).
  const detailMatch = path.match(/^\/mergers\/((MN|WA)-\d+)(?:\/[^/]+)?\/?$/i);
  if (detailMatch && !path.toLowerCase().endsWith('.pdf') && isBotRequest(request)) {
    const matterId = detailMatch[1].toUpperCase();
    const merger = await loadMerger(matterId, url.origin, env);
    if (merger) return redirectStaleSlug(path, url, merger) ?? ogResponse(matterId, merger, url.origin);
    // Fall through if the merger data couldn't be fetched
  }

  // Only intercept .pdf requests — let everything else (SPA routes, etc.) pass through
  if (!path.toLowerCase().endsWith('.pdf')) {
    return context.next();
  }

  // Extract matter ID from the path: /mergers/{MN,WA}-XXXXX/filename.pdf
  const match = path.match(/^\/mergers\/((MN|WA)-\d+)\//i);
  if (!match) {
    return context.next();
  }

  // Only GET and HEAD read from R2; OPTIONS answers CORS preflight without
  // touching storage, and anything else is refused (RFC 9110 also forbids 304
  // on non-GET/HEAD requests).
  if (request.method === 'OPTIONS') {
    return new Response(null, {
      status: 204,
      headers: {
        Allow: 'GET, HEAD, OPTIONS',
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
        'Access-Control-Allow-Headers': 'Range, If-None-Match, If-Range',
      },
    });
  }
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response(null, {
      status: 405,
      headers: { Allow: 'GET, HEAD, OPTIONS' },
    });
  }

  const matterId = match[1].toUpperCase();
  const canonicalPath = canonicalisePath(path);
  const displayName = safeDecode(path.split('/').pop()).replace(/\.pdf$/i, '');

  // At ?raw=1 the answer is the PDF itself. Passing the caller's ETag on lets
  // conditional revalidation end in a 304 instead of re-reading the whole file.
  const raw = url.searchParams.has('raw');
  const ifNoneMatch = raw ? request.headers.get('If-None-Match') : null;
  const bodyWanted = raw && request.method !== 'HEAD';
  const rangeHeaders = bodyWanted && request.headers.has('Range') && !request.headers.has('If-Range')
    ? request.headers
    : null;
  const located = await locatePdf(path, matterId, url.origin, env, { bodyWanted, ifNoneMatch, rangeHeaders });
  if (located.retiredTarget) {
    // Keeps ?raw, so the viewer, its embedded PDF and direct links all land
    // on the matching form of the surviving document. Explicit Cache-Control
    // caps edge caching (Cloudflare otherwise caches bare 302s on .pdf URLs
    // for 20 minutes).
    return new Response(null, {
      status: 302,
      headers: {
        Location: new URL(located.retiredTarget + url.search, url.origin).toString(),
        'Cache-Control': 'public, max-age=300',
      },
    });
  }
  if (located.sourceUrl) {
    // Never cache a fallback triggered by a transient R2 error; keep normal
    // misses short (5 min, matching notFoundResponse) so a newly uploaded PDF
    // isn't masked for Cloudflare's 20-minute default 302 TTL.
    return new Response(null, {
      status: 302,
      headers: {
        Location: located.sourceUrl,
        'Cache-Control': located.bucketError ? 'no-store' : 'public, max-age=300',
      },
    });
  }
  if (!located.asset) {
    return notFoundResponse(matterId, displayName, located.merger);
  }

  // If ?raw param is present, serve the actual PDF (used by the embedded
  // viewer and direct download links).
  if (raw) {
    return located.asset;
  }

  // The viewer (or the redirect past it) only needed to know the file exists;
  // the PDF itself is fetched again with ?raw=1.
  await located.asset.body?.cancel();
  const rawPdfUrl = `${canonicalPath}?raw=1`;

  // Mobile browsers (Android, iPhone, iPod) don't support inline PDF rendering
  // via <object> tags, so send them to the raw PDF instead of the viewer.
  // A redirect rather than the bytes: this URL's response depends on the UA, so
  // it has to stay out of the edge cache, and that cache is what answers range
  // and If-None-Match requests. At ?raw=1 every reader gets the same PDF, so it
  // can be cached there.
  const ua = request.headers.get('User-Agent') || '';
  if (/Android|iPhone|iPod/i.test(ua)) {
    return new Response(null, {
      status: 302,
      headers: {
        Location: new URL(rawPdfUrl, url.origin).toString(),
        'Cache-Control': 'private, max-age=3600',
        Vary: 'User-Agent',
      },
    });
  }

  const html = renderViewer({
    matterId,
    displayName,
    rawPdfUrl,
    mergerPageUrl: `/mergers/${matterId}`,
  });

  return viewerResponse(html);
}
