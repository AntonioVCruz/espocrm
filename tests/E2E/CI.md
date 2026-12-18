# Opt-in browser CI

`.github/workflows/e2e-tests.yml` is a manual, advisory check on the repository's
default branch. It has no push, PR or schedule trigger and should not be a
required merge check. Missing configuration skips browser execution cleanly.

## Configuration

A repository administrator must configure:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `TESTRIGOR_CI_TOKEN` | Token for the dedicated CI suite |
| Variable | `TESTRIGOR_SUITE_ID` | Dedicated WebDesktopChrome suite ID |
| Variable | `ESPOCRM_E2E_ENABLED` | `true` to enable |

Before enabling, agree who owns the suite, credentials and failure triage, and
review service access and test-data visibility. Disable parallel execution and
set failed-test retries to zero. The dispatch checkbox confirms these settings
and that no other run is active; the workflow does not change suite settings.

## Execution

An Ubuntu 24.04 hosted runner builds the checkout using the pinned Docker
images, provisions an isolated app on loopback port 8098 and runs all fifteen
cases through the testRigor localhost tunnel. CLI 3.0.0 receives its token only
through `TESTRIGOR_API_KEY`; local rules are expanded before upload. Repository
permissions are read-only, checkout credentials are not persisted and actions
are pinned to full commit SHAs.

The browser job has a 65-minute limit, including separate build/run timeouts.
CLI status, exact JUnit counts, API postchecks and fixture cleanup gate success.
Suite-specific concurrency does not cancel an executing workflow; coordinate
workstation runs and other repositories separately. After a timeout or
cancellation, check for an active cloud run before starting another.

Filtered JUnit, CLI/syntax logs, result/state JSON and provenance are uploaded
with unique run/attempt names and seven-day retention. Failed jobs also collect
container logs. Known credentials are redacted; private environment files,
fixture variables/manifests, backups and screenshots are excluded. The workflow
always attempts to remove its ephemeral containers and volumes; host loss or
cancellation may prevent cleanup.

## Maintenance

Triage build/tunnel failures separately from browser or API assertion failures.
Use the run URL and filtered artifacts to investigate. Rotate the token by
replacing the repository secret, verifying access and revoking the old token.
Set `ESPOCRM_E2E_ENABLED=false` to disable execution. To retire the integration,
wait for active runs, remove its secret/variables and workflow, then archive the
suite through its owner.
