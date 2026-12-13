"""Verify the failure path of the wheel and native artifact gate."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from qa_artifacts import artifact_report, same_resource


class ArtifactEvidenceTest(unittest.TestCase):
    def test_missing_and_changed_content_fail_without_disclosing_private_details(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "expected"
            delivered = root / "delivered"
            report = root / "reports" / "artifacts.json"
            source.write_bytes(b"fixture")
            for content in (None, b"changed"):
                with self.subTest(content=content):
                    if content is not None:
                        delivered.write_bytes(content)
                    with self.assertRaises(ValueError), artifact_report(report, "test wheel"):
                        same_resource(source, delivered, str(delivered))
                    self.assertEqual(
                        json.loads(report.read_bytes()),
                        {"artifact": "test wheel", "status": "failed", "errorType": "ValueError"},
                    )
