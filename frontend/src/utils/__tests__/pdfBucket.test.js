import { readFileSync } from 'node:fs';
import { afterEach, describe, it, expect, vi } from 'vitest';

// The PDF Function with an R2 bucket bound as PDFS: the same answers it gives
// from the deployment (pdfViewerFunction.test.js), from the bucket instead.
import { onRequest } from '../../../../functions/mergers/[matter]/[[path]].js';
import { PDF_HEADERS } from '../../../../functions/_lib/pdf-bucket.js';

const KEY = 'MN-01116/Questionnaire – Toll (glass).pdf';
const URL_PATH = `/mergers/${KEY.split('/').map(encodeURIComponent).join('/')}`;
const RAW = `https://mergers.fyi${URL_PATH}?raw=1`;
const SOURCE_URL = 'https://www.accc.gov.au/system/files/Questionnaire.pdf';
const BODY = '%PDF-1.7 ...';
const ETAG = 'd41d8cd98f00b204e9800998ecf8427e';

// As much of R2Bucket as the Function uses, with R2's own rules: a get whose
// condition fails returns the object without a body, etagDoesNotMatch takes
// the ETag without its quotes, and range slices a single byte range, throws
// (10039) when that is out of bounds, and reads the whole object for a header it
// can't use. `range` on the result describes the bytes sent, whole object or not.
function makeBucket(objects) {
  const meta = (body) => ({ etag: ETAG, httpEtag: `"${ETAG}"`, size: body.length });
  return {
    head: vi.fn(async (key) => (key in objects ? meta(objects[key]) : null)),
    get: vi.fn(async (key, { onlyIf, range } = {}) => {
      if (!(key in objects)) return null;
      const body = objects[key];
      const object = meta(body);
      if (onlyIf?.etagDoesNotMatch === ETAG) return object;
      const rangeHeader = range instanceof Headers ? range.get('Range') : null;
      if (rangeHeader) {
        const match = rangeHeader.match(/^bytes=(\d+)-(\d*)$/);
        if (match) {
          const offset = Number(match[1]);
          const end = match[2] === '' ? body.length - 1 : Math.min(Number(match[2]), body.length - 1);
          if (offset >= body.length || end < offset) {
            throw new Error('The requested range is not satisfiable (10039)');
          }
          const length = end - offset + 1;
          return {
            ...object,
            range: { offset, length },
            body: new Response(body.slice(offset, end + 1)).body,
          };
        }
      }
      return { ...object, range: { offset: 0, length: body.length }, body: new Response(body).body };
    }),
  };
}

// A deployment without the PDFs, which Pages answers for with the SPA shell.
function makeContext(url, bucket, { events = [], assets = {}, method = 'GET', headers = {} } = {}) {
  const fetchAsset = vi.fn(async (request) => {
    const path = decodeURIComponent(new URL(request.url).pathname);
    if (path in assets) return assets[path];
    if (path === '/data/mergers/MN-01116.json') return Response.json({ merger_name: 'Toll / Silk', events });
    return new Response('<!doctype html>', { headers: { 'Content-Type': 'text/html' } });
  });
  return {
    request: new Request(url, { method, headers: { 'User-Agent': 'Mozilla/5.0 (Macintosh)', ...headers } }),
    env: { PDFS: bucket, ASSETS: { fetch: fetchAsset } },
    next: async () => new Response('passed through', { status: 599 }),
  };
}

describe('PDFs served from the bucket', () => {
  afterEach(() => vi.restoreAllMocks());

  it('serves the file by its decoded path, without asking the deployment', async () => {
    const bucket = makeBucket({ [KEY]: BODY });
    const context = makeContext(RAW, bucket);
    const response = await onRequest(context);

    expect(response.status).toBe(200);
    expect(await response.text()).toBe(BODY);
    expect(response.headers.get('Accept-Ranges')).toBe('bytes');
    expect(response.headers.get('ETag')).toBe(`"${ETAG}"`);
    expect(response.headers.get('Content-Length')).toBe(String(BODY.length));
    expect(bucket.get.mock.calls[0][0]).toBe(KEY);
    expect(context.env.ASSETS.fetch).not.toHaveBeenCalled();
  });

  it('carries every header a deployed PDF gets from public/_headers', () => {
    // Pages doesn't apply _headers to a Function's response, so a header added
    // there has to be added in pdf-bucket.js too.
    const rules = readFileSync('public/_headers', 'utf8').split('\n');
    const start = rules.indexOf('/*');
    const block = rules.slice(start + 1, rules.indexOf('', start)).map((line) => line.trim());
    expect(block.length).toBeGreaterThan(4);
    for (const line of block) {
      const [name, ...value] = line.split(': ');
      expect(PDF_HEADERS[name], name).toBe(value.join(': '));
    }
  });

  it.each([`"${ETAG}"`, `W/"${ETAG}"`])('answers a current copy (%s) with a bare 304', async (tag) => {
    const response = await onRequest(
      makeContext(RAW, makeBucket({ [KEY]: BODY }), { headers: { 'If-None-Match': tag } }),
    );
    expect(response.status).toBe(304);
    expect(response.body).toBeNull();
    expect(response.headers.get('ETag')).toBe(`"${ETAG}"`);
  });

  it('answers 304 if R2 returns a bodiless object for a conditional get', async () => {
    const bucket = {
      head: vi.fn(),
      get: vi.fn(async () => ({ etag: `"${ETAG}"`, httpEtag: `"${ETAG}"`, size: BODY.length })),
    };
    const response = await onRequest(
      makeContext(RAW, bucket, { headers: { 'If-None-Match': `"${ETAG}"` } }),
    );
    expect(response.status).toBe(304);
    expect(response.body).toBeNull();
  });

  it.each(['"older"', '*', `"older", "${ETAG}"`])('sends the whole file for %s', async (tag) => {
    const response = await onRequest(
      makeContext(RAW, makeBucket({ [KEY]: BODY }), { headers: { 'If-None-Match': tag } }),
    );
    expect(response.status).toBe(200);
    expect(await response.text()).toBe(BODY);
  });

  it('answers a byte-range request with 206 Partial Content and Content-Range', async () => {
    const response = await onRequest(
      makeContext(RAW, makeBucket({ [KEY]: BODY }), { headers: { Range: 'bytes=0-4' } }),
    );
    expect(response.status).toBe(206);
    expect(response.headers.get('Content-Range')).toBe(`bytes 0-4/${BODY.length}`);
    expect(response.headers.get('Content-Length')).toBe('5');
    expect(await response.text()).toBe(BODY.slice(0, 5));
  });

  it.each(['bytes=0-4,8-12', 'bytes=abc', 'pages=1-2', 'bytes=0-'])(
    'answers 200, not 206, when %s gets the whole file',
    async (range) => {
      const response = await onRequest(
        makeContext(RAW, makeBucket({ [KEY]: BODY }), { headers: { Range: range } }),
      );
      expect(response.status).toBe(200);
      expect(response.headers.get('Content-Range')).toBeNull();
      expect(response.headers.get('Content-Length')).toBe(String(BODY.length));
      expect(await response.text()).toBe(BODY);
    },
  );

  it('answers an unsatisfiable byte range with 416 and the object size', async () => {
    const response = await onRequest(
      makeContext(RAW, makeBucket({ [KEY]: BODY }), { headers: { Range: 'bytes=999-1000' } }),
    );
    expect(response.status).toBe(416);
    expect(response.headers.get('Content-Range')).toBe(`bytes */${BODY.length}`);
    expect(response.headers.get('Cache-Control')).toBe('no-store');
    expect(response.headers.get('CDN-Cache-Control')).toBeNull();
    expect(response.headers.get('Content-Type')).toBeNull();
  });

  it('sets browser and edge caching headers without directives that disable SWR', async () => {
    const response = await onRequest(makeContext(RAW, makeBucket({ [KEY]: BODY })));
    expect(response.headers.get('Cache-Control')).toBe('public, max-age=3600');
    const cdn = response.headers.get('CDN-Cache-Control');
    expect(cdn).toBe('public, max-age=86400, stale-while-revalidate=604800');
    expect(cdn).not.toMatch(/must-revalidate|s-maxage/i);
  });

  it('answers OPTIONS without touching R2 and refuses non-GET/HEAD methods', async () => {
    const bucket = makeBucket({ [KEY]: BODY });
    const options = await onRequest(makeContext(RAW, bucket, { method: 'OPTIONS' }));
    expect(options.status).toBe(204);
    expect(options.headers.get('Access-Control-Allow-Origin')).toBe('*');
    expect(options.headers.get('Allow')).toBe('GET, HEAD, OPTIONS');

    const post = await onRequest(makeContext(RAW, bucket, { method: 'POST', headers: { 'If-None-Match': `"${ETAG}"` } }));
    expect(post.status).toBe(405);
    expect(post.headers.get('Allow')).toBe('GET, HEAD, OPTIONS');

    expect(bucket.get).not.toHaveBeenCalled();
    expect(bucket.head).not.toHaveBeenCalled();
  });

  it('answers a HEAD request without opening the file', async () => {
    const bucket = makeBucket({ [KEY]: BODY });
    const response = await onRequest(makeContext(RAW, bucket, { method: 'HEAD' }));
    expect(response.status).toBe(200);
    expect(response.headers.get('Accept-Ranges')).toBe('bytes');
    expect(response.headers.get('Content-Length')).toBe(String(BODY.length));
    expect(bucket.get).not.toHaveBeenCalled();
  });

  it('only checks the file is there for the viewer, and for a phone', async () => {
    const bucket = makeBucket({ [KEY]: BODY });
    const viewer = await onRequest(makeContext(RAW.replace('?raw=1', ''), bucket));
    expect(viewer.status).toBe(200);
    expect(await viewer.text()).toContain('?raw=1');

    const phone = await onRequest(makeContext(RAW.replace('?raw=1', ''), bucket, {
      headers: { 'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)' },
    }));
    expect(phone.status).toBe(302);
    expect(phone.headers.get('Location')).toBe(RAW);

    expect(bucket.head).toHaveBeenCalledTimes(2);
    expect(bucket.get).not.toHaveBeenCalled();
  });
});

describe('when the bucket cannot answer', () => {
  afterEach(() => vi.restoreAllMocks());

  const events = [{ url: SOURCE_URL, url_gh: `/mergers/${KEY}` }];

  it('uses a copy in the deployment, if it has one', async () => {
    // A deployment made before the switch, or a build that couldn't tell.
    const asset = new Response(BODY, { headers: { 'Content-Type': 'application/pdf' } });
    const response = await onRequest(makeContext(RAW, makeBucket({}), { assets: { [`/mergers/${KEY}`]: asset } }));
    expect(response).toBe(asset);
  });

  it("sends the reader to the document's source for a missing object, with short cache TTL", async () => {
    const response = await onRequest(makeContext(RAW, makeBucket({}), { events }));
    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(SOURCE_URL);
    expect(response.headers.get('Cache-Control')).toBe('public, max-age=300');
  });

  it('does the same when R2 is failing, without letting the edge cache the redirect', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {});
    const bucket = { get: async () => { throw new Error('internal error'); }, head: async () => { throw new Error('internal error'); } };
    for (const url of [RAW, RAW.replace('?raw=1', '')]) {
      const response = await onRequest(makeContext(url, bucket, { events }));
      expect(response.status).toBe(302);
      expect(response.headers.get('Location')).toBe(SOURCE_URL);
      expect(response.headers.get('Cache-Control')).toBe('no-store');
    }
    expect(log).toHaveBeenCalledTimes(2);
  });

  it('still redirects a retired duplicate to the copy that replaced it, with short cache TTL', async () => {
    const old = { url_gh: `/mergers/${KEY}`, retired_url_gh: ['/mergers/MN-01116/Old.pdf'] };
    const response = await onRequest(
      makeContext('https://mergers.fyi/mergers/MN-01116/Old.pdf?raw=1', makeBucket({ [KEY]: BODY }), { events: [old] }),
    );
    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(RAW);
    expect(response.headers.get('Cache-Control')).toBe('public, max-age=300');
  });

  it('caches no answer that an R2 failure may have made wrong', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const fail = async () => { throw new Error('internal error'); };
    const retired = [{ url_gh: '/mergers/MN-01116/New.pdf', retired_url_gh: [`/mergers/${KEY}`] }];
    // The retired document's redirect, and the not-found page.
    for (const [data, status] of [[retired, 302], [[], 404]]) {
      const response = await onRequest(makeContext(RAW, { get: fail, head: fail }, { events: data }));
      expect(response.status).toBe(status);
      expect(response.headers.get('Cache-Control')).toBe('no-store');
    }
    const missing = await onRequest(makeContext(RAW, makeBucket({})));
    expect(missing.status).toBe(404);
    expect(missing.headers.get('Cache-Control')).toBe('public, max-age=300');
  });

  it("does not take a 304 to the SPA shell's ETag for the document", async () => {
    // Pages answers a path it has no file for with index.html, and that page's
    // ETag with a bare 304: no Content-Type, nothing to say it isn't the PDF.
    const SHELL_ETAG = '"4af67f1a5713660706807e70601af37f"';
    const context = makeContext(RAW, makeBucket({}), { events, headers: { 'If-None-Match': SHELL_ETAG } });
    const { fetch } = context.env.ASSETS;
    context.env.ASSETS.fetch = async (request) => (
      request.headers.get('If-None-Match') === SHELL_ETAG ? new Response(null, { status: 304 }) : fetch(request)
    );
    const response = await onRequest(context);
    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(SOURCE_URL);
  });

  it('closes the SPA shell it was sent in place of the document', async () => {
    const cancel = vi.fn();
    const shell = new Response(new ReadableStream({ cancel }), { headers: { 'Content-Type': 'text/html' } });
    const context = makeContext(RAW, makeBucket({}), { events, assets: { [`/mergers/${KEY}`]: shell } });
    expect((await onRequest(context)).status).toBe(302);
    expect(cancel).toHaveBeenCalledOnce();
  });
});
