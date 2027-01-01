from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from weightsync.credentials import key_to_env_var
from weightsync.garmin import GarminClient, GarminError, sync_garmin
from weightsync.models import WeightMeasurement


class MemoryStore:
    name = "keychain"
    writable = True

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self.data: dict[str, str] = dict(initial or {})
        self.set_calls: list[tuple[str, str]] = []

    def label(self, key: str) -> str:
        return key if self.name == "keychain" else key_to_env_var(key)

    def get(self, key: str) -> str | None:
        value = self.data.get(key)
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def set(self, key: str, value: str) -> None:
        self.set_calls.append((key, value))
        self.data[key] = value

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


class FakeInnerClient:
    def __init__(self, dumped: str = '{"token": "new"}') -> None:
        self._dumped = dumped

    def dumps(self) -> str:
        return self._dumped


class FakeGarminAPI:
    def __init__(
        self,
        email: str | None = None,
        password: str | None = None,
        prompt_mfa: Callable[[], str] | None = None,
        *,
        dumped_tokens: str = '{"token": "new"}',
        trigger_mfa: bool = False,
        login_error: Exception | None = None,
        upload_error: Exception | None = None,
    ) -> None:
        self.email = email
        self.password = password
        self.prompt_mfa = prompt_mfa
        self.client = FakeInnerClient(dumped_tokens)
        self._trigger_mfa = trigger_mfa
        self._login_error = login_error
        self._upload_error = upload_error
        self.login_calls: list[str | None] = []
        self.uploads: list[dict[str, Any]] = []
        self.mfa_code_received: str | None = None

    def login(self, /, tokenstore: str | None = None) -> tuple[str | None, Any]:
        self.login_calls.append(tokenstore)
        if self._login_error is not None:
            raise self._login_error
        if self._trigger_mfa and self.prompt_mfa is not None:
            self.mfa_code_received = self.prompt_mfa()
        return (None, None)

    def add_body_composition(self, **kwargs: Any) -> dict[str, Any]:
        if self._upload_error is not None:
            raise self._upload_error
        self.uploads.append(kwargs)
        return {"status": "ok"}


def test_login_uses_stored_tokens_and_persists_updated_tokens() -> None:
    store = MemoryStore({"garmin.tokens": '{"token": "old"}'})
    created: list[FakeGarminAPI] = []

    def factory(
        email: str | None,
        password: str | None,
        prompt_mfa: Callable[[], str] | None = None,
    ) -> FakeGarminAPI:
        api = FakeGarminAPI(email, password, prompt_mfa, dumped_tokens='{"token": "rotated"}')
        created.append(api)
        return api

    client = GarminClient(store, garmin_factory=factory)
    client.login()

    assert len(created) == 1
    assert created[0].login_calls == ['{"token": "old"}']
    assert store.get("garmin.tokens") == '{"token": "rotated"}'
    assert store.set_calls == [("garmin.tokens", '{"token": "rotated"}')]


def test_login_skips_save_when_tokens_unchanged() -> None:
    existing = '{"token": "same"}'
    store = MemoryStore({"garmin.tokens": existing})
    client = GarminClient(
        store,
        garmin_factory=lambda e, p, prompt_mfa=None: FakeGarminAPI(
            e, p, prompt_mfa, dumped_tokens=existing
        ),
    )
    client.login()
    assert store.set_calls == []


def test_login_falls_back_to_username_password_when_no_tokens() -> None:
    store = MemoryStore({"garmin.username": "guser", "garmin.password": "gpass"})
    created: list[FakeGarminAPI] = []

    def factory(
        email: str | None,
        password: str | None,
        prompt_mfa: Callable[[], str] | None = None,
    ) -> FakeGarminAPI:
        api = FakeGarminAPI(email, password, prompt_mfa, dumped_tokens='{"token": "fresh"}')
        created.append(api)
        return api

    client = GarminClient(store, garmin_factory=factory)
    client.login()

    assert created[0].email == "guser"
    assert created[0].password == "gpass"
    assert created[0].login_calls == [None]
    assert store.get("garmin.tokens") == '{"token": "fresh"}'


def test_mfa_fails_fast_when_non_interactive() -> None:
    store = MemoryStore({"garmin.username": "guser", "garmin.password": "gpass"})
    client = GarminClient(
        store,
        garmin_factory=lambda e, p, prompt_mfa=None: FakeGarminAPI(
            e, p, prompt_mfa, trigger_mfa=True
        ),
        isatty=lambda: False,
    )
    with pytest.raises(GarminError, match="GARMIN_TOKENS"):
        client.login()


def test_mfa_prompts_when_interactive() -> None:
    store = MemoryStore({"garmin.username": "guser", "garmin.password": "gpass"})
    created: list[FakeGarminAPI] = []

    def factory(
        email: str | None,
        password: str | None,
        prompt_mfa: Callable[[], str] | None = None,
    ) -> FakeGarminAPI:
        api = FakeGarminAPI(email, password, prompt_mfa, trigger_mfa=True)
        created.append(api)
        return api

    client = GarminClient(
        store,
        garmin_factory=factory,
        isatty=lambda: True,
        mfa_prompt=lambda: "123456",
    )
    client.login()
    assert created[0].mfa_code_received == "123456"


def test_upload_measurements_maps_all_body_composition_fields() -> None:
    store = MemoryStore({"garmin.tokens": '{"token": "ok"}'})
    api = FakeGarminAPI(dumped_tokens='{"token": "ok"}')
    client = GarminClient(store, garmin_factory=lambda _e, _p, prompt_mfa=None: api)

    measurements = [
        WeightMeasurement(
            timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
            weight_kg=75.4,
            fat_ratio=14.2,
            percent_hydration=62.5,
            bone_mass_kg=3.2,
            muscle_mass_kg=61.3,
            bmi=23.3,
        ),
        WeightMeasurement(
            timestamp=datetime(2027, 1, 2, 7, 20, 0, tzinfo=UTC),
            weight_kg=75.1,
        ),
    ]

    uploaded = client.upload_measurements(measurements)
    assert uploaded == 2
    assert len(api.login_calls) == 1
    assert api.uploads == [
        {
            "timestamp": "2027-01-01T07:15:00+00:00",
            "weight": 75.4,
            "percent_fat": 14.2,
            "percent_hydration": 62.5,
            "bone_mass": 3.2,
            "muscle_mass": 61.3,
            "bmi": 23.3,
        },
        {
            "timestamp": "2027-01-02T07:20:00+00:00",
            "weight": 75.1,
            "percent_fat": None,
            "percent_hydration": None,
            "bone_mass": None,
            "muscle_mass": None,
            "bmi": None,
        },
    ]


def test_upload_empty_measurements_skips_login() -> None:
    store = MemoryStore({"garmin.tokens": '{"token": "ok"}'})
    calls = 0

    def factory(
        email: str | None,
        password: str | None,
        prompt_mfa: Callable[[], str] | None = None,
    ) -> FakeGarminAPI:
        nonlocal calls
        calls += 1
        return FakeGarminAPI(email, password, prompt_mfa)

    client = GarminClient(store, garmin_factory=factory)
    assert client.upload_measurements([]) == 0
    assert calls == 0


def test_login_and_upload_errors_wrapped_without_password_leak() -> None:
    secret_pw = "ultra-secret-garmin-pw-999"
    secret_tok = "ultra-secret-garmin-tok-888"
    store = MemoryStore(
        {
            "garmin.username": "guser",
            "garmin.password": secret_pw,
            "garmin.tokens": secret_tok,
        }
    )

    bad_login = GarminClient(
        store,
        garmin_factory=lambda e, p, prompt_mfa=None: FakeGarminAPI(
            e,
            p,
            prompt_mfa,
            login_error=RuntimeError(f"bad login {secret_pw} {secret_tok}"),
        ),
    )
    with pytest.raises(GarminError) as login_err:
        bad_login.login()
    assert secret_pw not in str(login_err.value)
    assert secret_tok not in str(login_err.value)

    bad_upload = GarminClient(
        store,
        garmin_factory=lambda e, p, prompt_mfa=None: FakeGarminAPI(
            e,
            p,
            prompt_mfa,
            dumped_tokens=secret_tok,
            upload_error=RuntimeError(f"upload boom {secret_pw}"),
        ),
    )
    with pytest.raises(GarminError) as upload_err:
        bad_upload.upload_measurements(
            [WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75.0)]
        )
    assert "2027-01-01T00:00:00+00:00" in str(upload_err.value)
    assert secret_pw not in str(upload_err.value)


def test_sync_garmin_returns_result() -> None:
    store = MemoryStore({"garmin.tokens": '{"token": "ok"}'})
    api = FakeGarminAPI(dumped_tokens='{"token": "ok"}')
    client = GarminClient(store, garmin_factory=lambda _e, _p, prompt_mfa=None: api)

    result = sync_garmin(
        store,
        [WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75.0)],
        client=client,
    )
    assert result.destination == "garmin"
    assert result.ok is True
    assert result.uploaded == 1
    assert "1 measurement(s)" in result.message
