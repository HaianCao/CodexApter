"""The Linux/macOS uninstaller and the user's own shell profile, in a temporary home."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Unix uninstaller")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "uninstall.sh"
START, END = "# >>> codex-ca PATH >>>\n", "# <<< codex-ca PATH <<<\n"


def uninstall(home):
    environment = {"HOME": str(home), "PATH": os.environ["PATH"]}
    subprocess.run(["bash", str(SCRIPT), "--non-interactive"], env=environment, check=True, capture_output=True)


def test_only_the_added_lines_leave_a_linked_profile(tmp_path):
    real = tmp_path / "dotfiles"
    real.write_text(f"first\n\n{START}path\n{END}last\n")
    real.chmod(0o600)
    (tmp_path / ".bashrc").symlink_to(real)
    uninstall(tmp_path)
    assert (tmp_path / ".bashrc").is_symlink()
    assert real.read_text() == "first\nlast\n"
    assert stat.S_IMODE(real.stat().st_mode) == 0o600


def test_a_profile_without_the_end_marker_keeps_everything(tmp_path):
    text = f"first\n\n{START}path\nexport MINE=1\n"
    (tmp_path / ".profile").write_text(text)
    uninstall(tmp_path)
    assert (tmp_path / ".profile").read_text() == text
