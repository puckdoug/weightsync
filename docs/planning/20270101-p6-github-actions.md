# Phase 6: GitHub Actions & Documentation

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [x] Red: Test GitHub environment secret updates and safe token persistence with mocked APIs.
- [x] Green: Implement GitHub environment secret updater and fail-safe refresh persistence.
- [x] Red: Test CI and sync workflow structure.
- [x] Green: Add scheduled/manual sync and CI workflows.
- [x] Docs: Update `README.md` with setup, operation, security, and recovery.
- [x] Red: Test twice-daily Central European scheduling and all three default destinations.
- [x] Green: Schedule and document twice-daily sync.
- [x] Docs: Add [GITHUB-SETUP.md](../../GITHUB-SETUP.md) with deployment, token handoff, and recovery steps, including public-log and Garmin duplicate risks.

## Token persistence

Use GitHub environment `weightsync`. Store `WITHINGS_REFRESH_TOKEN` and, if used, `GARMIN_TOKENS` as environment secrets. `GH_SECRET_TOKEN` is a fine-grained PAT limited to this repository with **Environments: write**; the built-in `GITHUB_TOKEN` cannot update environment secrets. Other credentials may be environment or repository secrets.

GitHub reads repository secrets at queue time and environment secrets at job start. The workflow serializes runs with a shared concurrency group; pending runs may be replaced by a newer pending run. Environment protection rules or other workflows using these credentials must not bypass this serialization.

The updater preflights the environment public key, uses PyNaCl's sealed box to encrypt the new token, and calls GitHub's environment secret API. A refresh persists `WITHINGS_REFRESH_TOKEN` before the access token is used. GitHub Actions sync fails before Withings access if persistence configuration is missing, and fails before using a new access token if persistence fails. A lost response or interruption can still require reauthorization. Local runs and other clients sharing the same Withings authorization are not serialized; do not run them concurrently or rotate that token elsewhere without updating the environment secret.

## Workflows

- `ci.yml`: push and pull request; read-only checkout, pinned actions, locked dependencies, Ruff, ty, and pytest. No secrets.
- `sync.yml`: 05:15 and 21:15 UTC (06:15 and 22:15 CET; 07:15 and 23:15 CEST), plus manual dispatch, main branch only; validated `days` and space-separated destinations in POSIX `sh`; empty destinations select Garmin, TrainerRoad, and Zwift. Uses environment `weightsync` and a non-cancelling concurrency group. The PAT and service secrets are available only to the sync step. GitHub may delay or drop scheduled runs and disables schedules in public repositories after 60 days of inactivity; two attempts do not guarantee a daily sync.
- `--dry-run` still refreshes Withings credentials. GitHub runs require the updater even for screen-only or dry-run operations.

## Verification

```sh
uv run --locked pytest
uv run --locked ruff check src tests
uv run --locked ty check src tests
```

Workflow tests use mocked HTTP and local encryption; a real GitHub Actions run must be verified after deployment and environment setup.
