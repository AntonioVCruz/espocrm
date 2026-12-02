"""Owned API prerequisites and postchecks for browser journeys.

Credentials, variables and the exact-ID manifest stay in a private state directory.
This module never changes application metadata, existing users or existing roles.
"""

import base64
import datetime as dt
import json
from pathlib import Path
import secrets
import urllib.error
import urllib.request
import uuid


ENTITIES = ("Account", "Contact", "Lead", "Opportunity", "Task", "Case", "Meeting")


class Fixtures:
    def __init__(self, state_dir, folder, recover=False):
        self.state_dir = Path(state_dir).resolve()
        self.folder = Path(folder).resolve()
        checkout = Path(__file__).resolve().parents[3]
        if self.state_dir.is_relative_to(checkout) or self.folder.is_relative_to(checkout):
            raise ValueError("Keep fixture credentials and state outside the checkout")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.config = dict(
            line.split("=", 1)
            for line in (self.state_dir / "environment.env").read_text().splitlines()
            if "=" in line
        )
        self.base = "http://127.0.0.1:" + self.config["HTTP_PORT"]
        self.prefix = "E2E" + uuid.uuid4().hex[:12]
        self.records = []
        self.refs = {}
        self.profile = {}
        self.values = {
            "username": "e2e-admin",
            "password": self.config["ADMIN_PASSWORD"],
            "runPrefix": self.prefix,
        }
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        manifest = self.folder / "manifest.json"
        if recover:
            saved = json.loads(manifest.read_text(encoding="utf-8"))
            self.prefix, self.records, self.refs = saved["prefix"], saved["records"], saved["refs"]
            self.profile = saved.get("profile", {})
            self.values = json.loads((self.folder / "variables.json").read_text(encoding="utf-8"))
            return
        if manifest.exists():
            raise ValueError("An existing fixture manifest must be recovered, not overwritten")
        self.persist()

    def request(self, method, path, data=None, actor=None):
        user, password = actor or ("e2e-admin", self.config["ADMIN_PASSWORD"])
        authorization = base64.b64encode((user + ":" + password).encode()).decode()
        request = urllib.request.Request(
            self.base + "/api/v1/" + path,
            method=method,
            data=None if data is None else json.dumps(data).encode(),
            headers={
                "Authorization": "Basic " + authorization,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                body = response.read()
                return json.loads(body) if body else None
        except urllib.error.HTTPError as error:
            # Do not include request headers, payloads or server bodies in errors.
            reason = error.headers.get("X-Status-Reason", "")
            for secret in (self.config["ADMIN_PASSWORD"], self.values.get("restrictedPassword", "")):
                if secret:
                    reason = reason.replace(secret, "[REDACTED]")
            raise RuntimeError(f"{method} {path.split('?')[0]} returned HTTP {error.code}: {reason}") from None

    def persist(self):
        (self.folder / "manifest.json").write_text(
            json.dumps({"prefix": self.prefix, "records": self.records, "refs": self.refs, "profile": self.profile}, indent=2),
            encoding="utf-8",
        )
        (self.folder / "variables.json").write_text(json.dumps(self.values, indent=2), encoding="utf-8")

    def create(self, entity, key, **data):
        record = self.request("POST", entity, data)
        # Persist each ID immediately, so partial preparation is recoverable.
        self.records.append({"entity": entity, "id": record["id"]})
        self.refs[key] = {"entity": entity, "id": record["id"]}
        self.values[key] = record.get("name") or record.get("userName")
        self.persist()
        return record

    def account(self, key, suffix, **data):
        return self.create("Account", key, name=self.prefix + suffix, **data)

    def get(self, key):
        ref = self.refs[key]
        return self.request("GET", ref["entity"] + "/" + ref["id"])

    def read_profile(self, data=None):
        data = data or self.request("GET", "App/user")
        preferences = data.get("preferences", {})
        settings = data.get("settings", {})
        result = {key: preferences.get(key) or settings.get(key) for key in ("dateFormat", "timeFormat", "timeZone")}
        result["language"] = data.get("language") if isinstance(data.get("language"), str) else None
        return result

    def prepare(self, selected):
        selected = set(selected)
        app_data = self.request("GET", "App/user")
        admin_id = app_data["user"]["id"]
        self.profile = self.read_profile(app_data)
        date_format = self.profile["dateFormat"]
        formats = {"DD.MM.YYYY": "%d.%m.%Y", "MM/DD/YYYY": "%m/%d/%Y", "DD/MM/YYYY": "%d/%m/%Y", "YYYY-MM-DD": "%Y-%m-%d"}
        if date_format not in formats:
            raise ValueError("The configured input date format is not supported by these fixtures")
        tomorrow = dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=30)
        self.values["closeDate"] = tomorrow.strftime(formats[date_format])
        self.values["closeDateIso"] = tomorrow.isoformat()
        moved = tomorrow + dt.timedelta(days=1)
        self.values["meetingNewDate"] = moved.strftime(formats[date_format])
        self.values["meetingNewDateDisplay"] = moved.strftime("%d %b")
        self.values["meetingNewDateIso"] = (tomorrow + dt.timedelta(days=1)).isoformat()
        if "TC-02" in selected:
            a = self.account("contactAccountA", "ContactA")
            self.account("contactAccountB", "ContactB")
            self.values["contactEmail"] = self.prefix.lower() + "@example.invalid"
            self.create("Contact", "contactName", firstName="Fixture", lastName=self.prefix + "Person",
                        accountId=a["id"], accountsIds=[a["id"]], emailAddress=self.values["contactEmail"],
                        description="Contact identity must survive reassignment")
        if "TC-03" in selected:
            self.values["convertedAccount"] = self.prefix + "ConvertedAccount"
            self.values["convertedOpportunity"] = self.prefix + "ConvertedDeal"
            self.values["leadEmail"] = self.prefix.lower() + "lead@example.invalid"
            self.create("Lead", "leadName", firstName="Lead", lastName=self.prefix + "Person",
                        accountName=self.values["convertedAccount"], emailAddress=self.values["leadEmail"],
                        opportunityAmount=1500, description="Conversion retains this description")
        if "TC-04" in selected:
            a = self.account("opportunityAccount", "SalesAccount")
            self.create("Opportunity", "opportunityName", name=self.prefix + "Deal", accountId=a["id"],
                        amount=2500, amountCurrency="USD", closeDate=tomorrow.isoformat(),
                        stage="Prospecting", probability=10)
        if "TC-05" in selected:
            a = self.account("taskAccount", "TaskAccount")
            self.create("Task", "taskName", name=self.prefix + "Task", parentType="Account", parentId=a["id"],
                        assignedUserId=admin_id, status="Not Started", priority="High", description="Task parent survives status changes")
        if "TC-06" in selected:
            a = self.account("caseAccount", "SupportAccount")
            c = self.create("Contact", "caseContact", firstName="Support", lastName=self.prefix + "Contact", accountId=a["id"])
            self.create("Case", "caseName", name=self.prefix + "Ticket", accountId=a["id"],
                        contactsIds=[c["id"]], contactId=c["id"], status="New", priority="High", type="Problem")
        if "TC-07" in selected:
            a = self.account("meetingAccount", "MeetingAccount")
            self.create("Meeting", "meetingName", name=self.prefix + "Meeting", parentType="Account", parentId=a["id"],
                        assignedUserId=admin_id,
                        dateStart=tomorrow.isoformat() + " 10:00:00", dateEnd=tomorrow.isoformat() + " 11:00:00",
                        status="Planned", description="No invitation or delivery is requested")
        if "TC-08" in selected:
            self.create("Lead", "mergeSurvivor", firstName="Merge", lastName=self.prefix + "Survivor", description="Keep survivor data")
            source = self.create("Lead", "mergeSource", firstName="Merge", lastName=self.prefix + "Source", description="Source lead")
            self.create("Meeting", "mergeMeeting", name=self.prefix + "RelatedMeeting", parentType="Lead", parentId=source["id"],
                        assignedUserId=admin_id,
                        dateStart=tomorrow.isoformat() + " 12:00:00", dateEnd=tomorrow.isoformat() + " 13:00:00")
            self.values["mergeSearch"] = self.prefix
        if "TC-09" in selected:
            role = self.create("Role", "restrictedRole", name=self.prefix + "OwnEditRole",
                               data={"Account": {"create": "no", "read": "all", "edit": "own", "delete": "no", "stream": "no"}})
            self.values["restrictedUsername"] = "e2e-" + self.prefix.lower()
            self.values["restrictedPassword"] = secrets.token_urlsafe(30)
            user = self.create("User", "restrictedUser", userName=self.values["restrictedUsername"],
                               firstName="E2E", lastName=self.prefix, type="regular", isActive=True,
                               rolesIds=[role["id"]], password=self.values["restrictedPassword"],
                               passwordConfirm=self.values["restrictedPassword"], sendAccessInfo=False)
            self.account("ownedAccount", "Own", assignedUserId=user["id"], description="Allowed original")
            self.account("otherAccount", "Other", description="Forbidden control unchanged")
            self.request("GET", "App/user", actor=(self.values["restrictedUsername"], self.values["restrictedPassword"]))
        if "TC-10" in selected:
            bulk_password = secrets.token_urlsafe(30)
            self.create("User", "bulkAssignee", userName="e2e-bulk-" + self.prefix.lower(),
                        firstName="Bulk", lastName=self.prefix + "Assignee", type="regular", isActive=True,
                        password=bulk_password, passwordConfirm=bulk_password, sendAccessInfo=False)
            self.values["bulkOriginalOwnerId"] = admin_id
            self.account("bulkFirst", "BulkFirst", assignedUserId=admin_id, type="Customer", description="Selected original")
            self.account("bulkSecond", "BulkSecond", assignedUserId=admin_id, type="Customer", description="Selected original")
            self.account("bulkControl", "BulkControl", assignedUserId=admin_id, type="Customer", description="Unselected control unchanged")
            self.values["bulkSearch"] = self.prefix + "Bulk"
        if "G-03" in selected:
            self.account("searchFirst", "SearchFirst", website="https://first.example.invalid")
            self.account("searchSecond", "SearchSecond", website="https://second.example.invalid")
        if "G-04" in selected:
            self.account("enumAccount", "EnumAccount", type="Customer", industry="Consulting")
        if "G-05" in selected:
            self.account("exportSelected", "ExportSelected", website="https://selected.example.invalid")
            self.account("exportControl", "ExportControl", website="https://control.example.invalid")
            self.values["exportSearch"] = self.prefix + "Export"
        self.persist()

    def discover_owned(self):
        """Recover UI-created records using this invocation's unique namespace."""
        import urllib.parse
        for entity in ENTITIES:
            params = {"where": [{"type": "contains", "attribute": "name", "value": self.prefix}], "maxSize": 200}
            result = self.request("GET", entity + "?" + urllib.parse.urlencode({"searchParams": json.dumps(params)}))
            if result.get("total", 0) > 200:
                raise RuntimeError("Owned record count exceeded the bounded cleanup query")
            for record in result.get("list", []):
                if self.prefix not in record.get("name", ""):
                    raise RuntimeError("Server returned a record outside this fixture namespace")
                ref = {"entity": entity, "id": record["id"]}
                if ref not in self.records:
                    self.records.append(ref)
        self.persist()

    def postcheck(self, selected):
        outcomes = {}
        for key in selected:
            if key in ("TC-01", "G-02"):
                import urllib.parse
                marker = self.prefix + ("Account" if key == "TC-01" else "Guide")
                query = {"where": [{"type": "contains", "attribute": "name", "value": marker}], "maxSize": 1}
                remaining = self.request("GET", "Account?" + urllib.parse.urlencode({"searchParams": json.dumps(query)}))
                assert remaining["total"] == 0
            elif key == "TC-02":
                r = self.get("contactName")
                assert self.refs["contactAccountB"]["id"] in r["accountsIds"]
                assert self.refs["contactAccountA"]["id"] not in r["accountsIds"]
                assert r["accountId"] == self.refs["contactAccountB"]["id"]
                assert r["emailAddress"] == self.values["contactEmail"]
            elif key == "TC-03":
                r = self.get("leadName")
                assert r["status"] == "Converted"
                assert r.get("createdAccountId") and r.get("createdContactId") and r.get("createdOpportunityId")
                contact = self.request("GET", "Contact/" + r["createdContactId"])
                opportunity = self.request("GET", "Opportunity/" + r["createdOpportunityId"])
                assert contact["emailAddress"] == self.values["leadEmail"]
                assert opportunity["accountId"] == r["createdAccountId"] and opportunity["amount"] == 1500
                assert opportunity["closeDate"] == self.values["closeDateIso"]
            elif key == "TC-04":
                r = self.get("opportunityName")
                assert r["stage"] == "Closed Won" and r["probability"] == 100 and r["amount"] == 2500
                assert r["accountId"] == self.refs["opportunityAccount"]["id"]
            elif key == "TC-05":
                r = self.get("taskName")
                assert r["status"] == "Started" and r["dateCompleted"] is None
                assert r["parentId"] == self.refs["taskAccount"]["id"]
            elif key == "TC-06":
                r = self.get("caseName")
                assert r["status"] == "Assigned" and r["accountId"] == self.refs["caseAccount"]["id"]
                assert self.refs["caseContact"]["id"] in r["contactsIds"]
            elif key == "TC-07":
                r = self.get("meetingName")
                assert r["dateStart"].startswith(self.values["meetingNewDateIso"])
                assert r["parentId"] == self.refs["meetingAccount"]["id"]
                start = dt.datetime.fromisoformat(r["dateStart"])
                end = dt.datetime.fromisoformat(r["dateEnd"])
                assert end - start == dt.timedelta(hours=1)
            elif key == "TC-08":
                r = self.get("mergeMeeting")
                assert r["parentId"] == self.refs["mergeSurvivor"]["id"] and r["parentType"] == "Lead"
                # Administrators can intentionally read soft-deleted records.
                assert self.get("mergeSource")["deleted"] is True
            elif key == "TC-09":
                assert self.get("ownedAccount")["description"] == "Allowed edited by owner"
                assert self.get("otherAccount")["description"] == "Forbidden control unchanged"
                actor = (self.values["restrictedUsername"], self.values["restrictedPassword"])
                self.request("GET", "Account/" + self.refs["ownedAccount"]["id"], actor=actor)
                try:
                    self.request("PATCH", "Account/" + self.refs["otherAccount"]["id"],
                                 {"description": "Forbidden mutation probe"}, actor=actor)
                except RuntimeError as error:
                    assert "HTTP 403" in str(error)
                else:
                    raise AssertionError("The restricted user could update another owner's record")
            elif key == "TC-10":
                assert self.get("bulkFirst")["assignedUserId"] == self.refs["bulkAssignee"]["id"]
                assert self.get("bulkSecond")["assignedUserId"] == self.refs["bulkAssignee"]["id"]
                assert self.get("bulkControl")["assignedUserId"] == self.values["bulkOriginalOwnerId"]
                assert self.get("bulkControl")["type"] == "Customer"
                assert self.get("bulkControl")["description"] == "Unselected control unchanged"
            elif key == "G-04":
                assert self.get("enumAccount")["type"] == "Partner"
                assert self.get("enumAccount")["industry"] == "Consulting"
            elif key == "G-03":
                assert self.get("searchFirst")["deleted"] is False
                assert self.get("searchSecond")["deleted"] is False
            elif key == "G-05":
                assert self.get("exportSelected")["website"] == "https://selected.example.invalid"
                assert self.get("exportControl")["website"] == "https://control.example.invalid"
                assert self.get("exportControl")["deleted"] is False
            else:
                outcomes[key] = "not applicable; browser assertions establish this outcome"
                continue
            outcomes[key] = "passed"
        return outcomes

    def cleanup(self):
        self.discover_owned()
        # Relationships are removed before their parents, then users before roles.
        order = {entity: i for i, entity in enumerate(("Meeting", "Task", "Case", "Opportunity", "Contact", "Lead", "Account", "User", "Role"))}
        failed = []
        for ref in sorted(self.records, key=lambda r: order[r["entity"]]):
            try:
                current = self.request("GET", ref["entity"] + "/" + ref["id"])
                if self.prefix not in current.get("name", ""):
                    raise RuntimeError("Refusing to delete a record outside this fixture namespace")
                self.request("DELETE", ref["entity"] + "/" + ref["id"])
            except RuntimeError as error:
                if "HTTP 404" not in str(error):
                    failed.append(ref)
        if failed:
            raise RuntimeError("Could not clean all fixture IDs; preserve the private manifest")
        (self.folder / "cleanup.json").write_text(
            json.dumps({"complete": True, "record_count": len(self.records)}), encoding="utf-8"
        )
