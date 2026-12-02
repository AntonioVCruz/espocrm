"""Opt-in configuration gate and filtered CI evidence; no cloud calls."""

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.parse


ROOT = Path(__file__).resolve().parents[1]


def gate():
    enabled = (
        os.environ.get("ESPOCRM_E2E_ENABLED") == "true"
        and bool(os.environ.get("TESTRIGOR_SUITE_ID", "").strip())
        and bool(os.environ.get("TESTRIGOR_API_KEY", "").strip())
        and os.environ.get("SUITE_SETTINGS_CONFIRMED") == "true"
    )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("enabled=" + str(enabled).lower() + "\n")
    print("Browser E2E enabled" if enabled else "Browser E2E skipped: opt-in configuration incomplete")


def private_values(state):
    values = [os.environ.get("TESTRIGOR_API_KEY", "")]
    environment = state / "environment.env"
    if environment.exists():
        values.extend(line.split("=", 1)[1] for line in environment.read_text().splitlines()
                      if "=" in line and "PASSWORD" in line.split("=", 1)[0])
    for variables in state.glob("fixtures/*/cycle-*/variables.json"):
        data = json.loads(variables.read_text(encoding="utf-8"))
        values.extend(str(v) for k, v in data.items() if "password" in k.lower())
    return sorted({v for v in values if v}, key=len, reverse=True)


def redact(text, secrets):
    for secret in secrets:
        # Basic authorization and URL/JSON representations may also occur in logs.
        variants = (secret, urllib.parse.quote(secret, safe=""), json.dumps(secret)[1:-1],
                    base64.b64encode(("e2e-admin:" + secret).encode()).decode())
        for value in variants:
            text = text.replace(value, "[REDACTED]")
    return text


def collect(state, artifacts):
    artifacts.mkdir(parents=True, exist_ok=True)
    destination = artifacts / "publish"
    if destination.exists():
        raise RuntimeError("Refusing to overwrite an existing evidence bundle")
    secrets = private_values(state)
    # Stage outside the upload directory. Any failure leaves no partial bundle.
    with tempfile.TemporaryDirectory(prefix="espocrm-filtered-") as temporary:
        staged = Path(temporary) / "publish"
        staged.mkdir()
        for session in artifacts.glob("*-e2e"):
            paths = [session / "state.json", session / "syntax.log"]
            for cycle in session.glob("cycle-*"):
                paths.extend(cycle / name for name in ("junit.xml", "result.json", "cli.log"))
            for path in paths:
                if path.is_file() and not path.is_symlink():
                    target = staged / path.relative_to(artifacts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(redact(path.read_text(encoding="utf-8"), secrets), encoding="utf-8")
        if os.environ.get("COLLECT_CONTAINER_LOGS") == "true" and (state / "environment.env").exists():
            process = subprocess.run(
                ["docker", "compose", "--project-name", "espocrm-testrigor-local", "--env-file",
                 str(state / "environment.env"), "-f", str(ROOT / "docker/compose.yaml"),
                 "logs", "--no-color", "--tail", "100"],
                capture_output=True, text=True, timeout=60,
            )
            (staged / "containers.log").write_text(redact(process.stdout + process.stderr, secrets), encoding="utf-8")
            if process.returncode:
                raise RuntimeError("Container diagnostic collection failed")
        provenance = {
            "source_sha": os.environ.get("SOURCE_SHA"),
            "harness_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "harness_files": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts},
            "workflow_sha256": hashlib.sha256((ROOT.parents[1] / ".github/workflows/e2e-tests.yml").read_bytes()).hexdigest(),
            "browser_metadata_review": "Required before any reliability claim; CI gates CLI/JUnit/API/cleanup only",
        }
        (staged / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
        shutil.copytree(staged, destination)
    print("Filtered evidence prepared")


def main():
    command = sys.argv[1]
    if command == "gate":
        gate()
        return
    state = Path(os.environ["ESPOCRM_E2E_STATE_DIR"]).resolve()
    if command == "mask":
        for value in private_values(state):
            escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print("::add-mask::" + escaped)
    elif command == "collect":
        collect(state, Path(os.environ["ESPOCRM_E2E_ARTIFACTS_DIR"]).resolve())
    else:
        raise ValueError("Expected gate, mask or collect")


if __name__ == "__main__":
    main()
