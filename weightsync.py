import argparse
import logging
import sys
from importlib.metadata import version

DESTINATIONS = ("garmin", "trainerroad", "zwift")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="weightsync",
        description="Sync Withings weight measurements to Garmin, TrainerRoad, and Zwift.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {version('weightsync')}")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="enable informational logging; use -vv for debug")
    parser.add_argument("--debug", action="store_true", help="enable debug logging")

    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config", help="set up credentials in the local keyring")
    sync = commands.add_parser("sync", help="sync weight measurements to selected destinations")
    sync.add_argument(
        "destinations",
        nargs="*",
        choices=DESTINATIONS,
        help="destinations to sync (default: all)",
    )

    args = parser.parse_args(argv)
    level = logging.WARNING
    if args.debug or args.verbose >= 2:
        level = logging.DEBUG
    elif args.verbose:
        level = logging.INFO
    logging.basicConfig(level=level)

    if args.command == "sync":
        logging.info("Selected destinations: %s", ", ".join(args.destinations or DESTINATIONS))

    print(f"weightsync: {args.command} is not implemented yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
