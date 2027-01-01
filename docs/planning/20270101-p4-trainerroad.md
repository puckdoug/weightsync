# Phase 4: Update TrainerRoad

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [x] Red: Write unit tests in `tests/test_trainerroad.py` for login JSON POST + custom `User-Agent`, profile GET (`trainerroad-jsonformat: camel-case`), metric vs imperial unit handling, skip-when-unchanged, PUT + read-back verification, and guaranteed logout.
- [x] Green: Implement `src/weightsync/trainerroad.py` using `httpx2` and verify `tests/test_trainerroad.py` passes.
- [ ] Red: Write sync tests in `tests/test_sync.py` for `weightsync sync trainerroad` (pushing latest measurement only).
- [ ] Green: Wire `trainerroad` destination into `src/weightsync/sync.py`; verify `uv run pytest`, `uv run ruff check`, and `uv run ty check` pass.
- [ ] Docs: Update `README.md` with TrainerRoad sync (`weightsync sync trainerroad`) and metric/imperial unit handling.

## Protocol Details

Based on TrainerRoad's web app API:
- Login: `POST https://www.trainerroad.com/app/api/login/login`
  - JSON body: `{"username": username, "password": password, "returnUrl": None}`
  - Expects HTTP `200` and JSON body where `body.get("Success", body.get("success"))` is truthy.
- Profile read/write: `GET`/`PUT https://www.trainerroad.com/app/api/profile/rider-information`
  - Header `trainerroad-jsonformat: camel-case` (returns camelCase keys like `weightKg`).
  - PUT expects HTTP `200` or `204`.
- Logout: `GET https://www.trainerroad.com/app/logout` (`follow_redirects=False`, expects `200` or `302`).
- Required session header: `User-Agent: weightsync/<version> (+https://github.com/puckdoug/weightsync)` so Cloudflare does not block default Python user agents with 403.

## Module Design (`src/weightsync/trainerroad.py`)

```python
LOGIN_URL = "https://www.trainerroad.com/app/api/login/login"
LOGOUT_URL = "https://www.trainerroad.com/app/logout"
PROFILE_URL = "https://www.trainerroad.com/app/api/profile/rider-information"
KG_PER_LB = 0.45359237
IMPERIAL_UNITS = "mph"
CAMEL_CASE_HEADERS = {"trainerroad-jsonformat": "camel-case"}


class TrainerRoadError(Exception):
    """Raised when TrainerRoad login, profile read, or weight update fails."""
```

### `TrainerRoadClient`
```python
class TrainerRoadClient:
    def __init__(
        self,
        username: str,
        password: str,
        client: httpx2.Client | None = None,
    ) -> None: ...
```
- `connect()`:
  - Creates `httpx2.Client(timeout=30.0, headers={"User-Agent": user_agent()})` if not injected.
  - POSTs credentials to `LOGIN_URL`.
  - Validates HTTP 200 and truthy `Success`/`success` key; raises `TrainerRoadError` otherwise.
- `disconnect()`:
  - Sends `GET LOGOUT_URL` with `follow_redirects=False`; logs warning if logout status is not 200/302 (does not mask an active exception from `__exit__`), and closes owned client.
- Context manager (`__enter__` / `__exit__`): calls `connect()` / `disconnect()`.
- `read_profile() -> dict[str, Any]`:
  - `GET PROFILE_URL` with `CAMEL_CASE_HEADERS`; validates HTTP 200 and JSON dict.
- `update_weight(weight_kg: float) -> bool`:
  - Reads current profile via `read_profile()`.
  - Detects imperial units by checking `(profile.get("Units") or profile.get("units")) == IMPERIAL_UNITS`.
  - Computes target weight:
    - Metric: `round(weight_kg, 1)`
    - Imperial: `round(weight_kg / KG_PER_LB, 1)`
  - Reads current `profile.get("weightKg")`. If numeric and `abs(float(current) - target) <= 0.05`: logs `"TrainerRoad weight already matches"` and returns `False` (unchanged, no PUT sent).
  - Sends `PUT PROFILE_URL` with `{**profile, "weightKg": target}` and `CAMEL_CASE_HEADERS`; validates HTTP `200` or `204`.
  - Re-reads profile via `read_profile()` and verifies `abs(float(updated["weightKg"]) - target) <= 0.1`; raises `TrainerRoadError` on mismatch.
  - Returns `True` (updated).

### Sync Adapter
```python
def sync_trainerroad(
    store: CredentialStore,
    measurements: Sequence[WeightMeasurement],
    client_factory: Callable[[str, str], TrainerRoadClient] = TrainerRoadClient,
) -> SyncResult: ...
```
- Uses the latest measurement (`max(measurements, key=lambda m: m.timestamp)`).
- Connects via `with client_factory(creds.username, creds.password) as tr:`.
- Returns `SyncResult(destination="trainerroad", ok=True, message=..., uploaded=1 if updated else 0)`.

## Test Cases

### `tests/test_trainerroad.py`
Use `httpx2.MockTransport`:
1. `test_login_sends_custom_user_agent_and_json_payload`: verifies `User-Agent` starts with `weightsync/` and body contains username/password/`returnUrl: None`.
2. `test_login_accepts_uppercase_or_lowercase_success`: both `{"Success": true}` and `{"success": true}` succeed.
3. `test_login_rejects_false_success_or_http_error`: `{"Success": false}` or HTTP 403/500 raises `TrainerRoadError`.
4. `test_update_weight_metric_puts_and_verifies`: rounds kg to 1 decimal, sends `trainerroad-jsonformat: camel-case` on GET and PUT, verifies read-back, returns `True`.
5. `test_update_weight_imperial_converts_to_lbs`: profile with `"Units": "mph"` converts kg to lbs (`75.0` -> `165.3`), sends PUT, verifies in lbs.
6. `test_update_weight_skips_put_when_already_matching`: current weight within `0.05` skips PUT and returns `False`.
7. `test_update_weight_verification_mismatch_raises`: follow-up GET returning stale weight raises `TrainerRoadError`.
8. `test_context_manager_logs_out_even_on_exception`: verifies `GET /app/logout` runs when `update_weight` fails.

### `tests/test_sync.py`
1. `test_sync_trainerroad_uses_latest_measurement`: passes newest measurement's `weight_kg` when multiple measurements are returned.
2. `test_sync_trainerroad_error_isolated`: `TrainerRoadError` returns failed `SyncResult`.

## Verification

```sh
uv run pytest tests/test_trainerroad.py tests/test_sync.py
uv run ruff check src tests
uv run ty check src tests
```
