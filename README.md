<div align="center">

# sf-exit

### Own your Salesforce data.

The open-source toolkit to **export** everything in a Salesforce org, **browse** it offline, **audit** what's really in there, **back it up** every night with a full **history of every record**, **restore** it, or **move it to another CRM**, all in open formats on your own disk.

[![CI](https://github.com/akhsterminator/sf-exit/actions/workflows/ci.yml/badge.svg)](https://github.com/akhsterminator/sf-exit/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/sf-exit?color=blue)](https://pypi.org/project/sf-exit/)
[![Python](https://img.shields.io/pypi/pyversions/sf-exit)](https://pypi.org/project/sf-exit/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/akhsterminator/sf-exit?style=social)](https://github.com/akhsterminator/sf-exit/stargazers)

[Try it](#try-it-in-10-seconds) · [Quick start](#quick-start) · [Browse](#browse-your-org-offline) · [Audit](#audit-whats-really-in-there) · [Backups](#nightly-backups-for-free) · [Time machine](#a-time-machine-for-your-org) · [Restore](#restore-into-a-sandbox-or-a-new-org) · [Migrate](#move-to-hubspot-pipedrive-attio-or-twenty) · [AI](#ask-an-ai-about-your-crm) · [Commands](docs/commands.md) · [FAQ](#faq)

<img src="docs/browse.png" alt="sf-exit browse: an exported Salesforce account with its fields, files and related lists, served offline" width="880">

<sub>Your whole org, offline and read-only, after two commands. Screenshots and recordings are real runs against the simulated org that powers the test suite and <code>sf-exit demo</code>.</sub>

</div>

---

## Try it in 10 seconds

No Salesforce org, no login, no setup:

```bash
uvx sf-exit demo          # or: pipx run sf-exit demo
```

sf-exit exports *Acme Corp*, a simulated company with thousands of records, PDF proposals, Apex and a month of nightly backups, through exactly the code path a real org takes. Then it audits it and opens it in your browser. Every other command works on the result: try `sf-exit history`, `snapshot`, `convert` or `mcp` on it.

<p align="center"><img src="docs/try.svg" alt="sf-exit demo: a simulated export, a month of nightly incremental backups, the audit and a tour of what to try next" width="860"></p>

## Quick start

```bash
pipx install 'sf-exit[duckdb]'                # or: uvx sf-exit · or the no-Python binary (see Install)
sf org login web --alias my-org               # log in once with the Salesforce CLI
sf-exit export --org my-org -d ./export --metadata --audit
sf-exit browse ./export                       # click through it in your browser
```

That's every record, file and piece of configuration on your disk, plus a health report. There's no connected app to configure: sf-exit reuses your [Salesforce CLI](https://developer.salesforce.com/tools/salesforcecli) login. Token, JWT and client-credentials logins are covered in [docs/authentication.md](docs/authentication.md).

Want to look before you leap? `sf-exit plan --org my-org` estimates sizes and API calls, and `sf-exit doctor --org my-org` checks your permissions. Both are read-only.

## What it does

|  |  |
|---|---|
| 📦 **Export everything** | Every object, record and field, plus files, attachments and the links between them. Bulk API 2.0 for big objects, batched REST for small ones. Resumable. [→](docs/commands.md#export) |
| 🧬 **Export the configuration** | Apex, Flows, objects, layouts, reports, dashboards and permission sets as a deployable Metadata API folder. [→](docs/commands.md#metadata) |
| 🖥️ **Browse it offline** | A local web app over your export: a dashboard, record pages, related lists, files and full-text search. Like Salesforce, minus the subscription. [→](docs/browse.md) |
| 🩺 **Audit the org** | A health score, a searchable data dictionary and findings: unused fields, duplicates, stale pipeline, orphaned records. [→](docs/audit.md) |
| 🔁 **Back up incrementally** | Nightly runs fetch only what changed or was deleted. `sf-exit diff` shows exactly what changed, field by field. [→](docs/recipes/nightly-backups.md) |
| ⏪ **Time machine** | Every backup records what changed. See any record's full history, or rebuild the whole org as it was at any moment, with no extra API calls. [→](docs/time-machine.md) |
| ♻️ **Restore** | Re-create records and files in a sandbox or a new org, parents first, with every lookup remapped. Upsert by external Id for safe re-runs. [→](docs/restore.md) |
| 🧳 **Move to another CRM** | `sf-exit convert --to hubspot` (or Pipedrive, Attio, Twenty): import-ready files, already linked, with a step-by-step import guide. [→](#move-to-hubspot-pipedrive-attio-or-twenty) |
| ☁️ **Keep an off-site copy** | `sf-exit push ./backup s3://…` mirrors to S3, GCS, Azure, SFTP or a NAS, uploading only what changed. [→](docs/commands.md#push--pull) |
| 🤖 **Ask an AI** | A built-in MCP server gives AI assistants read-only SQL, search and record tools over your export. [→](docs/ai-assistants.md) |
| 🔎 **Query it instantly** | `sf-exit sql ./export "SELECT …"`: typed SQL with no load step. [→](docs/commands.md#sql) |
| 🚚 **Load it anywhere** | DuckDB, Postgres, SQLite or Parquet with real column types, generated DDL and an ER diagram. [→](docs/commands.md#load) |
| 🔐 **Share it safely** | `--redact-pii` hashes emails, phones and other PII consistently, so joins and dedupe still work. [→](docs/commands.md#export) |

**Read-only by default. No telemetry. No servers.** Data goes straight from Salesforce to your disk. The one command that writes to Salesforce, `restore`, is a dry run unless you say otherwise.

<p align="center"><img src="docs/demo.svg" alt="sf-exit exporting records, files and metadata, then auditing the result" width="860"></p>

## Browse your org offline

Cancelled the licences but legal still asks "what did that account look like"? `sf-exit browse` serves the export as a local, read-only web app: a dashboard, every object, sortable list views, record pages with lookups you can click, related lists, attached files, each record's history and search across every record.

```bash
sf-exit browse ./export
```

<p align="center"><img src="docs/dashboard.png" alt="sf-exit browse dashboard: records created per month, largest objects, open pipeline by stage, files and backup history" width="860"></p>

It uses only the Python standard library, listens on localhost, and opens its index read-only. The charts are drawn locally too, with no JavaScript libraries and no network. [More →](docs/browse.md)

## Audit what's really in there

`sf-exit audit` reads an export and produces a **health score**, a **searchable data dictionary** and a list of **findings**, entirely offline.

<p align="center"><img src="docs/audit.png" alt="sf-exit audit: health score, what's been built, and findings such as overdue pipeline and duplicate contacts" width="860"></p>

- **Which custom fields does nobody use?** Fill rates for every field, plus never-filled fields, never-ticked checkboxes, fields that always hold the same value and picklist values nobody picks.
- **How dirty is the data?** Duplicate contacts and leads by email, open leads that already exist as contacts, duplicate accounts by normalised company name.
- **What's rotting?** Open opportunities past their close date (with the total amount), records owned by deactivated users, custom objects untouched for a year.
- **How much has been built?** Apex classes and lines of code, Flows, layouts, reports and permission sets, counted from the metadata export.

<p align="center"><img src="docs/dictionary.png" alt="Data dictionary with fill rates, help text and picklist usage for every field" width="860"></p>

You get one self-contained HTML file you can email, `data-dictionary.csv` for Excel, `findings.md` for tickets and `audit.json` for automation. [What each finding means →](docs/audit.md)

## Nightly backups, for free

Salesforce charges extra for backup, and third-party tools charge per user per month. sf-exit does it with a cron job or a scheduled GitHub Action and storage you already own.

```bash
sf-exit export --org prod -d ./backup --incremental    # only records changed or deleted since last night
sf-exit verify ./backup                                # every row count and checksum
sf-exit diff ./backup-yesterday ./backup               # what changed today, field by field
sf-exit push ./backup s3://my-bucket/salesforce        # off-site copy: only tonight's changes are uploaded
```

<p align="center"><img src="docs/tools.svg" alt="sf-exit sql, an incremental backup and a diff between two backups" width="860"></p>

The complete GitHub Actions + S3 setup, with weekly full runs, point-in-time history and restore steps, is in [docs/recipes/nightly-backups.md](docs/recipes/nightly-backups.md). It also ships as an Action:

```yaml
- uses: akhsterminator/sf-exit@v1
  with:
    args: export -d sf-backup --incremental --include-deleted --push s3://my-bucket/salesforce
  env:
    SF_INSTANCE_URL: ${{ secrets.SF_INSTANCE_URL }}
    SF_CLIENT_ID: ${{ secrets.SF_CLIENT_ID }}
    SF_CLIENT_SECRET: ${{ secrets.SF_CLIENT_SECRET }}
```

## A time machine for your org

Every backup run into the same folder records what changed and what it replaced. Within weeks you have something Salesforce doesn't give you: the history of **every field of every object**, for as long as you keep the folder. Field history tracking stops at 20 fields per object and 18–24 months.

```bash
sf-exit history  ./backup 0015g00000ABCDEAA4                          # who changed what, and when
sf-exit snapshot ./backup --as-of 2026-11-20T09:00:00Z -o ./before    # the whole org, as it was then
```

<p align="center"><img src="docs/history.png" alt="A record's history in sf-exit browse: three nightly backups with old and new values for each changed field" width="760"></p>

A snapshot is an ordinary export folder, so you can browse it, diff it against today, query it, or restore from it. Someone's import overwrote 3,000 contacts on Tuesday morning? Snapshot Monday night and `diff` it against today to see every field that changed, with the old values ready to load back. Records deleted since then come back with `sf-exit restore`. [More →](docs/time-machine.md)

## Restore into a sandbox or a new org

A backup you can't restore is only an archive. `sf-exit restore` re-creates records in dependency order and rewrites every lookup to the new Ids, so accounts, contacts, opportunities and your custom objects arrive still connected. With `--files`, Salesforce Files and attachments come back too, linked to the right records. Use it to seed a sandbox with real data, or to bring back what was deleted: restoring into the source org re-creates only the records that no longer exist there.

<p align="center"><img src="docs/restore.svg" alt="sf-exit restore: a dry run showing the insert order, then the real run" width="860"></p>

It shows a plan unless you add `--execute`, refuses production orgs unless you pass `--allow-production`, and resumes without creating duplicates. `--upsert '*.Legacy_Id__c'` matches records on an external Id, so re-runs update instead of duplicating, and a write whose outcome is unknown after a network failure is never blindly repeated. It's marked experimental: try it on a sandbox first. [Exactly what it does and doesn't do →](docs/restore.md)

## Move to HubSpot, Pipedrive, Attio or Twenty

Leaving Salesforce? `sf-exit convert` turns an export into the files your next CRM's importer wants: companies, people (contacts and open leads) and deals, in its own column names, linked together the way it links records (a unique *Salesforce ID* property in HubSpot, names in Pipedrive and Twenty, domains and emails in Attio), with owners as email addresses and dates and amounts in the right format.

```bash
sf-exit convert ./export --to hubspot -o ./hubspot
```

```text
Ready for HubSpot → hubspot
  companies.csv    2,999 rows
  contacts.csv     5,641 rows
  deals.csv        3,607 rows
Next: follow hubspot/IMPORT.md: it lists the import order, the 7 deal stages to create and what to map.
```

`IMPORT.md` is a step-by-step guide for that CRM: the property to create first, the order to import in, which column links to what, and every pipeline stage in your data with its deal count. `--all-fields` carries your custom fields across too. Run `sf-exit audit` first: the duplicates and dead fields it finds are things you don't have to migrate. For activities, cases and custom objects, the [migration recipe](docs/recipes/migrate-to-another-crm.md) shapes any other import file with SQL.

## Ask an AI about your CRM

`sf-exit mcp ./export` is a [Model Context Protocol](https://modelcontextprotocol.io) server. Point any MCP-capable assistant at it and ask "which EMEA accounts have no open opportunities?" or "which custom fields look abandoned?". It works on the export, so the assistant never gets Salesforce credentials, can't change anything, and uses no API calls.

```json
{ "mcpServers": { "salesforce": { "command": "sf-exit", "args": ["mcp", "/path/to/export"] } } }
```

Tools: `list_objects`, `describe_object`, `query` (read-only SQL), `search`, `get_record`, `get_record_history`, `audit_findings`. [Set-up and privacy notes →](docs/ai-assistants.md)

## What you get

```text
export/
├── data/                     one CSV per object, every field, original 18-char Ids
│   ├── Account.csv
│   ├── Opportunity.csv
│   ├── Invoice__c.csv            custom objects, history, tasks, emails, Chatter, Knowledge…
│   └── ContentDocumentLink.csv   which file belongs to which record
├── files/                    every file, attachment and document, MD5-checked against Salesforce
│   └── index.csv                 file → record mapping
├── metadata/                 Apex, Flows, objects, layouts, reports… + package.xml   (--metadata)
├── audit/                    index.html, data-dictionary.csv, findings.md            (--audit)
├── changes/<run>/            what each backup run changed, and what it replaced      (time machine)
├── restore/<org id>/         id-map.csv, errors.csv and files-map.csv per restore    (restore)
├── schema/Account.json       full describe: labels, picklists, relationships
├── schema.postgres.sql       ready-to-run DDL (also .duckdb.sql and .sqlite.sql)
├── erd.mmd                   Mermaid entity-relationship diagram
├── manifest.json             counts + SHA-256 checksums
└── REPORT.md                 what was exported, what was skipped and why
```

The format is documented in [docs/output-format.md](docs/output-format.md). It's plain CSV, so it outlives every tool, this one included.

## Recipes

| I want to… | Recipe |
|---|---|
| Move to HubSpot, Pipedrive, Attio or Twenty | `sf-exit convert --to …`, then the [migration recipe](docs/recipes/migrate-to-another-crm.md) for the rest |
| Move to Zoho, Close or anything that imports CSV | [Migrate to another CRM](docs/recipes/migrate-to-another-crm.md) |
| Stop paying for backups | [Free nightly backups](docs/recipes/nightly-backups.md) |
| Shut down an org but keep everything for legal | [Archive before shutdown](docs/recipes/archive-before-shutdown.md) |
| Fill a sandbox with realistic data | [Restore](docs/restore.md), with `--redact-pii` on the export |
| Run real SQL and BI on CRM data | [Postgres / DuckDB warehouse](docs/recipes/postgres-warehouse.md) |
| Let an assistant answer questions about the CRM | [AI assistants](docs/ai-assistants.md) |

## Why sf-exit

|                                              | **sf-exit** | Data Export Service | Data Loader | Paid backup tools |
|----------------------------------------------|:---:|:---:|:---:|:---:|
| Every object in one run                      | ✅ | ✅ | ❌ one at a time | ✅ |
| Files & attachments linked to their records  | ✅ | ✅ zipped | ❌ | ✅ |
| Configuration (Apex, Flows, layouts…)        | ✅ | ❌ | ❌ | some |
| Run whenever you want                        | ✅ | ❌ weekly or monthly | ✅ | ✅ |
| Incremental backups + diff between them      | ✅ | ❌ | ❌ | ✅ |
| Every record's history, point-in-time copies | ✅ | ❌ | ❌ | ✅ |
| Restore records + files, lookups remapped    | ✅ experimental | ❌ | manual | ✅ |
| Browse the backup offline                    | ✅ | ❌ | ❌ | vendor portal |
| Org audit & data dictionary                  | ✅ | ❌ | ❌ | rarely |
| SQL, Postgres/DuckDB/Parquet, AI access      | ✅ | ❌ | ❌ | rarely |
| Ready-to-import files for another CRM        | ✅ | ❌ | ❌ | ❌ |
| Off-site copies to your own S3/GCS/Azure     | ✅ changes only | ❌ | ❌ | vendor storage |
| Try it without an org                        | ✅ `sf-exit demo` | ❌ | ❌ | sales call |
| Resumable, checksummed, verifiable           | ✅ | ❌ | ❌ | varies |
| Data never leaves your machine               | ✅ | ✅ | ✅ | ❌ vendor-hosted |
| Price                                        | **free, MIT** | included | free | per user / month |

## Built to be trusted

- **Complete by default.** It finds every queryable object, including history, activities, Chatter, email, Knowledge and custom metadata, and every field. Objects Salesforce refuses to export unfiltered are handled (`ContentDocumentLink`, Knowledge `__kav`) or skipped with the reason written down.
- **Gentle on API limits.** Schemas are described **25 objects per API call** and small objects are queried **5 per call** through the Composite API, which Salesforce bills as one call. Large objects use Bulk API 2.0 jobs that cost a handful of calls whatever their size. `sf-exit plan` shows the cost before you start.
- **Resumable and verifiable.** Press Ctrl-C at any point and re-run to continue. Every CSV and file is SHA-256'd in `manifest.json`, file bodies are checked against Salesforce's own MD5, and `sf-exit verify --live` compares row counts with the org.
- **Survives bad networks.** Connections that drop halfway through a Bulk results page or a file download are retried from where it's safe. One object that still fails is reported, and the rest of the export carries on. Writes are never blindly repeated.
- **Exact.** Numbers are written exactly as Salesforce stores them, with no floating-point rounding, and profiles and permission sets come with their complete field and object permissions.
- **Fast where it counts.** Parallel object exports and file downloads; audit and diff use every CPU core on large exports.
- **Small and inspectable.** Three runtime dependencies. Browse, MCP, audit, diff, convert and the demo are pure standard library.
- **Tested end to end.** The suite runs against an in-process simulated Salesforce (the one `sf-exit demo` uses) speaking REST, Bulk API 2.0, composite, sObject collections, file uploads and the Metadata API, including injected failures such as dropped connections and missing permissions, on Linux, macOS and Windows, Python 3.10–3.14, plus a real Postgres. The standalone binaries are smoke-tested in CI too.

## How it works

```mermaid
flowchart LR
  A[describeGlobal] --> B[describe objects<br/>25 per call]
  B --> C{rows ≥ 10k?}
  C -- yes --> D[Bulk API 2.0 job<br/>stream CSV pages]
  C -- no --> E[composite<br/>5 queries per call]
  D -. refused .-> E
  D & E --> F[data/*.csv<br/>merge deltas, record history]
  F --> G[ContentDocumentLink<br/>chunked by Id]
  G --> H[files<br/>parallel, MD5-verified]
  H --> M[Metadata API retrieve<br/>--metadata]
  M --> I[schema · ERD · manifest · REPORT]
  I --> J[(local index)]
  J --> K[browse · mcp]
  I --> L[audit · sql · diff · load · restore]
```

## Authentication

| Method | Command | Best for |
|---|---|---|
| Salesforce CLI | `sf-exit export --org my-alias` | Laptops. Zero setup. With no flags, your default CLI org is used |
| OAuth client credentials | `--instance-url … --client-id … --client-secret …` | Servers and CI ([setup](docs/authentication.md#client-credentials)) |
| JWT bearer | `--client-id … --username … --jwt-key-file server.key` | CI with certificates (`pip install 'sf-exit[jwt]'`) |
| Access token | `--instance-url … --access-token 00D…` | One-offs, other tools |
| Username + password | `--client-id … -u … --password 'pw+token'` | Legacy setups |

Every flag can also be set with an `SF_*` environment variable, for example `SF_ORG` or `SF_CLIENT_ID`. Add `--sandbox` for sandboxes. For a complete export, the user needs **View All Data** and **Query All Files** (plus **View Setup and Configuration** for up-front record counts); `sf-exit doctor` checks.

## Install

```bash
pipx install sf-exit               # export, browse, audit, diff, history, restore, mcp, SQLite
pipx install 'sf-exit[duckdb]'     # + sf-exit sql, DuckDB and Parquet
pipx install 'sf-exit[s3]'         # + push/pull to S3 (also [gcs], [azure], [cloud])
pipx install 'sf-exit[all]'        # + Postgres, JWT login and every cloud backend
docker run --rm -it -v "$PWD:/work" ghcr.io/akhsterminator/sf-exit --help
```

No Python? Install the single-file binary for Linux (x86_64, arm64), macOS (Apple silicon) or Windows:

```bash
curl -fsSL https://raw.githubusercontent.com/akhsterminator/sf-exit/main/install.sh | sh
```

The script picks the right file from the [latest release](https://github.com/akhsterminator/sf-exit/releases/latest), checks it against `SHA256SUMS` and installs it to `~/.local/bin`. On Windows, download `sf-exit-windows-x86_64.exe` from the release. The binaries include DuckDB; Postgres loading needs the Python package. With Python, any of 3.10–3.14 on macOS, Linux and Windows works.

## FAQ

<details><summary><b>Can I try it without a Salesforce org?</b></summary>

Yes: `uvx sf-exit demo`. It runs a real export against a simulated org built into sf-exit, replays a month of backups, audits it and opens it in your browser. Nothing touches the network, and the folder it creates works with every other command.
</details>

<details><summary><b>Will this use up my API limits?</b></summary>

Rarely by much. Schemas come 25 per call and small objects 5 per call, a Bulk API job costs a handful of calls however large it is, and each file costs one call. `sf-exit plan` shows the estimate against your remaining daily allowance before you start. Incremental backups usually take a few dozen calls plus one per new file, and the history they build costs nothing extra.
</details>

<details><summary><b>Is it safe to run against production?</b></summary>

Yes. Every command except `restore` is read-only: the only write-style calls are Bulk API *query* jobs and Metadata API *retrieve* jobs. `restore` creates records, so it's a dry run by default and refuses production orgs unless you pass `--allow-production`. Use `--workers 1` to go gently on a busy org.
</details>

<details><summary><b>Which editions are supported?</b></summary>

Any org with API access: Enterprise, Unlimited, Performance and Developer editions, plus Professional Edition with the API add-on. Sandboxes work too.
</details>

<details><summary><b>How are deletions handled in incremental backups?</b></summary>

Incremental runs use `queryAll`, so records sent to the Recycle Bin since the last run are removed (or kept and flagged, with `--include-deleted`). Records already *purged* from the Recycle Bin are invisible to every API, so schedule a full export weekly. The [backup recipe](docs/recipes/nightly-backups.md) does this.
</details>

<details><summary><b>Does restore put files and metadata back too?</b></summary>

Files, yes: `--files` uploads the newest version of each Salesforce File and every Attachment, and links them to the restored records. Metadata goes back with `sf project deploy start --metadata-dir ./export/metadata` (do that first). See [docs/restore.md](docs/restore.md).
</details>

<details><summary><b>Can I see what a record looked like last month?</b></summary>

Yes, if you've been backing up into the same folder: `sf-exit history ./backup <record id>` shows every change with old and new values, and `sf-exit snapshot ./backup --as-of 2026-10-31 -o ./oct31` rebuilds the whole org as it was. In `sf-exit browse`, every record page has a History section. See [docs/time-machine.md](docs/time-machine.md).
</details>

<details><summary><b>Why are some objects skipped?</b></summary>

Some "objects" are metadata views (`FieldDefinition`), virtual roll-ups of data exported elsewhere (`OpenActivity`, `CombinedAttachment`), streaming events (`*ChangeEvent`) or external data (`__x`). Every skip and its reason is listed in `REPORT.md`.
</details>

<details><summary><b>Is my data sent anywhere?</b></summary>

No. sf-exit talks only to your Salesforce instance and writes only to your disk. There's no telemetry, account or server. The audit and the browser are generated and served locally. The exceptions are your own choices: `sf-exit push` copies the export to storage you name, and if you connect an AI assistant through `sf-exit mcp`, what it reads goes to that assistant's provider.
</details>

## Roadmap

- [x] Records, files and attachments, resumable
- [x] Metadata (Apex, Flows, layouts, reports…)
- [x] Incremental backups and `diff`
- [x] Time machine: every record's history and point-in-time snapshots
- [x] Org audit, health score and data dictionary
- [x] Offline browser with a dashboard
- [x] MCP server for AI assistants
- [x] Restore records and files with remapped relationships, upsert by external Id (experimental)
- [x] PII redaction
- [x] Single-file binaries
- [x] `sf-exit demo`: the whole toolkit on a simulated org, no account needed
- [x] Import-ready files for HubSpot, Pipedrive, Attio and Twenty
- [x] Incremental push / pull to S3, GCS, Azure, SFTP or any folder
- [ ] More `convert` targets: Zoho, Close, Copper, folk (one function each; [contributions welcome](CONTRIBUTING.md))
- [ ] Activities and notes in `convert`
- [ ] Homebrew and Scoop packages
- [ ] Big object (`__b`) and Field Audit Trail export
- [ ] Browse: saved views

Ideas and requests are welcome: [open an issue](https://github.com/akhsterminator/sf-exit/issues/new/choose) or start a [discussion](https://github.com/akhsterminator/sf-exit/discussions). Easy starting points are labelled [good first issue](https://github.com/akhsterminator/sf-exit/labels/good%20first%20issue).

## Contributing

You don't need a Salesforce account to contribute: the whole test suite runs against the simulated org in `src/sf_exit/simulator.py` (the same one behind `sf-exit demo`).

```bash
git clone https://github.com/akhsterminator/sf-exit && cd sf-exit
pip install -e '.[dev]'
pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md). The most valuable bug report is an object that fails in your org: paste the line from `REPORT.md`.

## License

[MIT](LICENSE). sf-exit is an independent open-source project and is not affiliated with, endorsed by or sponsored by Salesforce, Inc. Salesforce is a trademark of Salesforce, Inc.
