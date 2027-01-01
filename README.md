# WeightSync

WeightSync fetches weight measurements from Withings and sends them to Garmin, TrainerRoad, and Zwift. It is designed to run locally or unattended from GitHub Actions.

This is a new implementation, not a port of the `withings-sync/load.sh` proof of concept. The CLI, package layout, test harness, and credential management (`config`, keychain, and GitHub environment backends) are implemented; service sync integrations and the GitHub Actions workflow are next.

## Command line

With Python 3.15 or later and `uv`, run `uv run weightsync --help` from the repository. Use `uv run` before any of the examples below, or run `weightsync` directly after installing the package.

| Command | Behavior |
| --- | --- |
| `weightsync config` | Prompt for and save credentials to the local system keyring (all services), or verify env vars in GitHub mode. |
| `weightsync config garmin zwift` | Configure or verify only the listed services (`withings`, `garmin`, `trainerroad`, `zwift`). |
| `weightsync config --print` | Print stored credentials for all services (or a subset, e.g. `weightsync config --print garmin`). |
| `weightsync sync` | Sync Withings weight measurements to all three destinations (not implemented yet). |
| `weightsync sync trainerroad` | Sync only to TrainerRoad (not implemented yet). |
| `weightsync sync zwift` | Sync only to Zwift (not implemented yet). |
| `weightsync sync garmin` | Sync only to Garmin (not implemented yet). |
| `weightsync sync zwift garmin` | Sync to Zwift and Garmin (not implemented yet). |

List any combination of `garmin`, `trainerroad`, and `zwift` after `sync`. Until Phase 2–5 integrations are implemented, `sync` reports that it is unavailable and exits with a nonzero status.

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
| Garmin | `garmin.username` | `GARMIN_USERNAME` | Required unless `GARMIN_TOKENS` is set |
| Garmin | `garmin.password` | `GARMIN_PASSWORD` | Required unless `GARMIN_TOKENS` is set |
| Garmin | `garmin.tokens` | `GARMIN_TOKENS` | Optional cached token JSON |
| TrainerRoad | `trainerroad.username` | `TRAINERROAD_USERNAME` | Required |
| TrainerRoad | `trainerroad.password` | `TRAINERROAD_PASSWORD` | Required |
| Zwift | `zwift.username` | `ZWIFT_USERNAME` | Required |
| Zwift | `zwift.password` | `ZWIFT_PASSWORD` | Required |
| Zwift | `zwift.rider_id` | `ZWIFT_RIDER_ID` | Positive integer |

Withings API endpoint: `https://wbsapi.withings.net` (Public / EU Medical Cloud).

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
