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
