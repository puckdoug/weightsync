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
        {"cron": "0 0,12 * * *", "timezone": "Europe/Berlin"},
    ]
    step = workflow["jobs"]["sync"]["steps"][-1]
    assert step["env"]["INPUT_DESTINATIONS"] == "${{ inputs.destinations || '' }}"
    assert set(DEFAULT_HANDLERS) == {"garmin", "trainerroad", "zwift"}
