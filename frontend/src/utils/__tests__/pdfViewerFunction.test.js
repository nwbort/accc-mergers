import { readFileSync } from 'node:fs';
import { describe, it, expect, vi } from 'vitest';

// The Pages Function that serves /mergers/{MN,WA}-XXXXX/<file>.pdf. Cloudflare
// only invokes onRequest, so exercising it here means faking the two pieces of
// the runtime it touches: the ASSETS binding and context.next().
import { onRequest } from '../../../../functions/mergers/[matter]/[[path]].js';
import { renderPage } from '../../../prerender.js';
import { mergerMeta } from '../pageMeta.js';

const PDF_PATH = '/mergers/MN-01068/Affidavit of Benjamin James Welk.pdf';
const SOURCE_URL =
  'https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0004/602167/Affidavit-of-Benjamin-James-Welk.pdf';

const MERGER_JSON = {
  merger_name: 'Woolworths / Coles Kalgoorlie',
  events: [
    {
      title: 'Affidavit of Benjamin James Welk',
      url: SOURCE_URL,
      url_gh: PDF_PATH,
    },
  ],
};

// Stands in for env.ASSETS: `assets` maps a pathname to the Response the
// deployment would return. Anything not listed is a miss, which Pages answers
// with the SPA shell (HTML, 200) rather than a 404 — the case the fallback in
// the Function has to recognise.
function makeEnv(assets) {
  return {
    ASSETS: {
      fetch: async (request) => {
        // Pathnames arrive percent-encoded; the asset map is keyed by the real
        // filename, as the deployment's file tree is.
        const pathname = decodeURIComponent(new URL(request.url).pathname);
        if (pathname in assets) return assets[pathname];
        return new Response('<!doctype html><title>Australian Merger Tracker</title>', {
          headers: { 'Content-Type': 'text/html; charset=utf-8' },
        });
      },
    },
  };
}

function pdfResponse() {
  return new Response('%PDF-1.7 ...', { headers: { 'Content-Type': 'application/pdf' } });
}

function jsonResponse(body) {
  return new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeContext({ url, env, userAgent = 'Mozilla/5.0 (Macintosh)', headers = {} }) {
  return {
    request: new Request(url, { headers: { 'User-Agent': userAgent, ...headers } }),
    env,
    next: async () => new Response('passed through', { status: 599 }),
  };
}

const rawUrl = `https://mergers.fyi${encodeURI(PDF_PATH)}?raw=1`;
const dataPath = '/data/mergers/MN-01068.json';

describe('PDF asset serving', () => {
  it('serves the deployed PDF when it is present', async () => {
    const env = makeEnv({ [PDF_PATH]: pdfResponse() });
    const response = await onRequest(makeContext({ url: rawUrl, env }));

    expect(response.status).toBe(200);
    expect(response.headers.get('Content-Type')).toBe('application/pdf');
  });

  describe('when the caller already holds a copy', () => {
    const ETAG = '"abc"';
    const headers = { 'If-None-Match': ETAG };
    // Answers as the deployment does: a 304 to the file's own ETag.
    const deployed = () => {
      const env = makeEnv({});
      env.ASSETS.fetch = vi.fn(async (request) => (
        request.headers.get('If-None-Match') === ETAG ? new Response(null, { status: 304 }) : pdfResponse()
      ));
      return env;
    };

    it('answers a raw request with a 304', async () => {
      const response = await onRequest(makeContext({ url: rawUrl, env: deployed(), headers }));
      expect(response.status).toBe(304);
    });

    it('still renders the viewer, whose own address the ETag is not for', async () => {
      const response = await onRequest(
        makeContext({ url: rawUrl.replace('?raw=1', ''), env: deployed(), headers }),
      );
      expect(response.status).toBe(200);
      expect(response.headers.get('Content-Type')).toContain('text/html');
    });
  });

  it('redirects to the source URL when the PDF is too big to deploy', async () => {
    // No PDF asset — scripts/build.sh leaves files over 25 MiB out of dist/.
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(makeContext({ url: rawUrl, env }));

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(SOURCE_URL);
  });

  it('redirects on mobile too, where the viewer wrapper is skipped', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(
      makeContext({
        url: `https://mergers.fyi${encodeURI(PDF_PATH)}`,
        env,
        userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
      }),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(SOURCE_URL);
  });

  it('redirects a lowercase matter ID to its canonical uppercase form', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(
      makeContext({
        url: `https://mergers.fyi${encodeURI(PDF_PATH.replace('MN-01068', 'mn-01068'))}?raw=1`,
        env,
      }),
    );

    expect(response.status).toBe(301);
    expect(response.headers.get('Location')).toBe(`https://mergers.fyi${encodeURI(PDF_PATH)}?raw=1`);
  });

  it('serves a not-found page when no source URL is known', async () => {
    const env = makeEnv({
      [dataPath]: jsonResponse({ ...MERGER_JSON, events: [{ title: 'No link' }] }),
    });
    const response = await onRequest(makeContext({ url: rawUrl, env }));

    expect(response.status).toBe(404);
    expect(response.headers.get('Content-Type')).toContain('text/html');
    await expect(response.text()).resolves.toContain('Document not found');
  });

  it('refuses to redirect to a non-http(s) source URL', async () => {
    const env = makeEnv({
      [dataPath]: jsonResponse({
        events: [{ url: 'javascript:alert(1)', url_gh: PDF_PATH }],
      }),
    });
    const response = await onRequest(makeContext({ url: rawUrl, env }));

    expect(response.status).toBe(404);
    expect(response.headers.get('Location')).toBeNull();
  });

  it('still renders the viewer wrapper for a desktop request', async () => {
    const env = makeEnv({ [PDF_PATH]: pdfResponse() });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(PDF_PATH)}`, env }),
    );

    expect(response.status).toBe(200);
    expect(response.headers.get('Content-Type')).toContain('text/html');
    // The same URL redirects a phone, so a shared cache must not keep it.
    expect(response.headers.get('Cache-Control')).toBe('private, max-age=3600');
    expect(response.headers.get('Vary')).toBe('User-Agent');
    await expect(response.text()).resolves.toContain('?raw=1');
  });

  it('sends a phone to the raw PDF, which has a URL of its own to cache', async () => {
    const userAgent = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)';
    const env = makeEnv({ [PDF_PATH]: pdfResponse() });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(PDF_PATH)}`, env, userAgent }),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(rawUrl);
    expect(response.headers.get('Cache-Control')).toBe('private, max-age=3600');
    expect(response.headers.get('Vary')).toBe('User-Agent');

    // The redirect ends there: ?raw=1 is the asset, untouched, for a phone too.
    const asset = pdfResponse();
    const raw = await onRequest(
      makeContext({ url: rawUrl, env: makeEnv({ [PDF_PATH]: asset }), userAgent }),
    );
    expect(raw).toBe(asset);
  });
});

// The pipeline deletes byte-identical re-uploads of a document
// (scripts/document_versions.py) and lists their old paths on the surviving
// event, so links to an old copy keep working.
describe('retired duplicate redirect', () => {
  const OLD_PATH = '/mergers/MN-30003/Questionnaire - 9 Feb 2026_0.pdf';
  const NEW_PATH = '/mergers/MN-30003/Questionnaire - 9 Feb 2026_4.pdf';
  // A function, as a Response body can only be read once.
  const retiredData = () => ({
    '/data/mergers/MN-30003.json': jsonResponse({
      events: [{
        title: 'Questionnaire',
        url: 'https://www.accc.gov.au/system/files/Questionnaire%20-%209%20Feb%202026_4.docx',
        url_gh: NEW_PATH,
        retired_url_gh: [OLD_PATH],
      }],
    }),
  });

  it('redirects a raw request for a retired copy to the surviving one', async () => {
    const env = makeEnv({ ...retiredData(), [NEW_PATH]: pdfResponse() });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(OLD_PATH)}?raw=1`, env }),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(`https://mergers.fyi${encodeURI(NEW_PATH)}?raw=1`);
  });

  it('redirects the viewer page too, so it names the document served', async () => {
    const env = makeEnv({ ...retiredData(), [NEW_PATH]: pdfResponse() });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(OLD_PATH)}`, env }),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(`https://mergers.fyi${encodeURI(NEW_PATH)}`);
  });

  it('serves a retired path that is somehow still deployed rather than redirecting', async () => {
    const env = makeEnv({ ...retiredData(), [OLD_PATH]: pdfResponse() });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(OLD_PATH)}?raw=1`, env }),
    );

    expect(response.status).toBe(200);
    expect(response.headers.get('Content-Type')).toBe('application/pdf');
  });

  it('never redirects outside the matter', async () => {
    const env = makeEnv({
      '/data/mergers/MN-30003.json': jsonResponse({
        events: [{ url_gh: '/mergers/MN-99999/Other.pdf', retired_url_gh: [OLD_PATH] }],
      }),
    });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(OLD_PATH)}?raw=1`, env }),
    );

    expect(response.status).toBe(404);
  });
});

describe('document not found', () => {
  const missingUrl = 'https://mergers.fyi/mergers/MN-01068/Not%20a%20real%20document.pdf';

  it('shows the miss in the viewer chrome with a link back to the matter', async () => {
    // Without this the SPA shell would treat the filename as a slug and send
    // the reader to the matter page with no explanation.
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(makeContext({ url: missingUrl, env }));
    const html = await response.text();

    expect(response.status).toBe(404);
    expect(html).toContain('Document not found');
    expect(html).toContain('Not a real document.pdf');
    expect(html).toContain('href="/mergers/MN-01068/woolworths-coles-kalgoorlie"');
    expect(html).toContain('noindex');
    expect(html).not.toContain('<object');
  });

  it('links to the merger list when the matter itself does not exist', async () => {
    const env = makeEnv({});
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-99999/Anything.pdf', env }),
    );
    const html = await response.text();

    expect(response.status).toBe(404);
    expect(html).toContain('href="/mergers"');
    expect(html).toContain('Browse all mergers');
  });

  it('serves the not-found page on mobile too', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(
      makeContext({
        url: missingUrl,
        env,
        userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
      }),
    );

    expect(response.status).toBe(404);
    await expect(response.text()).resolves.toContain('Document not found');
  });

  it('sends a desktop reader straight to the source URL for an undeployed PDF', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(
      makeContext({ url: `https://mergers.fyi${encodeURI(PDF_PATH)}`, env }),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get('Location')).toBe(SOURCE_URL);
  });
});

describe('matter ID case redirect', () => {
  it('redirects a bare lowercase matter ID to its uppercase form', async () => {
    const env = makeEnv({});
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/mn-01068', env }),
    );

    expect(response.status).toBe(301);
    expect(response.headers.get('Location')).toBe('https://mergers.fyi/mergers/MN-01068');
  });

  it('redirects a lowercase matter ID followed by a slug, preserving the slug', async () => {
    const env = makeEnv({});
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/wa-70017/some-readable-slug', env }),
    );

    expect(response.status).toBe(301);
    expect(response.headers.get('Location')).toBe(
      'https://mergers.fyi/mergers/WA-70017/some-readable-slug',
    );
  });

  it('leaves an already-uppercase matter ID alone and passes it through', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-01068', env }),
    );

    // Not a bot, not a .pdf request — falls through to context.next(), whose
    // stand-in here returns the 599 sentinel (see makeContext above).
    expect(response.status).toBe(599);
  });
});

describe('stale slug redirect', () => {
  // MERGER_JSON's name slugifies to this.
  const current = 'https://mergers.fyi/mergers/MN-01068/woolworths-coles-kalgoorlie';
  const env = () => makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });

  it('sends a slug from an earlier name to the current one', async () => {
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-01068/coles-kalgoorlie?ref=x', env: env() }),
    );

    expect(response.status).toBe(301);
    expect(response.headers.get('Location')).toBe(`${current}?ref=x`);
    // Not cached for good: a name can change back.
    expect(response.headers.get('Cache-Control')).toBe('public, max-age=86400');
  });

  it('redirects bots too, before the link-preview page', async () => {
    const response = await onRequest(
      makeContext({
        url: 'https://mergers.fyi/mergers/MN-01068/coles-kalgoorlie',
        env: env(),
        userAgent: 'LinkedInBot/1.0',
      }),
    );

    expect(response.status).toBe(301);
    expect(response.headers.get('Location')).toBe(current);
  });

  it('passes the current slug through', async () => {
    const response = await onRequest(makeContext({ url: current, env: env() }));
    expect(response.status).toBe(599);
  });

  it('leaves the bare matter URL alone', async () => {
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-01068', env: env() }),
    );
    expect(response.status).toBe(599);
  });

  it('passes through when the matter has no detail file', async () => {
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-99999/anything', env: env() }),
    );
    expect(response.status).toBe(599);
  });

  it('never treats a document path as a slug', async () => {
    // A .docx (not .pdf) passes through to the static asset untouched.
    const response = await onRequest(
      makeContext({ url: 'https://mergers.fyi/mergers/MN-01068/notice.docx', env: env() }),
    );
    expect(response.status).toBe(599);
  });
});

describe('link-preview page for bots', () => {
  const detailUrl = 'https://mergers.fyi/mergers/MN-01068';
  const bot = 'LinkedInBot/1.0 (compatible; Mozilla/5.0; Apache-HttpClient +http://www.linkedin.com)';

  async function ogPage(merger) {
    const env = makeEnv({ [dataPath]: jsonResponse(merger) });
    const response = await onRequest(makeContext({ url: detailUrl, env, userAgent: bot }));
    return response.text();
  }

  it('declares the 2x size for a milestone card', async () => {
    const html = await ogPage({ ...MERGER_JSON, og_card: 'cleared-by-the-accc.png' });
    expect(html).toContain('<meta property="og:image" content="https://mergers.fyi/og/cleared-by-the-accc.png" />');
    expect(html).toContain('<meta property="og:image:width" content="2400" />');
    expect(html).toContain('<meta property="og:image:height" content="1260" />');
  });

  it('keeps the shared image at its own size', async () => {
    const html = await ogPage(MERGER_JSON);
    expect(html).toContain('<meta property="og:image" content="https://mergers.fyi/og-image.png" />');
    expect(html).toContain('<meta property="og:image:width" content="1200" />');
    expect(html).toContain('<meta property="og:image:height" content="630" />');
  });

  it('does not include a self-redirecting script and marks bot responses private with Vary: User-Agent', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const response = await onRequest(makeContext({ url: detailUrl, env, userAgent: bot }));
    expect(response.headers.get('Cache-Control')).toBe('private, max-age=3600');
    expect(response.headers.get('Vary')).toBe('User-Agent');
    const html = await response.text();
    expect(html).not.toContain('window.location.replace');
  });

  it('passes in-app mobile browsers through instead of serving bot HTML', async () => {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    for (const ua of [
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Slack/24.08.10',
      'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Mobile Safari/537.36 WhatsApp/2.24.1',
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Flipboard/4.2',
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Tumblr/30.0',
    ]) {
      const response = await onRequest(makeContext({ url: detailUrl, env, userAgent: ua }));
      expect(response.status).toBe(599);
    }
  });

  it("still serves link-preview HTML to those apps' own preview fetchers", async () => {
    for (const ua of [
      'Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)',
      'WhatsApp/2.23.20.0 A',
      'Tumblr/14.0.835.186',
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.11; rv:49.0) Gecko/20100101 Firefox/49.0 (FlipboardProxy/1.2; +http://flipboard.com/browserproxy)',
    ]) {
      const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
      const response = await onRequest(makeContext({ url: detailUrl, env, userAgent: ua }));
      expect(response.status).toBe(200);
      expect(await response.text()).toContain('og:title');
    }
  });
});

describe('skipping the data fetch for a current slug', () => {
  const template = readFileSync('index.html', 'utf8');
  const html = { 'Content-Type': 'text/html; charset=utf-8' };
  const currentPath = '/mergers/MN-01068/woolworths-coles-kalgoorlie';
  const oldPath = '/mergers/MN-01068/coles-kalgoorlie';

  // The page the build stamps for a matter of this name, from the real template.
  const prerendered = (name) =>
    renderPage(template, mergerMeta({ ...MERGER_JSON, merger_id: 'MN-01068', merger_name: name }), '<main></main>');

  async function request(path, page, userAgent) {
    const env = makeEnv({ [dataPath]: jsonResponse(MERGER_JSON) });
    const dataFetch = vi.spyOn(env.ASSETS, 'fetch');
    const context = makeContext({ url: `https://mergers.fyi${path}`, env, userAgent });
    context.next = vi.fn(async () => page);
    const response = await onRequest(context);
    return { response, dataFetch, next: context.next };
  }

  it('serves the prerendered page whole, without reading the data', async () => {
    const body = prerendered(MERGER_JSON.merger_name);
    const page = new Response(body, { headers: { ...html, ETag: '"abc"' } });
    const { response, dataFetch, next } = await request(currentPath, page);

    expect(response.status).toBe(200);
    expect(response.headers.get('ETag')).toBe('"abc"');
    expect(await response.text()).toBe(body);
    expect(dataFetch).not.toHaveBeenCalled();
    expect(next).toHaveBeenCalledTimes(1);
  });

  it('finds the canonical link when it is split across chunks', async () => {
    const body = prerendered(MERGER_JSON.merger_name);
    const bytes = new TextEncoder().encode(body);
    const stream = new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += 7) controller.enqueue(bytes.slice(i, i + 7));
        controller.close();
      },
    });
    const { response, dataFetch } = await request(currentPath, new Response(stream, { headers: html }));

    expect(await response.text()).toBe(body);
    expect(dataFetch).not.toHaveBeenCalled();
  });

  it('redirects a stale slug answered with the SPA shell', async () => {
    const { response } = await request(oldPath, new Response(template, { headers: html }));
    expect(response.status).toBe(301);
    expect(new URL(response.headers.get('Location')).pathname).toBe(currentPath);
  });

  it('redirects a stale slug answered with its old page from an earlier deployment', async () => {
    // Pages replays it from its preservation cache for up to a week, marked
    // noindex. Its canonical link is the old URL, so the body alone looks right.
    const page = new Response(prerendered('Coles Kalgoorlie'), {
      headers: { ...html, 'X-Robots-Tag': 'noindex' },
    });
    const { response } = await request(oldPath, page);
    expect(response.status).toBe(301);
    expect(new URL(response.headers.get('Location')).pathname).toBe(currentPath);
  });

  it('checks the data for a 304, which says nothing about the page', async () => {
    const stale = await request(oldPath, new Response(null, { status: 304 }));
    expect(stale.response.status).toBe(301);

    const current = await request(currentPath, new Response(null, { status: 304 }));
    expect(current.response.status).toBe(304);
    expect(current.next).toHaveBeenCalledTimes(1);
  });

  it('checks the data for a response that is not HTML', async () => {
    const page = new Response(prerendered(MERGER_JSON.merger_name), {
      headers: { 'Content-Type': 'text/plain' },
    });
    const { response, dataFetch } = await request(currentPath, page);
    expect(response.status).toBe(200);
    expect(dataFetch).toHaveBeenCalledTimes(1);
  });

  it('gives up on a body with no end to its head', async () => {
    let sent = 0;
    const stream = new ReadableStream({
      pull(controller) {
        sent += 1024;
        // Errors rather than running for ever if the cap is ever lost.
        if (sent > 1024 * 1024) controller.error(new Error('read past the cap'));
        else controller.enqueue(new TextEncoder().encode('x'.repeat(1024)));
      },
    });
    const { response, dataFetch } = await request(currentPath, new Response(stream, { headers: html }));
    expect(response.status).toBe(200);
    expect(dataFetch).toHaveBeenCalledTimes(1);
    expect(sent).toBeLessThan(128 * 1024);
    await response.body.cancel();
  });

  it('still serves bots the link-preview page', async () => {
    const page = new Response(prerendered(MERGER_JSON.merger_name), { headers: html });
    const { response, dataFetch, next } = await request(currentPath, page, 'LinkedInBot/1.0');

    expect(response.status).toBe(200);
    expect(await response.text()).toContain('og:title');
    expect(next).not.toHaveBeenCalled();
    // One read of the data both checks the slug and fills the page.
    expect(dataFetch).toHaveBeenCalledTimes(1);
  });
});
