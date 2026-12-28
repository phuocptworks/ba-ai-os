**English** | [Tiếng Việt](configuration.md)

# Runtimes and personal configuration

Version `1.2.0` defaults to `claude-code`. During initialization, select
`antigravity`, `codex`, `both` (Claude Code and Antigravity) or `all` (all three); `--runtime` on `sync`, `doctor`, and `rollback` overrides the profile
for that invocation. The profile also accepts `runtimes = ["claude-code", "codex"]`.

```sh
python3 -B setup.py init --runtime all
python3 -B setup.py sync --runtime all --dry-run
python3 -B setup.py sync --runtime all
python3 -B setup.py doctor --runtime all
python3 -B setup.py rollback --runtime antigravity
```

| Scope | Claude Code | Antigravity | Codex |
|---|---|---|---|
| Tools and Safety Floor | `~/.claude/ba-ai-os/` | `~/.gemini/ba-ai-os/` | `~/.codex/ba-ai-os/` |
| Skills | `~/.claude/skills/` | `~/.gemini/config/skills/` | `~/.agents/skills/` |
| Settings | `~/.claude/settings.json` | `~/.gemini/ba-ai-os/settings.json` | `~/.codex/ba-ai-os/settings.json` |
| State | `~/.ai-os/managed-state.json` | `~/.ai-os/managed-state-antigravity.json` | `~/.ai-os/managed-state-codex.json` |
| Backups | `~/.ai-os/backups/` | `~/.ai-os/backups-antigravity/` | `~/.ai-os/backups-codex/` |

Each runtime syncs and rolls back independently. An existing `both` profile does not add
Codex by itself. The engine preserves `CLAUDE.md`, `GEMINI.md`, `AGENTS.md`,
`~/.codex/config.toml`, `~/.codex/hooks.json`, and unmanaged personal skills. For Antigravity, add
`@~/.gemini/ba-ai-os/safety-floor.md` to your personal instructions if needed. The
Antigravity and Codex adapters declare no hook support, so packs requiring write guards become read-only.
The `agy` and `codex` CLI checks are optional and do not fail preflight on Claude-only machines.

Codex reads personal skills from `~/.agents/skills/`, even with a custom `CODEX_HOME`. Since
0.176, Codex CLI gives the model only skill names by default, without descriptions. If Codex
does not pick the right skill, call it with `$skill-name` (for example `$ba-backlog-audit`),
or add this to `~/.codex/config.toml` yourself:

```toml
[features]
omit_skill_descriptions = false
```

The gitignored `local/` folder holds personal additions. Put each pack in
`local/packs/<name>/` with `pack.json` and an adapter for each selected runtime;
put each skill in `local/skills/<name>/SKILL.md`. Select them in the profile:

```toml
runtime = "all"
sync_mode = "copy"
enabled_packs = ["local-memory", "test-data-factory", "csv-json-tracker", "office-docs", "spec-validators", "control-panel"]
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

See also [how the engine installs, keeps and restores files](../core/README.md) (Vietnamese).
