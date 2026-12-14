**English** | [Tiếng Việt](README.md)

# ba-ai-os (MIT)

`ba-ai-os` provides 9 BA skills for Claude Code, the BA Safety Floor and 5 local
tool packs. IT BAs, POs and PMs can prepare requirements, inspect backlog quality,
plan verification and deliver developer handoffs from one open-source repository.

The default runtime uses only the Python 3.11+ standard library on Windows 10/11
and Linux. Core CLIs need no pip packages, Node, Rust, Chromium or Admin rights.

### Choose by requested output

| Skill | Owned deliverable |
| --- | --- |
| `ba-requirement-spec` | SRS/BRD, User Stories, AC, 12-dimension edge-case matrix; Word spec export. |
| `ba-work-item-intake` | One bug/feature ticket, evidence, duplicate candidates and approval-ready payload. |
| `ba-backlog-audit` | Per-ID owner/AC, aging and coverage findings; Excel audit export. |
| `ba-verify-and-demo` | Test Cases, RTM, FK-checked demo data and multi-sheet Excel export. |
| `ba-weekly-status` | Weekly/sprint progress, STATUS, Word brief or PPTX Weekly Deck. |
| `ba-discovery-and-options` | Unapproved solution options, trade-offs, recommendation and proposed ADR. |
| `ba-meeting-to-action` | Meeting minutes, agreed decisions, action items and open questions; Word MOM export. |
| `ba-change-impact` | CR against a baseline, eight impact dimensions and Go/No-Go/Split recommendation. |
| `ba-api-ui-blueprint` | OpenAPI JSON, UI/API/DB field map, HTML wireframe and offline diagram preview. |

Export format keeps the owning skill: an Excel RTM belongs to `ba-verify-and-demo`;
an Excel backlog audit belongs to `ba-backlog-audit`. Skills label unknown facts
and require scoped human approval before changing external systems.

### Local tools

| Pack | Capability |
| --- | --- |
| `local-memory` | STATUS, facts and ADR files under `./.ba-os/`, with path containment. |
| `csv-json-tracker` | Read, search and audit CSV/JSON with coverage and unassessable-field reporting. |
| `test-data-factory` | SQL, UTF-8 BOM CSV and JSON generation with SQLite CHECK/FK validation. |
| `office-docs` | Read, write and verify DOCX/XLSX/PPTX; cached Markdown conversion. |
| `spec-validators` | OpenAPI JSON checks, field maps, Mermaid lint and offline prototypes. |

### Install and check

Run from the repository root. Use `python3` on Linux or `py -3` on Windows.

```sh
python3 -B check_env.py
python3 -B setup.py init --defaults
python3 -B setup.py sync --dry-run
python3 -B setup.py sync
python3 -B setup.py doctor
```

`init` creates `local/profile.toml` and preserves existing sample inputs. For an
older profile, `python3 -B setup.py init --upgrade-profile` appends missing defaults.
`sync` copies tools to `~/.claude/ba-ai-os/` and nine skills to `~/.claude/skills/`,
protecting manual edits and private skills. `sync --rollback` restores the prior snapshot.

Doctor checks managed files, enabled packs and skill tool availability. A skill
falls back to Markdown when `office-docs` or `spec-validators` is disabled, clearly
labeling unexecuted exports/checks. See [sync details](core/README.md).

### Convert before reading

```sh
python3 -B packs/tools/office-docs/office_docs.py to-md input.docx
python3 -B packs/tools/office-docs/office_docs.py to-md backlog.xlsx --stdlib-only --max-rows 200
```

The JSON receipt points to `.ba-os/converted/<stem>-<sha8>.md`. Read that file to
save tokens. Matching SHA-256 and options reuse the cache. Native stdlib formats
are DOCX, XLSX, PPTX, HTML, CSV, TSV and JSON; full audits require the complete data.

[Microsoft MarkItDown](https://github.com/microsoft/markitdown) is an optional MIT
converter, detected when installed separately. The non-Admin install command is:

```sh
pip install --user "markitdown[pdf,docx,xlsx,pptx]"
```

Native formats fall back to stdlib when MarkItDown is unavailable or fails. PDF
can also try an existing `pdftotext`; extended formats need an appropriate converter.
The Read guard is opt-in; see [office-docs setup and raw-source exceptions](packs/tools/office-docs/README.md).

### Examples and maintenance

[HomeCare Booking](sample-project/README.md) covers all nine skills without a
tracker token. [Ten BA pitfalls](docs/ba-ai-pitfalls.md) illustrate common failures.

Python CLIs process files locally. Claude Code prompts still use cloud inference;
provide only data you may share. Setup leaves personal CLAUDE.md files alone.
A project can import `@~/.claude/ba-ai-os/safety-floor.md` in its own CLAUDE.md.

Original code and skills use [MIT](LICENSE), with no bundled third-party skills.
See the [maintainer guide](docs/maintenance/README.en.md), [eval guide](evals/README.md)
and [optional component notices](THIRD_PARTY_NOTICES.md).
