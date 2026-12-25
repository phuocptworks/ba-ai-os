**English** | [Tiếng Việt](README.md)

# ba-ai-os (MIT)

`ba-ai-os` is an open-source, full-lifecycle AI toolkit for **IT BAs, POs, and PMs** using **Claude Code and Antigravity** (Windows 10/11 and Linux). It combines 9 original MIT BA skills, a shared safety floor, Office document read/write tools, technical spec validators, and token-saving Markdown conversion.

All core tools run on the **Python 3.11+ standard library** with no Admin rights, mandatory pip packages, Node.js, Rust, or Docker, and leave personal skills and settings untouched.

---

### Features

#### 1. Full BA Lifecycle Coverage (9 Original MIT Skills)

| Stage | Skill | Deliverables |
|---|---|---|
| **Discovery & Options** | `ba-discovery-and-options` | Problem framing, Option A/B/C comparison with trade-offs, recommendation, and proposed ADR |
| **Meetings & Actions** | `ba-meeting-to-action` | Minutes of Meeting (MOM), agreed decisions, action items with owners/deadlines, open questions; `.docx` export |
| **Requirement Specs** | `ba-requirement-spec` | SRS/BRD with In/Out scope, actors, business rules, measurable User Stories + AC, 12-dimension edge-case matrix; `.docx` export |
| **Change Impact** | `ba-change-impact` | 8-dimension Change Request impact analysis (Flow, Role, UI, API, DB, Backlog, Test, Rollout) with Go/No-Go/Split advice; `.docx`/`.xlsx` export |
| **Dev & UI Handoff** | `ba-api-ui-blueprint` | OpenAPI JSON contract, UI/API/DB Field Mapping (`.xlsx`), clickable offline HTML wireframe, and offline Mermaid diagram preview |
| **Work Item Intake** | `ba-work-item-intake` | Observations-first bug/feature draft, duplicate check against backlog, and approval-gated payload |
| **Backlog Audit** | `ba-backlog-audit` | Per-ID audit for missing owners, missing AC, and stale items with explicit coverage status; multi-sheet `.xlsx` report |
| **Verification & Demo** | `ba-verify-and-demo` | Multi-sheet Testcase/RTM workbook (`.xlsx`) plus FK-verified Vietnamese demo data (`.sql`, UTF-8 BOM `.csv`, `.json`) |
| **Weekly Reporting** | `ba-weekly-status` | Weekly progress report (Markdown, `.docx`, or 16:9 `.pptx` deck) and project status updates (default `./.ba-os/`) |

#### 2. Office Documents & Token-Saving Reads

- **Direct Office export (`.docx`, `.xlsx`, `.pptx`):** Generates structured Word specs and MOMs with tables and page numbers, multi-sheet Excel workbooks with freeze panes, filters, formulas, and status fills, and 16:9 PowerPoint decks with automatic pagination and structural checks.
- **Convert-Before-Read (`office-docs`):** Converts `.docx`, `.xlsx`, `.pptx`, `.html`, `.csv`, and `.json` into compact cached Markdown under `./.ba-os/converted/` before Claude reads them. Automatically detects [Microsoft MarkItDown](https://github.com/microsoft/markitdown) (MIT, optional non-Admin install via `pip install --user "markitdown[pdf,docx,xlsx,pptx]"`) for `.pdf`, `.doc`, `.xls`, and more, with an opt-in Read guard hook.
- **Advanced Office tool, installed separately:** [Agent Office Toolkit](https://github.com/phuocptworks/agent-office-toolkit) (MIT) edits existing Office files, reads comments and tracked changes, compares two versions, and exports PDF/PNG. It needs Rust and Node.js, so it is not part of this kit. Without it, every skill still exports Office files with Python. See [how to enable it](packs/tools/office-docs/README.md#agent-office-toolkit-tùy-chọn).

#### 3. Local Tool Packs

- **Project memory (`local-memory`):** Stores `STATUS.md`, `facts.md`, and `decisions/ADR-NNN.md` inside each project's `./.ba-os/` folder.
- **Test data generator (`test-data-factory`):** Creates realistic `vi_VN` datasets validated with SQLite `PRAGMA foreign_keys = ON` and exports `.sql`, UTF-8 BOM `.csv`, and `.json`.
- **Backlog tracking (`csv-json-tracker`):** Reads, searches, and audits `.csv`/`.json` backlogs (plus `.xlsx` via `office-docs`) with explicit coverage reporting.
- **Technical validators (`spec-validators`):** Validates OpenAPI 3.0/3.1 JSON, extracts Field Mapping tables, lints Mermaid diagrams with an offline preview, and builds self-contained interactive HTML wireframes.

#### 4. Built-in Guardrails (`BA Safety Floor`)

- **No invented details:** Unknown SLAs, owners, deadlines, priority, or root causes stay marked as `Open Questions` or `TBD`.
- **Read and plan before writing:** External mutations always present a preview for explicit human approval.
- **Spec-Lock on edits:** Keeps `MUST`, `SHALL`, `phải`, `không được`, numbers, operators, IDs, enums, and field names intact when editing prose.
- **No false clean audits:** Flags truncated pages and missing columns as `Unassessable` instead of reporting zero issues.
- **Facts, Assumptions, and Recommendations separated**, with readback checks on generated files.

#### 5. Ready-to-Run Sample Project (No Token Needed)

- **HomeCare Booking ([sample-project/README.md](sample-project/README.md)):** Sample fixtures for all 9 skills, runnable end-to-end in 10 minutes.
- **10 BA AI Pitfalls ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** Common AI failure modes in BA work and the check that catches each one.

---

### Quick Setup

Run from the repository root *(use `python3` on Linux, or `py -3` on Windows)*:

```sh
python3 -B check_env.py
python3 -B setup.py init --defaults
python3 -B setup.py sync --dry-run
python3 -B setup.py sync
python3 -B setup.py doctor
```

To upgrade an existing profile, run `python3 -B setup.py init --upgrade-profile` then `sync`; use `sync --rollback` to restore the previous snapshot. See [core/README.md](core/README.md) and [packs/tools/office-docs/README.md](packs/tools/office-docs/README.md) for details.

### Runtimes and personal configuration

Version `1.2.0` defaults to `claude-code`. Select `antigravity` or `both` during
initialization; `--runtime` on `sync`, `doctor`, and `rollback` overrides the profile
for that invocation. The profile also accepts `runtimes = ["claude-code", "antigravity"]`.

```sh
python3 -B setup.py init --runtime both
python3 -B setup.py sync --runtime both --dry-run
python3 -B setup.py sync --runtime both
python3 -B setup.py doctor --runtime both
python3 -B setup.py rollback --runtime antigravity
```

| Scope | Claude Code | Antigravity |
|---|---|---|
| Tools and Safety Floor | `~/.claude/ba-ai-os/` | `~/.gemini/ba-ai-os/` |
| Skills | `~/.claude/skills/` | `~/.gemini/config/skills/` |
| Settings | `~/.claude/settings.json` | `~/.gemini/ba-ai-os/settings.json` |
| State | `~/.ai-os/managed-state.json` | `~/.ai-os/managed-state-antigravity.json` |
| Backups | `~/.ai-os/backups/` | `~/.ai-os/backups-antigravity/` |

Each runtime syncs and rolls back independently. The engine preserves `CLAUDE.md`,
`GEMINI.md`, `config/AGENTS.md`, and unmanaged personal skills. For Antigravity, add
`@~/.gemini/ba-ai-os/safety-floor.md` to your personal instructions if needed. Its
adapters declare no hook support, so packs requiring write guards become read-only.
The `agy` CLI check is optional and does not fail preflight on Claude-only machines.

The gitignored `local/` folder holds personal additions. Put each pack in
`local/packs/<name>/` with `pack.json` and an adapter for each selected runtime;
put each skill in `local/skills/<name>/SKILL.md`. Select them in the profile:

```toml
runtime = "both"
sync_mode = "copy"
enabled_packs = ["local-memory", "test-data-factory", "csv-json-tracker", "office-docs", "spec-validators"]
local_packs = ["personal-tools"]
local_skills = ["personal-notes"]
```

Personal packs install under `<base_dir>/local-packs/<name>/`, separate from default
packs. Only these local packs may use a non-MIT license and provenance `original`,
`local`, `internal`, or `third-party`; schema and write-guard checks still apply.
Names cannot contain `/`, `\`, or `..`, personal skills cannot share a `CORE_SKILLS`
name, and symlinks are rejected. Personal skills receive SHA-256 ownership checks,
collision protection even with `--force`, and rollback. Profile upgrades preserve
runtime selection, local additions, and comments.

---

### Notes & Maintenance

- **Data classification:** Local scripts process files on your machine, while your AI runtime may send prompts to its configured cloud service. Only share project data approved under your policy.
- **License & maintenance:** Original code and skills are released under [MIT License](LICENSE) with no bundled third-party skills. See the [maintainer guide](docs/maintenance/README.en.md), [eval guide](evals/README.md), and [optional component notices](THIRD_PARTY_NOTICES.md).
