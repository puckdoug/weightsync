import logging

import pytest

from weightsync import __version__
from weightsync.cli import DESTINATIONS, build_parser, configure_logging, main


@pytest.mark.parametrize(
    "argv",
    [
        ["-h"],
        ["--help"],
        ["config", "--help"],
        ["sync", "-h"],
    ],
)
def test_help_flags(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)

    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "usage:" in out
    if argv in (["-h"], ["--help"], ["config", "--help"]):
        assert "--print" in out
    if argv in (["-h"], ["--help"], ["sync", "-h"]):
        assert "--dry-run" in out
    if argv in (["-h"], ["--help"]):
        assert "update all destinations" in out


@pytest.mark.parametrize("flag", ["-V", "--version"])
def test_version_flags(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main([flag])

    assert exc_info.value.code == 0
    assert f"weightsync {__version__}" in capsys.readouterr().out


def test_missing_command_exits_2() -> None:
    with pytest.raises(SystemExit) as exc_info:
        main([])

    assert exc_info.value.code == 2


def test_unknown_destination_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["sync", "strava"])

    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "expected_level"),
    [
        (["sync"], logging.WARNING),
        (["-v", "sync"], logging.INFO),
        (["--verbose", "sync"], logging.INFO),
        (["-vv", "sync"], logging.DEBUG),
        (["--debug", "sync"], logging.DEBUG),
        (["-v", "--debug", "sync"], logging.DEBUG),
    ],
)
def test_verbosity_levels(argv: list[str], expected_level: int) -> None:
    args = build_parser().parse_args(argv)
    assert configure_logging(args.verbose, args.debug) == expected_level


def test_sync_displays_withings_table(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from datetime import UTC, datetime

    from weightsync.models import WeightMeasurement

    class FakeWithings:
        def __enter__(self) -> FakeWithings:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def fetch_measurements(
            self,
            start: datetime,
            end: datetime,
        ) -> list[WeightMeasurement]:
            return [
                WeightMeasurement(
                    timestamp=datetime(2027, 1, 1, 7, 15, 0, tzinfo=UTC),
                    weight_kg=75.4,
                )
            ]

    monkeypatch.setattr("weightsync.sync.WithingsClient", lambda _store: FakeWithings())
    monkeypatch.setattr("weightsync.sync.DEFAULT_HANDLERS", {})
    assert main(["--github", "sync", "--days", "3"]) == 0
    out = capsys.readouterr().out
    assert "Date (UTC)" in out
    assert "75.40" in out

    assert main(["--github", "sync", "screen", "--days", "3"]) == 0
    screen_out = capsys.readouterr().out
    assert "Date (UTC)" in screen_out
    assert "75.40" in screen_out


def test_dry_run_cli_passes_selection_and_exit_status(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], int, bool]] = []

    def fake_sync(_store: object, destinations: list[str], *, days: int, dry_run: bool) -> int:
        calls.append((destinations, days, dry_run))
        return 1

    monkeypatch.setattr("weightsync.cli.run_sync", fake_sync)
    assert main(["--github", "sync", "--days", "3", "--dry-run", "zwift"]) == 1
    assert calls == [(["zwift"], 3, True)]


def test_actions_sync_requires_token_persistence_before_fetch(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("GH_SECRET_TOKEN", raising=False)
    monkeypatch.setattr(
        "weightsync.cli.run_sync", lambda *args, **kwargs: pytest.fail("must not fetch")
    )
    assert main(["sync", "screen"]) == 1
    assert "GH_SECRET_TOKEN" in capsys.readouterr().err


def test_debug_limits_http_transport_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("httpcore2", "httpx2"):
        monkeypatch.setattr(logging.getLogger(name), "level", logging.NOTSET)
    configure_logging(2, False)
    for name in ("httpcore2", "httpx2"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


@pytest.mark.parametrize("bad_days", ["0", "-1", "abc"])
def test_sync_days_validation(bad_days: str) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["sync", "--days", bad_days])
    assert exc_info.value.code == 2


def test_config_withings_runs_oauth_when_refresh_token_missing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved: dict[tuple[str, str], str] = {}
    exchanged: list[str] = []

    class FakeBackend:
        def get_password(self, service: str, key: str) -> str | None:
            return saved.get((service, key))

        def set_password(self, service: str, key: str, value: str) -> None:
            saved[(service, key)] = value

        def delete_password(self, service: str, key: str) -> None:
            saved.pop((service, key), None)

    class FakeWithings:
        def __init__(self, _store: object) -> None:
            pass

        def __enter__(self) -> FakeWithings:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def exchange_code(self, code: str) -> None:
            exchanged.append(code)
            saved[("weightsync", "withings.refresh_token")] = "new-refresh"

    inputs = iter(
        [
            "cid-123",
            "https://puckdoug.github.io/weightsync/callback.html",
            "https://puckdoug.github.io/weightsync/callback.html?code=auth-xyz&state=weightsync",
        ]
    )
    monkeypatch.setattr("weightsync.cli.keyring", FakeBackend())
    monkeypatch.setattr("weightsync.cli.WithingsClient", FakeWithings)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(inputs))
    monkeypatch.setattr("weightsync.credentials.getpass", lambda _prompt: "csecret-456")

    assert main(["--keychain", "config", "withings"]) == 0
    assert exchanged == ["auth-xyz"]
    out = capsys.readouterr().out
    assert "https://account.withings.com/oauth2_user/authorize2" in out
    assert "withings: authorized" in out


def test_github_and_keychain_flags_mutually_exclusive(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--github", "--keychain", "config"])

    assert exc_info.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_config_unknown_service_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["config", "strava"])

    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_config_github_mode_validates_env(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("TRAINERROAD_USERNAME", raising=False)
    monkeypatch.delenv("TRAINERROAD_PASSWORD", raising=False)

    assert main(["--github", "config", "trainerroad"]) == 1
    missing_out = capsys.readouterr().out
    assert "TRAINERROAD_USERNAME" in missing_out

    monkeypatch.setenv("TRAINERROAD_USERNAME", "puckdoug")
    monkeypatch.setenv("TRAINERROAD_PASSWORD", "super-secret-pw")

    assert main(["--github", "config", "trainerroad"]) == 0
    ok_out = capsys.readouterr().out
    assert "trainerroad: OK" in ok_out
    assert "super-secret-pw" not in ok_out


def test_config_auto_detects_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("TRAINERROAD_USERNAME", "puckdoug")
    monkeypatch.setenv("TRAINERROAD_PASSWORD", "secret")

    assert main(["config", "trainerroad"]) == 0
    assert "trainerroad: OK" in capsys.readouterr().out


def test_config_keychain_mode_prompts_for_selected_services(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved: dict[tuple[str, str], str] = {}

    class FakeBackend:
        def get_password(self, service: str, key: str) -> str | None:
            return saved.get((service, key))

        def set_password(self, service: str, key: str, value: str) -> None:
            saved[(service, key)] = value

        def delete_password(self, service: str, key: str) -> None:
            saved.pop((service, key), None)

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr("weightsync.cli.keyring", FakeBackend())
    monkeypatch.setattr("builtins.input", lambda _prompt: "puckdoug")
    monkeypatch.setattr("weightsync.credentials.getpass", lambda _prompt: "tr-secret")

    assert main(["--keychain", "config", "trainerroad"]) == 0
    assert saved[("weightsync", "trainerroad.username")] == "puckdoug"
    assert saved[("weightsync", "trainerroad.password")] == "tr-secret"
    out = capsys.readouterr().out
    assert "trainerroad: configured" in out
    assert "tr-secret" not in out


def test_config_print_keychain_and_github_modes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved = {
        ("weightsync", "trainerroad.username"): "puckdoug",
        ("weightsync", "trainerroad.password"): "tr-secret",
    }

    class FakeBackend:
        def get_password(self, service: str, key: str) -> str | None:
            return saved.get((service, key))

        def set_password(self, service: str, key: str, value: str) -> None:
            saved[(service, key)] = value

        def delete_password(self, service: str, key: str) -> None:
            saved.pop((service, key), None)

    monkeypatch.setattr("weightsync.cli.keyring", FakeBackend())
    assert main(["--keychain", "config", "--print", "trainerroad"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "trainerroad.username=puckdoug",
        "trainerroad.password=tr-secret",
    ]

    monkeypatch.setenv("TRAINERROAD_USERNAME", "ghuser")
    monkeypatch.delenv("TRAINERROAD_PASSWORD", raising=False)
    assert main(["--github", "config", "--print", "trainerroad"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "TRAINERROAD_USERNAME=ghuser",
        "# TRAINERROAD_PASSWORD (not set)",
    ]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["sync"], []),
        (["sync", "trainerroad"], ["trainerroad"]),
        (["sync", "zwift"], ["zwift"]),
        (["sync", "garmin"], ["garmin"]),
        (["sync", "zwift", "garmin"], ["zwift", "garmin"]),
        (["sync", "screen"], ["screen"]),
        (["sync", "screen", "garmin"], ["screen", "garmin"]),
        (["sync", *DESTINATIONS], list(DESTINATIONS)),
    ],
)
def test_sync_destination_subsets(argv: list[str], expected: list[str]) -> None:
    args = build_parser().parse_args(argv)
    assert args.command == "sync"
    assert args.destinations == expected
