from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest

from weightsync.credentials import key_to_env_var
from weightsync.models import WeightMeasurement
from weightsync.withings import (
    GETMEAS_URL,
    TOKEN_URL,
    TYPE_BONE_MASS,
    TYPE_DIASTOLIC_BP,
    TYPE_FAT_FREE_MASS,
    TYPE_FAT_MASS,
    TYPE_FAT_RATIO,
    TYPE_HEIGHT,
    TYPE_HYDRATION,
    TYPE_MUSCLE_MASS,
    TYPE_WEIGHT,
    WithingsClient,
    WithingsError,
    build_authorize_url,
    extract_auth_code,
    format_measurements,
    parse_measurements,
)


class MemoryStore:
    name = "keychain"
    writable = True

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self.data: dict[str, str] = dict(initial or {})

    def label(self, key: str) -> str:
        return key if self.name == "keychain" else key_to_env_var(key)

    def get(self, key: str) -> str | None:
        value = self.data.get(key)
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def set(self, key: str, value: str) -> None:
        self.data[key] = value

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


def _withings_store(**overrides: str) -> MemoryStore:
    data = {
        "withings.client_id": "cid-123",
        "withings.client_secret": "csecret-456",
        "withings.callback_url": "https://puckdoug.github.io/weightsync/callback.html",
        "withings.refresh_token": "old-refresh",
        "withings.access_token": "old-access",
        "withings.user_id": "42",
    }
    data.update(overrides)
    return MemoryStore(data)


def test_build_authorize_url_encodes_params() -> None:
    url = build_authorize_url(
        client_id="cid-123",
        callback_url="https://puckdoug.github.io/weightsync/callback.html?a=1&b=2",
        state="nonce-xyz",
    )
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "account.withings.com"
    assert parsed.path == "/oauth2_user/authorize2"
    params = parse_qs(parsed.query)
    assert params["response_type"] == ["code"]
    assert params["client_id"] == ["cid-123"]
    assert params["scope"] == ["user.metrics"]
    assert params["state"] == ["nonce-xyz"]
    assert params["redirect_uri"] == ["https://puckdoug.github.io/weightsync/callback.html?a=1&b=2"]


def test_extract_auth_code_accepts_raw_code_or_redirect_url() -> None:
    assert extract_auth_code("abc123", expected_state="s1") == "abc123"
    assert (
        extract_auth_code(
            "https://puckdoug.github.io/weightsync/callback.html?code=xyz789&state=s1",
            expected_state="s1",
        )
        == "xyz789"
    )
    with pytest.raises(WithingsError, match="state"):
        extract_auth_code(
            "https://puckdoug.github.io/weightsync/callback.html?code=xyz789&state=wrong",
            expected_state="s1",
        )
    with pytest.raises(WithingsError, match="access_denied"):
        extract_auth_code(
            "https://puckdoug.github.io/weightsync/callback.html?error=access_denied",
        )
    with pytest.raises(WithingsError, match="code"):
        extract_auth_code("   ")


def test_exchange_code_persists_tokens() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == TOKEN_URL
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        seen.append(body)
        return httpx2.Response(
            200,
            json={
                "status": 0,
                "body": {
                    "userid": 999,
                    "access_token": "new-access",
                    "refresh_token": "new-refresh",
                },
            },
        )

    store = _withings_store()
    store.delete("withings.access_token")
    store.delete("withings.refresh_token")
    store.delete("withings.user_id")

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with WithingsClient(store, client=client) as withings:
        withings.exchange_code("auth-code-1")

    assert seen == [
        {
            "action": "requesttoken",
            "grant_type": "authorization_code",
            "client_id": "cid-123",
            "client_secret": "csecret-456",
            "code": "auth-code-1",
            "redirect_uri": "https://puckdoug.github.io/weightsync/callback.html",
        }
    ]
    assert store.get("withings.access_token") == "new-access"
    assert store.get("withings.refresh_token") == "new-refresh"
    assert store.get("withings.user_id") == "999"


def test_refresh_tokens_rotates_and_saves() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == TOKEN_URL
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        seen.append(body)
        return httpx2.Response(
            200,
            json={
                "status": 0,
                "body": {
                    "userid": "42",
                    "access_token": "rotated-access",
                    "refresh_token": "rotated-refresh",
                },
            },
        )

    store = _withings_store()
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with WithingsClient(store, client=client) as withings:
        token = withings.refresh_tokens()

    assert token == "rotated-access"
    assert seen[0]["grant_type"] == "refresh_token"
    assert seen[0]["refresh_token"] == "old-refresh"
    assert store.get("withings.access_token") == "rotated-access"
    assert store.get("withings.refresh_token") == "rotated-refresh"


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, json={"status": 503, "error": "invalid refresh token"}),
        httpx2.Response(200, json={"status": 0, "body": {"access_token": "a", "userid": "42"}}),
        httpx2.Response(500, text="server error"),
    ],
)
def test_refresh_tokens_failure_does_not_overwrite_or_retry(response: httpx2.Response) -> None:
    calls = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return response

    store = _withings_store()
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with WithingsClient(store, client=client) as withings, pytest.raises(WithingsError):
        withings.refresh_tokens()

    assert calls == 1
    assert store.get("withings.access_token") == "old-access"
    assert store.get("withings.refresh_token") == "old-refresh"


def test_parse_measurements_scaling_and_derived_fields() -> None:
    ts_old = 1700000000
    ts_new = 1700086400
    payload = {
        "status": 0,
        "body": {
            "measuregrps": [
                {
                    "date": ts_new,
                    "measures": [
                        {"type": TYPE_WEIGHT, "value": 7540, "unit": -2},
                        {"type": TYPE_FAT_RATIO, "value": 1420, "unit": -2},
                        {"type": TYPE_FAT_MASS, "value": 1071, "unit": -2},
                        {"type": TYPE_FAT_FREE_MASS, "value": 6469, "unit": -2},
                        {"type": TYPE_MUSCLE_MASS, "value": 6130, "unit": -2},
                        {"type": TYPE_BONE_MASS, "value": 320, "unit": -2},
                        {"type": TYPE_HYDRATION, "value": 4710, "unit": -2},
                    ],
                },
                {
                    "date": ts_old + 100,
                    "measures": [{"type": TYPE_DIASTOLIC_BP, "value": 75, "unit": 0}],
                },
                {
                    "date": ts_old,
                    "measures": [{"type": TYPE_WEIGHT, "value": 760, "unit": -1}],
                },
            ]
        },
    }

    measurements = parse_measurements(payload, height_m=1.80)
    assert len(measurements) == 2
    assert measurements[0].timestamp == datetime.fromtimestamp(ts_old, tz=UTC)
    assert measurements[0].weight_kg == 76.0
    assert measurements[0].bmi == round(76.0 / (1.80**2), 1)
    assert measurements[0].percent_hydration is None

    second = measurements[1]
    assert second.timestamp == datetime.fromtimestamp(ts_new, tz=UTC)
    assert second.weight_kg == 75.4
    assert second.fat_ratio == 14.2
    assert second.fat_mass_kg == 10.71
    assert second.fat_free_mass_kg == 64.69
    assert second.muscle_mass_kg == 61.3
    assert second.bone_mass_kg == 3.2
    assert second.hydration_kg == 47.1
    assert second.percent_hydration == round(47.1 * 100.0 / 75.4, 2)
    assert second.bmi == round(75.4 / (1.80**2), 1)


def test_parse_measurements_merges_same_timestamp() -> None:
    ts = 1700000000
    payload = {
        "status": 0,
        "body": {
            "measuregrps": [
                {"date": ts, "measures": [{"type": TYPE_WEIGHT, "value": 7500, "unit": -2}]},
                {"date": ts, "measures": [{"type": TYPE_FAT_RATIO, "value": 1500, "unit": -2}]},
            ]
        },
    }
    measurements = parse_measurements(payload)
    assert len(measurements) == 1
    assert measurements[0].weight_kg == 75.0
    assert measurements[0].fat_ratio == 15.0


def test_getmeas_retries_on_rate_limit_601() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        if str(request.url) == TOKEN_URL:
            return httpx2.Response(
                200,
                json={
                    "status": 0,
                    "body": {
                        "userid": "42",
                        "access_token": "tok",
                        "refresh_token": "ref",
                    },
                },
            )
        assert str(request.url) == GETMEAS_URL
        body = parse_qs(request.content.decode())
        if body.get("meastype") == [str(TYPE_HEIGHT)]:
            return httpx2.Response(200, json={"status": 0, "body": {"measuregrps": []}})
        if calls == 3:
            return httpx2.Response(200, json={"status": 601, "body": {"wait_seconds": 2}})
        return httpx2.Response(
            200,
            json={
                "status": 0,
                "body": {
                    "measuregrps": [
                        {
                            "date": 1700000000,
                            "measures": [{"type": TYPE_WEIGHT, "value": 7450, "unit": -2}],
                        }
                    ]
                },
            },
        )

    store = _withings_store()
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with WithingsClient(store, client=client, sleep_fn=sleeps.append) as withings:
        measurements = withings.fetch_measurements(
            datetime.fromtimestamp(1699900000, tz=UTC),
            datetime.fromtimestamp(1700100000, tz=UTC),
        )

    assert sleeps == [2.0]
    assert len(measurements) == 1
    assert measurements[0].weight_kg == 74.5


def test_getmeas_retries_on_503_and_exhausts() -> None:
    sleeps: list[float] = []
    calls = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(503, text="unavailable")

    store = _withings_store()
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with (
        WithingsClient(store, client=client, sleep_fn=sleeps.append) as withings,
        pytest.raises(WithingsError, match="exhausted 3 attempts"),
    ):
        withings._api_post(GETMEAS_URL, {"access_token": "tok"}, max_retries=3)

    assert calls == 3
    assert sleeps == [1.0, 2.0]


def test_get_height_picks_latest_and_handles_error() -> None:
    def ok_handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "status": 0,
                "body": {
                    "measuregrps": [
                        {
                            "date": 100,
                            "measures": [{"type": TYPE_HEIGHT, "value": 178, "unit": -2}],
                        },
                        {
                            "date": 300,
                            "measures": [{"type": TYPE_HEIGHT, "value": 181, "unit": -2}],
                        },
                        {
                            "date": 200,
                            "measures": [{"type": TYPE_HEIGHT, "value": 179, "unit": -2}],
                        },
                    ]
                },
            },
        )

    store = _withings_store()
    client = httpx2.Client(transport=httpx2.MockTransport(ok_handler))
    with WithingsClient(store, client=client) as withings:
        assert withings.get_height("tok") == 1.81

    def err_handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, text="bad request")

    err_client = httpx2.Client(transport=httpx2.MockTransport(err_handler))
    with WithingsClient(store, client=err_client) as withings:
        assert withings.get_height("tok") is None


def test_format_measurements_empty_and_populated() -> None:
    assert format_measurements([]) == "No weight measurements found."

    table = format_measurements(
        [
            WeightMeasurement(
                timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
                weight_kg=75.4,
                fat_ratio=14.2,
                muscle_mass_kg=61.3,
                bone_mass_kg=3.2,
                percent_hydration=62.47,
                bmi=23.3,
            ),
            WeightMeasurement(
                timestamp=datetime(2027, 1, 2, 7, 15, 0, tzinfo=UTC),
                weight_kg=75.1,
            ),
        ]
    )
    lines = table.splitlines()
    assert "Date (UTC)" in lines[0]
    assert "75.40" in lines[2]
    assert "14.20" in lines[2]
    assert "23.3" in lines[2]
    assert "75.10" in lines[3]
    assert "-" in lines[3]
