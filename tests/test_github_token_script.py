import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-github-token.sh"


def test_script_passes_token_to_gh_without_printing_it(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    gh.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$ARGS_FILE"\ncat > "$TOKEN_FILE"\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    args_file = tmp_path / "args"
    token_file = tmp_path / "token"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "ARGS_FILE": str(args_file),
        "TOKEN_FILE": str(token_file),
    }
    result = subprocess.run(
        ["sh", str(SCRIPT)],
        input="fake-token\n",
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0
    assert args_file.read_text().splitlines() == [
        "secret",
        "set",
        "GH_SECRET_TOKEN",
        "--env",
        "weightsync",
    ]
    assert token_file.read_text() == "fake-token\n"
    assert "fake-token" not in result.stdout + result.stderr


def test_script_propagates_gh_failure(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
    gh.chmod(0o755)
    result = subprocess.run(
        ["sh", str(SCRIPT), "custom"],
        input="fake-token\n",
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
    )
    assert result.returncode == 2


def test_uploader_sets_missing_github_token(tmp_path: Path) -> None:
    uv = tmp_path / "uv"
    uv.write_text("#!/bin/sh\nprintf 'garmin.email=test@example.com\\n'\n", encoding="utf-8")
    uv.chmod(0o755)
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        'if [ "$2" = list ]; then exit 0; fi\n'
        'printf "%s\\n" "$3" >> "$NAMES_FILE"\n'
        'cat >> "$VALUES_FILE"\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    names_file = tmp_path / "names"
    values_file = tmp_path / "values"
    uploader = SCRIPT.with_name("upload-github-secrets.sh")
    result = subprocess.run(
        ["sh", str(uploader)],
        input="fake-pat\n",
        text=True,
        capture_output=True,
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "NAMES_FILE": str(names_file),
            "VALUES_FILE": str(values_file),
        },
        check=False,
    )
    assert result.returncode == 0
    assert names_file.read_text().splitlines() == ["GARMIN_EMAIL", "GH_SECRET_TOKEN"]
    assert "fake-pat" not in result.stdout + result.stderr
