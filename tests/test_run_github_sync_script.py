import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run-github-sync.sh"


def _make_fake_gh(tmp_path: Path, *, run_exit: int = 0) -> tuple[Path, Path]:
    gh = tmp_path / "gh"
    log = tmp_path / "gh.log"
    state = tmp_path / "listed"
    gh.write_text(
        f"""#!/bin/sh
printf '%s\\n' "$*" >> "{log}"
case "$1 $2" in
  "run list")
    if [ -f "{state}" ]; then
      printf '200\\n'
    else
      touch "{state}"
      printf '100\\n'
    fi
    ;;
  "workflow run")
    exit 0
    ;;
  "run watch")
    exit {run_exit}
    ;;
  *)
    exit 1
    ;;
esac
""",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return gh, log


def test_default_runs_screen_for_7_days_and_watches(tmp_path: Path) -> None:
    _, log = _make_fake_gh(tmp_path)
    result = subprocess.run(
        ["sh", str(SCRIPT)],
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 0
    lines = log.read_text().splitlines()
    assert "workflow run sync.yml --ref main -f destinations=screen -f days=7" in lines
    assert "run watch 200 --exit-status" in lines


def test_all_omits_destinations_input(tmp_path: Path) -> None:
    _, log = _make_fake_gh(tmp_path)
    result = subprocess.run(
        ["sh", str(SCRIPT), "all", "14"],
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 0
    lines = log.read_text().splitlines()
    assert "workflow run sync.yml --ref main -f days=14" in lines
    assert "run watch 200 --exit-status" in lines


def test_propagates_watch_failure(tmp_path: Path) -> None:
    _make_fake_gh(tmp_path, run_exit=1)
    result = subprocess.run(
        ["sh", str(SCRIPT), "trainerroad zwift", "3"],
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 1


def test_accepts_multiple_destination_args(tmp_path: Path) -> None:
    _, log = _make_fake_gh(tmp_path)
    result = subprocess.run(
        ["sh", str(SCRIPT), "zwift", "trainerroad"],
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 0
    lines = log.read_text().splitlines()
    assert "workflow run sync.yml --ref main -f destinations=zwift trainerroad -f days=7" in lines


def test_accepts_days_flag_with_multiple_destinations(tmp_path: Path) -> None:
    _, log = _make_fake_gh(tmp_path)
    result = subprocess.run(
        ["sh", str(SCRIPT), "--days", "14", "zwift", "garmin"],
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 0
    lines = log.read_text().splitlines()
    assert "workflow run sync.yml --ref main -f destinations=zwift garmin -f days=14" in lines
