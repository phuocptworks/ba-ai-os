**English** | [Tiếng Việt](README.md)

# ba-ai-os (v1.0, MIT)

`ba-ai-os` is an open-source harness for **Claude Code** (Windows 10/11 and Linux). It bundles **5 core BA skills**, the **BA Safety Floor** rules, and **3 local Python tools** for IT BAs, POs, and PMs.

Four problems show up constantly when BAs rely on AI: invented SLAs on vague requests, false "clean backlog" reports when columns are missing or pages are truncated, softened acceptance criteria after prose edits, and dummy demo data with broken foreign keys. The v1.0 core uses **Python 3.11+ standard library only** (no third-party skills, no Node.js, Rust, Docker, or Admin rights).

---

### 1. What Is Included?

#### A. Base Rules (`BA Safety Floor`)
- **No invented details:** Leave missing owners, deadlines, SLAs, severity, or root causes in `Open Questions` instead of guessing.
- **Separate Read/Plan from Write:** Require explicit human approval before changing external state.
- **Verify actual files and outputs** after acting, and separate **Facts, Assumptions, and Recommendations**.
- **Spec-Lock during edits:** Keep `MUST`, `SHALL`, `phải`, `không được`, numbers, operators, IDs, enums, and field names untouched when polishing prose.

#### B. Five Core BA Skills (`core/skills/`, 100% Original MIT)

| Skill | When to Use It | Primary Output |
|---|---|---|
| **`ba-requirement-spec`** | You need to turn a rough request into a structured spec | In/Out Scope, Actors, Business Rules, User Stories + measurable AC, Mermaid text, Open Questions; Spec-Lock prose polish |
| **`ba-work-item-intake`** | You have a bug report or support note and need one ticket | Work Item draft (`observations-first`), duplicate check, approval-gated payload |
| **`ba-backlog-audit`** | You want to check a backlog for missing owners, missing AC, or stale items | Per-ID findings and coverage status (report-only; missing columns report **Unassessable**) |
| **`ba-verify-and-demo`** | You need Testcases/RTM and clean data for Desk Check or Demo | Traceable Testcase/RTM plus FK-verified `.sql`, UTF-8 BOM `.csv` *(Windows Excel ready)*, and `.json` |
| **`ba-weekly-status`** | You need a weekly update and durable project notes | Concise weekly report plus `./.ba-os/` (`STATUS.md`, `facts.md`, `decisions/ADR-NNN.md`) updates |

#### C. Three Local Tool Packs (`packs/tools/`, Python Stdlib Only)

| Tool | What It Does | Output |
|---|---|---|
| **`local-memory`** | Keeps project notes strictly inside `./.ba-os/` (blocks path traversal) | `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |
| **`test-data-factory`** | Generates offline `vi_VN` sample data and validates foreign keys with SQLite `PRAGMA foreign_keys = ON` | `.sql`, UTF-8 BOM `.csv`, `.json` |
| **`csv-json-tracker`** | Reads, searches, and audits `.csv`/`.json` exports under Semantic Contract v1 (`--require`, `--as-of YYYY-MM-DD`) | Standard `status` / `audit_ready` / `unassessable_fields` envelope |

#### D. Sample Project & Pitfalls (No API Token Needed)
- **10-Minute Walkthrough ([sample-project/README.md](sample-project/README.md)):** Synthetic *HomeCare Booking* project with a raw request, bug report, backlog CSVs (including deliberate missing-column and owner traps), and `schema.sql`.
- **10 BA AI Pitfalls ([docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md)):** Ten synthetic failure cases showing which check prevents each mistake.

---

### 2. Quickstart

Run from the repository root (use `python3` on Linux, or `py -3` on Windows if `python3` opens the Microsoft Store):

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

- `init` writes `local/profile.toml` while leaving `sample-project/` intact. Pass `--repo DIR` or `--home DIR` (`BA_AI_OS_HOME`) for isolated setups.
- `sync` copies tools to `.claude/ba-ai-os/` and 5 skills to `.claude/skills/`, merges only the `ba_ai_os_managed` key in `.claude/settings.json`, and leaves personal skills and other settings alone. Edited files are skipped (core skills skip as a whole unless `--force` is passed; collisions with unmanaged skills are always refused). `sync --rollback` restores the prior snapshot.
- `doctor` checks the managed manifest and ignores unrelated user skills. See [core/README.md](core/README.md) for details.

---

### 3. Environment, Privacy, and Verification

- **Local setup needs no external tracker, Node.js, pip, or Admin rights.** Install Python >= 3.11 and Claude Code via IT-approved channels; `check_env.py` is read-only and prints an IT request template if anything is missing.
- **Claude Code sends prompts to Anthropic cloud.** Local setup does not change that boundary, so only paste data approved for sharing.
- **Never touches your personal `~/.claude/CLAUDE.md`:** Turn on the Safety Floor per project with `@~/.claude/ba-ai-os/safety-floor.md` inside the project's `CLAUDE.md` (see `sample-project/CLAUDE.md`). The default adapter sets `supports_hooks: false` (fail-closed read-only).

```sh
# Offline tests, eval self-checks, and clean-room gates
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

See [evals/README.md](evals/README.md) for the `dev`/`held_out` routing eval and Spec-Lock harness. Original code uses the [MIT License](LICENSE); third-party policy lives in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
