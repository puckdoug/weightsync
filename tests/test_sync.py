import io
from datetime import UTC, datetime

from weightsync.credentials import CredentialError
from weightsync.models import WeightMeasurement
from weightsync.sync import run_sync
from weightsync.withings import WithingsError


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
