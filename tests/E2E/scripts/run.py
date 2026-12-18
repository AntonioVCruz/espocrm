"""Run selected file-based browser cases with private, owned API fixtures.

Requires Python 3.11+, PyYAML and testRigor CLI 3.0.0. The caller supplies
TESTRIGOR_API_KEY; neither credentials nor cloud authentication are stored here.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import yaml

from fixtures import Fixtures


ROOT = Path(__file__).resolve().parents[1]


def inventory():
    cases = {}
    for directory in ("test-cases", "guide-cases"):
        for path in (ROOT / directory).glob("*.yaml"):
            key = path.name.split(" ", 1)[0]
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            if key in cases or not isinstance(data.get("customSteps"), str):
                raise ValueError("Invalid or duplicate case identity")
            cases[key] = (path, data)
    return cases


def expand_rules(steps, rules, stack=()):
    """Compile fixed-name local rules without sending remote rule mutations."""
    expanded = []
    for line in steps.splitlines():
        name = line.strip()
        if name in rules:
            if name in stack:
                raise ValueError("Recursive rule cycle: " + " -> ".join(stack + (name,)))
            expanded.extend(expand_rules(rules[name], rules, stack + (name,)).splitlines())
        else:
            if name.startswith("espo-"):
                raise ValueError("Unknown local rule: " + name)
            expanded.append(line)
    return "\n".join(expanded) + "\n"


def fingerprint():
    files = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in ROOT.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    # Inspect only provenance/state, never container environment variables.
    containers = []
    for name in ("espocrm-testrigor-local-app-1", "espocrm-testrigor-local-db-1"):
        raw = subprocess.check_output(
            ["docker", "inspect", name, "--format", "{{.Id}} {{.Image}} {{.State.StartedAt}} {{.State.Health.Status}}"],
            text=True,
        ).strip()
        if not raw.endswith(" healthy"):
            raise RuntimeError("The isolated application/database must be healthy")
        containers.append(raw)
    return {"files": files, "containers": containers}


def cli_command():
    if os.environ.get("TESTRIGOR_CLI_ENTRY"):
        return [shutil.which("node"), os.environ["TESTRIGOR_CLI_ENTRY"]]
    command = shutil.which("testrigor.cmd" if os.name == "nt" else "testrigor")
    if not command:
        raise RuntimeError("Install the pinned testRigor CLI before running")
    return [command]


def main(argv=None, on_finish=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--artifacts-dir", required=True, type=Path)
    parser.add_argument("--scope", choices=["main", "guide", "all"], default="main")
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--cycles", type=int, choices=[1, 3], default=1)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    os.umask(0o077)
    if not os.environ.get("TESTRIGOR_API_KEY"):
        raise RuntimeError("Supply TESTRIGOR_API_KEY in the process environment")
    found = inventory()
    keys = sorted(args.case or [k for k in found if args.scope == "all" or k.startswith("TC-" if args.scope == "main" else "G-")])
    if not keys or any(k not in found for k in keys):
        raise ValueError("Select known case IDs, for example --case TC-04")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    session = args.artifacts_dir.resolve() / (stamp + "-e2e")
    checkout = ROOT.parents[1]
    if session.is_relative_to(checkout):
        raise ValueError("Keep browser artifacts outside the checkout")
    session.mkdir(parents=True)
    snapshots = session / "cases"
    snapshots.mkdir()
    local_rules = {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "rules").glob("*.txt")}
    for key in keys:
        data = dict(found[key][1])
        data["customSteps"] = expand_rules(data["customSteps"], local_rules)
        (snapshots / found[key][0].name).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    rules = session / "rules"
    shutil.copytree(ROOT / "rules", rules)
    command = cli_command()
    cli_version = subprocess.check_output(command + ["--version"], text=True).strip()
    if not cli_version.startswith("@testrigor/testrigor-cli/3.0.0 "):
        raise RuntimeError("This harness requires the reviewed CLI version 3.0.0")
    token = os.environ["TESTRIGOR_API_KEY"]
    private = dict(line.split("=", 1) for line in (args.state_dir / "environment.env").read_text().splitlines() if "=" in line)
    secrets = [token] + [v for k, v in private.items() if "PASSWORD" in k]

    def execute(flags, log_path, extra_secrets=()):
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command + flags, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace")
            for line in process.stdout:
                for value in secrets + list(extra_secrets):
                    if value:
                        line = line.replace(value, "[REDACTED]")
                log.write(line)
                log.flush()
                print(line, end="", flush=True)
            return process.wait()

    validation = execute(["test-suite", "validate-syntax", args.suite, "--test-cases-path", (snapshots / "*.yaml").as_posix()],
                         session / "syntax.log")
    if validation:
        print(json.dumps({"validation_failed": True, "session": str(session)}), flush=True)
        return validation
    if args.validate_only:
        print(json.dumps({"syntax_valid": keys, "session": str(session)}), flush=True)
        return 0
    frozen = fingerprint()
    environment_hash = hashlib.sha256((args.state_dir / "environment.env").read_bytes()).hexdigest()
    state = {"suite": args.suite, "cases": keys, "target": args.cycles, "clean_cycles": [], "cycles": [],
             "fingerprint": frozen, "environment_file_hash": environment_hash, "cli_version": cli_version,
             "application_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT.parents[1], text=True).strip(),
             "complete": False, "parallel": "disabled, user-confirmed", "retries": "0, user-confirmed"}
    state_path = session / "state.json"

    def save():
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    save()
    for number in range(1, args.cycles + 1):
        if fingerprint() != frozen:
            raise RuntimeError("Configuration changed; restart the whole-scope streak")
        if hashlib.sha256((args.state_dir / "environment.env").read_bytes()).hexdigest() != environment_hash:
            raise RuntimeError("Private environment configuration changed")
        if subprocess.check_output(command + ["--version"], text=True).strip() != cli_version:
            raise RuntimeError("CLI runtime changed")
        cycle = session / f"cycle-{number}"
        cycle.mkdir()
        fixture = Fixtures(args.state_dir, args.state_dir / "fixtures" / session.name / f"cycle-{number}")
        result = {"number": number, "cases": keys, "clean": False}
        try:
            fixture.prepare(keys)
            if "profile" not in state:
                state["profile"] = fixture.profile
            if fixture.profile != state["profile"]:
                raise RuntimeError("Authenticated locale/timezone profile changed")
            print(json.dumps({"cycle": number, "cases": keys, "artifacts": str(cycle)}), flush=True)
            code = execute([
                "test-suite", "run", args.suite, "--localhost", "--url", "http://localhost:" + private["HTTP_PORT"],
                "--min-port", "44987", "--max-port", "44987", "--test-cases-path", (snapshots / "*.yaml").as_posix(),
                "--variables-path", str(fixture.folder / "variables.json"),
                "--labels", "espocrm-e2e", "--junit-report-save-path", str(cycle / "junit.xml"),
            ], cycle / "cli.log", [fixture.values.get("restrictedPassword", "")])
            result["cli_exit_code"] = code
            if (cycle / "junit.xml").exists():
                report = ET.parse(cycle / "junit.xml")
                result["run_id"] = next((e.get("value") for e in report.iter() if e.get("name") == "taskId"), None)
                suites = list(report.iter("testsuite"))
                result["junit"] = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
            if on_finish:
                result["browser_evidence"] = on_finish(cycle, result, fixture)
                if not result["browser_evidence"].get("clean"):
                    raise RuntimeError("Browser execution evidence is not clean; inspect the saved steps")
            if code != 0 or result.get("junit") != {"tests": len(keys), "failures": 0, "errors": 0, "skipped": 0}:
                raise RuntimeError("The complete selected scope did not pass CLI/JUnit checks")
            result["postchecks"] = fixture.postcheck(keys)
            if fixture.read_profile() != state["profile"]:
                raise RuntimeError("Authenticated locale/timezone profile changed during the run")
            if hashlib.sha256((args.state_dir / "environment.env").read_bytes()).hexdigest() != environment_hash:
                raise RuntimeError("Private environment configuration changed during the run")
            if fingerprint() != frozen:
                raise RuntimeError("Configuration changed during the run")
            result["clean"] = True
        except Exception as error:
            result["error"] = str(error) or type(error).__name__
        finally:
            try:
                fixture.cleanup()
                result["cleanup"] = "passed"
            except Exception as error:
                result["cleanup_error"] = str(error)
                result["clean"] = False
            (cycle / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            state["cycles"].append(result)
            if result["clean"]:
                state["clean_cycles"].append(result["run_id"])
            else:
                state["clean_cycles"] = []
            save()
        print(json.dumps(result), flush=True)
        if not result["clean"]:
            print(json.dumps({"stopped": True, "state": str(state_path)}), flush=True)
            return 1
    state["complete"] = True
    save()
    print(json.dumps({"complete": True, "state": str(state_path), "run_ids": state["clean_cycles"]}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
