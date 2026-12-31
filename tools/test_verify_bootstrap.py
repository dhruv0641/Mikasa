import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from verify_bootstrap import select_host, verify_skill_mirror


class BootstrapHostTests(unittest.TestCase):
    def test_auto_selects_copilot_without_codex(self):
        with patch("verify_bootstrap.shutil.which", return_value=None):
            self.assertEqual(select_host("auto"), "copilot")

    def test_auto_preserves_codex_checks_when_available(self):
        with patch("verify_bootstrap.shutil.which", return_value="codex.exe"):
            self.assertEqual(select_host("auto"), "codex")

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
