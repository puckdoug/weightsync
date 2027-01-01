# GitHub Actions setup

This guide deploys WeightSync to `puckdoug/weightsync`. The workflow runs on `main` at midnight and noon Central European time (`Europe/Berlin`, including daylight saving time). Each scheduled run targets Garmin, TrainerRoad, and Zwift.

## Before enabling the workflow

**Review privacy first.** This repository is public, so its Actions logs are visible to others. The default sync prints weight and body-composition measurements; TrainerRoad and Zwift status messages can also contain weight. A manual `screen` run prints measurements too. GitHub masks configured secrets, not health data. Do not enable the workflow until you are comfortable with that exposure or have changed the logging. If considering a private repository, first check your GitHub plan's support for environment secrets and GitHub Pages.

**Review Garmin behavior.** Every run fetches the last seven days by default and attempts to upload every returned weight measurement to Garmin. WeightSync does not yet track which measurements Garmin has received, so repeated runs may create duplicates. Check Garmin after the first upload before relying on the schedule.

## Do I need to authorize Withings again?

Normally, **no**. The Withings client ID and client secret already saved in your local keyring identify the same Withings app. The existing, current refresh token represents your authorization; copy that token to GitHub along with the app credentials. GitHub Actions does not need its own browser authorization or a new Withings app.

The refresh token changes on every sync. GitHub Actions saves the new token in a GitHub environment secret, but it does **not** update your local keyring. Conversely, a local sync changes the token in the keyring, not in GitHub. Once Actions has run, the local copy will become stale; using it locally can also invalidate the token Actions needs. Treat the two copies as a handoff, not independent credentials. Avoid local syncs and other clients using the same authorization while Actions is active, and never run them concurrently.

If the token is missing, expired, revoked, or no longer works, reauthorize and hand off a fresh token using the recovery steps below.

## 1. Prepare the local credentials

1. Confirm the local configuration has the Withings client ID, client secret, and a current refresh token, plus credentials for Garmin, TrainerRoad, and Zwift. Configure any missing values with `uv run weightsync config <service>`.
2. If Garmin requires MFA, complete a local Garmin login and ensure a cached `garmin.tokens` value is saved. A local `uv run weightsync sync garmin` can perform this login, but it also uploads measurements to Garmin. Do this **before** copying the Withings refresh token to GitHub, because it refreshes that token.
3. To view values for transfer, run these commands **in a private terminal**:

   ```sh
   uv run weightsync config --print withings
   uv run weightsync config --print garmin
   uv run weightsync config --print trainerroad
   uv run weightsync config --print zwift
   ```

   These commands print passwords and tokens in plaintext. Do not share terminal output, paste it into logs or issues, save it in a file, or commit it. Copy only the needed values into GitHub's secret forms. Do not run another local sync after copying the Withings refresh token unless you repeat the handoff.

## 2. Create the GitHub environment and PAT

1. In `puckdoug/weightsync`, open **Settings → Environments → New environment** and create an environment named exactly `weightsync`. The workflow references this name. Do not require an approval for every run if it must run unattended; check any branch restrictions allow `main`.
2. Create a fine-grained PAT at <https://github.com/settings/personal-access-tokens/new>:
   - **Repository access:** only `puckdoug/weightsync`.
   - **Repository permissions:** **Environments: Read and write**.
   - Set an expiration and note when to rotate it. The built-in `GITHUB_TOKEN` cannot update environment secrets.
3. Store that PAT in the `weightsync` environment:

   ```sh
   ./scripts/setup-github-token.sh
   ```

   Paste the PAT when `gh` prompts. It can manage environment settings and secrets within this repository; protect it accordingly.

Do not add secret values to workflow files, Git commits, shell commands, or `GITHUB-SETUP.md`.

## 3. Add the service secrets

Upload service secrets directly from your local keyring with `gh` (never prints secret values). If `GH_SECRET_TOKEN` is missing, the script also prompts for it and stores it:

```sh
./scripts/upload-github-secrets.sh
```

Or add them manually in **Settings → Environments → weightsync → Environment secrets**. The right column is the key shown by the local `config --print` commands, not a literal value to enter.

| GitHub environment secret | Local keyring value | Requirement |
| --- | --- | --- |
| `WITHINGS_CLIENT_ID` | `withings.client_id` | Required |
| `WITHINGS_CLIENT_SECRET` | `withings.client_secret` | Required |
| `WITHINGS_REFRESH_TOKEN` | `withings.refresh_token` | Required; must be an **environment** secret |
| `GARMIN_EMAIL` | `garmin.email` | Required with password unless using cached tokens |
| `GARMIN_PASSWORD` | `garmin.password` | Required with email unless using cached tokens |
| `GARMIN_TOKENS` | `garmin.tokens` | Use cached tokens for MFA; if provided, make this an **environment** secret |
| `TRAINERROAD_USERNAME` | `trainerroad.username` | Required for TrainerRoad |
| `TRAINERROAD_PASSWORD` | `trainerroad.password` | Required for TrainerRoad |
| `ZWIFT_USERNAME` | `zwift.username` | Required for Zwift |
| `ZWIFT_PASSWORD` | `zwift.password` | Required for Zwift |
| `ZWIFT_RIDER_ID` | `zwift.rider_id` | Required for Zwift; numeric Zwift rider ID, not ZwiftPower ID |

The scheduled run selects all three services, so configure all three. `WITHINGS_CALLBACK_URL`, `WITHINGS_ACCESS_TOKEN`, and `WITHINGS_USER_ID` are not required for scheduled sync: the existing refresh token supplies a new access token and user ID. The workflow can also read non-rotating values from repository secrets, but putting them in the environment keeps setup together. Environment secrets take precedence over same-named repository secrets.

`WITHINGS_REFRESH_TOKEN` and `GARMIN_TOKENS` must be environment secrets because the program updates them there. Repository secrets are read when a workflow is queued; environment secrets are read when the job starts. The workflow serializes its runs to reduce token rotation conflicts.

## 4. Deploy and verify

1. After addressing the privacy and Garmin cautions above, merge the reviewed `p6-github-actions` branch into `main` and push `main` to GitHub. The scheduled workflow must exist on the default branch. Confirm GitHub Actions is enabled in **Settings → Actions → General**.
2. Run `./scripts/run-github-sync.sh` (defaults to `screen` and `7` days), or open **Actions → Sync weight → Run workflow**, select `main`, and enter `screen` for **destinations**. This tests Withings without updating Garmin, TrainerRoad, or Zwift, but it **does** print health data to the Actions log and rotate the Withings refresh token.
3. Check the run succeeds. Run `./scripts/run-github-sync.sh` a second time to check that GitHub saved and reused the rotated token. GitHub does not show secret values after saving them; success of the second run is the practical check.
4. Run `./scripts/run-github-sync.sh trainerroad zwift` and check both statuses. When ready for Garmin uploads, run `./scripts/run-github-sync.sh garmin` and check Garmin for duplicates. Passing `all` (or leaving the Actions input blank) runs all three. Use `--days N` to override the 7-day window.
5. Check subsequent scheduled runs in **Actions**. The workflow uses the latest commit on `main`; `days` defaults to seven for scheduled runs.

GitHub can delay or drop scheduled runs, especially at the start of the hour. Two attempts per day improve the chance of an update but do not guarantee one. GitHub also disables scheduled workflows in public repositories after 60 days without repository activity; re-enable the workflow if needed. A successful run with no measurements is not evidence that an upload occurred.

## Recovery and maintenance

- **Token update fails:** Check the `weightsync` environment exists, `GH_SECRET_TOKEN` has not expired, and the PAT has **Environments: Read and write** for this repository. The run stops before using the new Withings access token if saving the new refresh token fails. Do not assume the previous token remains valid indefinitely: Withings can invalidate it after eight hours or once the new access token is used.
- **Withings authorization is lost:** Pause or disable the sync workflow and wait for any active run to finish. The current CLI only starts Withings authorization when the local `withings.refresh_token` key is absent. If a stale value is present, remove that single key from the system keyring. On macOS, open **Keychain Access**, search for service `weightsync`, and remove the entry with account `withings.refresh_token`; leave the client ID and secret entries intact. Then run `uv run weightsync config withings`, press Enter to retain the configured app credentials, and complete browser authorization. This replaces the authorization; it does not recover the GitHub token. Immediately copy the new `withings.refresh_token` to the `WITHINGS_REFRESH_TOKEN` environment secret, then resume the workflow and repeat the two `screen` checks. Keep token values private.
- **Garmin asks for MFA or its tokens expire:** Pause the workflow, complete an interactive local Garmin login, and copy the resulting `garmin.tokens` to the `GARMIN_TOKENS` environment secret. A local Garmin sync also rotates the Withings token, so copy its current refresh token to `WITHINGS_REFRESH_TOKEN` after the local run and before resuming Actions.
- **PAT expires or is revoked:** Create a replacement with the same repository scope and environment permission, update `GH_SECRET_TOKEN`, and run a manual check. Avoid printing the PAT or passing it on a shell command line.
- **A run fails for one destination:** Check its status in the Actions log; the other destinations are still attempted. Avoid posting the log publicly: it can contain health data.
