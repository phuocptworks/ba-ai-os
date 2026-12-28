**English** | [Tiếng Việt](README.md)

# Maintaining ba-ai-os

This guide records the contracts that source changes must preserve. New users
can start with the [README](../../README.md) and [sample walkthrough](../../sample-project/README.md).

### Sync and tools

`CORE_SKILLS` in `core/engine.py` owns the ten-skill list. Sync manages those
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

Routing has 82 dev and 68 held-out prompts. The harness derives distributions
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


### Local memory 2.0 maintenance

The runtime bundles one 3.16 MB MIT embedding model and requires only Python
stdlib. Rebuild it with `scripts/build_memory_model.py --source CACHE`; numpy
is a maintenance-only dependency. Rebuilding twice must produce SHA-256
`7f15753c4a309f2077fbeb15801cb26d6aa6d6ba9773d90269aa256e8b9818d0`.
Use `scripts/measure_memory.py --source CACHE --lab LAB` for both tokenizer
rules, BA top-3, XQuAD and the 1,000-fact timing/size budget. It reads no golden
or full evaluation directories. The allowlist third-party exception is limited
to `packs/tools/local-memory/memory_model.bin` and the three files in
`ui/vendor/`; the pack remains original/MIT. When upgrading a graph library,
update `NOTICES.txt`, the SHA-256 and version in THIRD_PARTY_NOTICES, then
regenerate the allowlist. The view server is `memory_ui.py`, covered by
`tests.test_memory_ui`.
See the pack README and THIRD_PARTY_NOTICES for thresholds and license checks.
Sync prunes runtime backups to the latest five after success and always keeps
the current state pointer; symlinks and unfamiliar names remain untouched.

The 24-query BA set in `lab/t.py` lowered the threshold from 0.43 to 0.25;
it is a tuning set, not an independent score. The final BA result is 18/24.
With the sentence rule, XQuAD top-3 is 95.75% / 77.50% / 94.25% at threshold=0
and 95.75% / 76.75% / 94.25% at the default threshold (vi / en / unaccented).
The word rule scores 95.75% / 76.75% / 94.25% at zero and
95.75% / 76.25% / 94.25% at default. Both use 400 questions with seed 3;
XQuAD helped select the tokenizer and is not an independent final holdout.

Only **15/42 = 35.71%** of authored unanswerable queries return empty, below
the 70% target. The set has 14 accented, 14 unaccented and 14 English queries
against the 24 BA facts. The threshold stays at 0.25 to retain BA recall;
false candidates, especially in Vietnamese, remain a known tradeoff. Treat
search results as candidates and verify their content and sources.

Indexing 1,000 facts takes 1.4057 s; five warm-index CLI searches including
startup take 0.2421–0.2742 s. The index is 827,392 bytes; the model is
3,163,062 bytes. Stores of 1, 2, 5 and 10 facts have accented/unaccented tests,
including missing FTS5 and missing-model coverage. A fact covering at least 60%
of meaningful query words survives the minimum-score filter. Context uses one
compact escaped JSON line per fact, omitting unknown/empty metadata; overhead
is at most 120 characters with a short source. Actual Windows/macOS runs are
not verified; file-lock, encoding and permission failures are simulated.

When verifying with a temporary Git index/object directory, keep those variables
for the source inventory. Synthetic Git repositories in tests remove index,
object and alternate-object variables and replace the environment completely
when inspecting their own history, so they do not share source objects.


T-010 remeasurement: the top hit is marked weak for **6/24 answerable questions** and **9/42 unanswerable questions**; empty results are not weak hits. The label requires score <0.43 and meaningful-word coverage <60%; the 0.25 threshold stays unchanged. `--json` is machine-readable: search/list/add keep arrays, context returns a `notice` and `items` object. Verify the sources of all returned data.

On Windows, an in-place edit preserving both mtime and size may evade the cache because st_ctime_ns can be creation time; run `reindex` after such edits.
