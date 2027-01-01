# Phase 6: GitHub Actions & Documentation

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [x] Red: Test GitHub environment secret updates and safe token persistence with mocked APIs.
- [x] Green: Implement GitHub environment secret updater, fail-safe refresh persistence, and Actions configuration.
- [x] Red: Test CI and sync workflow structure.

Decision: Use a dedicated `weightsync` GitHub environment for rotating `WITHINGS_REFRESH_TOKEN` and `GARMIN_TOKENS`. A fine-grained PAT (`GH_SECRET_TOKEN`) requires repository Environments: write. Environment secrets are read when the job starts, unlike repository secrets, which are read when queued. Serialize sync jobs and persist the refresh token before using the new access token. Independent local or external clients must not share this authorization concurrently.
- [ ] Add `.github/workflows/sync.yml` for scheduled and manual (`workflow_dispatch`) sync runs.
- [ ] Add `.github/workflows/ci.yml` to run `uv run pytest` and `uv run ruff check` on pushes and PRs.
- [ ] Docs: Update `README.md` with GitHub Actions workflow setup, triggers, and a final review against the implemented CLI.

## Workflows

### `.github/workflows/ci.yml`
- Triggers: `push`, `pull_request`.
- Steps:
  1. `actions/checkout`
  2. `astral-sh/setup-uv` with Python `3.15`
  3. `uv sync --locked --group dev`
  4. `uv run ruff check src tests`
  5. `uv run ty check src tests`
  6. `uv run pytest`

### `.github/workflows/sync.yml`
- Triggers:
  - `schedule`: daily cron (e.g. `0 13 * * *`, configurable).
  - `workflow_dispatch`: optional `destinations` input (space-separated subset or empty for all) and `days` input (default `7`).
- Environment variables mapped from GitHub Repository Secrets:
  - `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`, `WITHINGS_CALLBACK_URL`, `WITHINGS_ACCESS_TOKEN`, `WITHINGS_REFRESH_TOKEN`, `WITHINGS_USER_ID`
  - `GARMIN_EMAIL`, `GARMIN_PASSWORD`, `GARMIN_TOKENS`
  - `TRAINERROAD_USERNAME`, `TRAINERROAD_PASSWORD`
  - `ZWIFT_USERNAME`, `ZWIFT_PASSWORD`, `ZWIFT_RIDER_ID`
  - Optional: `GH_SECRET_TOKEN` (if automated secret rotation back to GitHub Secrets is enabled)
- Steps:
  1. `actions/checkout`
  2. `astral-sh/setup-uv` with Python `3.15`
  3. `uv sync --locked`
  4. `uv run weightsync sync --days "${{ inputs.days || '7' }}" ${{ inputs.destinations }}`
     (Auto-detects `GITHUB_ACTIONS=true` and uses `EnvSecretStore` automatically.)

## `README.md` Updates

Add and verify:
- GitHub Actions setup: `.github/workflows/sync.yml` triggers (cron + `workflow_dispatch`), required repository secrets, and CI checks (`.github/workflows/ci.yml`).
- Final pass verifying all CLI flags, commands, env vars, and status notes match the implemented code.

## Verification

```sh
uv run pytest
uv run ruff check src tests
uv run ty check src tests
uv run weightsync --help
uv run weightsync config --help
uv run weightsync sync --help
```
