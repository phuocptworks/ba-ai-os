**English** | [Tiếng Việt](README.md)

# ba-ai-os v1.0

License: MIT · Python 3.11+ · Windows 10/11 and Linux.
The v1.0 core uses the Python standard library only and ships **0 third-party skills or bundled dependencies**.

### Scope

- **Gate 0 (Clean-Room & Provenance):** Deny-by-default SHA-256 manifest (`allowlist.toml`), full working-tree and Git-history leak scanner (`scripts/clean_room_scan.py`), commit author/committer email enforcement, and a `pre-push` gate.
- **Core & Skills (P1 + P2):** Five original MIT BA Core Skills, the BA Safety Floor, copy-based sync with SHA-256 verification and backup/rollback, manifest canary checks (`doctor`), three default tool packs, a synthetic HomeCare sample project, 10 synthetic BA AI pitfalls, and reproducible Routing & Spec-Lock evaluation harnesses.

| Default Pack | Capability | Output |
| --- | --- | --- |
| `local-memory` | Living project memory inside `./.ba-os/` | `STATUS.md`, `facts.md`, `decisions/ADR-NNN.md` |
| `test-data-factory` | Realistic `vi_VN` seed data verified with SQLite `PRAGMA foreign_keys = ON` | `.sql`, UTF-8 BOM `.csv`, `.json` |
| `csv-json-tracker` | Read-only issue tracking & backlog audit with explicit coverage invariants | Semantic Contract v1 envelope |

### Five BA Core Skills & HomeCare Sample

| Skill | Primary Output |
| --- | --- |
| `ba-requirement-spec` | Structured spec, user stories, measurable AC, Open Questions; Spec-Lock prose polish |
| `ba-work-item-intake` | Single normalized Work Item preview and approval-gated payload (`observations-first`) |
| `ba-backlog-audit` | Per-ID defect & coverage audit via Semantic Contract v1 (report-only) |
| `ba-verify-and-demo` | Traceable Testcase/RTM matrix and FK-verified SQL / UTF-8 BOM CSV / JSON demo data |
| `ba-weekly-status` | Concise executive weekly status report and `./.ba-os/` memory updates |

Walk through all five skills in 10 minutes with [sample-project/README.md](sample-project/README.md), and review common failure modes in [docs/ba-ai-pitfalls.md](docs/ba-ai-pitfalls.md). Core sync ownership and rollback details live in [core/README.md](core/README.md); evaluation datasets and gates live in [evals/README.md](evals/README.md).

### Quickstart

Run from the repository root (use `python3` on Linux, or `py -3` on Windows if `python3` invokes the Microsoft Store stub):

```sh
python check_env.py
python setup.py init --defaults
python setup.py sync --dry-run
python setup.py sync
python setup.py doctor
```

- `init` creates `local/profile.toml` while preserving the tracked `sample-project/` fixtures. Use `--repo DIR` to select a source checkout and `--home DIR` (or `BA_AI_OS_HOME`) to target an isolated `HOME`.
- `sync` copies packs into `.claude/ba-ai-os/` and the five core skills into `.claude/skills/`, merges only the `ba_ai_os_managed` key inside `.claude/settings.json`, and preserves all unrelated user keys and user-owned skills.
- User-edited managed files are skipped unless `--force` is passed (core skills skip atomically as a whole; collisions with pre-existing unmanaged skills are always refused). If `.claude/skills` is a symlink, skill installation is skipped safely.
- `sync --rollback` restores the snapshot taken before the last modifying sync (refusing to wipe post-sync edits to managed skills). `doctor` checks the managed manifest only and ignores unrelated skills in `.claude/skills/`.

### Runtime & Write Safety

- Runtime adapters record bindings in metadata and install pack files without silently injecting global hooks, MCP servers, or modifying your personal `~/.claude/CLAUDE.md`. To activate the Safety Floor in a project, import `@~/.claude/ba-ai-os/safety-floor.md` from the project's `CLAUDE.md` (see `sample-project/CLAUDE.md`).
- The default adapter declares `supports_hooks: false`, so packs requiring a write guard automatically downgrade fail-closed to read-only.

### Environment & Data Privacy

- **Local installation requires no external tracker, Node.js, Rust, pip, or Admin rights.** Python 3.11+ and Claude Code must be provisioned through IT-approved channels. `check_env.py` is strictly read-only and prints remediation steps (plus an IT request template). `faker` is an optional enhancement; `test-data-factory` works offline with stdlib `vi_VN` generation.
- **Claude Code cloud inference sends prompts to Anthropic.** Local installation does not change that inference boundary. Only include data approved for sharing in prompts; the stdlib tools in this repository do not make network calls.

### Testing, Evals & Clean-Room Verification

```sh
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

After modifying source files, run `git add .`, regenerate `allowlist.toml` with `python scripts/allowlist_tool.py --generate`, and stage `allowlist.toml` before committing. External clean-room denylists can be passed via `--denylist FILE` or `CLEANROOM_DENYLIST_FILE`.

Original code is licensed under the [MIT License](LICENSE); third-party provenance policy is documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
