# Browser E2E tests

These testRigor cases exercise installed CRM workflows through the browser, with
API fixtures, outcome checks and cleanup. Ten main cases cover customer records,
sales, activities and access control; five optional guide cases cover basic UI
patterns. See [COVERAGE.md](COVERAGE.md) for the scenarios and native-test overlap.

## Start the application

Requirements: Docker with Compose v2, Bash, Git and OpenSSL. Use Linux Bash or
Git Bash on Windows. The installer builds the checkout with locked Composer/npm
dependencies and Grunt's `offline` target; the pinned official EspoCRM image
supplies PHP, Apache and first-run provisioning.

```bash
export ESPOCRM_E2E_STATE_DIR=/absolute/private/path/espocrm-state
export ESPOCRM_E2E_ARTIFACTS_DIR=/absolute/private/path/espocrm-results
bash tests/E2E/scripts/install-espocrm.sh up
```

The app is at `http://127.0.0.1:8097`; the database has no published port. Set
`ESPOCRM_E2E_HTTP_PORT` before installation to choose a different app port.
Reserve the Compose project `espocrm-testrigor-local` for this isolated instance.
The generated `environment.env` contains credentials for administrator
`e2e-admin` and the database. Keep it and all runtime state outside the checkout.
On Windows, protect the state directory with filesystem permissions.

The installer also supports `build`, `status`, `logs` and `restart`. Repeated
`up` and `restart` preserve data and credentials. `reset --confirm` backs up the
database and application data/customizations, then recreates this project's
volumes. It clears records, uploads and customizations but retains credentials
and private backups; a failed backup prevents the reset.

## Run the cases

Requirements: Python 3.11+, Node.js and `@testrigor/testrigor-cli@3.0.0`.
Configure a dedicated WebDesktopChrome suite with parallel execution disabled
and failed-test retries set to zero. Supply its token through the process
variable `TESTRIGOR_API_KEY` and its ID through `TESTRIGOR_SUITE_ID`.

```bash
python -m pip install -r tests/E2E/requirements.txt
npm install --global @testrigor/testrigor-cli@3.0.0
python tests/E2E/scripts/run.py \
  --suite "$TESTRIGOR_SUITE_ID" \
  --state-dir "$ESPOCRM_E2E_STATE_DIR" \
  --artifacts-dir "$ESPOCRM_E2E_ARTIFACTS_DIR" \
  --scope all
```

Use `--scope main` (the default), `--scope guide` or `--case TC-04` (repeatable)
for a subset. `--validate-only` checks syntax without browser execution.
`--cycles 3` repeats the complete selected scope and stops on a failure or
configuration change. Runs use a cloud service; use a suite and account you are
authorized to operate, and keep suite runs sequential. The localhost tunnel uses
fixed port 44987. On Windows, `TESTRIGOR_CLI_ENTRY` can point to the installed
package's `bin/run` to invoke it through Node.

The runner expands reusable rules locally, creates uniquely named fixtures and
checks business outcomes before exact-ID cleanup. It sends no rules, settings
file or authoritative suite replacement. Custom Selectize dropdowns and the
Contact unlink control use visual AI descriptions; other steps use visible
labels. Date inputs follow the authenticated user's preferences.

Private credentials, variables and manifests go under the state directory's
`fixtures/` subdirectory. Logs, JUnit, compiled cases and results go under the
artifacts directory. If a run is interrupted, restore application availability
and recover its exact manifest:

```bash
python tests/E2E/scripts/cleanup.py \
  --state-dir "$ESPOCRM_E2E_STATE_DIR" \
  --manifest-dir /absolute/private/path/to/cycle-manifest-directory
```

Cleanup rechecks record ownership and can be repeated. Keep runtime files and
tokens out of commits and shared artifacts. CLI/JUnit, API postchecks and cleanup
gate success; review browser execution counts, warnings and screenshots before
claiming repeatability. [CI.md](CI.md) describes the manual opt-in workflow.
