# Phase 6: GitHub Actions & Documentation

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [ ] Red: If GitHub Secret auto-update is enabled, write unit tests in `tests/test_credentials.py` for the GitHub Secrets API updater (NaCl sealed-box encryption + PUT request via `httpx2.MockTransport`).
- [ ] Green: Implement optional GitHub Secret updater (if confirmed) and wire into `resolve_store()`.
- [ ] Add `.github/workflows/sync.yml` for scheduled and manual (`workflow_dispatch`) sync runs.
- [ ] Add `.github/workflows/ci.yml` to run `uv run pytest` and `uv run ruff check` on pushes and PRs.
- [ ] Update `README.md` with setup instructions for local keyring, GitHub Secrets, local `--github` testing, and all CLI flags/examples.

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
  - `GARMIN_USERNAME`, `GARMIN_PASSWORD`, `GARMIN_TOKENS`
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

Document:
- Overview and supported services (Withings -> Garmin, TrainerRoad, Zwift).
- Installation and local development (`uv sync --group dev`, `uv run pytest`, `uv run ruff check`).
- Local setup via `weightsync config` (and per-service `weightsync config withings`, etc.).
- Credential backends: automatic detection (`GITHUB_ACTIONS=true` vs local keychain), `--github` and `--keychain` overrides, and how to test GitHub mode locally with env vars (`WITHINGS_*`, `GARMIN_*`, etc.).
- Complete CLI command and flag reference (`--help`, `--version`, `-v`, `-vv`, `--debug`, `--github`, `--keychain`, `--days`, `--dry-run`, `config`, `sync`).
- GitHub Actions setup: required repository secrets and workflow triggers.

## Verification

```sh
uv run pytest
uv run ruff check src tests
uv run weightsync --help
uv run weightsync config --help
uv run weightsync sync --help
```
