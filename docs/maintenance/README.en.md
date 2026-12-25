**English** | [Tiếng Việt](README.md)

# Maintaining ba-ai-os

This guide records the contracts that source changes must preserve. New users
can start with the [README](../../README.en.md) and [sample walkthrough](../../sample-project/README.md).

### Sync and tools

`CORE_SKILLS` in `core/engine.py` owns the nine-skill list. Sync manages those
folders, selected personal skills and enabled packs, merging only `ba_ai_os_managed` in settings.json.
Manual edits, collisions and symlinks are protected; rollback verifies hashes first.

`SKILL_PACKS` lists workflow tool needs. Doctor checks missing enabled packs and
reports deliberate pack disabling with a Markdown fallback. Adapter hook support
is pack-specific; write-guarded packs become read-only without hook support.

The office-docs Convert-Before-Read hook is adapter metadata, not an automatic
top-level settings change. See [hook setup and conversion contracts](../../packs/tools/office-docs/README.md).
`.ba-os/converted/` is a local cache and stays out of Git and the allowlist.

### Runtime and provenance

The default runtime uses Python 3.11+ stdlib only. MarkItDown is detected on PATH
or as a module, invoked without a shell and limited to 60 seconds; it is not
vendored. `check_env.py` treats it as optional and provides a non-Admin install hint.
Agent Office Toolkit needs Rust and Node.js, so it stays a separate install: this kit
only checks whether its skill is present and never calls or vendors its code.

Keep new source and skills original MIT and add SPDX headers to new Python files.
Do not add Office/PDF/ZIP binaries, private paths, credentials or organization data.
Create binary fixtures in TemporaryDirectory and inspect actual output.

### Verification

```sh
python3 -B -m unittest discover -s tests -v
python3 -B evals/routing_eval.py --offline-check
python3 -B evals/spec_lock.py --self-check
python3 -B scripts/clean_room_scan.py
python3 -B scripts/allowlist_tool.py --verify
```

Routing has 72 dev and 60 held-out prompts. The harness derives distributions
from CORE_SKILLS, requiring at least 6/5 positives per skill for dev/held_out and
negative examples. Gates need at least 2 repeats, ≥90% overall, ≥80% per skill,
≤10% negative false positives and zero INVALID. Pilots cannot pass. Offline/mock
results validate the harness; see [live eval](../../evals/README.md) for model measurements.

### Allowlist without changing the real index

The helper reads tracked paths from the selected Git index. A Worker can include
new files through a temporary index without committing or accessing remotes:

```sh
task_index=$(mktemp)
rm "$task_index"
task_objects=$(mktemp -d)
export GIT_INDEX_FILE="$task_index"
export GIT_OBJECT_DIRECTORY="$task_objects"
export GIT_ALTERNATE_OBJECT_DIRECTORIES="$(git rev-parse --absolute-git-dir)/objects"
git read-tree HEAD
git add -A -- .
python3 -B scripts/allowlist_tool.py --generate
git add -- allowlist.toml
python3 -B scripts/allowlist_tool.py --verify
python3 -B -m unittest discover -s tests -v
rm "$task_index"
unset GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
rm -r "$task_objects"
```

Keep the same index/object environment for license tests so inventory includes
new files. The temporary object directory lets git add work with a read-only .git/.
Pass a private external denylist with `--denylist FILE` or `CLEANROOM_DENYLIST_FILE`.
See [notices](../../THIRD_PARTY_NOTICES.md) and the [MIT license](../../LICENSE).

### Antigravity, Codex and personal overlays

Version `1.2.0` retains the Claude Code layout and adds explicit `RUNTIME_LAYOUTS`
for Antigravity: `.gemini/ba-ai-os/`, `.gemini/config/skills/`, settings at
`.gemini/ba-ai-os/settings.json`, state at `.ai-os/managed-state-antigravity.json`,
and backups at `.ai-os/backups-antigravity/`. Codex uses
`.codex/ba-ai-os/`, `.agents/skills/`, state at `.ai-os/managed-state-codex.json` and
backups at `.ai-os/backups-codex/`. `--runtime claude-code|antigravity|codex|both|all`
works on `init`, `sync`, `doctor`, and `rollback`; `sync --rollback` remains supported.
Profiles accept `runtime` or `runtimes`; upgrades preserve selection, overlays, and comments.

A runtime's state and snapshots must only contain targets in its own layout.
With `both` (Claude Code and Antigravity) or `all` (all three), each runtime completes or recovers independently; any failed runtime
makes the command fail. Legacy Claude `1.0.0`/`1.1.0` states remain readable and
support rollback. Never edit `CLAUDE.md`, `GEMINI.md`, `AGENTS.md`, or Codex's `config.toml` and `hooks.json`; print
the Antigravity Safety Floor inclusion path. Installed core Markdown uses the
selected tool path without changing source routing descriptions.

Keep all five `adapters/antigravity.json` and five `adapters/codex.json` files at exact
`ADAPTER_KEYS`, with the matching runtime name, `supports_hooks: false`, empty MCP/hooks, and empty rule
snippets. Packs with `requires_write_guard: true` become read-only; tools without
that guard requirement remain available. The `agy` and `codex` CLIs are optional in preflight.

The gitignored `local/` tree stays out of the allowlist. `local_packs` load from
`local/packs/<name>/` and install into the separate `local-packs/` namespace;
`local_skills` load from `local/skills/<name>/SKILL.md` and install under the
runtime's skill root. Reject traversal, symlinks, and core skill name collisions.
Only personal packs use `allow_local=True`: any nonempty license and provenance
`original`, `local`, `internal`, or `third-party`. Repository packs in `packs/tools/`
must still be MIT/original with the same exact schema and fail-closed write guards.

Check `managed_local_skills`, SHA-256 ownership, and `post_hashes` when changing
the engine. Unmanaged skills survive collisions even under `--force`; rollback
restores prior ownership when an overlay was deselected. See the [engine contract](../../core/README.md)
and [runtime/overlay tests](../../tests/test_multiruntime_and_overlay.py).
