import argparse
import logging
import sys

import keyring

from weightsync import __version__
from weightsync.credentials import (
    SERVICES,
    check_credentials,
    configure_keychain,
    print_credentials,
    resolve_store,
)

DESTINATIONS = ("garmin", "trainerroad", "zwift")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weightsync",
        description="Sync Withings weight measurements to Garmin, TrainerRoad, and Zwift.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  weightsync config                 configure credentials (or verify with --github)\n"
            "  weightsync config --print         print stored credentials\n"
            "  weightsync config --print garmin  print credentials for selected services\n"
            "  weightsync sync                   sync all destinations\n"
            "  weightsync sync zwift garmin      sync selected destinations"
        ),
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="enable informational logging; use -vv for debug",
    )
    parser.add_argument("--debug", action="store_true", help="enable debug logging")

    backend = parser.add_mutually_exclusive_group()
    backend.add_argument(
        "--github",
        action="store_true",
        help="read credentials from GitHub Secrets / environment variables",
    )
    backend.add_argument(
        "--keychain",
        action="store_true",
        help="read credentials from the local system keyring",
    )

    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("config", help="configure, verify, or print credentials")
    config.add_argument(
        "--print",
        dest="print_values",
        action="store_true",
        help="print stored credentials for selected services",
    )
    config.add_argument(
        "services",
        nargs="*",
        choices=SERVICES,
        help="services to configure or verify (default: all)",
    )

    sync = commands.add_parser("sync", help="sync weight measurements to selected destinations")
    sync.add_argument(
        "destinations",
        nargs="*",
        choices=DESTINATIONS,
        help="destinations to sync (default: all)",
    )
    return parser


def configure_logging(verbose: int, debug: bool) -> int:
    level = logging.WARNING
    if debug or verbose >= 2:
        level = logging.DEBUG
    elif verbose:
        level = logging.INFO
    logging.basicConfig(level=level, force=True)
    return level


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose, args.debug)

    store = resolve_store(
        force_github=args.github,
        force_keychain=args.keychain,
        keyring_backend=keyring,
    )
    logging.debug("Using credential backend: %s", store.name)

    if args.command == "config":
        if args.print_values:
            return print_credentials(store, args.services)
        if store.name == "github":
            return check_credentials(store, args.services)
        return configure_keychain(store, args.services)

    if args.command == "sync":
        logging.info("Selected destinations: %s", ", ".join(args.destinations or DESTINATIONS))

    print(f"weightsync: {args.command} is not implemented yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
