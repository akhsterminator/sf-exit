"""A realistic simulated company for ``sf-exit demo`` and the README recordings.

Acme Corp: a few thousand accounts, contacts and deals created over two years, real PDF
proposals, Apex and Flows, duplicates and unused fields for the audit to find, and a month of
nightly backups in which the Northwind Traders account gets an eventful renewal.

Everything runs in-process against :mod:`sf_exit.simulator`; nothing touches the network.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from sf_exit.simulator import F, FakeOrg, build_org

NORTHWIND = "001000000000001AAA"

COMPANIES = ["Northwind Traders", "Globex", "Initech", "Umbrella Health", "Stark Industries",
             "Wayne Logistics", "Hooli", "Vandelay Imports", "Soylent Foods", "Cyberdyne Systems",
             "Wonka Confectionery", "Tyrell Robotics", "Massive Dynamic", "Pied Piper", "Gringotts",
             "Oscorp", "Aperture Labs", "Black Mesa", "Monarch Solutions", "Dunder Mifflin"]
FIRST = ["Ada", "Grace", "Alan", "Katherine", "Linus", "Margaret", "Dennis", "Barbara", "Ken",
         "Radia", "Tim", "Frances", "John", "Hedy", "Edsger", "Sophie", "Guido", "Annie"]
LAST = ["Lovelace", "Hopper", "Turing", "Johnson", "Torvalds", "Hamilton", "Ritchie", "Liskov",
        "Thompson", "Perlman", "Berners-Lee", "Allen", "McCarthy", "Lamarr", "Dijkstra", "Wilson"]
STAGES = ["Prospecting", "Qualification", "Needs Analysis", "Proposal", "Negotiation",
          "Closed Won", "Closed Lost"]

OBJECT_LABELS = {"Invoice__c": "Invoice", "FAQ__kav": "FAQ", "SomeSetting__mdt": "Billing Setting",
                 "ContentDocumentLink": "Content Document Link", "ContentDocument": "File",
                 "ContentVersion": "File Version", "EmptyThing__c": "Legacy Import"}
FIELD_LABELS = {"AccountId": "Account", "OwnerId": "Owner", "ParentId": "Parent", "CreatedById": "Created By",
                "StageName": "Stage", "IsDeleted": "Deleted", "IsClosed": "Closed", "WhatId": "Related To",
                "HasOptedOutOfEmail": "Email Opt Out", "NumberOfEmployees": "Employees",
                "Account__c": "Account", "Id": "Record ID", "LinkedEntityId": "Linked To",
                "ContentDocumentId": "File", "IsConverted": "Converted", "IsActive": "Active"}


def stamp(when: dt.datetime) -> str:
    """Salesforce's datetime format."""
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _utc(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _humanise(name: str) -> str:
    base = name[:-3] if name.endswith("__c") else name
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base.replace("_", " ")).strip()


def _night(day: dt.datetime) -> dt.datetime:
    return day.replace(hour=22, minute=0, second=0, microsecond=0)


class Timeline:
    """When the demo's backups ran: a first export a month ago, then three nightly runs."""

    def __init__(self, now: Optional[dt.datetime] = None):
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
        self.now = now
        self.first = _night(now - dt.timedelta(days=31))
        self.nights = [_night(now - dt.timedelta(days=d)) for d in (22, 13, 3)]
        # Records were created over the two years before the first backup.
        self.history_start = self.first - dt.timedelta(days=730)


def pdf(title: str, lines: List[str]) -> bytes:
    """A small, valid one-page PDF, so files open in the browser like the real thing."""

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    text = [f"BT /F1 22 Tf 72 760 Td ({esc(title)}) Tj ET"]
    for i, line in enumerate(lines):
        text.append(f"BT /F1 11 Tf 72 {720 - 18 * i} Td ({esc(line)}) Tj ET")
    stream = "\n".join(text).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def demo_org(scale: int = 120, files: int = 60, when: Optional[Timeline] = None) -> FakeOrg:
    """Acme Corp. ``scale`` 120 is ~3,000 accounts and ~4,800 contacts; 420 crosses the Bulk API
    threshold (the README recordings use it)."""
    t = when or Timeline()
    rnd = random.Random(42)
    org = build_org(scale=scale)
    org.bulk_page, org.rest_page = 5000, 2000
    accounts = org.objects["Account"]["records"]
    for i, a in enumerate(accounts):
        base = COMPANIES[i % len(COMPANIES)]
        suffix = ["Inc", "Ltd", "LLC", "GmbH", "Corp", ""][i % 6]
        a["Name"] = f"{base} {suffix}".strip() if i < 60 else f"{base} {i}"
        a["Region__c"] = rnd.choice(["EMEA", "AMER", "APAC", None])
        a["Old_CRM_Id__c"] = None
        a["Churn_Risk__c"] = None if i % 40 else "High"
        slug = re.sub(r"[^a-z0-9]+", "", base.lower())
        a["Website"] = (f"https://www.{slug}.example" if i < 60 else f"https://{slug}{i}.example") if i % 9 != 4 else None
        a["Phone"] = f"+1 415 555 {1000 + i % 9000:04d}"
        a["BillingCountry"] = {"EMEA": "United Kingdom", "AMER": "United States", "APAC": "Singapore"}.get(a["Region__c"] or "")
    org.objects["Account"]["describe"]["fields"] += [
        F("Website", "url"), F("Phone", "phone"), F("BillingCountry"),
        F("Region__c", "picklist", custom=True, label="Region",
          picklistValues=[{"value": v, "active": True} for v in ["EMEA", "AMER", "APAC", "LATAM"]]),
        F("Old_CRM_Id__c", custom=True, label="Old CRM Id", inlineHelpText="Id from the 2017 migration"),
        F("Churn_Risk__c", custom=True, label="Churn risk"),
    ]
    contacts = org.objects["Contact"]["records"]
    for i, c in enumerate(contacts):
        c["FirstName"], c["LastName"] = FIRST[i % len(FIRST)], LAST[(i // 3) % len(LAST)]
        c["Email"] = f"{c['FirstName'].lower()}.{c['LastName'].lower()}{i % 7000}@example.com"
        c["Title"] = ["VP Sales", "Head of Operations", "CFO", "Engineer", "Buyer", None][i % 6]
        c["Phone"] = f"+44 20 7946 {i % 10000:04d}" if i % 3 else None
    dupes = min(150, len(contacts) // 4)
    for i in range(dupes):  # the same people entered twice, as in every real CRM
        contacts[len(contacts) // 2 + i]["Email"] = contacts[i]["Email"]
    for c in contacts:
        c["Name"] = f"{c['FirstName']} {c['LastName']}"
    org.objects["Contact"]["describe"]["fields"].insert(1, F("Name", nameField=True, createable=False))
    org.objects["Contact"]["describe"]["fields"] += [F("Title"), F("Phone", "phone")]
    for i, u in enumerate(org.objects["User"]["records"]):
        u["Name"] = f"{FIRST[i * 3 % len(FIRST)]} {LAST[i * 5 % len(LAST)]}"
    accounts[0].update(Description="Strategic account. Renewal due in Q3; expansion into APAC under discussion.",
                       Region__c="EMEA", Churn_Risk__c="Low", AnnualRevenue=332000.0, NumberOfEmployees=1200,
                       OwnerId="005000000000002AAA")

    # Two years of growth, so the dashboard has something to show.
    span = (t.first - dt.timedelta(days=2) - t.history_start).total_seconds()
    for name in ("Account", "Contact", "Opportunity", "Lead", "Invoice__c", "Task"):
        for r in org.objects[name]["records"]:
            created = t.history_start + dt.timedelta(seconds=span * rnd.random() ** 0.62)
            modified = created + (t.first - dt.timedelta(days=1) - created) * rnd.random() ** 3
            r["CreatedDate"] = stamp(created)
            r["LastModifiedDate"] = r["SystemModstamp"] = stamp(modified)
    by_id = {a["Id"]: a for a in accounts}
    for o in org.objects["Opportunity"]["records"]:
        stage = rnd.choices(STAGES, [14, 12, 9, 8, 6, 30, 21])[0]
        closed = stage.startswith("Closed")
        created = _utc(o["CreatedDate"])
        if closed:
            close = created + dt.timedelta(days=rnd.randint(14, 120))
            close = min(close, t.first - dt.timedelta(days=2))
        else:  # most open deals close in the coming months; a few have slipped
            close = t.now + dt.timedelta(days=rnd.randint(-40, 240) if rnd.random() < 0.12
                                         else rnd.randint(10, 240))
        account = by_id.get(o.get("AccountId") or "")
        product = rnd.choice(["Platform licence", "Expansion", "Renewal", "Pilot", "Services", "Add-on seats"])
        o["Name"] = f"{account['Name']}: {product}" if account else product
        o.update(StageName=stage, IsClosed=closed, CloseDate=close.date().isoformat(),
                 Amount=float(max(500, round(rnd.lognormvariate(9.6, 0.8) / 500) * 500)),
                 Tier__c=rnd.choice(["Gold", "Silver", None, None]), Is_Partner__c=rnd.random() < 0.15,
                 Source_System__c=rnd.choice(["SFDC", "SFDC", "Web", "Partner portal"]))
    # Owners: mostly active users; a handful still belong to someone who left.
    users = [u["Id"] for u in org.objects["User"]["records"] if u.get("IsActive")]
    leaver = next(u["Id"] for u in org.objects["User"]["records"] if not u.get("IsActive"))
    for name in ("Account", "Opportunity"):
        for r in org.objects[name]["records"][1:]:
            r["OwnerId"] = leaver if rnd.random() < 0.03 else rnd.choice(users)
    for f in org.objects["Opportunity"]["describe"]["fields"]:
        if f["name"] == "StageName":
            f["picklistValues"] = [{"value": v, "active": True} for v in STAGES]
    for name, obj in org.objects.items():
        obj["describe"]["label"] = OBJECT_LABELS.get(name, obj["describe"]["label"])
        for f in obj["describe"]["fields"]:
            if f["label"] == f["name"]:
                f["label"] = FIELD_LABELS.get(f["name"]) or _humanise(f["name"])

    md = org.metadata
    md.pop("BrokenType", None)
    for i in range(48):
        md["ApexClass"][f"Service{i}"] = {f"classes/Service{i}.cls": "public class X {}"}
    for i in range(14):
        md["Flow"][f"Flow_{i}"] = {f"flows/Flow_{i}.flow-meta.xml": "<Flow/>"}
    md["PermissionSet"] = {f"PS_{i}": {} for i in range(9)}
    md["ApexTrigger"] = {f"T{i}": {f"triggers/T{i}.trigger": "trigger T on Account (before insert) {}"}
                         for i in range(6)}
    add_files(org, files, t)
    return org


def add_files(org: FakeOrg, n: int, t: Timeline, padding: Tuple[int, int] = (2_000, 40_000)) -> None:
    """``n`` proposal PDFs linked to the first accounts (Northwind gets a few)."""
    rnd = random.Random(1)
    accounts = org.objects["Account"]["records"]
    cv = org.objects["ContentVersion"]["records"]
    cd = org.objects["ContentDocument"]["records"]
    links = org.objects["ContentDocumentLink"]["records"]
    for i in range(10, 10 + n):
        account = accounts[(i - 10) % min(len(accounts), 40)]
        title = f"Proposal {i}"
        amount = rnd.randint(8, 240) * 500
        data = pdf(f"{account['Name']}: {title}", [
            f"Prepared for {account['Name']}",
            f"Annual subscription: ${amount:,}",
            "Term: 36 months, billed annually",
            "This is a sample file from sf-exit's simulated org.",
        ])
        data += b"\n%" + b"x" * rnd.randint(*padding) + b"\n"  # realistic sizes; ignored by PDF readers
        vid, did = f"068{i:012d}AAA", f"069{i:012d}AAA"
        when = stamp(t.history_start + dt.timedelta(days=rnd.randint(30, 700)))
        cv.append({"Id": vid, "ContentDocumentId": did, "Title": title, "FileExtension": "pdf",
                   "VersionNumber": "1", "ContentSize": len(data), "IsLatest": True, "IsDeleted": False,
                   "Checksum": hashlib.md5(data).hexdigest(), "CreatedDate": when, "SystemModstamp": when})
        cd.append({"Id": did, "Title": title, "IsDeleted": False, "CreatedDate": when})
        links.append({"Id": f"06A{i:012d}AAA", "ContentDocumentId": did, "LinkedEntityId": account["Id"],
                      "ShareType": "V"})
        org.blobs[f"ContentVersion/{vid}"] = data


def edit(record: Dict, when: str, **values) -> None:
    """Change a record the way a user would: new values and a new modstamp."""
    record.update(values, SystemModstamp=when, LastModifiedDate=when)


def restamp(out: Path, finished: dt.datetime, minutes: int = 14) -> None:
    """Pretend the last run into ``out`` finished at ``finished``.

    The demo's runs happen seconds apart; history, the dashboard and the next incremental
    watermark all read these times, so they are moved to when a nightly job would have run.
    """
    end = stamp(finished)[:19] + "Z"
    began = stamp(finished - dt.timedelta(minutes=minutes))[:19] + "Z"
    m = json.loads((out / "manifest.json").read_text("utf-8"))
    m["started_at"], m["finished_at"] = began, end
    for o in (m.get("objects") or {}).values():
        if o.get("started_at"):
            o["started_at"] = began
    if m.get("runs"):
        run = m["runs"][-1]
        run["started_at"], run["finished_at"] = began, end
        if run.get("changes"):
            meta = out / run["changes"] / "run.json"
            d = json.loads(meta.read_text("utf-8"))
            d["started_at"], d["finished_at"] = began, end
            meta.write_text(json.dumps(d, indent=1), "utf-8")
    (out / "manifest.json").write_text(json.dumps(m, indent=1), "utf-8")


def night_edits(org: FakeOrg, night: int, when: str) -> str:
    """What Acme's users changed on day ``night`` (0-2) of the month. Returns a one-line story."""
    rnd = random.Random(3 + night)
    accounts = org.objects["Account"]["records"]
    contacts = org.objects["Contact"]["records"]
    opps = org.objects["Opportunity"]["records"]
    northwind = accounts[0]
    if night == 0:
        edit(northwind, when, Churn_Risk__c="Medium",
             Description="Strategic account. Renewal at risk since the October reorg; "
                         "exec sponsor meeting booked.")
        for c in rnd.sample(contacts, 18):
            edit(c, when, Email=c["Email"].replace("@example.com", "@mail.example"))
        ladder = STAGES[:5]
        for o in [o for o in opps if o["StageName"] in ladder[:-1]][:6]:
            edit(o, when, StageName=ladder[ladder.index(o["StageName"]) + 1])
        leads = org.objects["Lead"]["records"]
        for i in range(4):
            leads.append({"Id": f"00Q9{i:011d}AAA", "Name": f"Web lead {i + 1}",
                          "Company": COMPANIES[i + 5], "Email": f"lead{i}@web.example",
                          "IsConverted": False, "Status": "Open", "IsDeleted": False,
                          "CreatedDate": when, "SystemModstamp": when, "LastModifiedDate": when})
        return "Northwind flagged at risk · 6 deals moved stage · 4 new leads"
    if night == 1:
        edit(northwind, when, OwnerId="005000000000004AAA", NumberOfEmployees=1450)
        for o in rnd.sample([o for o in opps if not o["IsClosed"]], 9):
            edit(o, when, Amount=o["Amount"] + 2500.0)
        for c in contacts[200:202]:
            edit(c, when, IsDeleted=True)
        for a in [a for a in accounts if not a.get("Region__c")][:25]:
            edit(a, when, Region__c=rnd.choice(["EMEA", "AMER", "APAC"]))
        return "Northwind changed owner · 9 deals re-priced · 2 contacts deleted"
    edit(northwind, when, AnnualRevenue=410000.0, Churn_Risk__c="Low",
         Description="Strategic account. Renewed for three years; APAC expansion signed.")
    for c in rnd.sample(contacts, 30):
        edit(c, when, HasOptedOutOfEmail=not c["HasOptedOutOfEmail"])
    for i in range(7):
        opps.append({"Id": f"0069{i:011d}AAA", "Name": f"{COMPANIES[i]} renewal",
                     "AccountId": accounts[i]["Id"], "StageName": "Qualification",
                     "Amount": 12000.0 + 3500 * i, "CloseDate": (_utc(when) + dt.timedelta(days=120)).date().isoformat(),
                     "IsClosed": False, "Is_Partner__c": False, "Source_System__c": "SFDC",
                     "IsDeleted": False, "OwnerId": "005000000000002AAA", "CreatedDate": when,
                     "SystemModstamp": when, "LastModifiedDate": when})
    return "Northwind renewed for 3 years · 7 renewal deals opened"


def a_month_of_backups(org: FakeOrg, out: Path, t: Timeline,
                       run: Callable[[], int],
                       on_night: Optional[Callable[[dt.datetime, str, int], None]] = None) -> None:
    """Replay three nightly incremental backups into ``out``.

    ``run`` performs one incremental export into ``out`` and returns how many records changed;
    ``on_night(finished_at, story, changed)`` is called after each.
    """
    rnd = random.Random(9)
    for i, night in enumerate(t.nights):
        day = night.replace(hour=rnd.randint(9, 17), minute=rnd.randint(0, 59))
        story = night_edits(org, i, stamp(day))
        changed = run()
        restamp(out, night)
        if on_night:
            on_night(night, story, changed)
