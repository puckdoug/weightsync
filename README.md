# WeightSync

WeightSync will fetch weight measurements from Withings and send them to Garmin, TrainerRoad, and Zwift. It is designed to run locally or unattended from GitHub Actions.

This is a new implementation, not a port of the `withings-sync/load.sh` proof of concept. The CLI is in place, but keyring setup, service integrations, and the GitHub Actions workflow are not implemented yet.

## Command line

With Python 3.15 or later and `uv`, run `uv run weightsync --help` from the repository. Use `uv run` before any of the examples below, or run `weightsync` directly after installing the package.

| Command | Intended behavior |
| --- | --- |
| `weightsync config` | Set up credentials in the local system keyring. |
| `weightsync sync` | Sync Withings weight measurements to all three destinations. |
| `weightsync sync trainerroad` | Sync only to TrainerRoad. |
| `weightsync sync zwift` | Sync only to Zwift. |
| `weightsync sync garmin` | Sync only to Garmin. |
| `weightsync sync zwift garmin` | Sync to Zwift and Garmin. |

List any combination of `garmin`, `trainerroad`, and `zwift` after `sync`. Until the integrations are implemented, `config` and `sync` report that they are unavailable and exit with a nonzero status.

Global options go before the command, for example `weightsync -vv sync zwift garmin`:

| Option | Meaning |
| --- | --- |
| `-h`, `--help` | Show help. Use `weightsync sync --help` for command-specific help. |
| `-V`, `--version` | Show the installed version. |
| `-v`, `--verbose` | Enable informational logging. |
| `-vv`, `--debug` | Enable debug logging. |
