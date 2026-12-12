"""Turn an export into import-ready CSVs for another CRM.

``sf-exit convert ./export --to hubspot -o ./hubspot`` writes one CSV per record type, with the
target's own column names, plus an IMPORT.md that walks through the import in the right order.

Salesforce's model is reduced to the three things every CRM has (companies, people, deals),
built from Account, Contact + Lead and Opportunity. Every row keeps its Salesforce ID, so
records can be matched up afterwards, and associations use whatever the target's importer
matches on (a unique Salesforce ID property, a domain, an email or a name).
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

TARGETS = ("hubspot", "pipedrive", "attio", "twenty")
NAMES = {"hubspot": "HubSpot", "pipedrive": "Pipedrive", "attio": "Attio", "twenty": "Twenty"}

# Fields every Salesforce object has that mean nothing in another CRM.
SYSTEM = {"Id", "IsDeleted", "CreatedById", "LastModifiedById", "LastModifiedDate", "SystemModstamp",
          "LastActivityDate", "LastViewedDate", "LastReferencedDate", "MasterRecordId", "PhotoUrl",
          "JigsawCompanyId", "Jigsaw", "CleanStatus", "OwnerId", "AccountId", "ParentId",
          "ConvertedAccountId", "ConvertedContactId", "ConvertedOpportunityId", "ReportsToId"}


class ConvertError(Exception):
    pass


Row = Dict[str, str]


def _rows(export: Path, obj: str) -> Iterator[Row]:
    path = export / "data" / f"{obj}.csv"
    if not path.exists():
        return
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if (r.get("IsDeleted") or "").lower() != "true":
                yield r


def domain(website: str) -> str:
    """``https://www.Acme.com/about`` -> ``acme.com``."""
    w = (website or "").strip().lower()
    if not w:
        return ""
    w = re.sub(r"^[a-z][a-z0-9+.-]*://", "", w)
    w = w.split("/")[0].split("?")[0].split("#")[0].split("@")[-1].split(":")[0]
    w = w[4:] if w.startswith("www.") else w
    return w if "." in w else ""


def _num(v: str) -> str:
    """``405000.0`` -> ``405000``; leaves anything else alone."""
    v = (v or "").strip()
    if re.fullmatch(r"-?\d+\.0+", v):
        return v.split(".")[0]
    return v


def _date(v: str) -> str:
    return (v or "")[:10]


def _join(*parts: str, sep: str = ", ") -> str:
    return sep.join(p for p in parts if p)


@dataclass
class Model:
    """The export reduced to companies, people and deals."""

    companies: List[Row] = field(default_factory=list)
    people: List[Row] = field(default_factory=list)
    deals: List[Row] = field(default_factory=list)
    owners: Dict[str, str] = field(default_factory=dict)  # User Id -> email
    accounts: Dict[str, Row] = field(default_factory=dict)  # Account Id -> row
    contacts: Dict[str, Row] = field(default_factory=dict)
    deal_contacts: Dict[str, str] = field(default_factory=dict)  # Opportunity Id -> primary Contact Id
    stages: Counter = field(default_factory=Counter)
    custom: Dict[str, List[str]] = field(default_factory=dict)  # object -> extra field names
    skipped_leads: int = 0


def load_model(export: Path, include_converted_leads: bool = False) -> Model:
    if not (export / "data").is_dir():
        raise ConvertError(f"{export} doesn't look like an sf-exit export (no data/ folder)")
    m = Model()
    m.owners = {u["Id"]: u.get("Email", "") for u in _rows(export, "User")}
    for a in _rows(export, "Account"):
        m.accounts[a["Id"]] = a
        m.companies.append(a)
    for c in _rows(export, "Contact"):
        c = dict(c, _kind="contact")
        m.contacts[c["Id"]] = c
        m.people.append(c)
    for lead in _rows(export, "Lead"):
        if (lead.get("IsConverted") or "").lower() == "true" and not include_converted_leads:
            m.skipped_leads += 1  # already a Contact (and maybe an Account and Opportunity)
            continue
        m.people.append(dict(lead, _kind="lead"))
    for r in _rows(export, "OpportunityContactRole"):
        if (r.get("IsPrimary") or "").lower() == "true" or r["OpportunityId"] not in m.deal_contacts:
            m.deal_contacts[r.get("OpportunityId", "")] = r.get("ContactId", "")
    for o in _rows(export, "Opportunity"):
        m.deals.append(o)
        m.stages[o.get("StageName") or ""] += 1
    for obj, rows in (("Account", m.companies), ("Contact", m.contacts.values()),
                      ("Opportunity", m.deals)):
        m.custom[obj] = _populated_custom(rows)
    return m


def _populated_custom(rows) -> List[str]:
    seen: Dict[str, None] = {}
    for r in rows:
        for k, v in r.items():
            if k.endswith("__c") and v and k not in seen:
                seen[k] = None
    return list(seen)


def _is_won(o: Row) -> bool:
    if (o.get("IsWon") or "").lower() in ("true", "false"):
        return o["IsWon"].lower() == "true"
    return (o.get("IsClosed") or "").lower() == "true" and "won" in (o.get("StageName") or "").lower()


def _status(o: Row) -> str:
    if (o.get("IsClosed") or "").lower() != "true":
        return "open"
    return "won" if _is_won(o) else "lost"


def _person_name(p: Row) -> Tuple[str, str]:
    first, last = p.get("FirstName") or "", p.get("LastName") or ""
    if not first and not last and p.get("Name"):
        bits = p["Name"].split(" ", 1)
        first, last = (bits[0], bits[1]) if len(bits) == 2 else ("", bits[0])
    return first, last


def _company_of(m: Model, p: Row) -> Optional[Row]:
    return m.accounts.get(p.get("AccountId") or "")


Column = Tuple[str, Callable[[Model, Row], str]]


def _f(name: str) -> Callable[[Model, Row], str]:
    return lambda m, r: r.get(name) or ""


def _street(prefix: str) -> Callable[[Model, Row], str]:
    return lambda m, r: (r.get(f"{prefix}Street") or "").replace("\n", ", ")


def _owner(m: Model, r: Row) -> str:
    return m.owners.get(r.get("OwnerId") or "", "")


def _company_domain(m: Model, r: Row) -> str:
    a = _company_of(m, r)
    return domain(a.get("Website", "")) if a else ""


def _company_name(m: Model, r: Row) -> str:
    a = _company_of(m, r)
    return a.get("Name", "") if a else (r.get("Company") or "")


def _company_id(m: Model, r: Row) -> str:
    return r.get("AccountId") or ""


def _deal_contact(m: Model, r: Row) -> Optional[Row]:
    return m.contacts.get(m.deal_contacts.get(r.get("Id", ""), "") or (r.get("ContactId") or ""))


def _deal_contact_email(m: Model, r: Row) -> str:
    c = _deal_contact(m, r)
    return c.get("Email", "") if c else ""


def _deal_contact_name(m: Model, r: Row) -> str:
    c = _deal_contact(m, r)
    return " ".join(x for x in _person_name(c) if x) if c else ""


def _city(m: Model, p: Row) -> str:
    return p.get("MailingCity") or p.get("City") or ""


def _country(m: Model, p: Row) -> str:
    return p.get("MailingCountry") or p.get("Country") or ""


def _deal_status(m: Model, o: Row) -> str:
    return _status(o)


@dataclass
class Sheet:
    filename: str
    source: str  # companies | people | deals
    columns: List[Column]
    custom_object: str = ""  # Salesforce object whose populated custom fields are appended
    rows: int = 0


def _sheets(target: str) -> List[Sheet]:
    sid: Column = ("Salesforce ID", _f("Id"))
    if target == "hubspot":
        return [
            Sheet("companies.csv", "companies", [
                ("Name", _f("Name")), ("Company Domain Name", lambda m, r: domain(r.get("Website", ""))),
                ("Website URL", _f("Website")), ("Phone Number", _f("Phone")), ("Industry", _f("Industry")),
                ("Type", _f("Type")), ("Annual Revenue", lambda m, r: _num(r.get("AnnualRevenue", ""))),
                ("Number of Employees", _f("NumberOfEmployees")), ("Street Address", _street("Billing")),
                ("City", _f("BillingCity")), ("State/Region", _f("BillingState")),
                ("Postal Code", _f("BillingPostalCode")), ("Country/Region", _f("BillingCountry")),
                ("Description", _f("Description")), ("Company owner", _owner),
                ("Create Date", lambda m, r: _date(r.get("CreatedDate", ""))), sid,
                ("Parent company Salesforce ID", _f("ParentId")),
            ], "Account"),
            Sheet("contacts.csv", "people", [
                ("First Name", lambda m, r: _person_name(r)[0]), ("Last Name", lambda m, r: _person_name(r)[1]),
                ("Email", _f("Email")), ("Phone Number", _f("Phone")), ("Mobile Phone Number", _f("MobilePhone")),
                ("Job Title", _f("Title")), ("City", _city), ("Country/Region", _country),
                ("Lifecycle Stage", lambda m, r: "lead" if r["_kind"] == "lead" else ""),
                ("Lead Status", lambda m, r: r.get("Status", "") if r["_kind"] == "lead" else ""),
                ("Company Name", _company_name), ("Contact owner", _owner),
                ("Create Date", lambda m, r: _date(r.get("CreatedDate", ""))), sid,
                ("Company Salesforce ID", _company_id),
            ], "Contact"),
            Sheet("deals.csv", "deals", [
                ("Deal Name", _f("Name")), ("Pipeline", lambda m, r: "Sales Pipeline"),
                ("Deal Stage", _f("StageName")), ("Amount", lambda m, r: _num(r.get("Amount", ""))),
                ("Close Date", lambda m, r: _date(r.get("CloseDate", ""))), ("Deal Type", _f("Type")),
                ("Deal Description", _f("Description")), ("Deal owner", _owner),
                ("Create Date", lambda m, r: _date(r.get("CreatedDate", ""))), sid,
                ("Company Salesforce ID", _company_id),
                ("Contact Email", _deal_contact_email),
            ], "Opportunity"),
        ]
    if target == "pipedrive":
        return [
            Sheet("organizations.csv", "companies", [
                ("Organization - Name", _f("Name")),
                ("Organization - Address", lambda m, r: _join(_street("Billing")(m, r), r.get("BillingCity", ""),
                                                              r.get("BillingState", ""), r.get("BillingPostalCode", ""),
                                                              r.get("BillingCountry", ""))),
                ("Organization - Owner", _owner), ("Organization - Website", _f("Website")),
                ("Organization - Industry", _f("Industry")),
                ("Organization - Annual revenue", lambda m, r: _num(r.get("AnnualRevenue", ""))),
                ("Organization - Number of employees", _f("NumberOfEmployees")),
                ("Organization - Salesforce ID", _f("Id")),
            ], "Account"),
            Sheet("people.csv", "people", [
                ("Person - Name", lambda m, r: " ".join(x for x in _person_name(r) if x)),
                ("Person - First name", lambda m, r: _person_name(r)[0]),
                ("Person - Last name", lambda m, r: _person_name(r)[1]),
                ("Person - Email", _f("Email")), ("Person - Phone", lambda m, r: r.get("Phone") or r.get("MobilePhone") or ""),
                ("Person - Job title", _f("Title")), ("Person - Owner", _owner),
                ("Person - Label", lambda m, r: "Lead" if r["_kind"] == "lead" else ""),
                ("Organization - Name", _company_name), ("Person - Salesforce ID", _f("Id")),
            ], "Contact"),
            Sheet("deals.csv", "deals", [
                ("Deal - Title", _f("Name")), ("Deal - Value", lambda m, r: _num(r.get("Amount", ""))),
                ("Deal - Currency", lambda m, r: r.get("CurrencyIsoCode") or ""),
                ("Deal - Pipeline", lambda m, r: "Salesforce"), ("Deal - Stage", _f("StageName")),
                ("Deal - Status", _deal_status), ("Deal - Expected close date", lambda m, r: _date(r.get("CloseDate", ""))),
                ("Deal - Won time", lambda m, r: _date(r.get("CloseDate", "")) if _status(r) == "won" else ""),
                ("Deal - Lost time", lambda m, r: _date(r.get("CloseDate", "")) if _status(r) == "lost" else ""),
                ("Deal - Owner", _owner), ("Organization - Name", _company_name),
                ("Person - Name", _deal_contact_name), ("Person - Email", _deal_contact_email),
                ("Deal - Salesforce ID", _f("Id")),
            ], "Opportunity"),
        ]
    if target == "attio":
        return [
            Sheet("companies.csv", "companies", [
                ("Name", _f("Name")), ("Domains", lambda m, r: domain(r.get("Website", ""))),
                ("Description", _f("Description")), ("Categories", _f("Industry")),
                ("Employee range", _f("NumberOfEmployees")),
                ("Primary location", lambda m, r: _join(r.get("BillingCity", ""), r.get("BillingCountry", ""))),
                ("Estimated ARR", lambda m, r: _num(r.get("AnnualRevenue", ""))),
                ("Owner", _owner), ("Salesforce ID", _f("Id")),
            ], "Account"),
            Sheet("people.csv", "people", [
                ("First name", lambda m, r: _person_name(r)[0]), ("Last name", lambda m, r: _person_name(r)[1]),
                ("Email addresses", _f("Email")),
                ("Phone numbers", lambda m, r: _join(r.get("Phone", ""), r.get("MobilePhone", ""))),
                ("Job title", _f("Title")),
                ("Primary location", lambda m, r: _join(_city(m, r), _country(m, r))),
                ("Company", _company_domain), ("Company name", _company_name), ("Salesforce ID", _f("Id")),
                ("Salesforce type", lambda m, r: r["_kind"].title()),
            ], "Contact"),
            Sheet("deals.csv", "deals", [
                ("Deal name", _f("Name")), ("Deal stage", _f("StageName")),
                ("Deal value", lambda m, r: _num(r.get("Amount", ""))),
                ("Close date", lambda m, r: _date(r.get("CloseDate", ""))),
                ("Deal owner", _owner), ("Associated company", _company_domain),
                ("Associated people", _deal_contact_email), ("Salesforce ID", _f("Id")),
            ], "Opportunity"),
        ]
    if target == "twenty":
        return [
            Sheet("companies.csv", "companies", [
                ("Name", _f("Name")), ("Domain Name", lambda m, r: domain(r.get("Website", ""))),
                ("Employees", _f("NumberOfEmployees")),
                ("Annual Recurring Revenue", lambda m, r: _num(r.get("AnnualRevenue", ""))),
                ("Address / Address 1", _street("Billing")), ("Address / City", _f("BillingCity")),
                ("Address / State", _f("BillingState")), ("Address / Post Code", _f("BillingPostalCode")),
                ("Address / Country", _f("BillingCountry")), ("Salesforce ID", _f("Id")),
            ], "Account"),
            Sheet("people.csv", "people", [
                ("Name / First Name", lambda m, r: _person_name(r)[0]),
                ("Name / Last Name", lambda m, r: _person_name(r)[1]),
                ("Emails / Primary Email", _f("Email")), ("Phones / Primary Phone Number", _f("Phone")),
                ("Job Title", _f("Title")), ("City", _city), ("Company", _company_name),
                ("Salesforce ID", _f("Id")),
            ], "Contact"),
            Sheet("opportunities.csv", "deals", [
                ("Name", _f("Name")), ("Amount / Amount", lambda m, r: _num(r.get("Amount", ""))),
                ("Amount / Currency", lambda m, r: r.get("CurrencyIsoCode") or ""),
                ("Close Date", lambda m, r: _date(r.get("CloseDate", ""))), ("Stage", _f("StageName")),
                ("Company", _company_name), ("Point of Contact", _deal_contact_name),
                ("Salesforce ID", _f("Id")),
            ], "Opportunity"),
        ]
    raise ConvertError(f"unknown target {target!r}; choose from {', '.join(TARGETS)}")


@dataclass
class ConvertResult:
    target: str
    out_dir: Path
    sheets: List[Sheet]
    stages: Counter
    skipped_leads: int
    missing_domains: int = 0
    warnings: List[str] = field(default_factory=list)


def _default(fn: Callable[[Model, Row], str], value: str) -> Callable[[Model, Row], str]:
    return lambda m, r: fn(m, r) or value


def convert(export: Path, target: str, out_dir: Path, all_fields: bool = False,
            include_converted_leads: bool = False, currency: str = "") -> ConvertResult:
    target = target.lower()
    if target not in TARGETS:
        raise ConvertError(f"unknown target {target!r}; choose from {', '.join(TARGETS)}")
    m = load_model(export, include_converted_leads)
    if not (m.companies or m.people or m.deals):
        raise ConvertError(f"{export} has no Accounts, Contacts, Leads or Opportunities to convert")
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = _labels(export)
    sheets = _sheets(target)
    for sheet in sheets:
        rows: Sequence[Row] = getattr(m, sheet.source)
        cols = list(sheet.columns)
        if currency:
            cols = [(h, _default(fn, currency)) if h.endswith("Currency") else (h, fn) for h, fn in cols]
        if all_fields and sheet.custom_object:
            taken = {h for h, _ in cols}
            for name in m.custom.get(sheet.custom_object, []):
                header = labels.get((sheet.custom_object, name)) or name
                header = f"{header} (Salesforce)" if header in taken else header
                taken.add(header)
                cols.append((header, _f(name)))
        with open(out_dir / sheet.filename, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow([h for h, _ in cols])
            for r in rows:
                w.writerow([fn(m, r) for _, fn in cols])
                sheet.rows += 1
    res = ConvertResult(target, out_dir, sheets, m.stages, m.skipped_leads)
    if target == "attio":
        res.missing_domains = sum(1 for a in m.companies if not domain(a.get("Website", "")))
    (out_dir / "IMPORT.md").write_text(import_guide(res, export), "utf-8")
    return res


def _labels(export: Path) -> Dict[Tuple[str, str], str]:
    import json

    out: Dict[Tuple[str, str], str] = {}
    for obj in ("Account", "Contact", "Opportunity"):
        p = export / "schema" / f"{obj}.json"
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text("utf-8"))
        except ValueError:
            continue
        for f in d.get("fields", []) if isinstance(d, dict) else []:
            if f.get("name") and f.get("label"):
                out[(obj, f["name"])] = f["label"]
    return out


# ------------------------------------------------------------------ guides
def _stage_list(stages: Counter) -> str:
    return "\n".join(f"- {s or '(blank)'} ({n:,} deals)" for s, n in stages.most_common())


def _files_table(res: ConvertResult) -> str:
    return "\n".join(f"| `{s.filename}` | {s.rows:,} |" for s in res.sheets)


def import_guide(res: ConvertResult, export: Path) -> str:
    name = NAMES[res.target]
    f = {s.source: s.filename for s in res.sheets}
    head = [
        f"# Importing into {name}",
        "",
        f"Generated by `sf-exit convert {export} --to {res.target}`. Every row keeps its Salesforce ID, "
        "so you can always trace a record back to the export.",
        "",
        "| File | Rows |", "|---|---|", _files_table(res), "",
    ]
    if res.skipped_leads:
        n = res.skipped_leads
        head += [f"{n:,} converted lead{'s were' if n != 1 else ' was'} left out: Salesforce already turned "
                 f"{'them' if n != 1 else 'it'} into a contact. Use `--include-converted-leads` to keep "
                 f"{'them' if n != 1 else 'it'}.", ""]
    stages = ["## Deal stages", "",
              f"Create these stages in {name} before importing deals, or map them during the import:", "",
              _stage_list(res.stages), ""]
    tail = ["## Not included", "",
            "Files and attachments (they are in the export's `files/` folder, indexed in `files/index.csv`), "
            "activities, cases, custom objects and anything else outside companies, people and deals. "
            "Everything is still in the export: `sf-exit browse`, `sf-exit sql` and `sf-exit load` read it.", ""]
    owners = ("Owners are matched by email address: invite your team to "
              f"{name} first so their emails exist as users.")
    if res.target == "hubspot":
        body = [
            "## 1. Create a `Salesforce ID` property", "",
            "In *Settings → Properties*, create a single-line text property called **Salesforce ID** on "
            "Companies, Contacts and Deals, and tick **Require unique values for this property**. The "
            "import uses it to link records together and to update rather than duplicate them if you "
            "import again.", "",
            "## 2. Import", "",
            "*CRM → Import → Start an import → File from computer → Multiple files with associations*. "
            "Upload the files in this order:", "",
            f"1. `{f['companies']}` as **Companies**. Map `Salesforce ID` to the property from step 1.",
            f"2. `{f['people']}` as **Contacts**, associated with Companies through the common column: map "
            "`Company Salesforce ID` to the Company's **Salesforce ID**.",
            f"3. `{f['deals']}` as **Deals**, associated with Companies the same way through "
            "`Company Salesforce ID`, and with Contacts through `Contact Email`.", "",
            "`Parent company Salesforce ID` is the Salesforce parent account; HubSpot can't link parents in "
            "an import, so keep it as a property or leave it unmapped.", "",
            owners, "",
        ]
    elif res.target == "pipedrive":
        body = [
            "## Import", "",
            "*… → Import data → From a spreadsheet*. Import in this order, so people and deals find their "
            "organization by name:", "",
            f"1. `{f['companies']}`: Organizations.",
            f"2. `{f['people']}`: People (linked to organizations by `Organization - Name`).",
            f"3. `{f['deals']}`: Deals (linked by `Organization - Name` and `Person - Email`). "
            "Pick an existing pipeline or create one called *Salesforce*.", "",
            "Pipedrive matches organizations by name, so two Salesforce accounts with the same name end up "
            "as one organization. Run `sf-exit audit` on the export to see duplicates first.", "",
            "`… - Salesforce ID` columns need a custom field to land in: create a text field called "
            "*Salesforce ID* on organizations, people and deals, or skip the column.", "",
            owners, "",
        ]
    elif res.target == "attio":
        body = [
            "## Import", "",
            "Create a text attribute called **Salesforce ID** on Companies, People and Deals. Then "
            "*Import → CSV* each file into its object, in this order:", "",
            f"1. `{f['companies']}`: Companies, matched by `Domains`.",
            f"2. `{f['people']}`: People, matched by `Email addresses`; `Company` holds the company's "
            "domain, which links the two.",
            f"3. `{f['deals']}`: Deals; `Associated company` is a domain and `Associated people` an email.", "",
        ]
        if res.missing_domains:
            body += [f"{res.missing_domains:,} companies have no website, so Attio can't match them by "
                     "domain. They import fine, but people and deals can't link to them automatically.", ""]
        body += [owners, ""]
    else:
        body = [
            "## Import", "",
            "In Twenty, add a text field called **Salesforce ID** to Companies, People and "
            "Opportunities (*Settings → Data model*). Then, on each object's list view, "
            "*⋯ → Import* the files in this order:", "",
            f"1. `{f['companies']}`: Companies.",
            f"2. `{f['people']}`: People; `Company` links each person to a company by name.",
            f"3. `{f['deals']}`: Opportunities; `Company` links by name, `Point of Contact` by person.", "",
            "Twenty self-hosted? The same files work with its import or REST API.", "",
        ]
    return "\n".join(head + body + stages + tail)
