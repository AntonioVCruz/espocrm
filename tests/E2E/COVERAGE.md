# Browser coverage

The main cases combine rendered forms, navigation, persistence and relationships
on an installed source build. Native tests retain detailed backend coverage;
these journeys check how the client and API work together.

| Case | Browser outcome | Native coverage or related implementation |
| --- | --- | --- |
| TC-01 | Account creation, edit persistence, removal and search absence | Account Create/ChangeFields/Search tests |
| TC-02 | Contact reassignment preserves email and primary Account | Relationship and ACL tests |
| TC-03 | Lead conversion creates linked Account, Contact and Opportunity | LeadCapture API tests |
| TC-04 | Sales stages recalculate probability without changing deal values | Stage view and probability metadata |
| TC-05 | Completing/reopening a Task updates its completion date and retains its parent | Task DateCompleted hook and dynamic logic |
| TC-06 | Closing/reopening a Case retains customer context | Case service access and ACL tests |
| TC-07 | Meeting rescheduling preserves duration and parent | Event and ICS tests |
| TC-08 | Lead merge transfers the related Meeting to the chosen survivor | MergeTest parent-transfer checks |
| TC-09 | A regular user can edit an owned Account but cannot edit another owner's | AclTest own/all access checks |
| TC-10 | Bulk assignment changes selected Accounts and preserves an unselected control | MassUpdate unit/API tests |

The five optional `guide-cases/` demonstrate smaller patterns and intentionally
have native-test overlap: G-01 invalid/valid login and logout, G-02 required-name
validation, G-03 search/reset, G-04 cancel/save on a custom dropdown and G-05
selected-only CSV export. Run them with `--scope guide`.

Fixtures create a unique namespace per invocation. TC-09 gets its own regular
user and role; TC-10 gets a separate assignee. API postchecks run before teardown,
including HTTP 403 for the forbidden edit, converted-record links, soft-deleted
merge source and retained control records. G-01 is browser-only; CSV contents
are asserted in the browser. A passing API check does not replace those UI
assertions. Cleanup checks ownership before deleting fixture records, users and
roles and does not modify existing users or application metadata.

The environment runs web and database services. Mail delivery, scheduled jobs,
WebSockets, external integrations and multiple browsers are outside this scope.
The native-test references above describe overlap, not an exhaustive audit.
