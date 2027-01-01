import logging
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, TextIO

from weightsync.credentials import CredentialError, CredentialStore
from weightsync.withings import WithingsClient, WithingsError, format_measurements

logger = logging.getLogger(__name__)


def run_sync(
    store: CredentialStore,
    destinations: Sequence[str],
    *,
    days: int = 7,
    withings_factory: Callable[[CredentialStore], Any] | None = None,
    now_fn: Callable[[], datetime] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Fetch weight measurements from Withings and display them."""
    target_out = sys.stdout if out is None else out
    target_err = sys.stderr if err is None else err
    factory = WithingsClient if withings_factory is None else withings_factory
    now = datetime.now(tz=UTC) if now_fn is None else now_fn()
    start = now - timedelta(days=days)

    logger.info("Fetching Withings measurements from %s to %s", start.isoformat(), now.isoformat())
    if destinations:
        logger.info("Selected destinations: %s", ", ".join(destinations))

    try:
        with factory(store) as withings:
            measurements = withings.fetch_measurements(start, now)
    except (CredentialError, WithingsError) as exc:
        print(f"weightsync: {exc}", file=target_err)
        return 1

    print(format_measurements(measurements), file=target_out)
    return 0
