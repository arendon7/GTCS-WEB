import os
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = PROJECT_ROOT / "scripts" / "dev" / "pip_bootstrap.sh"


def test_setup_bootstraps_pip_when_venv_has_no_pip(tmp_path):
    marker = tmp_path / "pip-enabled"
    python = tmp_path / "python"
    python.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then\n'
        f"  [ -f '{marker}' ] && exit 0 || exit 1\n"
        "fi\n"
        'if [ "$1" = "-m" ] && [ "$2" = "ensurepip" ]; then\n'
        f"  touch '{marker}'\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    python.chmod(0o755)

    result = subprocess.run(
        ["bash", "-c", 'source "$1"; cth_ensure_pip "$2"', "pip-bootstrap-test", str(BOOTSTRAP), str(python)],
        check=True,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )

    assert marker.exists()
    assert "ensurepip" in result.stderr


def test_setup_fails_clearly_when_pip_and_ensurepip_are_unavailable(tmp_path):
    python = tmp_path / "python"
    python.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    python.chmod(0o755)

    result = subprocess.run(
        ["bash", "-c", 'source "$1"; cth_ensure_pip "$2"', "pip-bootstrap-test", str(BOOTSTRAP), str(python)],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )

    assert result.returncode != 0
    assert "No se pudo habilitar pip" in result.stderr
