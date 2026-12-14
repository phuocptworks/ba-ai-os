**English** | [Tiếng Việt](README.md)

# Maintainer Guide for `ba-ai-os` (Upstream MIT)

This guide is for maintainers of the open-source `ba-ai-os` core. New users only need [README.en.md](../../README.en.md) and [sample-project/README.md](../../sample-project/README.md).

---

### 1. Sync Ownership, Guards, and Rollback

- `sync` copies tools into `.claude/ba-ai-os/` and the exact five `CORE_SKILLS` into `.claude/skills/`, merging only the `ba_ai_os_managed` key inside `.claude/settings.json`.
- Manually edited files are protected (core skills skip atomically unless `--force` is passed; collisions with unmanaged skills are always refused). `sync --rollback` restores the prior snapshot.
- The default adapter sets `supports_hooks: false`, downgrading write-guarded packs fail-closed to read-only. See [core/README.md](../../core/README.md) for details.

### 2. Tests, Evals, and Clean-Room Gates

```sh
python -m unittest discover -s tests -v
python evals/routing_eval.py --offline-check
python evals/spec_lock.py --self-check
python scripts/clean_room_scan.py --commits
python scripts/allowlist_tool.py --verify
python scripts/install_git_hooks.py
```

- After changing source files, run `git add .`, regenerate `allowlist.toml` with `python scripts/allowlist_tool.py --generate`, and stage `allowlist.toml` before committing.
- External denylists can be passed via `--denylist FILE` or `CLEANROOM_DENYLIST_FILE`. See [evals/README.md](../../evals/README.md) for routing evals and Spec-Lock details.
- Original code uses the [MIT License](../../LICENSE); third-party provenance policy lives in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).
