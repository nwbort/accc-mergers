# Cloudflare Workers

Standalone Workers, each deployed on its own with `wrangler` and each
independent of the Cloudflare Pages project that serves the site.

**Every directory here is named after the Worker it deploys** — the
directory name matches `name` in its `wrangler.toml` and the name shown in
the Cloudflare dashboard, so `workers/<name>/` is always where `<name>`
lives.

| Directory | Trigger | What it does |
| --- | --- | --- |
| [`mergers-digest-signup/`](mergers-digest-signup/) | HTTP | Public API for the site: `POST /` (weekly-digest signup via Resend + Turnstile) and `POST /feedback` (writes to the `mergers-feedback` D1 database). Also holds the key-admin script for the API ([`docs/api.md`](../docs/api.md)). |
| [`accc-register-watcher/`](accc-register-watcher/) | Email | Bound to a Cloudflare Email Routing address subscribed to the ACCC register update mailing list. Fires a `repository_dispatch` (`new_merger_detected`) so [`pipeline.yml`](../.github/workflows/pipeline.yml) runs immediately. |

## Layout convention

Each Worker directory follows the same shape:

```
workers/<worker-name>/
├── README.md        # what it does, setup, deploy
├── package.json     # pinned wrangler + the standard scripts below
├── wrangler.toml    # name/main/bindings; documents its secrets, never holds them
└── src/
    └── index.js     # entry point (main = "src/index.js")
```

and the same npm scripts, so you never have to look them up (except that
`mergers-digest-signup` has no `tail` script yet — use `npx wrangler tail`):

```bash
npm install
npm run dev          # local wrangler dev server
npm run deploy:dry   # build without uploading
npm run deploy       # production deploy
npm run tail         # stream live logs
```

Secrets are never committed. Each `wrangler.toml` lists the
`wrangler secret put ...` commands its Worker needs in a comment.

## CI

[`workers-test.yml`](../.github/workflows/workers-test.yml) (pull requests
touching `workers/**`, plus manual `workflow_dispatch`) walks every directory
here and runs `npm ci`, `npm test --if-present`, `npm run deploy:dry`, then
[`check-starts.sh`](check-starts.sh), which starts the Worker with
`wrangler dev --local` and passes once it answers with any HTTP status. It
finds Workers by globbing `workers/*/package.json`, so a new Worker directory
following the layout above is picked up with no change to the workflow. Both
Workers have a test suite today; one added without is still bundled,
validated and started. To run the start check by hand, after `npm install`:

```bash
bash workers/check-starts.sh workers/<worker-name>   # from the repo root
```

## Deploying from GitHub

[`deploy-workers.yml`](../.github/workflows/deploy-workers.yml) deploys
`accc-register-watcher` and `mergers-digest-signup` with `wrangler deploy`:

- **On push to `main`** touching a Worker's directory, it deploys just that
  Worker (both, if the workflow file itself changed), after re-running its
  `npm test`.
- **By hand**: Actions → *Deploy Workers* → *Run workflow*, choosing one
  Worker or both.

It needs two repository secrets (Settings → Secrets and variables →
Actions):

| Secret | Value |
| --- | --- |
| `CLOUDFLARE_API_TOKEN` | A Cloudflare API token from the **Edit Cloudflare Workers** template, scoped to this account. Deploying the site from Actions needs **Cloudflare Pages: Edit** added to it, and syncing PDFs to R2 uses the template's **Workers R2 Storage: Edit** (see [`docs/deployment.md`](../docs/deployment.md#who-deploys-the-site)). |
| `CLOUDFLARE_ACCOUNT_ID` | The account ID (dashboard → Workers & Pages, right-hand sidebar). |

Without them a push run skips with a notice and a manual run fails. A deploy
replaces each Worker's code and `[vars]` from `wrangler.toml` but leaves its
`wrangler secret put` secrets alone, so those are still set once, by hand.

## What is *not* here

Two pieces of Cloudflare config have to stay at the repository root and
cannot be moved under `workers/`:

- **`/wrangler.toml`** — the **Pages** project config (`mergers-fyi`),
  not a Worker. Wrangler reads it from the project root.
- **`/functions/`** — [Pages Functions](https://developers.cloudflare.com/pages/functions/),
  which run on the Pages project alongside the SPA. Pages requires the
  directory to sit at the build root. See [`functions/README.md`](../functions/README.md).

## Shared state

`mergers-digest-signup` and the Pages project (for the API) both bind the
**same** `mergers-feedback` D1 database. `database_id` is duplicated in that
Worker's `wrangler.toml` and the root one: change one, change the other. The
schema lives in
[`mergers-digest-signup/schema.sql`](mergers-digest-signup/schema.sql).
