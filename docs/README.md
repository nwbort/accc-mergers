# Documentation

This directory contains all project documentation for the ACCC Mergers Tracker.

## Contents

- [deployment.md](deployment.md) - Deployment guide, architecture, and CI/CD workflows
- [commentary.md](commentary.md) - Commentary details and structure
- [walkthrough.md](walkthrough.md) - Linear code walkthrough covering the data pipeline, frontend, and GitHub Actions automation
- [accessibility.md](accessibility.md) - WCAG 2.2 AA target, how to run the axe audit, and the frontend conventions that keep it passing
- [atproto.md](atproto.md) - Publishing the register into the ATmosphere: the `mergers.fyi` handle, the `fyi.mergers.*` lexicons and records, and the Bluesky posts
- [linkedin.md](linkedin.md) - Posting the same milestones to LinkedIn through a Make.com scenario, and the manual share-link fallback
- [notifications.md](notifications.md) - ntfy push notifications for the workflows that open a PR or issue for review
- [android-push.md](android-push.md) - Push notifications to the Android and iOS apps over Firebase Cloud Messaging topics, and how to set them up
- [adr-raw-data-storage.md](adr-raw-data-storage.md) - ADR: where the raw scraped data (`data/raw/`) should live

## Related Documentation

- [Main README](../README.md) - Project overview, features, and quick start
- [Frontend README](../frontend/README.md) - Frontend-specific documentation
- [Workers README](../workers/README.md) - Index of the standalone Cloudflare Workers and their layout convention
