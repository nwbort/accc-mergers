// Reads the mirrored PDFs from R2, when the deployment has the bucket bound as
// PDFS (wrangler.toml). Without the binding they are ordinary files in the
// deployment and nothing here runs. See docs/deployment.md ("PDFs in R2").

// What a PDF deployed as a static asset is served with: Pages' own defaults,
// then every header public/_headers puts on `/*`, which Pages doesn't apply to
// a response a Function builds. pdfBucket.test.js holds the second half to that
// file.
export const PDF_HEADERS = {
  'Content-Type': 'application/pdf',
  'Accept-Ranges': 'bytes',
  'Cache-Control': 'public, max-age=0, must-revalidate',
  'Access-Control-Allow-Origin': '*',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'SAMEORIGIN',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'accelerometer=(), camera=(), geolocation=(), gyroscope=(), microphone=(), payment=(), usb=()',
  'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
  'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline' https://challenges.cloudflare.com https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; connect-src 'self' https://signup.mergers.fyi https://challenges.cloudflare.com https://cloudflareinsights.com https://firebaseinstallations.googleapis.com https://fcmregistrations.googleapis.com; frame-src https://challenges.cloudflare.com; frame-ancestors 'self'; object-src 'self'; base-uri 'self'; form-action 'self'; upgrade-insecure-requests",
};

const PATH_PREFIX = '/mergers/';

/**
 * The object key for a document's path: its path under data/raw/matters, which
 * is how scripts/sync_pdfs_r2.py names the objects it uploads.
 *
 * @param {string} path - decoded, e.g. "/mergers/MN-01068/NOCC - March 2026.pdf"
 */
export function pdfKey(path) {
  return path.slice(PATH_PREFIX.length);
}

/**
 * A document from the bucket, as the Response its static asset would have been,
 * or null if the bucket doesn't have it. An R2 error also reads as a miss, so
 * the caller falls through to what it does for any other missing document: send
 * the reader to the ACCC's or Tribunal's own copy.
 *
 * Single-range requests are passed through to R2 so cold-cache and preview
 * requests (e.g. mobile Safari) still receive 206 Partial Content with
 * Content-Range, matching Pages' static asset responses.
 *
 * @param {R2Bucket} bucket
 * @param {string} path - the decoded document path
 * @param {{ bodyWanted: boolean, ifNoneMatch?: string|null, rangeHeaders?: Headers|null }} options -
 *   `bodyWanted: false` leaves the body out, for a HEAD request or a caller
 *   that only needs to know the document exists.
 * @returns {Promise<Response|null>}
 */
export async function pdfFromBucket(bucket, path, { bodyWanted, ifNoneMatch = null, rangeHeaders = null }) {
  const key = pdfKey(path);
  // A single ETag, weak or strong, is all a browser or the edge cache sends for
  // one URL. Anything else goes unconditioned, which costs a full response and
  // never a wrong one.
  const etag = ifNoneMatch?.match(/^(?:W\/)?"([^"]+)"$/)?.[1];
  const getOptions = {};
  if (etag) getOptions.onlyIf = { etagDoesNotMatch: etag };
  if (bodyWanted && rangeHeaders) getOptions.range = rangeHeaders;

  let object;
  try {
    object = bodyWanted ? await bucket.get(key, getOptions) : await bucket.head(key);
  } catch (err) {
    // R2 error 10039: well-formed Range outside the object's bounds.
    if (bodyWanted && rangeHeaders && err?.message?.endsWith('(10039)')) {
      try {
        const head = await bucket.head(key);
        if (!head) return null;
        const headers = new Headers(PDF_HEADERS);
        headers.set('ETag', head.httpEtag);
        headers.set('Content-Range', `bytes */${head.size}`);
        return new Response(null, { status: 416, headers });
      } catch (headErr) {
        console.error(`R2 head failed for ${key}: ${headErr.message}`);
        return null;
      }
    }
    console.error(`R2 read failed for ${key}: ${err.message}`);
    return null;
  }
  if (!object) return null;

  const headers = new Headers(PDF_HEADERS);
  headers.set('ETag', object.httpEtag);
  // The caller's copy is current. (A get whose condition fails returns the
  // object without its body; a head has none either way, so compare both.)
  if (etag && (etag === object.etag || (bodyWanted && !object.body))) {
    await object.body?.cancel();
    return new Response(null, { status: 304, headers });
  }
  if (
    bodyWanted &&
    rangeHeaders &&
    object.range &&
    typeof object.range.offset === 'number' &&
    typeof object.range.length === 'number' &&
    object.range.length > 0
  ) {
    const { offset, length } = object.range;
    headers.set('Content-Range', `bytes ${offset}-${offset + length - 1}/${object.size}`);
    headers.set('Content-Length', String(length));
    return new Response(object.body ?? null, { status: 206, headers });
  }
  headers.set('Content-Length', String(object.size));
  return new Response(object.body ?? null, { headers });
}
