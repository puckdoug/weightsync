import base64
import binascii
from urllib.parse import quote

import httpx2
from nacl.exceptions import CryptoError
from nacl.public import PublicKey, SealedBox

from weightsync.credentials import CredentialError


class GitHubSecretUpdater:
    """Write rotated tokens to a GitHub Actions environment."""

    def __init__(
        self, repository: str, environment: str, token: str, *, client: httpx2.Client | None = None
    ) -> None:
        parts = repository.split("/")
        if len(parts) != 2 or not all(parts) or not environment or not token:
            raise CredentialError(
                "GitHub secret persistence requires repository, environment, and PAT"
            )
        owner, repo = (quote(part, safe="") for part in parts)
        env = quote(environment, safe="")
        self._url = f"https://api.github.com/repos/{owner}/{repo}/environments/{env}/secrets"
        self._token = token
        self._client = client if client is not None else httpx2.Client(timeout=30.0)
        self._owns_client = client is None
        self._key: PublicKey | None = None
        self._key_id: str | None = None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "Accept": "application/vnd.github+json"}

    def prepare(self) -> None:
        try:
            response = self._client.get(f"{self._url}/public-key", headers=self._headers())
            if response.status_code != 200:
                raise CredentialError(
                    f"GitHub environment public key request failed (HTTP {response.status_code})"
                )
            body = response.json()
            self._key = PublicKey(base64.b64decode(body["key"], validate=True))
            self._key_id = body["key_id"]
            if not isinstance(self._key_id, str) or not self._key_id:
                raise ValueError("invalid key id")
        except httpx2.HTTPError, ValueError, KeyError, TypeError, binascii.Error, CryptoError:
            raise CredentialError("GitHub environment public key request failed") from None

    def __call__(self, name: str, value: str) -> None:
        if name not in {"WITHINGS_REFRESH_TOKEN", "GARMIN_TOKENS"}:
            raise CredentialError("Unsupported GitHub secret")
        if self._key is None or self._key_id is None:
            raise CredentialError("GitHub secret updater is not prepared")
        encrypted = base64.b64encode(SealedBox(self._key).encrypt(value.encode())).decode()
        try:
            response = self._client.put(
                f"{self._url}/{name}",
                headers=self._headers(),
                json={"encrypted_value": encrypted, "key_id": self._key_id},
            )
        except httpx2.HTTPError:
            raise CredentialError(f"Could not persist {name} in GitHub environment") from None
        if response.status_code not in (201, 204):
            raise CredentialError(
                f"Could not persist {name} in GitHub environment (HTTP {response.status_code})"
            )
