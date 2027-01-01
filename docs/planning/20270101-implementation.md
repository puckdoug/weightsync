# WeightSync Implementation Plan

Date: 2027-01-01
Methodology: Strict Test-Driven Development (write failing tests first, then implement until `pytest`, `ruff`, and `ty` pass with zero warnings or errors).

## Implementation Checklist

### [Phase 0: Test Harness & Package Layout](20270101-p0-test-harness.md)
- [x] Configure `pytest`, `ruff`, and `ty` dev dependencies and `src/` package layout in `pyproject.toml`.
- [x] Red: Add baseline CLI tests in `tests/test_cli.py` covering existing flags and subcommands.
- [x] Green: Move `weightsync.py` to `src/weightsync/cli.py` and `src/weightsync/__init__.py`; verify `uv run pytest`, `uv run ruff check`, and `uv run ty check` pass.
- [x] Docs: Update `README.md` with `src/` project layout and `pytest`/`ruff`/`ty` dev commands.

### [Phase 1: Credentials Management](20270101-p1-credentials.md)
- [x] Red: Write unit tests in `tests/test_credentials.py` for backend auto-detection (`GITHUB_ACTIONS=true` vs local), `--github`/`--keychain` overrides, `KeyringStore`, `EnvSecretStore`, secret redaction, and missing-credential errors.
- [x] Green: Implement `src/weightsync/credentials.py`.
- [x] Red: Write CLI tests in `tests/test_cli.py` for `--github`, `--keychain` (mutually exclusive), and `weightsync config [service ...]`.
- [x] Green: Wire `--github`, `--keychain`, and `weightsync config` into `src/weightsync/cli.py`; verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with credential backends, `--github`/`--keychain`, `weightsync config`, keyring keys, and env vars.

#### P1.1: Dump Credentials (`weightsync config --print`)
- [x] Red: Write unit and CLI tests for `print_credentials()` and `weightsync config --print [service ...]`.
- [x] Green: Implement `print_credentials()` in `src/weightsync/credentials.py` and wire `--print` into `src/weightsync/cli.py`; verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with `weightsync config --print` usage and examples.

### [Phase 2: Fetch from Withings (Display Only)](20270101-p2-withings.md)
- [x] Red: Write unit tests in `tests/test_withings.py` for `WeightMeasurement` parsing, height/BMI/hydration calculations, OAuth2 token refresh and persistence, rate-limit/transient retry on `getmeas`, no-retry on token rotation, and table formatting.
- [x] Green: Implement `src/weightsync/models.py` and `src/weightsync/withings.py` using `httpx2`.
- [x] Red: Write tests in `tests/test_cli.py` and `tests/test_sync.py` for `weightsync sync` fetching from Withings, `--days`, and printing measurements to stdout.
- [x] Green: Implement initial `src/weightsync/sync.py`, wire Withings fetch + display into `weightsync sync` and interactive OAuth setup into `weightsync config withings`; verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with Withings OAuth setup, `--days`, and measurement output behavior.
- [x] Add `screen` destination (`weightsync sync screen`) for explicit stdout output; update docs and tests.

### [Phase 3: Update Garmin](20270101-p3-garmin.md)
- [x] Add `garminconnect` to `pyproject.toml` dependencies.
- [x] Red: Write unit tests in `tests/test_garmin.py` for token-first login, credential fallback, non-interactive MFA fail-fast, token JSON persistence, `add_body_composition()` upload mapping, and error handling.
- [x] Green: Implement `src/weightsync/garmin.py` and wire `garmin` destination into `src/weightsync/sync.py`.
- [x] Red & Green: Add sync tests in `tests/test_sync.py` for `sync garmin` and verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with Garmin sync, `GARMIN_TOKENS`, and non-interactive MFA behavior.

### [Phase 4: Update TrainerRoad](20270101-p4-trainerroad.md)
- [x] Red: Write unit tests in `tests/test_trainerroad.py` for login JSON POST with custom `User-Agent`, profile GET (`trainerroad-jsonformat: camel-case`), kg/lbs unit handling, skip-when-unchanged, PUT + read-back verification, and guaranteed logout.
- [x] Green: Implement `src/weightsync/trainerroad.py` using `httpx2` and wire `trainerroad` destination into `src/weightsync/sync.py`.
- [x] Red & Green: Add sync tests in `tests/test_sync.py` for `sync trainerroad` and verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with TrainerRoad sync and imperial/metric weight handling.

### [Phase 5: Update Zwift & Multi-Destination Sync](20270101-p5-zwift.md)
- [x] Red: Write unit tests in `tests/test_zwift.py` for `weight_in_grams()`, `ZwiftAuth` error redaction, profile GET and `rider_id` mismatch protection, skip-when-unchanged, no-retry PUT with `Source: zwift-web`, and post-PUT GET verification.
- [x] Green: Implement `src/weightsync/zwift.py` using `zdatafetch.auth.ZwiftAuth` and `httpx2`.
- [x] Red: Add multi-destination orchestration and CLI tests (all destinations, subsets, `--dry-run`, partial failures, exit codes, and safe debug logging).
- [x] Green: Complete `src/weightsync/sync.py` and CLI; verify `pytest`, `ruff`, and `ty` pass.
- [x] Docs: Update `README.md` with Zwift sync (`ZWIFT_RIDER_ID`), `--dry-run`, destination subsets, and exit codes.

### [Phase 6: GitHub Actions & Documentation](20270101-p6-github-actions.md)
- [x] Red: Test GitHub environment secret updates and safe token persistence.
- [x] Green: Implement GitHub environment secret updates and fail-safe token persistence.
- [x] Red: Test CI and sync workflow structure.
- [x] Add `.github/workflows/ci.yml` and `.github/workflows/sync.yml`.
- [x] Docs: Update `README.md` with GitHub Actions workflow setup, triggers, and final accuracy review.
- [x] Red: Test twice-daily Central European scheduling and all three default destinations.
- [x] Green: Schedule and document twice-daily sync.
- [x] Docs: Add [GITHUB-SETUP.md](../../GITHUB-SETUP.md) for deployment, credential handoff, and recovery.

---

## Architecture & Module Layout

```text
src/weightsync/
├── __init__.py          # Package version helper
├── cli.py               # Argument parser, logging setup, command dispatch
├── credentials.py       # CredentialStore backends, env/keyring resolution, config wizard
├── models.py            # WeightMeasurement and SyncResult dataclasses
├── withings.py          # Withings OAuth2 + measurement API client + table formatter
├── garmin.py            # Garmin Connect adapter (garminconnect)
├── trainerroad.py       # TrainerRoad HTTP client (httpx2)
├── zwift.py             # Zwift HTTP client (zdatafetch.auth.ZwiftAuth + httpx2)
└── sync.py              # Sync orchestrator and destination registry
tests/
├── conftest.py          # Shared fixtures, in-memory CredentialStore fake, HTTP helpers
├── test_cli.py
├── test_credentials.py
├── test_withings.py
├── test_garmin.py
├── test_trainerroad.py
├── test_zwift.py
└── test_sync.py
```

Dependencies:
- Runtime: `keyring>=25.7.0`, `zpdatafetch>=2.5.0`, `httpx2>=2.18.0`, `garminconnect>=0.3.5` (Phase 3).
- Dev (`[dependency-groups]`): `pytest>=8.0`, `ruff>=0.9`, `ty>=1.5.0`.

---

## Phase Plans

- **Phase 0 — Test Harness & Package Layout**: [20270101-p0-test-harness.md](20270101-p0-test-harness.md)
  Move to `src/weightsync/`, configure `pytest`, `ruff`, and `ty`, establish passing CLI test baseline.
- **Phase 1 — Credentials Management**: [20270101-p1-credentials.md](20270101-p1-credentials.md)
  `KeyringStore` (local keychain) and `EnvSecretStore` (GitHub Secrets), auto-detection via `GITHUB_ACTIONS=true`, `--github` / `--keychain` overrides, secret redaction, and `weightsync config`.
- **Phase 2 — Fetch from Withings**: [20270101-p2-withings.md](20270101-p2-withings.md)
  OAuth2 authorization code exchange & refresh rotation, `getmeas` retry handling, `WeightMeasurement` parsing (BMI, hydration %), and formatted screen output.
- **Phase 3 — Update Garmin**: [20270101-p3-garmin.md](20270101-p3-garmin.md)
  `garminconnect` token-first login with inline JSON token storage, fail-fast MFA guard in non-interactive runs, and `add_body_composition()` upload.
- **Phase 4 — Update TrainerRoad**: [20270101-p4-trainerroad.md](20270101-p4-trainerroad.md)
  Custom `User-Agent` login, `camel-case` profile read/write, metric/imperial conversion, skip-when-unchanged, read-back verification, and guaranteed logout.
- **Phase 5 — Update Zwift & Multi-Destination Sync**: [20270101-p5-zwift.md](20270101-p5-zwift.md)
  `ZwiftAuth` login with redacted errors, `rider_id` profile check, gram conversion (`30–300 kg`), single non-retried PUT with read-back verification, `--dry-run`, and partial-failure orchestration.
- **Phase 6 — GitHub Actions & Documentation**: [20270101-p6-github-actions.md](20270101-p6-github-actions.md)
  CI workflow, scheduled/manual sync workflow, optional secret rotation updater, and updated `README.md`.

---

## Open Decisions to Confirm Before Phase 1

1. **Resolved — GitHub token rotation:** Store `WITHINGS_REFRESH_TOKEN` and `GARMIN_TOKENS` as GitHub environment secrets; update with a repository-limited `GH_SECRET_TOKEN` PAT and serialize workflow runs. See the Phase 6 plan for limitations.
2. **Default sync window**: Should runs stay stateless with `--days 7` (latest weight to TrainerRoad/Zwift, recent measurements to Garmin), or persist per-destination `last_sync` timestamps?
3. **Withings OAuth app credentials**: Always user-supplied via `config`/secrets (`client_id`, `client_secret`, `callback_url`), or bundled defaults?
