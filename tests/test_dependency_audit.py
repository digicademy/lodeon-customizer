"""Regressions for auditing the resolved release package set and its severity gate."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from qa_audit import advisory_matches, advisory_status, npm_packages, python_packages


class DependencyAuditTest(unittest.TestCase):
    def test_only_active_installed_dependencies_enter_the_inventory(self):
        installed = {
            "app": SimpleNamespace(
                version="1", requires=["sdk[client]", "dummy; python_version < '3'"]
            ),
            "sdk": SimpleNamespace(
                version="2", requires=["http; extra == 'client'", "other; extra == 'test'"]
            ),
            "http": SimpleNamespace(version="3", requires=[]),
        }
        with patch("qa_audit.distribution", side_effect=installed.__getitem__):
            self.assertEqual(python_packages(["app"]), [("app", "1"), ("http", "3"), ("sdk", "2")])
        tree = {
            "dependencies": {"absent-optional": {}, "alias": {"name": "actual", "version": "1"}}
        }
        self.assertEqual(npm_packages(tree), [("actual", "1")])

    def test_matches_are_linked_to_the_affected_versions_and_missing_details_block(self):
        packages = [("npm", "widget", "1.0"), ("npm", "widget", "2.0")]
        responses = {
            "/querybatch": {"results": [{"vulns": [{"id": "example"}]}, {}]},
            "/vulns/example": {"id": "example", "database_specific": {"severity": "HIGH"}},
        }

        def fetch(path, data=None):
            return responses[path]

        findings = advisory_matches(packages, fetch)
        self.assertEqual(
            findings, [{"id": "example", "severity": "HIGH", "packages": [packages[0]]}]
        )
        self.assertEqual(advisory_status(findings), "failed")
        responses["/vulns/example"].pop("database_specific")
        self.assertEqual(advisory_status(advisory_matches(packages, fetch)), "incomplete")
        responses["/querybatch"] = {"results": [{}]}
        with self.assertRaises(ValueError):
            advisory_matches(packages, fetch)
        self.assertEqual(advisory_status([]), "passed")
