import logging
from collections.abc import Callable, Sequence
from types import TracebackType
from typing import Any

import httpx2

from weightsync import __version__
from weightsync.credentials import CredentialStore, load_trainerroad_credentials
from weightsync.models import SyncResult, WeightMeasurement

logger = logging.getLogger(__name__)

LOGIN_URL = "https://www.trainerroad.com/app/api/login/login"
LOGOUT_URL = "https://www.trainerroad.com/app/logout"
PROFILE_URL = "https://www.trainerroad.com/app/api/profile/rider-information"
KG_PER_LB = 0.45359237
IMPERIAL_UNITS = "mph"
CAMEL_CASE_HEADERS = {"trainerroad-jsonformat": "camel-case"}


class TrainerRoadError(Exception):
    """Raised when TrainerRoad login, profile read, or weight update fails."""


def user_agent() -> str:
    return f"weightsync/{__version__} (+https://github.com/puckdoug/weightsync)"


class TrainerRoadClient:
    """HTTP client for TrainerRoad's web app profile API."""

    def __init__(
        self,
        username: str,
        password: str,
        client: httpx2.Client | None = None,
    ) -> None:
        self._username = username
        self._password = password
        self._owns_client = client is None
        self._client = (
            httpx2.Client(timeout=30.0, headers={"User-Agent": user_agent()})
            if client is None
            else client
        )
        if "User-Agent" not in self._client.headers or self._client.headers[
            "User-Agent"
        ].startswith("python-"):
            self._client.headers["User-Agent"] = user_agent()
        self._connected = False

    def connect(self) -> None:
        payload = {
            "username": self._username,
            "password": self._password,
            "returnUrl": None,
        }
        try:
            response = self._client.post(
                LOGIN_URL,
                json=payload,
                headers={"User-Agent": user_agent()},
            )
        except httpx2.HTTPError as exc:
            raise TrainerRoadError(f"TrainerRoad login request failed: {exc}") from None

        if response.status_code != 200:
            raise TrainerRoadError(
                f"TrainerRoad login failed (HTTP {response.status_code})"
            )

        try:
            body = response.json()
        except ValueError:
            raise TrainerRoadError("TrainerRoad login returned invalid JSON") from None

        if not isinstance(body, dict) or not body.get("Success", body.get("success")):
            raise TrainerRoadError("TrainerRoad login rejected (invalid credentials)")

        self._connected = True
        logger.info("Logged into TrainerRoad as %s", self._username)

    def disconnect(self) -> None:
        if self._connected:
            try:
                response = self._client.get(LOGOUT_URL, follow_redirects=False)
                if response.status_code not in (200, 302):
                    logger.warning(
                        "TrainerRoad logout returned unexpected HTTP %s",
                        response.status_code,
                    )
            except httpx2.HTTPError as exc:
                logger.warning("TrainerRoad logout failed: %s", exc)
            finally:
                self._connected = False
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> TrainerRoadClient:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.disconnect()

    def read_profile(self) -> dict[str, Any]:
        if not self._connected:
            raise TrainerRoadError("Not connected to TrainerRoad")
        try:
            response = self._client.get(PROFILE_URL, headers=CAMEL_CASE_HEADERS)
        except httpx2.HTTPError as exc:
            raise TrainerRoadError(f"TrainerRoad profile read failed: {exc}") from None

        if response.status_code != 200:
            raise TrainerRoadError(
                f"TrainerRoad profile read failed (HTTP {response.status_code})"
            )

        try:
            data = response.json()
        except ValueError:
            raise TrainerRoadError("TrainerRoad profile response was not valid JSON") from None
        if not isinstance(data, dict):
            raise TrainerRoadError("TrainerRoad profile response must be a JSON object")
        return data

    def update_weight(self, weight_kg: float) -> bool:
        """Update weight in TrainerRoad. Returns True if changed, False if already matching."""
        profile = self.read_profile()
        units = profile.get("Units") or profile.get("units")
        if units == IMPERIAL_UNITS:
            target = round(weight_kg / KG_PER_LB, 1)
            unit_label = "lbs"
        else:
            target = round(weight_kg, 1)
            unit_label = "kg"

        current = profile.get("weightKg")
        if isinstance(current, (int, float)) and abs(float(current) - target) <= 0.05:
            logger.info("TrainerRoad weight already matches: %.1f %s", target, unit_label)
            return False

        updated_payload = {**profile, "weightKg": target}
        try:
            response = self._client.put(
                PROFILE_URL,
                json=updated_payload,
                headers=CAMEL_CASE_HEADERS,
            )
        except httpx2.HTTPError as exc:
            raise TrainerRoadError(f"TrainerRoad profile update failed: {exc}") from None

        if response.status_code not in (200, 204):
            raise TrainerRoadError(
                f"TrainerRoad profile update failed (HTTP {response.status_code})"
            )

        verified = self.read_profile()
        actual_raw = verified.get("weightKg")
        if not isinstance(actual_raw, (int, float)) or abs(float(actual_raw) - target) > 0.1:
            raise TrainerRoadError(
                f"Failed to verify TrainerRoad weight: expected {target} {unit_label}, "
                f"got {actual_raw!r}"
            )
        logger.info("Updated TrainerRoad weight to %.1f %s", target, unit_label)
        return True


def sync_trainerroad(
    store: CredentialStore,
    measurements: Sequence[WeightMeasurement],
    client_factory: Callable[[str, str], Any] = TrainerRoadClient,
) -> SyncResult:
    """Push the latest Withings weight measurement to TrainerRoad."""
    if not measurements:
        return SyncResult(destination="trainerroad", ok=True, message="No measurements to upload")

    creds = load_trainerroad_credentials(store)
    latest = max(measurements, key=lambda m: m.timestamp)
    with client_factory(creds.username, creds.password) as tr:
        updated = tr.update_weight(latest.weight_kg)

    if updated:
        return SyncResult(
            destination="trainerroad",
            ok=True,
            message=f"Updated weight to {latest.weight_kg:.2f} kg",
            uploaded=1,
        )
    return SyncResult(
        destination="trainerroad",
        ok=True,
        message=f"Weight already matches ({latest.weight_kg:.2f} kg)",
        uploaded=0,
    )
