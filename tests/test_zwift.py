import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx2
import pytest

from weightsync.credentials import EnvSecretStore
from weightsync.models import WeightMeasurement
from weightsync.zwift import (
    PROFILE_URL,
    WRITE_URL,
    ZwiftError,
    sync_zwift,
    update_weight,
    weight_in_grams,
)


class FakeAuth:
    def __init__(self, username: str, password: str) -> None:
        self.username = username
        self.password = password

    def login(self) -> None:
        pass

    def get_access_token(self) -> str:
        return "fake-access-token"


def test_weight_in_grams_rounding_and_bounds() -> None:
    assert weight_in_grams(30) == 30000
    assert weight_in_grams(300) == 300000
    assert weight_in_grams(Decimal("75.1235")) == 75124


@pytest.mark.parametrize("value", ["abc", "NaN", "Infinity", "29.999", "300.001", "-1"])
def test_weight_in_grams_rejects_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        weight_in_grams(value)


def test_auth_error_does_not_expose_credentials_or_response() -> None:
    class BadAuth(FakeAuth):
        def login(self) -> None:
            raise RuntimeError("password and raw token body")

    with pytest.raises(ZwiftError) as error:
        update_weight("rider", "password", 123, 75, auth_factory=BadAuth)
    assert "password" not in str(error.value)
    assert "raw token body" not in str(error.value)


def test_profile_id_mismatch_prevents_write() -> None:
    requests: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.method)
        return httpx2.Response(200, json={"id": 456, "weight": 74000})

    with pytest.raises(ZwiftError, match="profile"):
        update_weight(
            "rider",
            "password",
            123,
            75,
            auth_factory=FakeAuth,
            client_factory=lambda **kw: httpx2.Client(
                transport=httpx2.MockTransport(handler), **kw
            ),
        )
    assert requests == ["GET"]


def test_matching_wrapped_profile_skips_write() -> None:
    requests: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.method)
        assert request.headers["authorization"] == "Bearer fake-access-token"
        return httpx2.Response(200, json={"data": {"id": "123", "weight": 75000}})

    updated = update_weight(
        "rider",
        "password",
        123,
        75,
        auth_factory=FakeAuth,
        client_factory=lambda **kw: httpx2.Client(transport=httpx2.MockTransport(handler), **kw),
    )
    assert updated is False
    assert requests == ["GET"]


@pytest.mark.parametrize("write_response", [200, 500, None])
@pytest.mark.parametrize("verified_weight", [75000, 74000])
def test_write_is_sent_once_and_always_verified(
    write_response: int | None,
    verified_weight: int,
) -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append((request.method, str(request.url)))
        if request.method == "PUT":
            assert request.headers["source"] == "zwift-web"
            assert json.loads(request.content) == {"id": 123, "weight": 75000, "name": "rider"}
            if write_response is None:
                raise httpx2.ConnectError("connection lost", request=request)
            return httpx2.Response(write_response)
        weight = 74000 if len(calls) == 1 else verified_weight
        return httpx2.Response(200, json={"id": 123, "weight": weight, "name": "rider"})

    def run() -> bool:
        return update_weight(
            "rider",
            "password",
            123,
            75,
            auth_factory=FakeAuth,
            client_factory=lambda **kw: httpx2.Client(
                transport=httpx2.MockTransport(handler), **kw
            ),
        )

    if verified_weight == 75000:
        assert run() is True
    else:
        with pytest.raises(ZwiftError, match="weight"):
            run()
    assert calls == [("GET", PROFILE_URL), ("PUT", f"{WRITE_URL}/123"), ("GET", PROFILE_URL)]


@pytest.mark.parametrize("profile", [None, [], {"id": 123}, {"id": 123, "weight": True}])
def test_invalid_profile_prevents_write(profile: object) -> None:
    calls: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.method)
        return httpx2.Response(200, json=profile)

    with pytest.raises(ZwiftError):
        update_weight(
            "rider",
            "password",
            123,
            75,
            auth_factory=FakeAuth,
            client_factory=lambda **kw: httpx2.Client(
                transport=httpx2.MockTransport(handler), **kw
            ),
        )
    assert calls == ["GET"]


def test_sync_zwift_uses_latest_measurement_and_credentials() -> None:
    store = EnvSecretStore(
        environ={
            "ZWIFT_USERNAME": "rider",
            "ZWIFT_PASSWORD": "password",
            "ZWIFT_RIDER_ID": "123",
        }
    )
    measurements = [
        WeightMeasurement(timestamp=datetime(2027, 1, 2, tzinfo=UTC), weight_kg=74.5),
        WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75),
    ]
    received: list[tuple[str, str, int, float]] = []

    def updater(username: str, password: str, rider_id: int, weight: float) -> bool:
        received.append((username, password, rider_id, weight))
        return True

    result = sync_zwift(store, measurements, updater=updater)
    assert received == [("rider", "password", 123, 74.5)]
    assert result.ok and result.uploaded == 1 and result.destination == "zwift"


def test_sync_empty_measurements_needs_no_credentials() -> None:
    result = sync_zwift(EnvSecretStore(environ={}), [])
    assert result.ok and result.uploaded == 0
