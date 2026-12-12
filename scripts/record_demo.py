"""Regenerate the README's demo assets from real sf-exit runs against a simulated org.

    python scripts/record_demo.py          # needs duckdb; audit screenshot needs playwright

Writes:
  docs/try.svg        sf-exit demo: the 10-second tour
  docs/demo.svg       export (records + files + metadata) and audit summary
  docs/tools.svg      sf-exit sql + incremental backup + diff
  docs/audit.png      the HTML audit report's findings (needs node + playwright)
  docs/dictionary.png the HTML audit report's data dictionary
  docs/browse.png     sf-exit browse: a record page with related lists and files
  docs/dashboard.png  sf-exit browse: the home page dashboard
  docs/history.png    sf-exit browse: one record's history across a month of nightly backups
  docs/restore.svg    sf-exit restore: dry run, then --execute into a sandbox
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from click.testing import CliRunner  # noqa: E402
from rich.console import Console  # noqa: E402

import sf_exit.cli as cli_mod  # noqa: E402
from sf_exit.demo import Timeline, add_files, edit, restamp  # noqa: E402
from sf_exit.demo import a_month_of_backups as _a_month  # noqa: E402
from sf_exit.demo import demo_org as _demo_org  # noqa: E402
from sf_exit.simulator import client_for  # noqa: E402

# A fixed "now", so the README's assets don't change every time they're regenerated.
WHEN = Timeline(dt.datetime(2026, 11, 24, 23, 0, tzinfo=dt.timezone.utc))


def demo_org():
    # ~10k Accounts, ~17k Contacts: big enough to use the Bulk API
    org = _demo_org(scale=420, files=0, when=WHEN)
    add_files(org, 240, WHEN, padding=(20_000, 400_000))
    return org


def a_month_of_backups(org, runner) -> None:
    def nightly() -> int:
        cli_mod.console = cli_mod.stdout = _console()  # not recorded
        runner.invoke(cli_mod.cli, ["export", "-d", "./acme", "--incremental", "--no-files"], obj={},
                      catch_exceptions=False)
        return 0

    _a_month(org, Path("acme"), WHEN, nightly)


def _console() -> Console:
    return Console(record=True, width=96, force_terminal=True, force_interactive=False,
                   highlight=False, color_system="truecolor")


def run(console, runner, args, shown=None):
    console.print(f"[bold green]$[/] sf-exit {shown or ' '.join(args)}")
    runner.invoke(cli_mod.cli, args, obj={}, catch_exceptions=False)


def record_try() -> None:
    """``sf-exit demo`` exactly as a first-time user sees it (minus the browser)."""
    import sf_exit.demo as demo_mod

    real = demo_mod.Timeline
    demo_mod.Timeline = lambda now=None: real(WHEN.now)
    make_client = cli_mod.make_client
    tmp = Path(tempfile.mkdtemp())
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        console = cli_mod.console = cli_mod.stdout = _console()
        run(console, CliRunner(), ["demo", "./sf-exit-demo", "--no-browse"], "demo")
        (ROOT / "docs" / "try.svg").write_text(console.export_svg(title="sf-exit demo"), "utf-8")
    finally:
        demo_mod.Timeline = real
        cli_mod.make_client = make_client
        os.chdir(cwd)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    record_try()
    org = demo_org()
    cli_mod.make_client = lambda kw: (kw.clear(), client_for(org))[1]
    tmp = Path(tempfile.mkdtemp())
    cwd = os.getcwd()
    os.chdir(tmp)
    runner = CliRunner()
    try:
        console = cli_mod.console = cli_mod.stdout = _console()
        run(console, runner, ["export", "-d", "./acme", "--metadata"],
            "export --org acme -d ./acme --metadata")
        console.print()
        run(console, runner, ["audit", "./acme"])
        (ROOT / "docs" / "demo.svg").write_text(console.export_svg(title="sf-exit export"), "utf-8")
        restamp(Path("acme"), WHEN.first)
        a_month_of_backups(org, runner)

        shutil.copytree("acme", "acme-monday")
        tonight = "2026-11-24T14:30:00.000Z"  # after the last nightly run
        contacts = org.objects["Contact"]["records"]
        for c in contacts[:37]:
            edit(c, tonight, Email=c["Email"].replace("@example.com", "@newco.example"))
        for c in contacts[100:105]:
            edit(c, tonight, LastName="Smith")
        for c in contacts[40:43]:
            edit(c, tonight, IsDeleted=True)
        for opp in [o for o in org.objects["Opportunity"]["records"] if not o["IsClosed"]][:12]:
            edit(opp, tonight, StageName="Closed Won", IsClosed=True)

        console = cli_mod.console = cli_mod.stdout = _console()
        run(console, runner, ["sql", "./acme",
                              'SELECT "StageName", count(*) AS deals, sum("Amount") AS pipeline '
                              'FROM "Opportunity" GROUP BY 1 ORDER BY pipeline DESC'],
            'sql ./acme "SELECT StageName, count(*) deals, sum(Amount) pipeline FROM Opportunity GROUP BY 1"')
        console.print()
        run(console, runner, ["export", "-d", "./acme", "--incremental", "--no-files"],
            "export --org acme -d ./acme --incremental   # tonight's backup")
        console.print()
        run(console, runner, ["diff", "./acme-monday", "./acme"])
        (ROOT / "docs" / "tools.svg").write_text(console.export_svg(title="sf-exit sql · backup · diff"),
                                                 "utf-8")
        restamp(Path("acme"), WHEN.now.replace(hour=22))
        _screenshot(tmp / "acme-monday" / "audit" / "index.html", ROOT / "docs" / "audit.png")
        _browse_shots(tmp / "acme", ROOT / "docs")

        sandbox = demo_org()
        for name in ("Account", "Contact", "Opportunity", "Invoice__c", "Task", "Lead", "FAQ__kav"):
            sandbox.objects[name]["records"].clear()
        sandbox.objects["Organization"]["records"][0].update(
            Id="00D000000000002AAA", Name="Acme UAT", IsSandbox=True)
        cli_mod.make_client = lambda kw: (kw.clear(), client_for(sandbox))[1]
        console = cli_mod.console = cli_mod.stdout = _console()
        args = ["restore", "./acme", "-i", "Account", "-i", "Contact", "-i", "Opportunity",
                "-i", "Invoice__c"]
        shown = "restore ./acme --org uat-sandbox -i Account -i Contact -i Opportunity -i Invoice__c"
        run(console, runner, args, shown)
        console.print()
        run(console, runner, args + ["--execute"], shown + " --execute")
        (ROOT / "docs" / "restore.svg").write_text(console.export_svg(title="sf-exit restore"), "utf-8")
    finally:
        os.chdir(cwd)
        shutil.rmtree(tmp, ignore_errors=True)


def _screenshot(html: Path, dest: Path) -> None:
    dictionary = dest.with_name("dictionary.png")
    script = f"""
const {{chromium}} = require('playwright');
(async () => {{
  const b = await chromium.launch();
  const p = await b.newPage({{viewport: {{width: 1200, height: 900}}, deviceScaleFactor: 2}});
  await p.goto('file://{html}');
  await p.click('details.finding.high >> nth=1');
  await p.waitForTimeout(200);
  const dictTop = () => [...document.querySelectorAll('h2')].find(h => h.textContent === 'Data dictionary').getBoundingClientRect().top + window.scrollY;
  const dictY = await p.evaluate(dictTop);
  await p.screenshot({{path: '{dest}', clip: {{x: 0, y: 0, width: 1200, height: dictY - 10}}, fullPage: true}});
  await p.click('details.finding.high >> nth=1 >> summary');
  await p.click('#objs th[data-k=name]');
  await p.click('tr.obj[data-n=Account]');
  await p.waitForTimeout(200);
  const y = await p.evaluate(dictTop);
  await p.screenshot({{path: '{dictionary}', clip: {{x: 0, y: y - 16, width: 1200, height: 820}}, fullPage: true}});
  await b.close();
}})();"""
    try:
        subprocess.run(["node", "-e", script], check=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"skipped audit screenshot: {exc}")


def _browse_shots(export_dir: Path, docs: Path) -> None:
    from sf_exit.browse import BrowseServer
    from sf_exit.index import ensure_index

    ensure_index(export_dir)
    server = BrowseServer(export_dir, 0)
    server.serve_in_thread()
    script = f"""
const {{chromium}} = require('playwright');
(async () => {{
  const b = await chromium.launch();
  const p = await b.newPage({{viewport: {{width: 1280, height: 860}}, deviceScaleFactor: 2}});
  await p.goto('{server.url}#/');
  await p.waitForSelector('#charts svg');
  await p.waitForTimeout(300);
  const dash = await p.evaluate(() => document.querySelector('#charts').getBoundingClientRect().bottom + window.scrollY);
  await p.setViewportSize({{width: 1280, height: Math.ceil(dash + 24)}});
  await p.waitForTimeout(200);
  await p.screenshot({{path: '{docs / "dashboard.png"}'}});
  await p.setViewportSize({{width: 1280, height: 860}});
  await p.goto('{server.url}#/r/001000000000001AAA');
  await p.waitForSelector('#rel table');
  await p.waitForSelector('.tl');
  await p.screenshot({{path: '{docs / "browse.png"}'}});
  await p.setViewportSize({{width: 1120, height: 1700}});
  const hist = await p.evaluate(() => {{
    const h = [...document.querySelectorAll('h2')].find(e => e.textContent.startsWith('History'));
    h.scrollIntoView({{block: 'start'}});
    const m = document.querySelector('#main').getBoundingClientRect();
    const top = h.getBoundingClientRect().top - 14;
    const end = document.querySelector('#main').lastElementChild.getBoundingClientRect().bottom + 18;
    return {{x: m.left, y: Math.max(0, top), w: m.width, h: Math.min(end, 1700) - Math.max(0, top)}};
  }});
  await p.screenshot({{path: '{docs / "history.png"}', clip: {{x: hist.x, y: hist.y, width: hist.w, height: hist.h}}}});
  await p.setViewportSize({{width: 1280, height: 860}});
  await p.goto('{server.url}#/s/northwind');
  await p.waitForSelector('.hit');
  await p.screenshot({{path: '{docs / "browse-search.png"}', clip: {{x: 0, y: 0, width: 1280, height: 560}}}});
  await b.close();
}})();"""
    try:
        subprocess.run(["node", "-e", script], check=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"skipped browse screenshots: {exc}")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
