# Phase 1: Credentials Management

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [x] Red: Write unit tests in `tests/test_credentials.py` for store resolution (`GITHUB_ACTIONS`, `--github`, `--keychain`), `KeyringStore`, `EnvSecretStore`, typed credential loaders, and secret redaction.
- [x] Green: Implement `src/weightsync/credentials.py` and verify `tests/test_credentials.py` passes.
- [x] Red: Write CLI tests in `tests/test_cli.py` for `--github`, `--keychain`, mutually exclusive flag rejection, and `weightsync config` (interactive local setup and `--github` validation mode).
- [x] Green: Wire backend flags and `weightsync config` into `src/weightsync/cli.py`; verify `uv run pytest`, `uv run ruff check`, and `uv run ty check` pass.
- [x] Docs: Update `README.md` with credential auto-detection (`GITHUB_ACTIONS=true`), `--github`/`--keychain` flags, `weightsync config [service ...]`, keyring keys, env var names, and local `--github` testing.

### P1.1: Dump Credentials (`weightsync config --print`)
- [x] Red: Write unit and CLI tests for `print_credentials()` and `weightsync config --print [service ...]` in `tests/test_credentials.py` and `tests/test_cli.py`.
- [x] Green: Implement `print_credentials()` in `src/weightsync/credentials.py` and wire `--print` into `config` subcommand in `src/weightsync/cli.py`; verify `uv run pytest`, `uv run ruff check`, and `uv run ty check` pass.
- [ ] Docs: Update `README.md` with `weightsync config --print` usage and examples.

## Requirements

- Local CLI runs use the system keychain (`keyring`).
- GitHub Actions runs read GitHub Secrets exposed as environment variables.
- Auto-detect the environment by default (`GITHUB_ACTIONS=true` -> GitHub mode; otherwise -> keychain mode).
- Provide mutually exclusive CLI overrides `--github` and `--keychain` so either mode can be forced and tested locally.
- Never log secrets (passwords, tokens, client secrets), even under `-vv` / `--debug`.

## Key Schema

Single keyring service name: `"weightsync"`.

| Logical Key | Env Var (GitHub Secret) | Secret? | Service |
| --- | --- | --- | --- |
| `withings.client_id` | `WITHINGS_CLIENT_ID` | No | `withings` |
| `withings.client_secret` | `WITHINGS_CLIENT_SECRET` | Yes | `withings` |
| `withings.callback_url` | `WITHINGS_CALLBACK_URL` | No | `withings` |

Registered Withings OAuth2 callback URL: `https://puckdoug.github.io/weightsync/callback.html` (served from [`docs/callback.html`](../callback.html) via GitHub Pages). Withings requires HTTPS on port 80/443 with no `localhost` or IP addresses and verifies the URL with an HTTP `HEAD` request.

Withings API endpoint: `https://wbsapi.withings.net` (Public / EU Medical Cloud).
| `withings.access_token` | `WITHINGS_ACCESS_TOKEN` | Yes | `withings` |
| `withings.refresh_token` | `WITHINGS_REFRESH_TOKEN` | Yes | `withings` |
| `withings.user_id` | `WITHINGS_USER_ID` | No | `withings` |
| `garmin.username` | `GARMIN_USERNAME` | No | `garmin` |
| `garmin.password` | `GARMIN_PASSWORD` | Yes | `garmin` |
| `garmin.tokens` | `GARMIN_TOKENS` | Yes | `garmin` |
| `trainerroad.username` | `TRAINERROAD_USERNAME` | No | `trainerroad` |
| `trainerroad.password` | `TRAINERROAD_PASSWORD` | Yes | `trainerroad` |
| `zwift.username` | `ZWIFT_USERNAME` | No | `zwift` |
| `zwift.password` | `ZWIFT_PASSWORD` | Yes | `zwift` |
| `zwift.rider_id` | `ZWIFT_RIDER_ID` | No | `zwift` |

Mapping rule: `key_to_env_var("withings.refresh_token") -> "WITHINGS_REFRESH_TOKEN"` (`key.replace(".", "_").upper()`), validated against an explicit `KEY_SPECS` registry so typos fail fast.

## Module Design (`src/weightsync/credentials.py`)

### Exceptions & Types
```python
class CredentialError(Exception):
    """Raised when required credentials are missing or invalid."""


@dataclass(frozen=True)
class KeySpec:
    key: str
    service: str
    env_var: str
    prompt: str
    secret: bool = False
    interactive: bool = True   # False for tokens populated by OAuth/login flows
```

### Store Protocol & Implementations
```python
class CredentialStore(Protocol):
    name: str          # "keychain" or "github"
    writable: bool

    def label(self, key: str) -> str: ...
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...
    def delete(self, key: str) -> None: ...
```

1. `KeyringStore(service_name: str = "weightsync", backend: Any = keyring)`
   - `name = "keychain"`, `writable = True`.
   - `label(key)` returns `key` (e.g. `garmin.username`).
   - `get(key)`: calls `backend.get_password(service_name, key)`, returns stripped non-empty string or `None`.
   - `set(key, value)`: calls `backend.set_password(service_name, key, value)`.
   - `delete(key)`: calls `backend.delete_password(service_name, key)`, ignoring `keyring.errors.PasswordDeleteError`.

2. `EnvSecretStore(environ: Mapping[str, str] | None = None, updater: Callable[[str, str], None] | None = None)`
   - `name = "github"`, `writable = updater is not None`.
   - `label(key)` returns `KEY_SPECS[key].env_var` (e.g. `GARMIN_USERNAME`).
   - `get(key)`: reads `environ.get(env_var)`, strips whitespace, returns `None` if blank.
   - `set(key, value)`:
     - Updates an in-memory overlay dict so subsequent `get(key)` calls within the same run see the rotated token.
     - If `updater` is provided, calls `updater(env_var, value)`.
     - Otherwise logs a `WARNING`: `"Secret %s rotated during run; update it in GitHub Secrets"` (never logs `value`).
   - `delete(key)`: removes from overlay dict; no-op on process env.

3. `resolve_store(force_github: bool = False, force_keychain: bool = False, environ: Mapping[str, str] | None = None, keyring_backend: Any = keyring, secret_updater: Callable[[str, str], None] | None = None) -> CredentialStore`
   - Raises `ValueError` if both `force_github` and `force_keychain` are `True`.
   - `force_github=True` -> `EnvSecretStore(...)`.
   - `force_keychain=True` -> `KeyringStore(...)`.
   - Default -> `EnvSecretStore(...)` when `(environ or os.environ).get("GITHUB_ACTIONS", "").lower() == "true"`, else `KeyringStore(...)`.

### Typed Service Credentials
All dataclasses set `repr=False` on secret fields (or custom `__repr__`) so secrets never appear in `repr()`, logs, or pytest tracebacks:
- `WithingsCredentials(client_id, client_secret, callback_url, access_token, refresh_token, user_id)`
- `GarminCredentials(username, password, tokens=None)` — valid if `tokens` is set OR both `username` and `password` are set.
- `TrainerRoadCredentials(username, password)`
- `ZwiftCredentials(username, password, rider_id: int)` — validates `rider_id` is a positive integer.

Loader functions:
- `load_withings_credentials(store) -> WithingsCredentials`
- `load_garmin_credentials(store) -> GarminCredentials`
- `load_trainerroad_credentials(store) -> TrainerRoadCredentials`
- `load_zwift_credentials(store) -> ZwiftCredentials`
- On missing fields, raise `CredentialError` listing each missing field via `store.label(key)` so local users see keyring keys and GitHub users see env var names.

### Config Command Logic
- `configure_keychain(store, services, input_fn=input, secret_fn=getpass, out=sys.stdout) -> int`:
  - Iterates requested services (default: `("withings", "garmin", "trainerroad", "zwift")`).
  - Prompts for each `interactive=True` `KeySpec` for that service.
  - Shows `[configured]` when `store.get(key)` already has a value; blank input preserves existing value.
  - Validates `zwift.rider_id` is a positive integer before saving.
- `check_credentials(store, services, out=sys.stdout) -> int`:
  - Used when `weightsync --github config` runs (or `GITHUB_ACTIONS=true`).
  - Reports present/missing env vars for each service (never prints secret values).
  - Returns `0` if all requested services have valid credentials, `1` otherwise.
- `print_credentials(store, services, out=sys.stdout) -> int`:
  - Used when `weightsync config --print [service ...]` runs (works with both `--keychain` and `--github`).
  - Prints `<label>=<value>` for each configured key in the selected services (including secret values, since the user explicitly requested a dump).
  - Prints `# <label> (not set)` for unset keys.
  - Returns `0`.

## CLI Changes (`src/weightsync/cli.py`)

Add mutually exclusive global flags before subcommands:
```python
backend = parser.add_mutually_exclusive_group()
backend.add_argument("--github", action="store_true", help="read credentials from GitHub Secrets / environment variables")
backend.add_argument("--keychain", action="store_true", help="read credentials from the local system keyring")
```

Update `config` subparser:
```python
config = commands.add_parser("config", help="configure or verify credentials")
config.add_argument(
    "--print",
    dest="print_values",
    action="store_true",
    help="print stored credentials for selected services",
)
config.add_argument(
    "services",
    nargs="*",
    choices=("withings", "garmin", "trainerroad", "zwift"),
    help="services to configure (default: all)",
)
```

## Test Cases

### `tests/test_credentials.py`
1. `test_resolve_store_defaults_to_keychain_locally`: `GITHUB_ACTIONS` unset or `"false"` -> `KeyringStore`.
2. `test_resolve_store_detects_github_actions`: `GITHUB_ACTIONS="true"` (case-insensitive) -> `EnvSecretStore`.
3. `test_resolve_store_overrides`: `force_github=True` overrides local env; `force_keychain=True` overrides `GITHUB_ACTIONS="true"`; both `True` raises `ValueError`.
4. `test_keyring_store_crud`: `set`, `get`, `delete`, missing key returns `None`, deleting absent key does not raise.
5. `test_env_store_reads_and_strips`: trims whitespace, treats `""` and `"   "` as `None`.
6. `test_env_store_set_readonly_warns_without_leaking_secret`: updates in-memory overlay, logs warning with env var name, never logs the secret value.
7. `test_env_store_set_with_updater`: invokes `updater(env_var, value)`.
8. `test_loaders_success_and_missing_errors`: verify all four loaders return typed objects on valid data and include backend-appropriate key names in `CredentialError` on missing data.
9. `test_garmin_loader_allows_tokens_only`: `garmin.tokens` alone is accepted; missing both tokens and username/password fails.
10. `test_zwift_loader_validates_positive_rider_id`: rejects `"0"`, `"-5"`, `"abc"`.
11. `test_credentials_repr_redacts_secrets`: `repr(creds)` does not contain password, `client_secret`, `access_token`, `refresh_token`, or `tokens`.
12. `test_configure_keychain_preserves_existing_on_blank`: existing values kept when user presses Enter; new values saved.
13. `test_check_credentials_reports_missing_without_printing_values`: returns `0` when complete, `1` when missing, stdout never contains secret strings.

### `tests/test_cli.py`
1. `test_github_and_keychain_flags_mutually_exclusive`: `main(["--github", "--keychain", "config"])` exits `2`.
2. `test_config_github_mode_validates_env`: `main(["--github", "config", "trainerroad"])` returns `0` with env vars set and `1` when missing.
3. `test_config_keychain_mode_prompts_for_selected_services`: monkeypatched store/input configures only requested service.

## Verification

```sh
uv run pytest tests/test_credentials.py tests/test_cli.py
uv run ruff check src tests
uv run ty check src tests
```
