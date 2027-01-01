import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, TextIO

from weightsync.credentials import CredentialError, CredentialStore
from weightsync.garmin import GarminError, sync_garmin
from weightsync.models import SyncResult, WeightMeasurement
from weightsync.trainerroad import TrainerRoadError, sync_trainerroad
from weightsync.withings import WithingsClient, WithingsError, format_measurements
from weightsync.zwift import ZwiftError, sync_zwift

logger = logging.getLogger(__name__)

type DestinationHandler = Callable[[CredentialStore, Sequence[WeightMeasurement]], SyncResult]

DEFAULT_HANDLERS: dict[str, DestinationHandler] = {
    "garmin": sync_garmin,
    "trainerroad": sync_trainerroad,
    "zwift": sync_zwift,
}


def run_sync(
    store: CredentialStore,
    destinations: Sequence[str],
    *,
    days: int = 7,
    dry_run: bool = False,
    withings_factory: Callable[[CredentialStore], Any] | None = None,
    destination_handlers: Mapping[str, DestinationHandler] | None = None,
    now_fn: Callable[[], datetime] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Fetch weight measurements from Withings, display if requested, and upload."""
    target_out = sys.stdout if out is None else out
    target_err = sys.stderr if err is None else err
    factory = WithingsClient if withings_factory is None else withings_factory
    handlers = DEFAULT_HANDLERS if destination_handlers is None else destination_handlers
    now = datetime.now(tz=UTC) if now_fn is None else now_fn()
    start = now - timedelta(days=days)

    ordered = tuple(dict.fromkeys(destinations))
    show_screen = dry_run or not ordered or "screen" in ordered
    upload_targets = (
        tuple(handlers.keys())
        if not ordered
        else tuple(dest for dest in ordered if dest != "screen")
    )

    logger.info("Fetching Withings measurements from %s to %s", start.isoformat(), now.isoformat())
    if ordered:
        logger.info("Selected destinations: %s", ", ".join(ordered))

    try:
        with factory(store) as withings:
            measurements = withings.fetch_measurements(start, now)
    except (CredentialError, WithingsError) as exc:
        print(f"weightsync: {exc}", file=target_err)
        return 1

    if show_screen:
        print(format_measurements(measurements), file=target_out)

    if dry_run or not measurements or not upload_targets:
        return 0

    results: list[SyncResult] = []
    for dest in upload_targets:
        handler = handlers.get(dest)
        if handler is None:
            print(f"{dest}: SKIPPED - not implemented yet", file=target_out)
            continue
        try:
            result = handler(store, measurements)
        except (CredentialError, GarminError, TrainerRoadError, ZwiftError) as exc:
            result = SyncResult(destination=dest, ok=False, message=str(exc))
        results.append(result)
        status = "OK" if result.ok else "FAILED"
        print(f"{result.destination}: {status} - {result.message}", file=target_out)

    return 0 if all(r.ok for r in results) else 1
