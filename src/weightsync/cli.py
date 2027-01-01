import argparse
import logging
import os
import sys

import keyring

from weightsync import __version__
from weightsync.credentials import (
    SERVICES,
    CredentialError,
    CredentialStore,
    check_credentials,
    configure_keychain,
    print_credentials,
    resolve_store,
)
from weightsync.github_secrets import GitHubSecretUpdater
from weightsync.sync import run_sync
from weightsync.withings import (
    WithingsClient,
    WithingsError,
    build_authorize_url,
    extract_auth_code,
)

DESTINATIONS = ("garmin", "trainerroad", "zwift", "screen")


def _positive_int(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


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
            "  weightsync sync                   display and update all destinations\n"
            "  weightsync sync screen            explicitly output measurements to screen\n"
            "  weightsync sync --days 14         fetch the last 14 days\n"
            "  weightsync sync --dry-run         display without updating destinations\n"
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
        "--days",
        type=_positive_int,
        default=7,
        help="days of Withings history to fetch (default: 7)",
    )
    sync.add_argument(
        "--dry-run", action="store_true", help="display measurements without updating destinations"
    )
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
    # HTTP debug logs can include authentication headers and cookies.
    for name in ("httpcore2", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    return level


def _authorize_withings(store: CredentialStore) -> int:
    client_id = store.get("withings.client_id")
    callback_url = store.get("withings.callback_url")
    if not client_id or not callback_url:
        return 0

    state = "weightsync"
    url = build_authorize_url(client_id, callback_url, state=state)
    print("\nAuthorize Withings in your browser (code expires in 30 seconds):")
    print(f"  {url}")
    raw = input("Authorization code or callback URL (blank to skip): ")
    if not raw.strip():
        return 0

    try:
        code = extract_auth_code(raw, expected_state=state)
        with WithingsClient(store) as withings:
            withings.exchange_code(code)
    except WithingsError as exc:
        print(f"weightsync: {exc}", file=sys.stderr)
        return 1

    print("withings: authorized")
    return 0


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
        status = configure_keychain(store, args.services)
        if status != 0:
            return status
        selected = args.services or SERVICES
        if "withings" in selected and store.get("withings.refresh_token") is None:
            return _authorize_withings(store)
        return 0

    if args.command == "sync":
        updater = None
        try:
            if store.name == "github":
                token = os.environ.get("GH_SECRET_TOKEN", "")
                environment = os.environ.get("WEIGHTSYNC_GITHUB_ENVIRONMENT", "")
                repo = os.environ.get("GITHUB_REPOSITORY", "")
                in_actions = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
                if in_actions and not all((token, environment, repo)):
                    raise CredentialError(
                        "GitHub sync requires GH_SECRET_TOKEN, WEIGHTSYNC_GITHUB_ENVIRONMENT, "
                        "and GITHUB_REPOSITORY to persist rotated tokens"
                    )
                if all((token, environment, repo)):
                    updater = GitHubSecretUpdater(repo, environment, token)
                    updater.prepare()
                    store = resolve_store(force_github=True, secret_updater=updater)
            return run_sync(store, args.destinations, days=args.days, dry_run=args.dry_run)
        except CredentialError as exc:
            print(f"weightsync: {exc}", file=sys.stderr)
            return 1
        finally:
            if updater is not None:
                updater.close()

    print(f"weightsync: {args.command} is not implemented yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
