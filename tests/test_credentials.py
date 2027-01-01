import io
import logging

import keyring.errors
import pytest

from weightsync.credentials import (
    KEY_SPECS,
    SERVICES,
    CredentialError,
    EnvSecretStore,
    GarminCredentials,
    KeyringStore,
    TrainerRoadCredentials,
    WithingsCredentials,
    ZwiftCredentials,
    check_credentials,
    configure_keychain,
    key_to_env_var,
    load_garmin_credentials,
    load_trainerroad_credentials,
    load_withings_credentials,
    load_zwift_credentials,
    print_credentials,
    resolve_store,
)


class FakeKeyringBackend:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.data:
            raise keyring.errors.PasswordDeleteError("not found")
        del self.data[(service, username)]


def test_key_to_env_var_and_registry() -> None:
    assert key_to_env_var("withings.refresh_token") == "WITHINGS_REFRESH_TOKEN"
    assert key_to_env_var("zwift.rider_id") == "ZWIFT_RIDER_ID"
    assert set(SERVICES) == {"withings", "garmin", "trainerroad", "zwift"}
    for key, spec in KEY_SPECS.items():
        assert spec.key == key
        assert spec.env_var == key.replace(".", "_").upper()
    with pytest.raises(KeyError):
        key_to_env_var("unknown.key")


@pytest.mark.parametrize("environ", [{}, {"GITHUB_ACTIONS": "false"}, {"GITHUB_ACTIONS": ""}])
def test_resolve_store_defaults_to_keychain_locally(environ: dict[str, str]) -> None:
    backend = FakeKeyringBackend()
    store = resolve_store(environ=environ, keyring_backend=backend)
    assert isinstance(store, KeyringStore)
    assert store.name == "keychain"
    assert store.writable is True


@pytest.mark.parametrize("flag_value", ["true", "TRUE", "True"])
def test_resolve_store_detects_github_actions(flag_value: str) -> None:
    store = resolve_store(environ={"GITHUB_ACTIONS": flag_value})
    assert isinstance(store, EnvSecretStore)
    assert store.name == "github"
    assert store.writable is False


def test_resolve_store_overrides() -> None:
    backend = FakeKeyringBackend()
    gh_store = resolve_store(force_github=True, environ={}, keyring_backend=backend)
    assert isinstance(gh_store, EnvSecretStore)

    kc_store = resolve_store(
        force_keychain=True,
        environ={"GITHUB_ACTIONS": "true"},
        keyring_backend=backend,
    )
    assert isinstance(kc_store, KeyringStore)

    with pytest.raises(ValueError, match="mutually exclusive"):
        resolve_store(force_github=True, force_keychain=True)


def test_keyring_store_crud() -> None:
    backend = FakeKeyringBackend()
    store = KeyringStore(backend=backend)

    assert store.label("garmin.username") == "garmin.username"
    assert store.get("garmin.username") is None

    store.set("garmin.username", "  doug@example.com  ")
    assert store.get("garmin.username") == "doug@example.com"

    store.set("garmin.username", "   ")
    assert store.get("garmin.username") is None

    store.delete("garmin.username")
    assert store.get("garmin.username") is None
    # Deleting absent key does not raise
    store.delete("garmin.username")

    with pytest.raises(KeyError):
        store.get("not.a.key")


def test_env_store_reads_and_strips() -> None:
    store = EnvSecretStore(
        environ={
            "GARMIN_USERNAME": "  doug@example.com \n",
            "GARMIN_PASSWORD": "   ",
            "ZWIFT_RIDER_ID": "",
        }
    )

    assert store.label("garmin.username") == "GARMIN_USERNAME"
    assert store.get("garmin.username") == "doug@example.com"
    assert store.get("garmin.password") is None
    assert store.get("zwift.rider_id") is None
    assert store.get("trainerroad.username") is None


def test_env_store_set_readonly_warns_without_leaking_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_val = "super-secret-rotated-token-999"
    store = EnvSecretStore(environ={"WITHINGS_REFRESH_TOKEN": "old-token"})

    with caplog.at_level(logging.WARNING):
        store.set("withings.refresh_token", secret_val)

    assert store.get("withings.refresh_token") == secret_val
    assert "WITHINGS_REFRESH_TOKEN" in caplog.text
    assert secret_val not in caplog.text

    store.delete("withings.refresh_token")
    assert store.get("withings.refresh_token") == "old-token"


def test_env_store_set_with_updater() -> None:
    updates: list[tuple[str, str]] = []
    store = EnvSecretStore(
        environ={},
        updater=lambda env_var, value: updates.append((env_var, value)),
    )

    assert store.writable is True
    store.set("withings.refresh_token", "new-refresh")
    assert store.get("withings.refresh_token") == "new-refresh"
    assert updates == [("WITHINGS_REFRESH_TOKEN", "new-refresh")]


def test_loaders_success_and_missing_errors() -> None:
    # Missing errors report backend-appropriate names
    empty_kc = KeyringStore(backend=FakeKeyringBackend())
    empty_gh = EnvSecretStore(environ={})

    with pytest.raises(CredentialError) as kc_err:
        load_withings_credentials(empty_kc)
    assert "withings.client_id" in str(kc_err.value)
    assert "withings.refresh_token" in str(kc_err.value)

    with pytest.raises(CredentialError) as gh_err:
        load_withings_credentials(empty_gh)
    assert "WITHINGS_CLIENT_ID" in str(gh_err.value)
    assert "WITHINGS_REFRESH_TOKEN" in str(gh_err.value)

    with pytest.raises(CredentialError) as tr_err:
        load_trainerroad_credentials(empty_gh)
    assert "TRAINERROAD_USERNAME" in str(tr_err.value)
    assert "TRAINERROAD_PASSWORD" in str(tr_err.value)

    with pytest.raises(CredentialError) as zw_err:
        load_zwift_credentials(empty_kc)
    assert "zwift.username" in str(zw_err.value)
    assert "zwift.password" in str(zw_err.value)
    assert "zwift.rider_id" in str(zw_err.value)

    # Full valid data
    full_env = EnvSecretStore(
        environ={
            "WITHINGS_CLIENT_ID": "cid",
            "WITHINGS_CLIENT_SECRET": "csecret",
            "WITHINGS_CALLBACK_URL": "https://example.com/cb",
            "WITHINGS_ACCESS_TOKEN": "atoken",
            "WITHINGS_REFRESH_TOKEN": "rtoken",
            "WITHINGS_USER_ID": "12345",
            "GARMIN_USERNAME": "guser",
            "GARMIN_PASSWORD": "gpass",
            "TRAINERROAD_USERNAME": "truser",
            "TRAINERROAD_PASSWORD": "trpass",
            "ZWIFT_USERNAME": "zuser",
            "ZWIFT_PASSWORD": "zpass",
            "ZWIFT_RIDER_ID": "550564",
        }
    )

    withings = load_withings_credentials(full_env)
    assert isinstance(withings, WithingsCredentials)
    assert withings.client_id == "cid"
    assert withings.refresh_token == "rtoken"

    garmin = load_garmin_credentials(full_env)
    assert isinstance(garmin, GarminCredentials)
    assert garmin.username == "guser"
    assert garmin.password == "gpass"
    assert garmin.tokens is None

    tr = load_trainerroad_credentials(full_env)
    assert isinstance(tr, TrainerRoadCredentials)
    assert tr.username == "truser"
    assert tr.password == "trpass"

    zwift = load_zwift_credentials(full_env)
    assert isinstance(zwift, ZwiftCredentials)
    assert zwift.username == "zuser"
    assert zwift.rider_id == 550564


def test_garmin_loader_allows_tokens_only() -> None:
    tokens_only = EnvSecretStore(environ={"GARMIN_TOKENS": '{"oauth1": "tok"}'})
    creds = load_garmin_credentials(tokens_only)
    assert creds.tokens == '{"oauth1": "tok"}'
    assert creds.username is None
    assert creds.password is None

    empty = EnvSecretStore(environ={})
    with pytest.raises(CredentialError) as err:
        load_garmin_credentials(empty)
    assert "GARMIN_USERNAME" in str(err.value)
    assert "GARMIN_PASSWORD" in str(err.value)
    assert "GARMIN_TOKENS" in str(err.value)


@pytest.mark.parametrize("bad_id", ["0", "-5", "abc"])
def test_zwift_loader_validates_positive_rider_id(bad_id: str) -> None:
    store = EnvSecretStore(
        environ={
            "ZWIFT_USERNAME": "zuser",
            "ZWIFT_PASSWORD": "zpass",
            "ZWIFT_RIDER_ID": bad_id,
        }
    )
    with pytest.raises(CredentialError, match="positive integer"):
        load_zwift_credentials(store)


def test_credentials_repr_redacts_secrets() -> None:
    withings = WithingsCredentials(
        client_id="cid",
        client_secret="s3cr3t-client",
        callback_url="https://example.com/cb",
        access_token="s3cr3t-access",
        refresh_token="s3cr3t-refresh",
        user_id="42",
    )
    garmin = GarminCredentials(
        username="guser",
        password="s3cr3t-garmin-pw",
        tokens='{"token": "s3cr3t-garmin-tok"}',
    )
    tr = TrainerRoadCredentials(username="truser", password="s3cr3t-tr-pw")
    zwift = ZwiftCredentials(username="zuser", password="s3cr3t-zwift-pw", rider_id=123)

    for obj, secrets in [
        (withings, ["s3cr3t-client", "s3cr3t-access", "s3cr3t-refresh"]),
        (garmin, ["s3cr3t-garmin-pw", "s3cr3t-garmin-tok"]),
        (tr, ["s3cr3t-tr-pw"]),
        (zwift, ["s3cr3t-zwift-pw"]),
    ]:
        rendered = repr(obj)
        for secret in secrets:
            assert secret not in rendered


def test_configure_keychain_preserves_existing_on_blank() -> None:
    backend = FakeKeyringBackend()
    store = KeyringStore(backend=backend)
    store.set("zwift.username", "old@example.com")
    store.set("zwift.password", "old-pw")
    store.set("zwift.rider_id", "550564")

    # Blank for username -> preserve, new rider_id -> update, blank for password -> preserve
    inputs = iter(["", "777777"])
    secrets = iter([""])
    out = io.StringIO()

    status = configure_keychain(
        store,
        services=["zwift"],
        input_fn=lambda _prompt: next(inputs),
        secret_fn=lambda _prompt: next(secrets),
        out=out,
    )

    assert status == 0
    assert store.get("zwift.username") == "old@example.com"
    assert store.get("zwift.password") == "old-pw"
    assert store.get("zwift.rider_id") == "777777"
    assert "old-pw" not in out.getvalue()


def test_configure_keychain_rejects_invalid_zwift_rider_id() -> None:
    backend = FakeKeyringBackend()
    store = KeyringStore(backend=backend)
    inputs = iter(["doug@example.com", "not-a-number"])
    secrets = iter(["pw123"])
    out = io.StringIO()

    status = configure_keychain(
        store,
        services=["zwift"],
        input_fn=lambda _prompt: next(inputs),
        secret_fn=lambda _prompt: next(secrets),
        out=out,
    )

    assert status == 1
    assert store.get("zwift.rider_id") is None


def test_check_credentials_reports_missing_without_printing_values() -> None:
    secret_pw = "ultra-secret-tr-pw"
    ok_store = EnvSecretStore(
        environ={
            "TRAINERROAD_USERNAME": "puckdoug",
            "TRAINERROAD_PASSWORD": secret_pw,
        }
    )
    ok_out = io.StringIO()
    assert check_credentials(ok_store, services=["trainerroad"], out=ok_out) == 0
    assert secret_pw not in ok_out.getvalue()
    assert "trainerroad: OK" in ok_out.getvalue()

    bad_store = EnvSecretStore(environ={"TRAINERROAD_USERNAME": "puckdoug"})
    bad_out = io.StringIO()
    assert check_credentials(bad_store, services=["trainerroad"], out=bad_out) == 1
    assert "TRAINERROAD_PASSWORD" in bad_out.getvalue()


def test_print_credentials_keychain_and_github_modes() -> None:
    backend = FakeKeyringBackend()
    kc_store = KeyringStore(backend=backend)
    kc_store.set("garmin.username", "doug@example.com")
    kc_store.set("garmin.password", "garmin-pw")

    kc_out = io.StringIO()
    assert print_credentials(kc_store, services=["garmin"], out=kc_out) == 0
    assert kc_out.getvalue().splitlines() == [
        "garmin.username=doug@example.com",
        "garmin.password=garmin-pw",
        "# garmin.tokens (not set)",
    ]

    gh_store = EnvSecretStore(
        environ={
            "TRAINERROAD_USERNAME": "puckdoug",
            "TRAINERROAD_PASSWORD": "tr-pw",
        }
    )
    gh_out = io.StringIO()
    assert print_credentials(gh_store, services=["trainerroad"], out=gh_out) == 0
    assert gh_out.getvalue().splitlines() == [
        "TRAINERROAD_USERNAME=puckdoug",
        "TRAINERROAD_PASSWORD=tr-pw",
    ]
