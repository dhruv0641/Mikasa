import unittest

from brain.assistant_tools import (
    MockSmartHomeAdapter,
    SmartHomeDevice,
    build_terminal_preview,
    explain_local_python,
    explain_traceback,
    extract_pdf_citations,
    preview_document_change,
)


def _minimal_blank_pdf_bytes() -> bytes:
    """Create a valid 1-page blank PDF in memory (tests OCR-required detection)."""
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj\n"
        b"xref\n0 4\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"trailer << /Size 4 /Root 1 0 R >>\nstartxref\n182\n%%EOF\n"
    )


class AssistantToolsTests(unittest.TestCase):
    def test_f08_explain_local_python_without_export(self):
        src = "import json\nfrom pathlib import Path\nclass A:\n    def f(self, x):\n        if x:\n            return json.dumps(str(Path(x)))\n"
        info = explain_local_python(src)
        self.assertFalse(info.exported)
        self.assertEqual(info.classes, ("A",))
        self.assertEqual(info.functions, ("f",))
        self.assertEqual(info.imports, ("json", "pathlib"))
        self.assertEqual(info.branch_count, 1)

    def test_f09_explain_traceback_redacts_dir_and_never_patches(self):
        tb = (
            "Traceback (most recent call last):\n"
            '  File "C:\\private\\secret_dir\\app.py", line 42, in run\n'
            "    return 1 / 0\n"
            "ZeroDivisionError: division by zero\n"
        )
        info = explain_traceback(tb)
        self.assertFalse(info.patch_generated)
        self.assertEqual(info.exception_type, "ZeroDivisionError")
        self.assertEqual(info.top_location, "app.py:42")
        self.assertNotIn("secret_dir", info.top_location)

    def test_f11_pdf_flags_blank_page_as_ocr_required(self):
        pages = extract_pdf_citations(_minimal_blank_pdf_bytes())
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].page, 1)
        self.assertEqual(pages[0].source, "ocr_required")
        self.assertEqual(pages[0].text, "")

    def test_f12_document_preview_does_not_save(self):
        preview = preview_document_change("notes.md", "a\nb\n", "a\nc\n")
        self.assertFalse(preview.saved)
        self.assertEqual(preview.changed_lines, 2)
        self.assertIn("-b", preview.unified_diff)
        self.assertIn("+c", preview.unified_diff)
        self.assertEqual(len(preview.preview_digest), 64)

    def test_f19_terminal_preview_blocks_dangerous_and_never_executes(self):
        ok = build_terminal_preview(("git", "status", "--short"), r"E:\Mikasa", 10)
        self.assertFalse(ok.executed)
        self.assertTrue(ok.requires_one_time_approval)
        self.assertEqual(len(ok.digest), 64)

        for bad in (
            ("rm", "-rf", "/"),
            ("powershell", "-c", "ls"),
            ("python", "-c", "print(1)"),
            ("curl", "https://x"),
            ("echo", "disable_firewall"),
            ("echo", "disable", "firewall"),
            ("pwsh.bat", "arg"),
        ):
            with self.subTest(bad=bad), self.assertRaises(PermissionError):
                build_terminal_preview(bad, r"E:\Mikasa", 10)
        with self.assertRaises(ValueError):
            build_terminal_preview(("git", "status"), r"E:\Mikasa\..\secret", 10)
        with self.assertRaises(ValueError):
            preview_document_change("../evil.md", "a", "b")

    def test_f30_smart_home_requires_positive_readback_and_blocks_high_risk(self):
        adapter = MockSmartHomeAdapter(
            (
                SmartHomeDevice("desk-lamp", "light", False),
                SmartHomeDevice("front-door", "lock", True),
            )
        )
        ok = adapter.set_power("desk-lamp", "light.set", power=True)
        self.assertTrue(ok.verified)
        self.assertTrue(ok.readback_power)

        with self.assertRaises(PermissionError):
            adapter.set_power("front-door", "light.set", power=False)

        stale = MockSmartHomeAdapter((SmartHomeDevice("desk-lamp", "light", False),), simulate_stale_readback=True)
        res = stale.set_power("desk-lamp", "light.set", power=True)
        self.assertFalse(res.verified)
        self.assertFalse(res.readback_power)


if __name__ == "__main__":
    unittest.main()
