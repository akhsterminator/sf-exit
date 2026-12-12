"""sf-exit demo, convert, push and pull."""

import csv
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from sf_exit import cli as cli_mod
from sf_exit import sync
from sf_exit.convert import TARGETS, ConvertError, convert, domain
from sf_exit.demo import NORTHWIND, Timeline, pdf
from sf_exit.exporter import Exporter, ExportOptions
from sf_exit.history import record_history

from .fake_org import build_org, client_for


def _csv(path: Path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("demo") / "acme"
    res = CliRunner().invoke(cli_mod.cli, ["demo", str(out), "--no-browse", "--scale", "8"], obj={},
                             catch_exceptions=False)
    assert res.exit_code == 0, res.output
    return out, res.output


# -------------------------------------------------------------------- demo
def test_demo_builds_an_export_with_a_month_of_history(demo_dir):
    out, output = demo_dir
    assert "Export complete" in output and "Health score" in output and "Try next" in output
    m = json.loads((out / "manifest.json").read_text())
    assert [r["kind"] for r in m["runs"]] == ["full", "incremental", "incremental", "incremental"]
    assert (out / "audit" / "index.html").exists()
    assert (out / ".sf-exit-demo").exists()
    h = record_history(out, NORTHWIND)
    assert [v["change"] for v in h["versions"]] == ["updated"] * 3
    assert "Churn_Risk__c" in h["versions"][0]["fields"]
    # the runs are spread over the last month, oldest first, all in the past
    stamps = [r["finished_at"] for r in m["runs"]]
    assert stamps == sorted(stamps)
    assert stamps[-1] < Timeline().now.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_demo_files_are_real_pdfs(demo_dir):
    out, _ = demo_dir
    pdfs = [p for p in (out / "files").rglob("*.pdf") if p.name.startswith("v1_Proposal")]
    assert pdfs
    head = pdfs[0].read_bytes()
    assert head.startswith(b"%PDF-1.4") and b"%%EOF" in head
    assert pdf("x", ["a (b)"]).count(b"\\(") == 1


def test_demo_refuses_to_overwrite_a_folder_it_did_not_make(tmp_path):
    (tmp_path / "mine.txt").write_text("keep me")
    res = CliRunner().invoke(cli_mod.cli, ["demo", str(tmp_path), "--no-browse", "--scale", "1"], obj={})
    assert res.exit_code == 2
    assert (tmp_path / "mine.txt").read_text() == "keep me"


def test_demo_can_be_rerun_into_the_same_folder(demo_dir, tmp_path):
    out = tmp_path / "again"
    for _ in range(2):
        res = CliRunner().invoke(cli_mod.cli, ["demo", str(out), "--no-browse", "--scale", "1"], obj={})
        assert res.exit_code == 0, res.output
    assert len(json.loads((out / "manifest.json").read_text())["runs"]) == 4


# ----------------------------------------------------------------- convert
def test_domain():
    assert domain("https://www.Acme.com/about?x=1") == "acme.com"
    assert domain("acme.co.uk") == "acme.co.uk"
    assert domain("http://user@shop.acme.io:8080") == "shop.acme.io"
    assert domain("") == "" and domain("localhost") == ""


@pytest.mark.parametrize("target", TARGETS)
def test_convert_every_target(demo_dir, tmp_path, target):
    out, _ = demo_dir
    res = convert(out, target, tmp_path / target)
    files = {s.source: tmp_path / target / s.filename for s in res.sheets}
    companies, people, deals = (_csv(files[k]) for k in ("companies", "people", "deals"))
    accounts = [r for r in _csv(out / "data" / "Account.csv") if r["IsDeleted"] == "false"]
    assert len(companies) == len(accounts)
    open_leads = [r for r in _csv(out / "data" / "Lead.csv") if r["IsConverted"] != "true"]
    assert len(people) == len(_csv(out / "data" / "Contact.csv")) + len(open_leads)
    assert len(deals) == len(_csv(out / "data" / "Opportunity.csv"))
    guide = (tmp_path / target / "IMPORT.md").read_text()
    assert "Closed Won" in guide and "Salesforce ID" in guide
    sid = next(k for k in companies[0] if k.endswith("Salesforce ID"))
    assert all(r[sid].startswith("001") for r in companies)


def test_convert_hubspot_links_and_formats(demo_dir, tmp_path):
    out, _ = demo_dir
    convert(out, "hubspot", tmp_path)
    companies = {r["Salesforce ID"]: r for r in _csv(tmp_path / "companies.csv")}
    northwind = companies[NORTHWIND]
    assert northwind["Company Domain Name"] == "northwindtraders.example"
    assert northwind["Annual Revenue"] == "410000"  # not 410000.0
    assert northwind["Company owner"].endswith("@acme.example")
    contacts = _csv(tmp_path / "contacts.csv")
    linked = [c for c in contacts if c["Company Salesforce ID"]]
    assert linked and all(c["Company Salesforce ID"] in companies or c["Company Salesforce ID"].startswith("001")
                          for c in linked)
    assert {c["Lifecycle Stage"] for c in contacts} >= {"lead", ""}
    deals = _csv(tmp_path / "deals.csv")
    renewal = next(d for d in deals if d["Deal Name"] == "Northwind Traders renewal")
    assert renewal["Company Salesforce ID"] == NORTHWIND and renewal["Close Date"][:2] == "20"


def test_convert_pipedrive_status_and_all_fields(demo_dir, tmp_path):
    out, _ = demo_dir
    convert(out, "pipedrive", tmp_path, all_fields=True, currency="EUR")
    deals = _csv(tmp_path / "deals.csv")
    statuses = {d["Deal - Status"] for d in deals}
    assert statuses == {"open", "won", "lost"}
    won = next(d for d in deals if d["Deal - Status"] == "won")
    assert won["Deal - Won time"] == won["Deal - Expected close date"]
    assert {d["Deal - Currency"] for d in deals} == {"EUR"}
    orgs = _csv(tmp_path / "organizations.csv")
    assert "Region" in orgs[0] and "Churn risk" in orgs[0]  # populated custom fields, by label


def test_convert_rejects_bad_input(tmp_path):
    with pytest.raises(ConvertError):
        convert(tmp_path, "hubspot", tmp_path / "x")
    (tmp_path / "data").mkdir()
    with pytest.raises(ConvertError):
        convert(tmp_path, "salesforce", tmp_path / "x")
    with pytest.raises(ConvertError):
        convert(tmp_path, "hubspot", tmp_path / "x")  # nothing to convert


def test_convert_cli(demo_dir, tmp_path):
    out, _ = demo_dir
    res = CliRunner().invoke(cli_mod.cli, ["convert", str(out), "--to", "Attio", "-o", str(tmp_path / "a")],
                             obj={})
    assert res.exit_code == 0, res.output
    assert "Ready for Attio" in res.output and (tmp_path / "a" / "IMPORT.md").exists()


# ------------------------------------------------------------- push / pull
def _export(tmp_path) -> Path:
    out = tmp_path / "exp"
    Exporter(client_for(build_org()), ExportOptions(out_dir=out, poll_interval=0)).run()
    (out / ".sf-exit").mkdir(exist_ok=True)
    (out / ".sf-exit" / "index.db").write_bytes(b"local only")
    return out


@pytest.mark.parametrize("dest", ["memory", "folder", "folder-no-fsspec"])
def test_push_uploads_only_what_changed_and_pull_round_trips(tmp_path, monkeypatch, dest):
    out = _export(tmp_path)
    if dest == "memory":
        url = f"memory://bucket/{tmp_path.name}"
    else:
        url = str(tmp_path / "mirror")
        if dest == "folder-no-fsspec":
            monkeypatch.setattr(sync, "_has_fsspec", lambda: False)
    first = sync.push(out, url)
    assert "manifest.json" in first.transferred and not first.unchanged
    assert not any(p.startswith(".sf-exit/") for p in first.transferred)
    assert first.transferred[-1] == "manifest.json"  # written last

    again = sync.push(out, url)
    assert again.transferred == [] and again.unchanged == len(first.transferred)

    csv_path = out / "data" / "Account.csv"
    csv_path.write_bytes(csv_path.read_bytes())  # touched, same content: not uploaded
    assert sync.push(out, url).transferred == []
    with open(csv_path, "a", encoding="utf-8") as fh:
        fh.write('"001zz","false"\n')
    assert sync.push(out, url).transferred == ["data/Account.csv"]

    back = tmp_path / "back"
    pulled = sync.pull(url, back)
    assert len(pulled.transferred) == len(first.transferred)
    assert (back / "data" / "Account.csv").read_bytes() == csv_path.read_bytes()
    assert not (back / ".sf-exit").exists()
    assert sync.pull(url, back).transferred == []


def test_push_delete_removes_files_gone_locally(tmp_path):
    out = _export(tmp_path)
    url = str(tmp_path / "mirror")
    sync.push(out, url)
    (out / "erd.mmd").unlink()
    assert sync.push(out, url).deleted == []
    assert sync.push(out, url, delete=True, dry_run=True).deleted == ["erd.mmd"]
    assert (tmp_path / "mirror" / "erd.mmd").exists()
    sync.push(out, url, delete=True)
    assert not (tmp_path / "mirror" / "erd.mmd").exists()


def test_pull_detects_corruption(tmp_path):
    out = _export(tmp_path)
    mirror = tmp_path / "mirror"
    sync.push(out, str(mirror))
    p = mirror / "data" / "Account.csv"
    p.write_bytes(p.read_bytes().replace(b"Account", b"Accounx"))
    with pytest.raises(sync.SyncError, match="checksum"):
        sync.pull(str(mirror), tmp_path / "back")


def test_push_errors_are_friendly(tmp_path):
    with pytest.raises(sync.SyncError, match="manifest.json"):
        sync.push(tmp_path, str(tmp_path / "m"))
    with pytest.raises(sync.SyncError, match="no sf-exit export"):
        sync.pull(str(tmp_path), tmp_path / "back")
    out = _export(tmp_path)
    res = CliRunner().invoke(cli_mod.cli, ["push", str(out), "nosuchscheme://x/y"], obj={})
    assert res.exit_code == 2


def test_export_push_option(tmp_path, monkeypatch):
    org = build_org()
    monkeypatch.setattr(cli_mod, "make_client", lambda kw: (kw.clear(), client_for(org))[1])
    out, mirror = tmp_path / "exp", tmp_path / "mirror"
    res = CliRunner().invoke(cli_mod.cli, ["export", "-d", str(out), "--push", str(mirror)], obj={})
    assert res.exit_code == 0, res.output
    assert (mirror / "manifest.json").exists() and (mirror / sync.SYNC_FILE).exists()
