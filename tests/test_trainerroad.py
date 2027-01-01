import json
from datetime import UTC, datetime

import httpx2
import pytest

from weightsync.credentials import key_to_env_var
from weightsync.models import WeightMeasurement
from weightsync.trainerroad import (
    LOGIN_URL,
    LOGOUT_URL,
    PROFILE_URL,
    TrainerRoadClient,
    TrainerRoadError,
    sync_trainerroad,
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


def test_login_sends_custom_user_agent_and_json_payload() -> None:
    seen: list[tuple[str, str, str | None, dict[str, object]]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        body = json.loads(request.content.decode()) if request.content else {}
        seen.append((request.method, url, request.headers.get("User-Agent"), body))
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            return httpx2.Response(302)
        return httpx2.Response(404)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with TrainerRoadClient("puckdoug", "tr-pw", client=client):
        pass

    assert seen[0][0] == "POST"
    assert seen[0][1] == LOGIN_URL
    assert (seen[0][2] or "").startswith("weightsync/")
    assert seen[0][3] == {"username": "puckdoug", "password": "tr-pw", "returnUrl": None}
    assert seen[1][0] == "GET"
    assert seen[1][1] == LOGOUT_URL


@pytest.mark.parametrize("body", [{"Success": True}, {"success": True}])
def test_login_accepts_uppercase_or_lowercase_success(body: dict[str, object]) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == LOGIN_URL:
            return httpx2.Response(200, json=body)
        return httpx2.Response(200)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with TrainerRoadClient("puckdoug", "tr-pw", client=client):
        pass


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, json={"Success": False}),
        httpx2.Response(403, text="blocked"),
        httpx2.Response(500, text="error"),
    ],
)
def test_login_rejects_false_success_or_http_error(response: httpx2.Response) -> None:
    client = httpx2.Client(transport=httpx2.MockTransport(lambda _req: response))
    tr = TrainerRoadClient("puckdoug", "tr-pw", client=client)
    with pytest.raises(TrainerRoadError):
        tr.connect()


def test_update_weight_metric_puts_and_verifies() -> None:
    state = {"weightKg": 76.2, "ftp": 280, "Units": "kmh"}
    methods: list[tuple[str, str | None]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            return httpx2.Response(200)
        assert url == PROFILE_URL
        methods.append((request.method, request.headers.get("trainerroad-jsonformat")))
        if request.method == "GET":
            return httpx2.Response(200, json=state)
        if request.method == "PUT":
            payload = json.loads(request.content.decode())
            assert payload["weightKg"] == 75.4
            assert payload["ftp"] == 280
            state.update(payload)
            return httpx2.Response(204)
        return httpx2.Response(405)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with TrainerRoadClient("puckdoug", "tr-pw", client=client) as tr:
        assert tr.update_weight(75.36) is True

    assert methods == [
        ("GET", "camel-case"),
        ("PUT", "camel-case"),
        ("GET", "camel-case"),
    ]


def test_update_weight_imperial_converts_to_lbs() -> None:
    state = {"weightKg": 160.0, "Units": "mph"}

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            return httpx2.Response(200)
        if request.method == "GET":
            return httpx2.Response(200, json=state)
        if request.method == "PUT":
            payload = json.loads(request.content.decode())
            assert payload["weightKg"] == 165.3
            state.update(payload)
            return httpx2.Response(200, json=state)
        return httpx2.Response(405)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with TrainerRoadClient("puckdoug", "tr-pw", client=client) as tr:
        assert tr.update_weight(75.0) is True


def test_update_weight_skips_put_when_already_matching() -> None:
    puts = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal puts
        url = str(request.url)
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            return httpx2.Response(200)
        if request.method == "GET":
            return httpx2.Response(200, json={"weightKg": 75.4, "Units": "kmh"})
        if request.method == "PUT":
            puts += 1
            return httpx2.Response(200)
        return httpx2.Response(405)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with TrainerRoadClient("puckdoug", "tr-pw", client=client) as tr:
        assert tr.update_weight(75.42) is False

    assert puts == 0


def test_update_weight_verification_mismatch_raises() -> None:
    get_count = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal get_count
        url = str(request.url)
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            return httpx2.Response(200)
        if request.method == "GET":
            get_count += 1
            return httpx2.Response(200, json={"weightKg": 76.5, "Units": "kmh"})
        if request.method == "PUT":
            return httpx2.Response(200)
        return httpx2.Response(405)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with (
        TrainerRoadClient("puckdoug", "tr-pw", client=client) as tr,
        pytest.raises(TrainerRoadError, match="verify"),
    ):
        tr.update_weight(75.0)
    assert get_count == 2


def test_context_manager_logs_out_even_on_exception() -> None:
    logout_called = False

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal logout_called
        url = str(request.url)
        if url == LOGIN_URL:
            return httpx2.Response(200, json={"Success": True})
        if url == LOGOUT_URL:
            logout_called = True
            return httpx2.Response(302)
        return httpx2.Response(500, text="boom")

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    with (
        pytest.raises(TrainerRoadError),
        TrainerRoadClient("puckdoug", "tr-pw", client=client) as tr,
    ):
        tr.update_weight(75.0)

    assert logout_called is True


def test_sync_trainerroad_uses_latest_measurement() -> None:
    seen_weights: list[float] = []

    class FakeTR:
        def __init__(self, _user: str, _pw: str) -> None:
            pass

        def __enter__(self) -> FakeTR:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def update_weight(self, weight_kg: float) -> bool:
            seen_weights.append(weight_kg)
            return True

    store = MemoryStore({"trainerroad.username": "puckdoug", "trainerroad.password": "tr-pw"})
    measurements = [
        WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=76.0),
        WeightMeasurement(timestamp=datetime(2027, 1, 3, tzinfo=UTC), weight_kg=74.8),
        WeightMeasurement(timestamp=datetime(2027, 1, 2, tzinfo=UTC), weight_kg=75.5),
    ]
    result = sync_trainerroad(store, measurements, client_factory=FakeTR)
    assert seen_weights == [74.8]
    assert result.destination == "trainerroad"
    assert result.ok is True
    assert result.uploaded == 1
