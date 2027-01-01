import logging
import sys
from collections.abc import Callable, Sequence
from typing import Any

from garminconnect import Garmin

from weightsync.credentials import CredentialStore, load_garmin_credentials
from weightsync.models import SyncResult, WeightMeasurement

logger = logging.getLogger(__name__)


class GarminError(Exception):
    """Raised when Garmin Connect authentication or upload fails."""


def _redact(text: str, secrets: Sequence[str | None]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


class GarminClient:
    """Adapter around garminconnect.Garmin using CredentialStore for inline tokens."""

    def __init__(
        self,
        store: CredentialStore,
        garmin_factory: Callable[..., Any] = Garmin,
        isatty: Callable[[], bool] | None = None,
        mfa_prompt: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._garmin_factory = garmin_factory
        self._isatty = sys.stdin.isatty if isatty is None else isatty
        self._mfa_prompt = (
            (lambda: input("Garmin MFA code: ")) if mfa_prompt is None else mfa_prompt
        )
        self._api: Any = None

    def _prompt_mfa(self) -> str:
        if not self._isatty():
            raise GarminError(
                "Garmin requires MFA, but stdin is not interactive. "
                "Run locally once and store GARMIN_TOKENS."
            )
        return self._mfa_prompt()

    def login(self) -> None:
        """Authenticate using stored tokens when available, falling back to credentials."""
        creds = load_garmin_credentials(self._store)
        secrets = (creds.password, creds.tokens)
        try:
            api = self._garmin_factory(
                creds.username,
                creds.password,
                prompt_mfa=self._prompt_mfa,
            )
            api.login(tokenstore=creds.tokens)
        except GarminError:
            raise
        except Exception as exc:
            detail = _redact(str(exc), secrets)
            raise GarminError(f"Garmin login failed: {detail}") from None

        self._api = api
        inner = getattr(api, "client", None)
        dumper = getattr(inner, "dumps", None)
        if callable(dumper):
            try:
                dumped = dumper()
            except Exception as exc:
                logger.warning("Could not serialize Garmin tokens: %s", _redact(str(exc), secrets))
            else:
                if isinstance(dumped, str) and dumped and dumped != creds.tokens:
                    self._store.set("garmin.tokens", dumped)

    def upload_measurements(self, measurements: Sequence[WeightMeasurement]) -> int:
        """Upload weight and body composition measurements as FIT records via garminconnect."""
        if not measurements:
            return 0
        if self._api is None:
            self.login()

        creds_password = self._store.get("garmin.password")
        creds_tokens = self._store.get("garmin.tokens")
        secrets = (creds_password, creds_tokens)

        uploaded = 0
        for m in measurements:
            ts = m.timestamp.isoformat()
            try:
                self._api.add_body_composition(
                    timestamp=ts,
                    weight=m.weight_kg,
                    percent_fat=m.fat_ratio,
                    percent_hydration=m.percent_hydration,
                    bone_mass=m.bone_mass_kg,
                    muscle_mass=m.muscle_mass_kg,
                    bmi=m.bmi,
                )
            except Exception as exc:
                detail = _redact(str(exc), secrets)
                raise GarminError(f"Garmin upload failed for {ts}: {detail}") from None
            uploaded += 1
        return uploaded


def sync_garmin(
    store: CredentialStore,
    measurements: Sequence[WeightMeasurement],
    client: GarminClient | None = None,
) -> SyncResult:
    """Upload Withings weight measurements to Garmin Connect."""
    garmin = GarminClient(store) if client is None else client
    count = garmin.upload_measurements(measurements)
    return SyncResult(
        destination="garmin",
        ok=True,
        message=f"Uploaded {count} measurement(s)",
        uploaded=count,
    )
