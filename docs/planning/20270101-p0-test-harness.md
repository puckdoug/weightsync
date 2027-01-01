# Phase 0: Test Harness & Package Layout

Parent plan: [20270101-implementation.md](20270101-implementation.md)

## Checklist

- [x] Add `pytest`, `ruff`, `ty`, and `src/` package configuration to `pyproject.toml` and sync `.venv`.
- [x] Red: Write baseline CLI tests in `tests/test_cli.py` and confirm they fail before moving to `src/weightsync/`.
- [x] Green: Create `src/weightsync/__init__.py` and `src/weightsync/cli.py`, remove root `weightsync.py`, reinstall editable package, and verify `uv run pytest`, `uv run ruff check`, and `uv run ty check` pass.
- [x] Docs: Update `README.md` with `src/` project layout and `pytest`/`ruff`/`ty` dev commands.
- [ ] P1.1: Note `weightsync config --print` in test scope (`tests/test_cli.py`, `tests/test_credentials.py`).

## Scope

Establish a clean TDD baseline before implementing features:
- Move from single module `weightsync.py` to `src/weightsync/` package layout.
- Add `pytest`, `ruff`, and `ty` as dev dependencies.
- Cover all existing CLI behavior with unit tests.

## File Changes

### `pyproject.toml`
- Update `[project.scripts]`:
  ```toml
  [project.scripts]
  weightsync = "weightsync.cli:main"
  ```
- Add `[dependency-groups]`:
  ```toml
  [dependency-groups]
  dev = [
      "pytest>=8.0",
      "ruff>=0.9",
      "ty>=1.5.0",
  ]
  ```
- Replace `[tool.setuptools]` with `src/` discovery:
  ```toml
  [tool.setuptools]
  package-dir = {"" = "src"}

  [tool.setuptools.packages.find]
  where = ["src"]
  ```
- Add test and lint config:
  ```toml
  [tool.pytest.ini_options]
  testpaths = ["tests"]

  [tool.ruff]
  line-length = 100
  target-version = "py315"

  [tool.ruff.lint]
  select = ["E", "F", "I", "W", "UP", "B", "SIM"]
  ```

### `src/weightsync/__init__.py`
```python
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("weightsync")
except PackageNotFoundError:
    __version__ = "0.0.0+dev"

__all__ = ["__version__"]
```

### `src/weightsync/cli.py`
- Export `DESTINATIONS = ("garmin", "trainerroad", "zwift")`.
- Extract `build_parser() -> argparse.ArgumentParser` and `configure_logging(verbose: int, debug: bool) -> int` (returns resolved logging level for clean unit testing without mutating root handlers inconsistently).
- Keep `main(argv: list[str] | None = None) -> int` behavior identical to current `weightsync.py`.
- Remove root `weightsync.py`.

### `tests/conftest.py`
- Reset root logger level/handlers between tests if needed.
- Provide shared helper fixtures introduced in later phases.

## Test Cases (`tests/test_cli.py`)

1. `test_help_flags`: `-h`, `--help`, `config --help`, `sync -h` raise `SystemExit(0)` and print `usage:` to stdout.
2. `test_version_flags`: `-V`, `--version` raise `SystemExit(0)` and print `weightsync <version>`.
3. `test_missing_command_exits_2`: `main([])` raises `SystemExit(2)`.
4. `test_unknown_destination_exits_2`: `main(["sync", "strava"])` raises `SystemExit(2)`.
5. `test_verbosity_levels`:
   - default -> `logging.WARNING`
   - `-v` / `--verbose` -> `logging.INFO`
   - `-vv` / `--debug` -> `logging.DEBUG`
6. `test_config_and_sync_placeholder_exit_1`: `main(["config"])` and `main(["sync"])` return `1` and write to stderr.
7. `test_sync_destination_subsets`: `sync`, `sync trainerroad`, `sync zwift`, `sync garmin`, `sync zwift garmin` parse cleanly into `args.destinations`.
8. P1.1: `config --print` and `config --print [service ...]` covered in `tests/test_cli.py` and `tests/test_credentials.py`.

## Verification

```sh
uv sync --group dev
uv run pytest
uv run ruff check src tests
uv run ty check src tests
uv run weightsync --help
uv run weightsync --version
```
