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
    assert "usage:" in capsys.readouterr().out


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


@pytest.mark.parametrize("command", ["config", "sync"])
def test_config_and_sync_placeholder_exit_1(
    command: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = main([command])

    assert status == 1
    assert f"{command} is not implemented yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["sync"], []),
        (["sync", "trainerroad"], ["trainerroad"]),
        (["sync", "zwift"], ["zwift"]),
        (["sync", "garmin"], ["garmin"]),
        (["sync", "zwift", "garmin"], ["zwift", "garmin"]),
        (["sync", *DESTINATIONS], list(DESTINATIONS)),
    ],
)
def test_sync_destination_subsets(argv: list[str], expected: list[str]) -> None:
    args = build_parser().parse_args(argv)
    assert args.command == "sync"
    assert args.destinations == expected
