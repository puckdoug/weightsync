import base64
import json

import httpx2
import pytest
from nacl.public import PrivateKey, SealedBox

from weightsync.credentials import CredentialError, EnvSecretStore
from weightsync.github_secrets import GitHubSecretUpdater
from weightsync.withings import WithingsClient


def test_environment_secret_update_encrypts_and_targets_environment() -> None:
    private = PrivateKey.generate()
    public = base64.b64encode(bytes(private.public_key)).decode()
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx2.Response(200, json={"key": public, "key_id": "key-id"})
        payload = json.loads(request.content)
        assert payload["key_id"] == "key-id"
        assert (
            SealedBox(private).decrypt(base64.b64decode(payload["encrypted_value"])) == b"new-token"
        )
        return httpx2.Response(204)

    client = httpx2.Client(transport=httpx2.MockTransport(handle))
    updater = GitHubSecretUpdater("doug/repo", "weightsync", "pat", client=client)
    updater.prepare()
    updater("WITHINGS_REFRESH_TOKEN", "new-token")
    assert requests[0].url.path == "/repos/doug/repo/environments/weightsync/secrets/public-key"
    assert requests[1].url.path.endswith("/secrets/WITHINGS_REFRESH_TOKEN")
    assert requests[1].headers["authorization"] == "Bearer pat"


def test_persistence_failure_stops_before_using_new_access_token() -> None:
    calls: list[str] = []

    def updater(key: str, value: str) -> None:
        calls.append(key)
        raise CredentialError("Could not persist rotated token")

    store = EnvSecretStore(
        environ={
            "WITHINGS_CLIENT_ID": "client",
            "WITHINGS_CLIENT_SECRET": "secret",
            "WITHINGS_REFRESH_TOKEN": "old",
        },
        updater=updater,
    )

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v2/oauth2"
        return httpx2.Response(
            200,
            json={
                "status": 0,
                "body": {
                    "access_token": "new-access",
                    "refresh_token": "new-refresh",
                    "userid": "42",
                },
            },
        )

    client = httpx2.Client(transport=httpx2.MockTransport(handle))
    with WithingsClient(store, client=client) as withings, pytest.raises(CredentialError):
        withings.refresh_tokens()
    assert calls == ["WITHINGS_REFRESH_TOKEN"]
    assert store.get("withings.refresh_token") == "old"


def test_environment_store_only_persists_rotating_tokens() -> None:
    changes: list[tuple[str, str]] = []
    store = EnvSecretStore(environ={}, updater=lambda k, v: changes.append((k, v)))
    store.set("withings.access_token", "access")
    store.set("withings.user_id", "user")
    store.set("withings.refresh_token", "refresh")
    store.set("garmin.tokens", "garmin")
    assert changes == [("WITHINGS_REFRESH_TOKEN", "refresh"), ("GARMIN_TOKENS", "garmin")]
    assert store.get("withings.access_token") == "access"


def test_github_api_errors_do_not_expose_tokens() -> None:
    client = httpx2.Client(
        transport=httpx2.MockTransport(
            lambda request: httpx2.Response(403, text="secret pat token")
        )
    )
    updater = GitHubSecretUpdater("doug/repo", "weightsync", "secret-pat", client=client)
    with pytest.raises(CredentialError) as error:
        updater.prepare()
    assert "secret" not in str(error.value)
    assert "403" in str(error.value)
