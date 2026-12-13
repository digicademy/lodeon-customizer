"""QA must reject disclosures from failed runs as well as successful runs."""

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from qa_credentials import GIT_KEY, check_reports, checked_output


class CredentialEvidenceTest(unittest.TestCase):
    def test_subprocess_failure_suppresses_private_line_and_keeps_diagnostics(self):
        output = io.StringIO()
        command = [
            sys.executable,
            "-c",
            "import os,sys; print('public diagnosis'); print(os.environ['QA_VALUE'], file=sys.stderr); sys.exit(1)",
        ]
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "synthetic credential"):
            checked_output(
                command, cwd=Path(__file__).parent, env={**os.environ, "QA_VALUE": GIT_KEY}
            )
        self.assertIn("public diagnosis", output.getvalue())
        self.assertNotIn(GIT_KEY, output.getvalue())

    def test_only_clean_reports_remain_available(self):
        with TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean.json"
            bad = Path(tmp) / "failed.json"
            clean.write_text('{"status":"passed"}', encoding="utf-8")
            bad.write_text(GIT_KEY, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "failed.json"):
                check_reports([clean, bad])
            self.assertTrue(clean.is_file())
            self.assertFalse(bad.exists())
