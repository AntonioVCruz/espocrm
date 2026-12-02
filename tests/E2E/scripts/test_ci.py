"""Local checks for CI opt-in and artifact credential boundaries."""

import base64
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ci


class CiTests(unittest.TestCase):
    def test_gate_requires_every_opt_in_input(self):
        configured = {"ESPOCRM_E2E_ENABLED": "true", "TESTRIGOR_SUITE_ID": "suite",
                      "TESTRIGOR_API_KEY": "synthetic-token", "SUITE_SETTINGS_CONFIRMED": "true"}
        for missing in (None, *configured):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary) / "output"
                environment = dict(configured, GITHUB_OUTPUT=str(output))
                if missing:
                    environment.pop(missing)
                with patch.dict(os.environ, environment, clear=True), contextlib.redirect_stdout(io.StringIO()) as log:
                    ci.gate()
                self.assertEqual(output.read_text().strip(), "enabled=" + str(missing is None).lower())
                self.assertNotIn("synthetic-token", log.getvalue())

    def test_collection_excludes_private_files_and_redacts_credentials(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state, artifacts = root / "private", root / "results"
            state.mkdir()
            (state / "environment.env").write_text("ADMIN_PASSWORD=admin-secret\nHTTP_PORT=8098\n")
            variables = state / "fixtures/session/cycle-1/variables.json"
            variables.parent.mkdir(parents=True)
            variables.write_text(json.dumps({"restrictedPassword": "restricted-secret"}))
            session = artifacts / "example-e2e"
            cycle = session / "cycle-1"
            cycle.mkdir(parents=True)
            encoded = base64.b64encode(b"e2e-admin:admin-secret").decode()
            (cycle / "cli.log").write_text("ci-token admin-secret restricted-secret " + encoded)
            (cycle / "junit.xml").write_text('<testsuite tests="15" failures="0"/>')
            (cycle / "variables.json").write_text("MUST-NOT-UPLOAD")
            (session / "state.json").write_text('{"complete": true}')
            with patch.dict(os.environ, {"TESTRIGOR_API_KEY": "ci-token", "COLLECT_CONTAINER_LOGS": "false"}), \
                    contextlib.redirect_stdout(io.StringIO()):
                ci.collect(state, artifacts)
            bundle = artifacts / "publish"
            names = {p.name for p in bundle.rglob("*") if p.is_file()}
            self.assertEqual(names, {"cli.log", "junit.xml", "state.json", "provenance.json"})
            text = "\n".join(p.read_text() for p in bundle.rglob("*") if p.is_file())
            for secret in ("ci-token", "admin-secret", "restricted-secret", encoded, "MUST-NOT-UPLOAD"):
                self.assertNotIn(secret, text)
            self.assertIn('[REDACTED]', text)

    def test_collection_failure_does_not_publish_partial_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state = root / "private"
            state.mkdir()
            (state / "environment.env").write_text("ADMIN_PASSWORD=synthetic\n")
            with patch.dict(os.environ, {"COLLECT_CONTAINER_LOGS": "true"}), \
                    patch.object(ci.subprocess, "run", side_effect=RuntimeError("diagnostics unavailable")):
                with self.assertRaises(RuntimeError):
                    ci.collect(state, root / "results")
            self.assertFalse((root / "results/publish").exists())


if __name__ == "__main__":
    unittest.main()
