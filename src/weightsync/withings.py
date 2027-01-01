import logging
import math
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx2

from weightsync.credentials import CredentialError, CredentialStore
from weightsync.models import WeightMeasurement

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
GETMEAS_URL = "https://wbsapi.withings.net/measure?action=getmeas"
RATE_LIMIT_STATUS = 601
RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})

# Withings measure type IDs
TYPE_WEIGHT = 1
TYPE_HEIGHT = 4
TYPE_FAT_FREE_MASS = 5
TYPE_FAT_RATIO = 6
TYPE_FAT_MASS = 8
TYPE_DIASTOLIC_BP = 9
TYPE_MUSCLE_MASS = 76
TYPE_HYDRATION = 77
TYPE_BONE_MASS = 88

_MEASURE_FIELD_MAP: dict[int, str] = {
    TYPE_WEIGHT: "weight_kg",
    TYPE_FAT_FREE_MASS: "fat_free_mass_kg",
    TYPE_FAT_RATIO: "fat_ratio",
    TYPE_FAT_MASS: "fat_mass_kg",
    TYPE_MUSCLE_MASS: "muscle_mass_kg",
    TYPE_HYDRATION: "hydration_kg",
    TYPE_BONE_MASS: "bone_mass_kg",
}


class WithingsError(Exception):
    """Raised on Withings authentication or API errors."""


def build_authorize_url(
    client_id: str,
    callback_url: str,
    state: str = "weightsync",
) -> str:
    """Build a properly encoded Withings OAuth2 authorization URL."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "state": state,
            "scope": "user.metrics",
            "redirect_uri": callback_url,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def extract_auth_code(raw_input: str, expected_state: str | None = None) -> str:
    """Extract an OAuth authorization code from a raw code or full callback URL."""
    cleaned = raw_input.strip()
    if not cleaned:
        raise WithingsError("Authorization code cannot be empty")

    if "://" not in cleaned and "code=" not in cleaned and "error=" not in cleaned:
        return cleaned

    parsed = urlparse(cleaned)
    query_str = parsed.query if parsed.query else cleaned
    params = parse_qs(query_str)

    if "error" in params:
        raise WithingsError(f"Withings authorization error: {params['error'][0]}")

    if expected_state is not None and "state" in params:
        returned_state = params["state"][0]
        if returned_state != expected_state:
            raise WithingsError("Withings OAuth state mismatch")

    codes = params.get("code")
    if not codes or not codes[0].strip():
        raise WithingsError("No authorization code found in callback URL")
    return codes[0].strip()


def _scaled_value(measure: dict[str, Any]) -> float:
    return round(float(measure["value"]) * (10 ** int(measure["unit"])), 2)


def parse_measurements(
    payload: dict[str, Any],
    height_m: float | None = None,
) -> list[WeightMeasurement]:
    """Parse Withings getmeas JSON payload into sorted WeightMeasurement records."""
    body = payload.get("body")
    groups = body.get("measuregrps", []) if isinstance(body, dict) else []

    merged: dict[int, dict[str, Any]] = {}
    for group in groups:
        raw_ts = group.get("date")
        if raw_ts is None:
            continue
        ts = int(raw_ts)
        entry = merged.setdefault(ts, {})
        for measure in group.get("measures", []):
            mtype = measure.get("type")
            field_name = _MEASURE_FIELD_MAP.get(mtype)
            if field_name is None:
                continue
            entry[field_name] = _scaled_value(measure)

    results: list[WeightMeasurement] = []
    for ts in sorted(merged):
        entry = merged[ts]
        weight_kg = entry.get("weight_kg")
        if weight_kg is None:
            continue

        bmi: float | None = None
        if height_m is not None and height_m > 0:
            bmi = round(weight_kg / (height_m**2), 1)

        hydration_kg = entry.get("hydration_kg")
        percent_hydration: float | None = None
        if hydration_kg is not None and weight_kg > 0:
            percent_hydration = round(hydration_kg * 100.0 / weight_kg, 2)

        results.append(
            WeightMeasurement(
                timestamp=datetime.fromtimestamp(ts, tz=UTC),
                weight_kg=weight_kg,
                height_m=height_m,
                bmi=bmi,
                fat_ratio=entry.get("fat_ratio"),
                fat_mass_kg=entry.get("fat_mass_kg"),
                fat_free_mass_kg=entry.get("fat_free_mass_kg"),
                muscle_mass_kg=entry.get("muscle_mass_kg"),
                bone_mass_kg=entry.get("bone_mass_kg"),
                hydration_kg=hydration_kg,
                percent_hydration=percent_hydration,
            )
        )
    return results


def _fmt(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "-"
    return f"{value:.{decimals}f}"


def format_measurements(measurements: Sequence[WeightMeasurement]) -> str:
    """Render measurements as an aligned plain-text table."""
    if not measurements:
        return "No weight measurements found."

    headers = (
        ("Date (UTC)", 19, "<"),
        ("Weight (kg)", 11, ">"),
        ("Fat (%)", 7, ">"),
        ("Muscle (kg)", 11, ">"),
        ("Bone (kg)", 9, ">"),
        ("Hydration (%)", 13, ">"),
        ("BMI", 4, ">"),
    )
    header_line = "  ".join(f"{name:<{width}}" for name, width, _ in headers)
    sep_line = "  ".join("-" * width for _, width, _ in headers)
    lines = [header_line, sep_line]

    for m in measurements:
        row = (
            (m.timestamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"), 19, "<"),
            (_fmt(m.weight_kg, 2), 11, ">"),
            (_fmt(m.fat_ratio, 2), 7, ">"),
            (_fmt(m.muscle_mass_kg, 2), 11, ">"),
            (_fmt(m.bone_mass_kg, 2), 9, ">"),
            (_fmt(m.percent_hydration, 2), 13, ">"),
            (_fmt(m.bmi, 1), 4, ">"),
        )
        lines.append("  ".join(f"{val:{align}{width}}" for val, width, align in row))
    return "\n".join(lines)


class WithingsClient:
    """HTTP client for Withings OAuth2 and measurement fetching."""

    def __init__(
        self,
        store: CredentialStore,
        client: httpx2.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._store = store
        self._owns_client = client is None
        self._client = httpx2.Client(timeout=30.0) if client is None else client
        self._sleep = sleep_fn

    def __enter__(self) -> WithingsClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._owns_client:
            self._client.close()

    def _require_key(self, key: str) -> str:
        value = self._store.get(key)
        if value is None:
            raise CredentialError(
                f"Missing withings credential ({self._store.name}): {self._store.label(key)}"
            )
        return value

    def _request_token(self, data: dict[str, str]) -> dict[str, Any]:
        """Request OAuth tokens without retrying (Withings rotates tokens on success)."""
        try:
            response = self._client.post(TOKEN_URL, data=data, timeout=30.0)
            response.raise_for_status()
            payload = response.json()
        except (httpx2.HTTPError, ValueError) as exc:
            raise WithingsError(f"Withings token request failed: {exc}") from exc

        if not isinstance(payload, dict):
            raise WithingsError("Withings token response must be a JSON object")

        status = payload.get("status")
        body = payload.get("body")
        if status != 0:
            error_msg = payload.get("error")
            if not isinstance(error_msg, str) or not error_msg:
                error_msg = body.get("error") if isinstance(body, dict) else None
            if not isinstance(error_msg, str) or not error_msg:
                error_msg = "no error message provided"
            raise WithingsError(
                f"Withings token request rejected (status {status}): {error_msg}. "
                "Re-run `weightsync config withings` if the refresh token expired."
            )

        if not isinstance(body, dict):
            raise WithingsError("Withings token response body must be a JSON object")
        for field_name in ("access_token", "refresh_token"):
            val = body.get(field_name)
            if not isinstance(val, str) or not val:
                raise WithingsError(
                    f"Withings token response requires a non-empty {field_name} string"
                )
        if body.get("userid") is None:
            raise WithingsError("Withings token response requires a userid")
        return body

    def _save_tokens(self, body: dict[str, Any]) -> None:
        self._store.set("withings.refresh_token", body["refresh_token"])
        self._store.set("withings.access_token", body["access_token"])
        self._store.set("withings.user_id", str(body["userid"]))

    def exchange_code(self, auth_code: str) -> None:
        """Exchange a 30-second authorization code for OAuth tokens."""
        client_id = self._require_key("withings.client_id")
        client_secret = self._require_key("withings.client_secret")
        callback_url = self._require_key("withings.callback_url")
        body = self._request_token(
            {
                "action": "requesttoken",
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "code": auth_code,
                "redirect_uri": callback_url,
            }
        )
        self._save_tokens(body)

    def refresh_tokens(self) -> str:
        """Refresh the Withings access token and persist the rotated refresh token."""
        client_id = self._require_key("withings.client_id")
        client_secret = self._require_key("withings.client_secret")
        refresh_token = self._require_key("withings.refresh_token")
        body = self._request_token(
            {
                "action": "requesttoken",
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            }
        )
        self._save_tokens(body)
        return str(body["access_token"])

    def _api_post(
        self,
        url: str,
        data: dict[str, Any],
        max_retries: int = 3,
    ) -> dict[str, Any]:
        """POST to the Withings API, retrying on rate limits and transient failures."""
        if max_retries < 1:
            raise ValueError("max_retries must be at least 1")

        retry_delay = 1.0
        for attempt in range(max_retries):
            delay = retry_delay
            cause: Exception | None = None
            try:
                response = self._client.post(url, data=data, timeout=30.0)
                response.raise_for_status()
                payload = response.json()
            except (httpx2.HTTPError, ValueError) as exc:
                cause = exc
                error_msg = f"Withings request failed: {exc}"
                if (
                    isinstance(exc, httpx2.HTTPStatusError)
                    and exc.response.status_code not in RETRYABLE_HTTP_STATUSES
                ):
                    raise WithingsError(error_msg) from exc
            else:
                if not isinstance(payload, dict):
                    raise WithingsError("Withings API response must be a JSON object")
                status = payload.get("status")
                if status == 0:
                    return payload
                error_msg = (
                    f"Withings API error (status {status}): "
                    f"{payload.get('error', 'unknown error')}"
                )
                if status != RATE_LIMIT_STATUS:
                    raise WithingsError(error_msg)

                body = payload.get("body")
                wait = body.get("wait_seconds") if isinstance(body, dict) else None
                if isinstance(wait, (int, float)) and math.isfinite(wait) and wait >= 0:
                    delay = float(wait)

            if attempt == max_retries - 1:
                raise WithingsError(
                    f"{error_msg}; exhausted {max_retries} attempts"
                ) from cause

            logger.warning("%s; retrying in %.1fs", error_msg, delay)
            self._sleep(delay)
            retry_delay *= 2

        raise WithingsError("Withings request failed unexpectedly")

    def get_height(self, access_token: str) -> float | None:
        """Fetch latest height in meters, returning None if unavailable."""
        try:
            payload = self._api_post(
                GETMEAS_URL,
                {
                    "access_token": access_token,
                    "meastype": TYPE_HEIGHT,
                    "category": 1,
                },
            )
        except WithingsError as exc:
            logger.warning("Could not fetch height from Withings: %s", exc)
            return None

        best_ts: int | None = None
        best_height: float | None = None
        groups = payload.get("body", {}).get("measuregrps", [])
        for group in groups:
            raw_ts = group.get("date")
            if raw_ts is None:
                continue
            ts = int(raw_ts)
            for measure in group.get("measures", []):
                if measure.get("type") == TYPE_HEIGHT and (best_ts is None or ts > best_ts):
                    best_ts = ts
                    best_height = _scaled_value(measure)
        return best_height

    def fetch_measurements(
        self,
        start: datetime,
        end: datetime,
    ) -> list[WeightMeasurement]:
        """Refresh tokens and fetch weight measurements for [start, end]."""
        access_token = self.refresh_tokens()
        height_m = self.get_height(access_token)
        payload = self._api_post(
            GETMEAS_URL,
            {
                "access_token": access_token,
                "category": 1,
                "startdate": int(start.timestamp()),
                "enddate": int(end.timestamp()),
            },
        )
        return parse_measurements(payload, height_m=height_m)
