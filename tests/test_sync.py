import io
from collections.abc import Sequence
from datetime import UTC, datetime

from weightsync.credentials import CredentialError
from weightsync.garmin import GarminError
from weightsync.models import SyncResult, WeightMeasurement
from weightsync.sync import run_sync
from weightsync.trainerroad import TrainerRoadError
from weightsync.withings import WithingsError
from weightsync.zwift import ZwiftError


class DummyStore:
    name = "keychain"
    writable = True

    def label(self, key: str) -> str:
        return key

    def get(self, key: str) -> str | None:
        return None

    def set(self, key: str, value: str) -> None:
        pass

    def delete(self, key: str) -> None:
        pass


class FakeWithingsClient:
    def __init__(
        self,
        measurements: list[WeightMeasurement] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._measurements = measurements or []
        self._error = error
        self.calls: list[tuple[datetime, datetime]] = []

    def __enter__(self) -> FakeWithingsClient:
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def fetch_measurements(self, start: datetime, end: datetime) -> list[WeightMeasurement]:
        self.calls.append((start, end))
        if self._error is not None:
            raise self._error
        return self._measurements


def test_run_sync_displays_withings_table() -> None:
    measurements = [
        WeightMeasurement(
            timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
            weight_kg=75.4,
            fat_ratio=14.2,
            bmi=23.3,
        )
    ]
    fake_client = FakeWithingsClient(measurements=measurements)
    out = io.StringIO()
    err = io.StringIO()

    status = run_sync(
        DummyStore(),
        destinations=(),
        days=14,
        withings_factory=lambda _store: fake_client,
        destination_handlers={},
        out=out,
        err=err,
    )

    assert status == 0
    start, end = fake_client.calls[0]
    assert round((end - start).total_seconds() / 86400) == 14
    output = out.getvalue()
    assert "Date (UTC)" in output
    assert "75.40" in output
    assert "14.20" in output
    assert "23.3" in output


def test_run_sync_empty_measurements() -> None:
    fake_client = FakeWithingsClient(measurements=[])
    out = io.StringIO()

    status = run_sync(
        DummyStore(),
        destinations=(),
        days=7,
        withings_factory=lambda _store: fake_client,
        out=out,
    )

    assert status == 0
    assert "No weight measurements found." in out.getvalue()


def test_run_sync_missing_withings_credentials() -> None:
    err = io.StringIO()
    fake_client = FakeWithingsClient(
        error=CredentialError("Missing withings credential (keychain): withings.refresh_token")
    )

    status = run_sync(
        DummyStore(),
        destinations=(),
        days=7,
        withings_factory=lambda _store: fake_client,
        err=err,
    )

    assert status == 1
    assert "withings.refresh_token" in err.getvalue()


def test_run_sync_withings_api_error() -> None:
    err = io.StringIO()
    fake_client = FakeWithingsClient(error=WithingsError("token expired"))

    status = run_sync(
        DummyStore(),
        destinations=(),
        days=7,
        withings_factory=lambda _store: fake_client,
        err=err,
    )

    assert status == 1
    assert "token expired" in err.getvalue()


def test_run_sync_screen_destination_prints_table() -> None:
    measurements = [
        WeightMeasurement(
            timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
            weight_kg=75.4,
        )
    ]
    fake_client = FakeWithingsClient(measurements=measurements)
    out = io.StringIO()

    status = run_sync(
        DummyStore(),
        destinations=("screen",),
        days=7,
        withings_factory=lambda _store: fake_client,
        out=out,
    )

    assert status == 0
    assert "Date (UTC)" in out.getvalue()
    assert "75.40" in out.getvalue()


def test_sync_garmin_only() -> None:
    measurements = [
        WeightMeasurement(
            timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
            weight_kg=75.4,
        )
    ]
    fake_client = FakeWithingsClient(measurements=measurements)
    called_with: list[list[WeightMeasurement]] = []

    def fake_garmin(_store: object, data: Sequence[WeightMeasurement]) -> SyncResult:
        called_with.append(list(data))
        return SyncResult(
            destination="garmin",
            ok=True,
            message="Uploaded 1 measurement(s)",
            uploaded=1,
        )

    out = io.StringIO()
    err = io.StringIO()
    status = run_sync(
        DummyStore(),
        destinations=("garmin",),
        days=7,
        withings_factory=lambda _store: fake_client,
        destination_handlers={"garmin": fake_garmin},
        out=out,
        err=err,
    )

    assert status == 0
    assert called_with == [measurements]
    assert "garmin: OK - Uploaded 1 measurement(s)" in out.getvalue()


def test_sync_garmin_error_returns_nonzero() -> None:
    measurements = [
        WeightMeasurement(
            timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
            weight_kg=75.4,
        )
    ]
    fake_client = FakeWithingsClient(measurements=measurements)

    def failing_garmin(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
        raise GarminError("Garmin login failed: bad credentials")

    out = io.StringIO()
    err = io.StringIO()
    status = run_sync(
        DummyStore(),
        destinations=("garmin",),
        days=7,
        withings_factory=lambda _store: fake_client,
        destination_handlers={"garmin": failing_garmin},
        out=out,
        err=err,
    )

    assert status == 1
    assert "garmin: FAILED - Garmin login failed: bad credentials" in out.getvalue()


def test_sync_trainerroad_uses_latest_measurement() -> None:
    measurements = [
        WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=76.0),
        WeightMeasurement(timestamp=datetime(2027, 1, 3, tzinfo=UTC), weight_kg=74.8),
    ]
    fake_client = FakeWithingsClient(measurements=measurements)
    seen: list[list[WeightMeasurement]] = []

    def fake_tr(_store: object, data: Sequence[WeightMeasurement]) -> SyncResult:
        seen.append(list(data))
        return SyncResult(
            destination="trainerroad",
            ok=True,
            message="Updated weight to 74.80 kg",
            uploaded=1,
        )

    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        destinations=("trainerroad",),
        days=7,
        withings_factory=lambda _store: fake_client,
        destination_handlers={"trainerroad": fake_tr},
        out=out,
    )

    assert status == 0
    assert seen == [measurements]
    assert "trainerroad: OK - Updated weight to 74.80 kg" in out.getvalue()


def test_sync_trainerroad_error_isolated() -> None:
    measurements = [WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75.0)]
    fake_client = FakeWithingsClient(measurements=measurements)

    def failing_tr(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
        raise TrainerRoadError("TrainerRoad login failed (HTTP 403)")

    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        destinations=("trainerroad",),
        days=7,
        withings_factory=lambda _store: fake_client,
        destination_handlers={"trainerroad": failing_tr},
        out=out,
    )

    assert status == 1
    assert "trainerroad: FAILED - TrainerRoad login failed (HTTP 403)" in out.getvalue()


def test_default_runs_all_destinations_in_order() -> None:
    from weightsync.sync import DEFAULT_HANDLERS

    assert list(DEFAULT_HANDLERS) == ["garmin", "trainerroad", "zwift"]
    calls: list[str] = []
    measurement = WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75)

    def make_handler(name: str):
        def handler(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
            calls.append(name)
            return SyncResult(destination=name, ok=True, message="ok")

        return handler

    handlers = {name: make_handler(name) for name in DEFAULT_HANDLERS}
    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        (),
        withings_factory=lambda _: FakeWithingsClient([measurement]),
        destination_handlers=handlers,
        out=out,
    )
    assert status == 0
    assert calls == ["garmin", "trainerroad", "zwift"]
    assert "Date (UTC)" in out.getvalue()


def test_subset_preserves_order_deduplicates_and_excludes_screen_handler() -> None:
    calls: list[str] = []
    measurement = WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75)

    def make_handler(name: str):
        def handler(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
            calls.append(name)
            return SyncResult(destination=name, ok=True, message="ok")

        return handler

    handlers = {name: make_handler(name) for name in ("garmin", "trainerroad", "zwift")}
    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        ("zwift", "screen", "garmin", "zwift"),
        withings_factory=lambda _: FakeWithingsClient([measurement]),
        destination_handlers=handlers,
        out=out,
    )
    assert status == 0
    assert calls == ["zwift", "garmin"]
    assert "Date (UTC)" in out.getvalue()


def test_dry_run_displays_data_without_calling_destinations() -> None:
    measurement = WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75)
    calls: list[str] = []

    def handler(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
        calls.append("zwift")
        return SyncResult(destination="zwift", ok=True, message="ok")

    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        ("zwift",),
        dry_run=True,
        withings_factory=lambda _: FakeWithingsClient([measurement]),
        destination_handlers={"zwift": handler},
        out=out,
    )
    assert status == 0
    assert calls == []
    assert "Date (UTC)" in out.getvalue()


def test_partial_failure_continues_and_reports_nonzero() -> None:
    calls: list[str] = []
    measurement = WeightMeasurement(timestamp=datetime(2027, 1, 1, tzinfo=UTC), weight_kg=75)

    def failure(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
        calls.append("zwift")
        raise ZwiftError("sign-in failed")

    def success(_store: object, _data: Sequence[WeightMeasurement]) -> SyncResult:
        calls.append("garmin")
        return SyncResult(destination="garmin", ok=True, message="ok")

    out = io.StringIO()
    status = run_sync(
        DummyStore(),
        ("zwift", "garmin"),
        withings_factory=lambda _: FakeWithingsClient([measurement]),
        destination_handlers={"zwift": failure, "garmin": success},
        out=out,
    )
    assert status == 1
    assert calls == ["zwift", "garmin"]
    assert "zwift: FAILED - sign-in failed" in out.getvalue()
    assert "garmin: OK - ok" in out.getvalue()
