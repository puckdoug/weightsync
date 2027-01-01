import logging
from collections.abc import Callable, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import httpx2
from shared.exceptions import AuthenticationError, NetworkError
from zdatafetch.auth import ZwiftAuth

from weightsync.credentials import CredentialStore, load_zwift_credentials
from weightsync.models import SyncResult, WeightMeasurement

logger = logging.getLogger(__name__)
PROFILE_URL = "https://us-or-rly101.zwift.com/api/profiles/me"
WRITE_URL = "https://www.zwift.com/api/profiles/me"


class ZwiftError(Exception):
    """Zwift authentication or profile update failed."""


def weight_in_grams(weight_kg: float | int | str | Decimal) -> int:
    try:
        weight = Decimal(str(weight_kg))
    except InvalidOperation, ValueError:
        raise ValueError("weight must be a number in kg") from None
    if not weight.is_finite() or not Decimal(30) <= weight <= Decimal(300):
        raise ValueError("weight must be between 30 and 300 kg")
    return int((weight * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def read_profile(client: httpx2.Client, rider_id: int) -> dict[str, Any]:
    try:
        response = client.get(PROFILE_URL)
        response.raise_for_status()
        profile = response.json()
    except httpx2.HTTPError, ValueError:
        raise ZwiftError("Zwift profile read failed; check your connection") from None

    if isinstance(profile, dict) and isinstance(profile.get("data"), dict):
        profile = profile["data"]
    if not isinstance(profile, dict):
        raise ZwiftError("Zwift returned an invalid profile")
    profile_id = profile.get("id")
    if type(profile_id) not in (int, str) or str(profile_id) != str(rider_id):
        raise ZwiftError("Signed-in Zwift profile ID does not match configured rider ID")
    weight = profile.get("weight")
    if type(weight) is not int or weight <= 0:
        raise ZwiftError("Zwift profile has an invalid weight")
    return profile


def update_weight(
    username: str,
    password: str,
    rider_id: int,
    weight_kg: float,
    *,
    auth_factory: Callable[[str, str], Any] = ZwiftAuth,
    client_factory: Callable[..., httpx2.Client] = httpx2.Client,
) -> bool:
    """Write at most once and verify the resulting profile weight."""
    try:
        grams = weight_in_grams(weight_kg)
    except ValueError as exc:
        raise ZwiftError(str(exc)) from None

    try:
        auth = auth_factory(username, password)
        auth.login()
        token = auth.get_access_token()
        if not isinstance(token, str) or not token:
            raise ValueError("missing access token")
    except AuthenticationError, NetworkError, ValueError, RuntimeError, TypeError, AttributeError:
        raise ZwiftError("Zwift sign-in failed; check credentials and connection") from None

    with client_factory(
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Cache-Control": "no-cache",
        },
        timeout=30.0,
        follow_redirects=False,
    ) as client:
        before = read_profile(client, rider_id)
        if before["weight"] == grams:
            logger.info("Zwift weight already matches")
            return False
        try:
            response = client.put(
                f"{WRITE_URL}/{rider_id}",
                json={**before, "weight": grams},
                headers={"Source": "zwift-web"},
            )
            status = f"HTTP {response.status_code}"
        except httpx2.RequestError:
            status = "no response"

        try:
            after = read_profile(client, rider_id)
        except ZwiftError:
            raise ZwiftError(f"Zwift write ({status}) could not be verified; check Zwift") from None
        if after["weight"] != grams:
            raise ZwiftError(f"Zwift weight update ({status}) could not be verified")
        return True


def sync_zwift(
    store: CredentialStore,
    measurements: Sequence[WeightMeasurement],
    updater: Callable[[str, str, int, float], bool] = update_weight,
) -> SyncResult:
    if not measurements:
        return SyncResult(destination="zwift", ok=True, message="No measurements to upload")
    creds = load_zwift_credentials(store)
    latest = max(measurements, key=lambda measurement: measurement.timestamp)
    updated = updater(creds.username, creds.password, creds.rider_id, latest.weight_kg)
    message = "Updated weight" if updated else "Weight already matches"
    return SyncResult(
        destination="zwift",
        ok=True,
        message=f"{message} ({latest.weight_kg:.2f} kg)",
        uploaded=int(updated),
    )
