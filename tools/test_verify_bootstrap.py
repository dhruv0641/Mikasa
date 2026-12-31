import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from verify_bootstrap import root, select_host, verify_skill_mirror


class BootstrapHostTests(unittest.TestCase):
    def test_auto_selects_copilot_without_codex(self):
        with patch("verify_bootstrap.shutil.which", return_value=None):
            self.assertEqual(select_host("auto"), "copilot")

    def test_auto_preserves_codex_checks_when_available(self):
        with patch("verify_bootstrap.shutil.which", return_value="codex.exe"):
            with patch("verify_bootstrap.subprocess.run") as run:
                self.assertEqual(select_host("auto"), "codex")
        run.assert_called_once_with(
            ["codex", "--version"],
            cwd=root,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )

    def test_auto_falls_back_when_codex_probe_fails(self):
        with patch("verify_bootstrap.shutil.which", return_value="codex.exe"):
            with patch("verify_bootstrap.subprocess.run", side_effect=OSError("blocked")):
                self.assertEqual(select_host("auto"), "copilot")

    def test_explicit_host_does_not_probe_codex(self):
        with patch("verify_bootstrap.subprocess.run") as run:
            self.assertEqual(select_host("copilot"), "copilot")
        run.assert_not_called()

    def test_auto_falls_back_when_codex_returns_error(self):
        with patch("verify_bootstrap.shutil.which", return_value="codex.exe"):
            with patch("verify_bootstrap.subprocess.run",
                       side_effect=subprocess.CalledProcessError(1, ["codex"])):
                self.assertEqual(select_host("auto"), "copilot")

    def test_auto_falls_back_when_codex_probe_times_out(self):
        timeout = subprocess.TimeoutExpired(["codex", "--version"], 5)
        with patch("verify_bootstrap.shutil.which", return_value="codex.exe"):
            with patch("verify_bootstrap.subprocess.run", side_effect=timeout):
                self.assertEqual(select_host("auto"), "copilot")

    def test_skill_mirror_must_match_canonical_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            mirror = root / "mirror"
            (source / "sample").mkdir(parents=True)
            (mirror / "sample").mkdir(parents=True)
            source_file = source / "sample/SKILL.md"
            mirror_file = mirror / "sample/SKILL.md"
            source_file.write_bytes(b"canonical skill\n")
            mirror_file.write_bytes(b"canonical skill\n")

            verify_skill_mirror(source, mirror)

            mirror_file.write_bytes(b"stale skill\n")
            with self.assertRaises(ValueError):
                verify_skill_mirror(source, mirror)


if __name__ == "__main__":
    unittest.main()
