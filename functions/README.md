# Cloudflare Pages Functions

[Pages Functions](https://developers.cloudflare.com/pages/functions/)
that run on the same project that serves the React SPA. They intercept
specific URLs before falling through to the static asset bundle.

These are **not** standalone Workers — those live under
[`workers/`](../workers/), one directory each. This directory has to stay at
the repository root because Pages resolves `functions/` relative to the build
root (see the root `wrangler.toml`), and because frontend tests (the slug and
`og_card` sync checks in `slug.test.js` and `pageMeta.test.js`, and
`pdfViewerFunction.test.js`) import `mergers/[matter]/[[path]].js` by a
relative path into this directory.

## Routes

| Path | File | Behaviour |
| --- | --- | --- |
| `/mergers/{mn,wa}-NNNNN[/...]` (lower-case ID) | `mergers/[matter]/[[path]].js` | `301` to the same URL with the matter ID upper-cased (the rest of the path untouched), before any other handling. |
| `/mergers/{MN,WA}-NNNNN/<slug>` (a slug that isn't the current one) | `mergers/[matter]/[[path]].js` | `301`s to the matter's current `/mergers/{id}/{slug}`, keeping the query string, for everyone including bots. The slug follows the matter's name, and the ACCC sometimes retitles a matter soon after listing it (MN-25063), leaving the old slug behind in search engines and links. Cached for a day, not for good, since a name can change back. Only a segment shaped like a slug (letters, digits, hyphens) is checked, so a document path never costs a data fetch. A reader's request doesn't either when the static page that comes back is provably the current one (its canonical link is this URL, and it isn't an old page Pages is replaying from an earlier deployment). The bare `/mergers/{id}` and a matter with no detail file pass through. |
| `/mergers/{MN,WA}-NNNNN[/<slug>]` (link-preview bots only) | `mergers/[matter]/[[path]].js` | A minimal page of Open Graph tags for the matter, with `og:image` pointing at its generic milestone card in `/og/` (the detail file's `og_card`, else the shared `og-image.png`). Everyone else falls through to the SPA, including people in those apps' in-app browsers: the bot list matches a fetcher's own token, never a bare app name. Sent `private` with `Vary: User-Agent`, since the URL answers bots and readers differently. |
| `/mergers/{MN,WA}-NNNNN/<file>.pdf` | `mergers/[matter]/[[path]].js` | Wraps the underlying PDF in a custom viewer (`_lib/pdf-viewer.js`) on desktop browsers. Mobile UAs are `302`d to `?raw=1`, which serves the raw PDF to everyone (from the R2 bucket bound as `PDFS` when there is one, else from the deployment through `env.ASSETS`; see [`docs/deployment.md`](../docs/deployment.md#pdfs-in-r2), which also covers how long each is cached and how to purge one) and is the only form a shared cache may keep: the bare URL's response depends on the UA, so it is `private` with `Vary: User-Agent`. If the file doesn't come back as a PDF (documents over Pages' 25 MiB limit are left out of the deployment by `scripts/build.sh`), it `302`s to the document's source URL from the matter's event data. Every form checks the file first: a byte-identical duplicate the pipeline deleted (listed in its event's `retired_url_gh`; see `scripts/document_versions.py`) `302`s to the copy that replaced it, keeping `?raw`; an undeployed document with a source URL `302`s there, and a path matching neither gets a `404` "Document not found" page in the viewer's chrome, linking back to the matter (or to `/mergers` if the matter doesn't exist) — rather than the SPA shell, which would read the filename as a slug and silently land on the matter page. Those last three are cached for five minutes, or not at all if R2 failed. `GET` and `HEAD` only: `OPTIONS` gets the CORS headers and anything else a `405`. |
| `/data/api/**` | `data/api/[[path]].js` | The API ([`docs/api.md`](../docs/api.md)). Serves each extensionless endpoint (`/data/api/v1/mergers`) from the `.json` file of the same name through `env.ASSETS` (`304` against the client's `ETag`); a `.json` URL itself is a `404`, as is any path Pages would answer with the SPA shell. When `API_REQUIRE_KEY` (root `wrangler.toml`) is anything but `"false"`, checks `Authorization: Bearer <key>` against `api_keys` in D1 (`API_DB`): `401` for a missing, unknown or revoked key, `503` — never the data — when the database isn't bound or can't be read. Counts every request served in `api_usage`. |

## Files

- `_lib/pdf-viewer.js` — Shared HTML/CSS for the PDF viewer banner
  (back link, document name, download button).
- `_lib/pdf-bucket.js` — Reads a PDF from the R2 bucket, answering a
  conditional request with a `304` and setting the headers `public/_headers`
  gives a deployed one, which Pages doesn't add to a Function's response. Tested
  in `frontend/src/utils/__tests__/pdfBucket.test.js`.
- `data/api/[[path]].js` — serves (and, when switched on, gates) the API. Tested in
  `frontend/src/utils/__tests__/apiFunction.test.js`.
- `mergers/[matter]/[[path]].js` — Pages Function entry point. Uses
  `[[path]]` to capture nested filenames under a matter directory.

Functions are deployed with the frontend; no separate build step.
