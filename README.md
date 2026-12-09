# Spec coding tryout

This repository is fully spec-coded using Codex with little to no interaction beside the original prompt as a test to see how far spec-coding with requirements up front can be taken using Sol 5.6. Using Matt Pocock's grill-me I've defined requirements which can be found in docs/. Afterwards, an implementation loop was used to implement each phase accordingly with a seperate reviewer for both the requirements and the potential drift to keep the project aligned.




# Minilog

Minilog is a privacy-first, self-hosted baby-care log designed for fast, one-handed use on mobile devices. The installable React PWA talks only to its same-origin FastAPI service; the service is the sole owner of a concrete SQLAlchemy/SQLite database.

It records breastfeeding, bottles, solid food, sleep, diapers, pumping, measurements, medication administrations, and notes. It also provides shared household accounts, foreground synchronization, offline creation, seven-day charts, profile pictures, English/Japanese PiyoLog text migration, and checked data export and recovery.

## Quick start with Compose

Linux with Docker Engine and Compose v2, or Podman with a Compose provider, is the only runtime prerequisite. Copy `.env.example` to `.env`, keep that file private, and generate a one-time setup token:

```sh
cp .env.example .env
openssl rand -base64 32
```

Put the generated value in `.env` as `MINILOG_SETUP_TOKEN`. The default `docker-compose.yml` builds the backend and frontend from this checkout. Pull and start the source-build stack:

```sh
docker compose up -d --build
```

For a server that should use published images without local builds, follow the [image-only deployment instructions](./docs/DEPLOYMENT.md#docker-hub-image-only-deployment), which use `docker compose -f docker-compose.images.yml` and explicit backend/frontend image references.

Open `http://localhost:8080`, enter the setup token, and create the first Owner. The SQLite database and application-managed recovery artifacts live only in the `minilog-data` volume.

Podman users can substitute `podman compose` for every `docker compose` command. Local-network HTTP is useful for initial testing, but browsers generally require HTTPS (or `localhost`) for installation, service workers, and reliable offline behavior. Use the HTTPS or private-VPN deployment described in [Deployment](./docs/DEPLOYMENT.md) before relying on the PWA from a phone.

After the first Owner exists, clear `MINILOG_SETUP_TOKEN` in `.env` and recreate both containers with `docker compose up -d --force-recreate api web`. Setup stays disabled by the database state; the token is no longer needed or logged.

For access beyond the local machine, place Minilog behind an HTTPS reverse proxy or a private VPN and set:

```dotenv
MINILOG_PUBLIC_ORIGIN=https://minilog.example.test
MINILOG_SECURE_COOKIES=true
```

Minilog deliberately does not provision DNS, certificates, port forwarding, hosted identity, or a cloud relay.

## Local development

Use Python 3.12 or 3.13 and Node.js 22.13+ with Corepack. `frontend/package.json` pins pnpm 11.19.0; use Corepack so the project-pinned version is selected, and keep installs lockfile-frozen. If Corepack and pnpm are not on `PATH`, bootstrap the pinned pnpm with npm exec:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e './backend[dev]'
npm exec --yes --package=pnpm@11.19.0 -- pnpm --dir frontend install --frozen-lockfile
MINILOG_DATABASE_URL=sqlite:///./data/minilog.db .venv/bin/alembic -c backend/alembic.ini upgrade head
```

Run the API and PWA in separate terminals:

```sh
cd backend
MINILOG_PUBLIC_ORIGIN=http://localhost:5173 MINILOG_SETUP_TOKEN=development-setup-token-change-me ../.venv/bin/uvicorn minilog.main:app --reload
```

```sh
cd frontend
VITE_API_TARGET=http://localhost:8000 corepack pnpm dev
```

Verify the repository with `make verify`. Regenerate the checked-in API contract after backend schema changes with `make openapi`, followed by `pnpm --dir frontend generate:api`.

### Frontend end-to-end tests

`make frontend-e2e` (or `corepack pnpm --dir frontend test:e2e`) builds the production frontend and runs the API-mocked Playwright suite in the `mobile-chromium` and `desktop-chromium` projects by default. Without Corepack/pnpm on `PATH`, run `npm exec --yes --package=pnpm@11.19.0 -- make frontend-e2e`. Playwright's configured `webServer` starts the loopback Node fixture server and stops it after the run; an already-running server is never reused. No Docker, Podman, backend service, or manual browser startup is used.

The browser version comes from the lockfile-pinned `@playwright/test` package. On first run, Playwright downloads its matching Chromium build into `${PLAYWRIGHT_BROWSERS_PATH}` or, by default, `${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright`; later runs verify/reuse that cache. Set `PLAYWRIGHT_BROWSERS_PATH` to an explicit writable cache when needed. These downloads require network access and enough disk space. Linux must also provide the shared libraries required by Playwright Chromium; browser launch errors list missing libraries. Diagnose them from that error and install the specific distro libraries through the normal approved platform provisioning process—`playwright install-deps` is not part of this non-root runner.

Ordinary Playwright test arguments can be forwarded, for example `corepack pnpm --dir frontend test:e2e -- --grep "offline"`. `E2E_PORT=NNNN` changes the fixture server and Playwright URL together when running concurrent worktrees; it must be a non-empty decimal TCP port from 1 through 65535, defaults to 4173 when unset, and fails rather than attaching to an occupied port. Set `E2E_FULL_MATRIX=1` to opt in to all configured projects (mobile WebKit, desktop Firefox, and both Chromium projects); the default Chromium path is the verified path, while the full matrix additionally downloads the pinned Firefox and WebKit browsers and requires their respective platform libraries.

## Migration, export, and recovery

PiyoLog migration is available to the Owner under Settings. Uploading an English or Japanese text export first produces a no-write preview. Confirmation preserves provenance and unknown lines; revised exports automatically replace unchanged imported records and require an explicit choice for locally corrected records.

Settings also provides a lossless, checksummed Minilog ZIP and a human-readable timeline CSV. Manual SQLite backup, checked restore, portable-export restore, and Owner-password recovery commands are documented in [Deployment](./docs/DEPLOYMENT.md).

## Privacy boundary

There are no ads, analytics, telemetry, remote fonts, CDN assets, vendor accounts, or third-party runtime requests. Session tokens are opaque and hashed at rest, passwords use Argon2id, mutations require CSRF validation, uploaded pictures are re-encoded with metadata removed, and request bodies never enter logs. See [Security](./docs/SECURITY.md) for the full threat model and operator responsibilities.

## Project documentation

- [Product contract](./docs/PRODUCT.md)
- [Architecture](./docs/ARCHITECTURE.md)
- [Concrete data model](./docs/DATA-MODEL.md)
- [Security and privacy model](./docs/SECURITY.md)
- [Deployment and recovery](./docs/DEPLOYMENT.md)
- [Repository delivery checklist](./docs/DELIVERY.md)
- [Implementation plan](./docs/IMPLEMENTATION-PLAN.md)
- [Nice-to-have backlog](./docs/NICE-TO-HAVE.md)
- [Domain language](./CONTEXT.md)
- [Architecture decisions](./docs/adr/)

Minilog is licensed under [AGPL-3.0-or-later](./LICENSE).
