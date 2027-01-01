import contextlib
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from getpass import getpass
from typing import Any, Protocol, TextIO

import keyring
import keyring.errors

logger = logging.getLogger(__name__)

KEYRING_SERVICE = "weightsync"
SERVICES: tuple[str, ...] = ("withings", "garmin", "trainerroad", "zwift")


class CredentialError(Exception):
    """Raised when required credentials are missing or invalid."""


@dataclass(frozen=True)
class KeySpec:
    key: str
    service: str
    env_var: str
    prompt: str
    secret: bool = False
    interactive: bool = True


_SPECS: tuple[KeySpec, ...] = (
    KeySpec("withings.client_id", "withings", "WITHINGS_CLIENT_ID", "Withings client ID"),
    KeySpec(
        "withings.client_secret",
        "withings",
        "WITHINGS_CLIENT_SECRET",
        "Withings client secret",
        secret=True,
    ),
    KeySpec(
        "withings.callback_url",
        "withings",
        "WITHINGS_CALLBACK_URL",
        "Withings callback URL",
    ),
    KeySpec(
        "withings.access_token",
        "withings",
        "WITHINGS_ACCESS_TOKEN",
        "Withings access token",
        secret=True,
        interactive=False,
    ),
    KeySpec(
        "withings.refresh_token",
        "withings",
        "WITHINGS_REFRESH_TOKEN",
        "Withings refresh token",
        secret=True,
        interactive=False,
    ),
    KeySpec(
        "withings.user_id",
        "withings",
        "WITHINGS_USER_ID",
        "Withings user ID",
        interactive=False,
    ),
    KeySpec("garmin.email", "garmin", "GARMIN_EMAIL", "Garmin email"),
    KeySpec("garmin.password", "garmin", "GARMIN_PASSWORD", "Garmin password", secret=True),
    KeySpec(
        "garmin.tokens",
        "garmin",
        "GARMIN_TOKENS",
        "Garmin tokens JSON",
        secret=True,
        interactive=False,
    ),
    KeySpec(
        "trainerroad.username",
        "trainerroad",
        "TRAINERROAD_USERNAME",
        "TrainerRoad username",
    ),
    KeySpec(
        "trainerroad.password",
        "trainerroad",
        "TRAINERROAD_PASSWORD",
        "TrainerRoad password",
        secret=True,
    ),
    KeySpec("zwift.username", "zwift", "ZWIFT_USERNAME", "Zwift username"),
    KeySpec("zwift.password", "zwift", "ZWIFT_PASSWORD", "Zwift password", secret=True),
    KeySpec("zwift.rider_id", "zwift", "ZWIFT_RIDER_ID", "Zwift rider ID"),
)

KEY_SPECS: dict[str, KeySpec] = {spec.key: spec for spec in _SPECS}


def _require_spec(key: str) -> KeySpec:
    if key not in KEY_SPECS:
        raise KeyError(f"Unknown credential key: {key!r}")
    return KEY_SPECS[key]


def key_to_env_var(key: str) -> str:
    """Return the environment variable name for a registered credential key."""
    return _require_spec(key).env_var


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class CredentialStore(Protocol):
    name: str
    writable: bool

    def label(self, key: str) -> str: ...
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...
    def delete(self, key: str) -> None: ...


class KeyringStore:
    """Credential store backed by the local system keyring."""

    name: str = "keychain"
    writable: bool = True

    def __init__(self, service_name: str = KEYRING_SERVICE, backend: Any = keyring) -> None:
        self._service_name = service_name
        self._backend = backend

    def label(self, key: str) -> str:
        return _require_spec(key).key

    def get(self, key: str) -> str | None:
        _require_spec(key)
        return _clean(self._backend.get_password(self._service_name, key))

    def set(self, key: str, value: str) -> None:
        _require_spec(key)
        self._backend.set_password(self._service_name, key, value)

    def delete(self, key: str) -> None:
        _require_spec(key)
        with contextlib.suppress(keyring.errors.PasswordDeleteError):
            self._backend.delete_password(self._service_name, key)


class EnvSecretStore:
    """Credential store backed by environment variables (GitHub Secrets)."""

    name: str = "github"

    def __init__(
        self,
        environ: Mapping[str, str] | None = None,
        updater: Callable[[str, str], None] | None = None,
    ) -> None:
        self._environ: Mapping[str, str] = os.environ if environ is None else environ
        self._updater = updater
        self._overlay: dict[str, str] = {}
        self.writable: bool = updater is not None

    def label(self, key: str) -> str:
        return _require_spec(key).env_var

    def get(self, key: str) -> str | None:
        env_var = _require_spec(key).env_var
        if key in self._overlay:
            return _clean(self._overlay[key])
        return _clean(self._environ.get(env_var))

    def set(self, key: str, value: str) -> None:
        env_var = _require_spec(key).env_var
        if env_var in {"WITHINGS_REFRESH_TOKEN", "GARMIN_TOKENS"}:
            if self._updater is not None:
                self._updater(env_var, value)
            else:
                logger.warning("Secret %s rotated during run; update it in GitHub Secrets", env_var)
        self._overlay[key] = value

    def delete(self, key: str) -> None:
        _require_spec(key)
        self._overlay.pop(key, None)


def resolve_store(
    *,
    force_github: bool = False,
    force_keychain: bool = False,
    environ: Mapping[str, str] | None = None,
    keyring_backend: Any = keyring,
    secret_updater: Callable[[str, str], None] | None = None,
) -> CredentialStore:
    """Select the active credential backend based on flags and environment."""
    if force_github and force_keychain:
        raise ValueError("--github and --keychain are mutually exclusive")

    env = os.environ if environ is None else environ
    if force_github:
        return EnvSecretStore(environ=env, updater=secret_updater)
    if force_keychain:
        return KeyringStore(backend=keyring_backend)

    if env.get("GITHUB_ACTIONS", "").strip().lower() == "true":
        return EnvSecretStore(environ=env, updater=secret_updater)
    return KeyringStore(backend=keyring_backend)


@dataclass(frozen=True)
class WithingsCredentials:
    client_id: str
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)
    callback_url: str | None = None
    access_token: str | None = field(default=None, repr=False)
    user_id: str | None = None


@dataclass(frozen=True)
class GarminCredentials:
    email: str | None = None
    password: str | None = field(default=None, repr=False)
    tokens: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class TrainerRoadCredentials:
    username: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class ZwiftCredentials:
    username: str
    password: str = field(repr=False)
    rider_id: int = 0


def _missing_error(service: str, store: CredentialStore, keys: Sequence[str]) -> CredentialError:
    labels = ", ".join(store.label(k) for k in keys)
    return CredentialError(f"Missing {service} credentials ({store.name}): {labels}")


def load_withings_credentials(store: CredentialStore) -> WithingsCredentials:
    required = ("withings.client_id", "withings.client_secret", "withings.refresh_token")
    values = {k: store.get(k) for k in required}
    missing = [k for k, v in values.items() if v is None]
    if missing:
        raise _missing_error("withings", store, missing)

    client_id = values["withings.client_id"]
    client_secret = values["withings.client_secret"]
    refresh_token = values["withings.refresh_token"]
    assert client_id is not None
    assert client_secret is not None
    assert refresh_token is not None

    return WithingsCredentials(
        client_id=client_id,
        client_secret=client_secret,
        refresh_token=refresh_token,
        callback_url=store.get("withings.callback_url"),
        access_token=store.get("withings.access_token"),
        user_id=store.get("withings.user_id"),
    )


def load_garmin_credentials(store: CredentialStore) -> GarminCredentials:
    email = store.get("garmin.email")
    password = store.get("garmin.password")
    tokens = store.get("garmin.tokens")

    if tokens is None and (email is None or password is None):
        raise _missing_error(
            "garmin",
            store,
            ("garmin.email", "garmin.password", "garmin.tokens"),
        )
    return GarminCredentials(email=email, password=password, tokens=tokens)


def load_trainerroad_credentials(store: CredentialStore) -> TrainerRoadCredentials:
    username = store.get("trainerroad.username")
    password = store.get("trainerroad.password")
    missing = []
    if username is None:
        missing.append("trainerroad.username")
    if password is None:
        missing.append("trainerroad.password")
    if missing:
        raise _missing_error("trainerroad", store, missing)
    assert username is not None
    assert password is not None
    return TrainerRoadCredentials(username=username, password=password)


def _parse_positive_int(raw: str, label: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise CredentialError(f"{label} must be a positive integer") from exc
    if value <= 0:
        raise CredentialError(f"{label} must be a positive integer")
    return value


def load_zwift_credentials(store: CredentialStore) -> ZwiftCredentials:
    username = store.get("zwift.username")
    password = store.get("zwift.password")
    rider_id_raw = store.get("zwift.rider_id")
    missing = []
    if username is None:
        missing.append("zwift.username")
    if password is None:
        missing.append("zwift.password")
    if rider_id_raw is None:
        missing.append("zwift.rider_id")
    if missing:
        raise _missing_error("zwift", store, missing)
    assert username is not None
    assert password is not None
    assert rider_id_raw is not None
    rider_id = _parse_positive_int(rider_id_raw, store.label("zwift.rider_id"))
    return ZwiftCredentials(username=username, password=password, rider_id=rider_id)


_LOADERS: dict[str, Callable[[CredentialStore], Any]] = {
    "withings": load_withings_credentials,
    "garmin": load_garmin_credentials,
    "trainerroad": load_trainerroad_credentials,
    "zwift": load_zwift_credentials,
}


def _normalize_services(services: Sequence[str] | None) -> tuple[str, ...]:
    if not services:
        return SERVICES
    return tuple(dict.fromkeys(services))


def configure_keychain(
    store: CredentialStore,
    services: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] | None = None,
    secret_fn: Callable[[str], str] | None = None,
    out: TextIO | None = None,
) -> int:
    """Interactively prompt for and save credentials to a writable store."""
    prompt_input = input if input_fn is None else input_fn
    prompt_secret = getpass if secret_fn is None else secret_fn
    target_out = sys.stdout if out is None else out

    selected = _normalize_services(services)
    for service in selected:
        specs = [s for s in _SPECS if s.service == service and s.interactive]
        for spec in specs:
            existing = store.get(spec.key)
            suffix = " [configured]" if existing is not None else ""
            prompt = f"{spec.prompt}{suffix}: "
            entered = (prompt_secret(prompt) if spec.secret else prompt_input(prompt)).strip()
            if not entered:
                continue
            if spec.key == "zwift.rider_id":
                try:
                    _parse_positive_int(entered, store.label(spec.key))
                except CredentialError as exc:
                    print(f"Error: {exc}", file=target_out)
                    return 1
            store.set(spec.key, entered)
        print(f"{service}: configured", file=target_out)
    return 0


def check_credentials(
    store: CredentialStore,
    services: Sequence[str] | None = None,
    *,
    out: TextIO | None = None,
) -> int:
    """Validate credentials for selected services without printing secret values."""
    target_out = sys.stdout if out is None else out
    selected = _normalize_services(services)
    all_ok = True
    for service in selected:
        loader = _LOADERS[service]
        try:
            loader(store)
        except CredentialError as exc:
            all_ok = False
            print(f"{service}: MISSING - {exc}", file=target_out)
        else:
            print(f"{service}: OK", file=target_out)
    return 0 if all_ok else 1


def print_credentials(
    store: CredentialStore,
    services: Sequence[str] | None = None,
    *,
    out: TextIO | None = None,
) -> int:
    """Print stored credentials for selected services."""
    target_out = sys.stdout if out is None else out
    selected = _normalize_services(services)
    for service in selected:
        specs = [s for s in _SPECS if s.service == service]
        for spec in specs:
            label = store.label(spec.key)
            value = store.get(spec.key)
            if value is None:
                print(f"# {label} (not set)", file=target_out)
            else:
                print(f"{label}={value}", file=target_out)
    return 0
