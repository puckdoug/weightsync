import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def reset_root_logger() -> Iterator[None]:
    """Restore root logger level and handlers after each test."""
    root = logging.getLogger()
    old_level = root.level
    old_handlers = list(root.handlers)
    yield
    root.setLevel(old_level)
    root.handlers[:] = old_handlers


@pytest.fixture(autouse=True)
def clear_github_actions_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate tests from GitHub Actions runner environment variables."""
    for var in (
        "GITHUB_ACTIONS",
        "GITHUB_REPOSITORY",
        "GH_SECRET_TOKEN",
        "WEIGHTSYNC_GITHUB_ENVIRONMENT",
    ):
        monkeypatch.delenv(var, raising=False)
