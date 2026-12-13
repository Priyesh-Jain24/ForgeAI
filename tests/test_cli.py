import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest


@pytest.mark.parametrize("args", [[], ["--help"]])
def test_help(args: list[str]) -> None:
    result = run_cli(args)
    assert result.returncode == 0
    assert "--version" in result.stdout


def test_version() -> None:
    result = run_cli(["--version"])
    assert result.returncode == 0
    assert result.stdout.strip() == f"ForgeAI {version('forgeai')}"


def test_invalid_argument() -> None:
    assert run_cli(["--unknown"]).returncode == 2


def run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    name = "forgeai.exe" if sys.platform == "win32" else "forgeai"
    executable = Path(sys.executable).with_name(name)
    return subprocess.run([executable, *args], capture_output=True, text=True, timeout=10)
