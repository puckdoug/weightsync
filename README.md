# WeightSync

WeightSync fetches weight measurements from Withings and sends them to Garmin, TrainerRoad, and Zwift. It is designed to run locally or unattended from GitHub Actions.

This is a new implementation, not a port of the `withings-sync/load.sh` proof of concept. It supports local runs and scheduled GitHub Actions runs.

## Command line

With Python 3.15 or later and `uv`, run `uv run weightsync --help` from the repository. Use `uv run` before any of the examples below, or run `weightsync` directly after installing the package.

| Command | Behavior |
| --- | --- |
| `weightsync config` | Prompt for and save credentials to the local system keyring (all services), or verify env vars in GitHub mode. |
| `weightsync config garmin zwift` | Configure or verify only the listed services (`withings`, `garmin`, `trainerroad`, `zwift`). |
| `weightsync config --print` | Print stored credentials for all services (or a subset, e.g. `weightsync config --print garmin`). |
| `weightsync sync` | Display measurements and update Garmin, TrainerRoad, and Zwift. |
| `weightsync sync screen` | Display measurements without updating destinations. |
| `weightsync sync --days 14` | Fetch the last 14 days of measurements (default: `7`). |
| `weightsync sync --dry-run zwift` | Display measurements without updating any destination. |
| `weightsync sync garmin` | Upload weight and body composition records to Garmin Connect. |
| `weightsync sync trainerroad` | Update TrainerRoad with the latest weight. |
| `weightsync sync zwift` | Update Zwift with the latest weight. |
| `weightsync sync zwift garmin` | Update Zwift and Garmin. |

List any combination of `garmin`, `trainerroad`, `zwift`, and `screen` after `sync`. Selected destinations run in the order listed; duplicates run once. Without a selection, all three services run and the measurements are displayed. `screen` can be combined with services to display measurements as well as update those services.

`--dry-run` never updates a destination, but it still fetches Withings data and refreshes its tokens. A destination failure is reported without stopping the other destinations; the command exits with status `1` if any destination fails and `0` if all succeed or there are no measurements.

Global options go before the command, for example `weightsync -vv --github config trainerroad`:

| Option | Meaning |
| --- | --- |
| `-h`, `--help` | Show help. Use `weightsync config --help` or `weightsync sync --help` for command-specific help. |
| `-V`, `--version` | Show the installed version. |
| `-v`, `--verbose` | Enable informational logging. |
| `-vv`, `--debug` | Enable debug logging. |
| `--github` | Force reading credentials from GitHub Secrets / environment variables (mutually exclusive with `--keychain`). |
| `--keychain` | Force reading and writing credentials using the local system keyring (mutually exclusive with `--github`). |

## Credentials

WeightSync picks its credential backend automatically:

- **GitHub Actions**: when `GITHUB_ACTIONS=true` is set, credentials are read from environment variables (mapped from GitHub Secrets).
- **Local CLI**: otherwise, credentials are stored in and read from the system keyring under service name `weightsync`.

Use `--github` or `--keychain` to override auto-detection. This lets you test GitHub mode locally:

```sh
TRAINERROAD_USERNAME=myuser TRAINERROAD_PASSWORD=mypass uv run weightsync --github config trainerroad
```

In keychain mode, `weightsync config [service ...]` prompts interactively (masking secrets with `getpass`). Existing values show `[configured]`; press Enter to keep them. In `--github` mode, `weightsync config [service ...]` checks which environment variables are present or missing without printing secret values.

To dump stored values (including secrets) in either mode, pass `--print`:

```sh
uv run weightsync config --print
uv run weightsync config --print garmin zwift
uv run weightsync --github config --print trainerroad
```

Configured keys print as `<label>=<value>` (keyring key locally, env var name in `--github` mode). Unset keys print as `# <label> (not set)`.

| Service | Keyring Key | Environment Variable (GitHub Secret) | Notes |
| --- | --- | --- | --- |
| Withings | `withings.client_id` | `WITHINGS_CLIENT_ID` | Required |
| Withings | `withings.client_secret` | `WITHINGS_CLIENT_SECRET` | Required |
| Withings | `withings.callback_url` | `WITHINGS_CALLBACK_URL` | `https://puckdoug.github.io/weightsync/callback.html` (`docs/callback.html`) |
| Withings | `withings.access_token` | `WITHINGS_ACCESS_TOKEN` | Managed by OAuth refresh |
| Withings | `withings.refresh_token` | `WITHINGS_REFRESH_TOKEN` | Required for sync |
| Withings | `withings.user_id` | `WITHINGS_USER_ID` | Managed by OAuth refresh |
| Garmin | `garmin.email` | `GARMIN_EMAIL` | Required unless `GARMIN_TOKENS` is set |
| Garmin | `garmin.password` | `GARMIN_PASSWORD` | Required unless `GARMIN_TOKENS` is set |
| Garmin | `garmin.tokens` | `GARMIN_TOKENS` | Optional cached token JSON |
| TrainerRoad | `trainerroad.username` | `TRAINERROAD_USERNAME` | Required |
| TrainerRoad | `trainerroad.password` | `TRAINERROAD_PASSWORD` | Required |
| Zwift | `zwift.username` | `ZWIFT_USERNAME` | Required |
| Zwift | `zwift.password` | `ZWIFT_PASSWORD` | Required |
| Zwift | `zwift.rider_id` | `ZWIFT_RIDER_ID` | Positive integer |

Withings API endpoint: `https://wbsapi.withings.net` (Public / EU Medical Cloud).

### Withings OAuth setup

1. Run `uv run weightsync config withings` in local keychain mode and enter your `client_id`, `client_secret`, and `callback_url` (`https://puckdoug.github.io/weightsync/callback.html`).
2. When `withings.refresh_token` is not set, `config withings` prints the Withings authorization URL.
3. Open the URL, authorize access, and paste either the authorization code or the full redirected callback URL back into the prompt within 30 seconds.
4. `weightsync` exchanges the code for `access_token`, `refresh_token`, and `user_id`, and stores them in the keyring. Each `sync` run refreshes tokens and persists the rotated `refresh_token`.

Run `uv run weightsync sync screen --days 7` to fetch and print recent Withings measurements (`Date (UTC)`, `Weight (kg)`, `Fat (%)`, `Muscle (kg)`, `Bone (kg)`, `Hydration (%)`, `BMI`).

GitHub Actions persists rotated Withings refresh tokens in a GitHub environment secret. For local `--github` runs without the updater configuration below, tokens are held only in memory; do not use that mode for a real sync unless token persistence is configured.

### Garmin Connect sync

Garmin uploads use `garminconnect.Garmin.add_body_composition(...)` (no separate FIT encoder file required) and store tokens inline in `garmin.tokens` / `GARMIN_TOKENS`:

1. Run `uv run weightsync config garmin` to store `garmin.email` and `garmin.password`.
2. Run `uv run weightsync sync garmin` (or `uv run weightsync sync screen garmin`). On first login, Garmin tokens are saved to `garmin.tokens` and reused on later runs.
3. If your Garmin account requires MFA, run once in an interactive terminal so tokens are saved. In non-interactive runs (for example GitHub Actions), WeightSync fails fast and instructs you to store `GARMIN_TOKENS`.
4. To copy the token JSON into GitHub Secrets, run `uv run weightsync config --print garmin`.

### TrainerRoad sync

TrainerRoad updates only the **latest** weight measurement using TrainerRoad's web profile API (`trainerroad-jsonformat: camel-case`) and a `weightsync/<version>` `User-Agent` header:

1. Run `uv run weightsync config trainerroad` to store `trainerroad.username` and `trainerroad.password`.
2. Run `uv run weightsync sync trainerroad`.
3. Metric profiles update `weightKg` rounded to 1 decimal place; imperial profiles (`Units: "mph"`) convert kg to lbs (`kg / 0.45359237`, rounded to 1 decimal place) before writing.
4. Writes are skipped when the profile already matches (within `0.05`). After each PUT, WeightSync re-reads the profile to verify the update (tolerance `0.1`) and always logs out on exit.

### Zwift sync

1. Run `uv run weightsync config zwift` and enter your Zwift username, password, and numeric **Zwift rider ID** (not a ZwiftPower ID). GitHub mode uses `ZWIFT_USERNAME`, `ZWIFT_PASSWORD`, and `ZWIFT_RIDER_ID`.
2. Run `uv run weightsync sync zwift`. WeightSync checks the signed-in profile ID and uses the latest Withings weight in the selected window.
3. Weights must be between 30 and 300 kg. If the weight already matches, no update is sent. Otherwise WeightSync sends one update and reads the profile again to verify it. If verification fails, check Zwift before retrying.

Zwift uses an unofficial profile API, which may change without notice. Updates send the full profile: changes made in Zwift between the profile read and write could be overwritten. Avoid editing the profile during a sync.

## GitHub Actions setup

See [GITHUB-SETUP.md](GITHUB-SETUP.md) for deployment, credential handoff, and recovery. **This public repository's Actions logs can expose weight measurements.** Repeated Garmin uploads may also create duplicates; review the guide before enabling the workflow.

The sync workflow runs twice daily at midnight and noon Central European time (`Europe/Berlin`, including daylight saving time), targeting Garmin, TrainerRoad, and Zwift. It can also be started from **Actions → Sync weight → Run workflow** on `main`. The optional inputs are `days` (default 7) and space-separated destinations (blank means all). CI runs tests, Ruff, and ty on pushes and pull requests.

GitHub may delay or drop scheduled runs, especially at the start of the hour, and disables scheduled workflows in public repositories after 60 days without repository activity. Two scheduled attempts improve coverage but do not guarantee a daily sync; check Actions for failures.

1. In repository **Settings → Environments**, create an environment named `weightsync`. Configure protection rules so the job can run without manual approval if unattended operation is desired.
2. Create a fine-grained personal access token limited to this repository with **Environments: read and write** permission. The built-in `GITHUB_TOKEN` cannot update environment secrets. Add it as the `GH_SECRET_TOKEN` environment secret. This token can manage environment settings and secrets; keep it private and rotate it before expiry.
3. Add `WITHINGS_REFRESH_TOKEN` as an **environment secret**, not just a repository secret. Copy it from your local keyring using `uv run weightsync config --print withings`; this prints secrets in plaintext, so do not share or save its output. If Garmin cached tokens are used, add `GARMIN_TOKENS` as an environment secret too. They are updated there after rotation.
4. Add `WITHINGS_CLIENT_ID` and `WITHINGS_CLIENT_SECRET`, plus credentials for the destinations you select, as repository or environment secrets using the names in the table above. Environment secrets take precedence. Default sync selects all three services. For Garmin, provide `GARMIN_EMAIL` and `GARMIN_PASSWORD` or `GARMIN_TOKENS`; for TrainerRoad, its username and password; for Zwift, its username, password, and rider ID.
5. After merging and pushing the workflow, start it manually and check its result. The workflow and API tests are mocked locally; a live Actions run is needed to verify your settings.

Each refresh stores the new Withings refresh token in the environment **before** using the new access token. If persistence is unavailable, the job fails rather than continuing with a token that cannot be saved. Runs are serialized, though GitHub may replace an older pending run with a newer one. Local syncs, other workflows, and other clients do not share that lock: avoid using the same Withings authorization elsewhere. If a refresh or token write is interrupted, reauthorize locally, then replace `WITHINGS_REFRESH_TOKEN` in the environment before retrying. Withings can invalidate the previous refresh token once the new access token is used or after eight hours.

To test GitHub-mode persistence locally, set `GITHUB_REPOSITORY` (for example `puckdoug/weightsync`), `WEIGHTSYNC_GITHUB_ENVIRONMENT=weightsync`, `GH_SECRET_TOKEN`, and the relevant credential environment variables, then run `uv run weightsync --github sync screen`. This performs a real Withings refresh and updates the environment secret; do not run it concurrently with Actions. Keep secrets out of shell history and logs.

## Project layout

```text
src/weightsync/   # Package source (entry point: weightsync.cli:main)
tests/            # Pytest test suite
docs/planning/    # Phase-by-phase TDD implementation plans
```

## Development

Install runtime and development dependencies (`pytest`, `ruff`, `ty`):

```sh
uv sync --group dev
```

Run tests, linting, and type checking:

```sh
uv run pytest
uv run ruff check src tests
uv run ty check src tests
```

See [docs/planning/20270101-implementation.md](docs/planning/20270101-implementation.md) for the full phase plan and progress checklist.
