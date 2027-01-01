import os
import subprocess
from pathlib import Path

import yaml


def test_ci_workflow_runs_checks_without_secrets() -> None:
    workflow = yaml.load(Path(".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"push", "pull_request"}
    steps = workflow["jobs"]["test"]["steps"]
    commands = [step.get("run", "") for step in steps]
    assert "uv run --locked pytest" in commands
    assert "uv run --locked ruff check src tests" in commands
    assert "uv run --locked ty check src tests" in commands
    assert "secrets." not in str(workflow)


def test_sync_workflow_uses_environment_and_serializes_runs() -> None:
    workflow = yaml.load(Path(".github/workflows/sync.yml").read_text(), Loader=yaml.BaseLoader)
    assert "schedule" in workflow["on"] and "workflow_dispatch" in workflow["on"]
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    job = workflow["jobs"]["sync"]
    assert job["environment"] == "weightsync"
    assert "refs/heads/main" in job["if"]
    step = job["steps"][-1]
    assert step["env"]["WEIGHTSYNC_GITHUB_ENVIRONMENT"] == "weightsync"
    assert step["env"]["WITHINGS_REFRESH_TOKEN"] == "${{ secrets.WITHINGS_REFRESH_TOKEN }}"
    assert step["env"]["GH_SECRET_TOKEN"] == "${{ secrets.GH_SECRET_TOKEN }}"
    assert "${{ inputs." not in step["run"]


def test_scheduled_sync_runs_twice_daily_in_central_europe() -> None:
    from weightsync.sync import DEFAULT_HANDLERS

    workflow = yaml.load(Path(".github/workflows/sync.yml").read_text(), Loader=yaml.BaseLoader)
    assert workflow["on"]["schedule"] == [
        {"cron": "15 6,22 * * *", "timezone": "Europe/Berlin"},
    ]
    step = workflow["jobs"]["sync"]["steps"][-1]
    assert step["shell"] == "sh"
    assert step["env"]["INPUT_DESTINATIONS"] == "${{ inputs.destinations || '' }}"
    assert set(DEFAULT_HANDLERS) == {"garmin", "trainerroad", "zwift"}


def test_sync_workflow_step_runs_under_posix_sh(tmp_path: Path) -> None:
    workflow = yaml.load(Path(".github/workflows/sync.yml").read_text(), Loader=yaml.BaseLoader)
    script = workflow["jobs"]["sync"]["steps"][-1]["run"]
    uv = tmp_path / "uv"
    args_file = tmp_path / "uv_args"
    uv.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{args_file}"\n', encoding="utf-8")
    uv.chmod(0o755)
    base_env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}

    # Scheduled run: empty INPUT_DESTINATIONS
    res_empty = subprocess.run(
        ["sh", "-c", script],
        env={**base_env, "INPUT_DAYS": "7", "INPUT_DESTINATIONS": ""},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_empty.returncode == 0
    assert args_file.read_text().splitlines() == [
        "run",
        "--locked",
        "--no-dev",
        "weightsync",
        "sync",
        "--days",
        "7",
    ]

    # Explicit destinations
    res_multi = subprocess.run(
        ["sh", "-c", script],
        env={**base_env, "INPUT_DAYS": "14", "INPUT_DESTINATIONS": "zwift trainerroad"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_multi.returncode == 0
    assert args_file.read_text().splitlines() == [
        "run",
        "--locked",
        "--no-dev",
        "weightsync",
        "sync",
        "--days",
        "14",
        "zwift",
        "trainerroad",
    ]

    # Rejects glob / invalid destination
    res_bad = subprocess.run(
        ["sh", "-c", script],
        env={**base_env, "INPUT_DAYS": "7", "INPUT_DESTINATIONS": "*"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad.returncode == 2
