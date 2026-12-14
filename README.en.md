**English** | [Tiếng Việt](README.md)

# ba-ai-os — Open-Source AI Operating System for IT BAs, POs & PMs

**`ba-ai-os`** is an open-source (MIT) harness of **five core BA skills**, a universal **BA Safety Floor**, and **three local verification tools** for **Claude Code** (Windows 10/11 & Linux), built specifically for **IT Business Analysts (BAs), Product Owners (POs), and Project Managers (PMs)**.

It addresses the four most common failure modes when BAs use AI: inventing business rules/SLAs on ambiguous requests, falsely reporting a backlog as clean when columns are missing or pages are truncated, softening acceptance criteria during prose edits, and generating repetitive demo data with broken foreign keys. The entire v1.0 core uses **Python 3.11+ standard library only** (**0 third-party skills, 0 Node.js, 0 Rust, 0 Docker, 0 Admin rights**).

---

### 1. What Is Inside `ba-ai-os`?

#### A. Universal Guardrails (`BA Safety Floor`)
- **No invented facts:** Never fabricate owners, deadlines, SLAs, severity, or root causes; flag missing details as `Open Questions`.
- **Separate Read/Plan from Write:** Require explicit human approval before any external state mutation.
- **Verify actual outputs** on disk/systems and clearly separate **Facts, Assumptions, and Recommendations**.
- **Spec-Lock during prose polish:** Never soften `MUST`/`SHALL`/`phải`/`không được` or alter numbers, operators, IDs, enums, or field names.

#### B. Five Core BA Skills (`core/skills/`, 100% Original MIT)

| Skill | What It Does | Primary Output |
|---|---|---|
| **`ba-requirement-spec`** | Turns raw/ambiguous requests into structured specifications | In/Out Scope, Actors, Business Rules, User Stories + measurable AC, Mermaid text, Open Questions; Spec-Lock prose polish |
| **`ba-work-item-intake`** | Converts bug reports or support notes into one clean ticket | Normalized Work Item (`observations-first`), backlog duplicate check, approval-gated payload |
| **`ba-backlog-audit`** | Audits backlogs for missing owners, missing AC, and staleness | Per-ID defect findings + explicit coverage status (report-only; missing columns report **Unassessable**) |
| **`ba-verify-and-demo`** | Produces Testcases/RTM and clean Desk Check/Demo datasets | Traceable Testcase/RTM + FK-verified `.sql`, UTF-8 BOM `.csv` *(Excel Windows ready)*, `.json` |
| **`ba-weekly-status`** | Compiles weekly reports and maintains living project memory | Concise executive report + `./.ba-os/` (`STATUS.md`, `facts.md`, `decisions/ADR-NNN.md`) updates |

#### C. Three Default Tool Packs (`packs/tools/`, Pure Python Stdlib)

| Tool Pack | Capability | Output |
|---|---|---|
| **`local-memory`** | Living project memory contained strictly inside `./.ba-os/` (blocks path traversal) | `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |
| **`test-data-factory`** | Offline realistic `vi_VN` seed data verified via SQLite `PRAGMA foreign_keys = ON` | `.sql`, UTF-8 BOM `.csv`, `.json` |
| **`csv-json-tracker`** | Reads, searches, and audits `.csv`/`.json` exports under Semantic Contract v1 (`--require`, `--as-of YYYY-MM-DD`) | Standard `status` / `audit_ready` / `unassessable_fields` envelope |

#### D. Ready-to-Run Practice Material (Zero API Tokens Required)
- **10-Minute Walkthrough ([sample-project/README.md](sample-project/README.md)):** Synthetic *HomeCare Booking* workspace with a raw request, bug report, backlog CSVs (with deliberate missing-column/owner traps), and `schema.sql`.
- **10 IT BA AI Pitfalls ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** Ten synthetic failure cases showing how each safeguard prevents real BA mistakes.

---

### 2. Quickstart

Run from the repository root (use `python3` on Linux, or `py -3` on Windows if `python3` opens the Microsoft Store stub):

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

- `init` creates `local/profile.toml` while preserving the tracked `sample-project/` fixtures. Pass `--repo DIR` or `--home DIR` (`BA_AI_OS_HOME`) for isolated setups.
- `sync` installs packs into `.claude/ba-ai-os/` and the 5 skills into `.claude/skills/`, merges only the `ba_ai_os_managed` key inside `.claude/settings.json`, and preserves all personal skills and unrelated settings. User-edited managed files are protected (core skills skip atomically unless `--force` is passed; collisions with unmanaged skills are always refused). `sync --rollback` restores the prior snapshot.
- `doctor` runs manifest canary checks while ignoring unrelated user skills. Details in [core/README.md](core/README.md).

---

### 3. Environment, Privacy & Verification

- **Local installation needs no external tracker, Node.js, pip, or Admin rights.** Python >= 3.11 and Claude Code must be provisioned via IT-approved channels; `check_env.py` is read-only and prints an IT request template if prerequisites are missing.
- **Claude Code sends prompts to Anthropic cloud.** Local installation does not change that inference boundary — only include approved data in prompts.
- **Never modifies your personal `~/.claude/CLAUDE.md`:** Activate the Safety Floor per project via `@~/.claude/ba-ai-os/safety-floor.md` (see `sample-project/CLAUDE.md`). The default adapter declares `supports_hooks: false` (fail-closed read-only).

```sh
# Run offline tests, evaluation self-checks, and clean-room gates
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

See [evals/README.md](evals/README.md) for the `dev`/`held_out` routing evaluation and Spec-Lock harness. Original code is licensed under the [MIT License](LICENSE); third-party provenance policy lives in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
