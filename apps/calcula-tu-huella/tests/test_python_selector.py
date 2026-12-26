import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SELECTOR = PROJECT_ROOT / "scripts" / "python_selector.sh"


def test_selector_finds_supported_python_in_user_local_bin(tmp_path):
    user_bin = tmp_path / ".local" / "bin"
    user_bin.mkdir(parents=True)
    candidate = user_bin / "python3.12"
    candidate.symlink_to(sys.executable)

    result = subprocess.run(
        [
            "/bin/bash",
            "-c",
            'source "$1"; cth_find_python; printf "%s" "$CTH_PYTHON_BIN"',
            "python-selector-test",
            str(SELECTOR),
        ],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
    )

    assert result.stdout == str(candidate)
