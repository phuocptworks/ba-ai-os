[English](configuration.en.md) | **Tiếng Việt**

# Runtime và cấu hình cá nhân

Phiên bản `1.2.0` dùng `claude-code` mặc định. Khi tạo profile, chọn
`antigravity`, `codex`, `both` (Claude Code và Antigravity) hoặc `all` (cả ba); `--runtime` trên `sync`, `doctor`, `rollback` ghi đè lựa chọn cho lần chạy đó.
Có thể dùng `runtimes = ["claude-code", "codex"]` trong `local/profile.toml`.

```sh
python3 -B setup.py init --runtime all
python3 -B setup.py sync --runtime all --dry-run
python3 -B setup.py sync --runtime all
python3 -B setup.py doctor --runtime all
python3 -B setup.py rollback --runtime antigravity
```

| Phạm vi | Claude Code | Antigravity | Codex |
|---|---|---|---|
| Công cụ và Safety Floor | `~/.claude/ba-ai-os/` | `~/.gemini/ba-ai-os/` | `~/.codex/ba-ai-os/` |
| Skills | `~/.claude/skills/` | `~/.gemini/config/skills/` | `~/.agents/skills/` |
| Settings | `~/.claude/settings.json` | `~/.gemini/ba-ai-os/settings.json` | `~/.codex/ba-ai-os/settings.json` |
| State | `~/.ai-os/managed-state.json` | `~/.ai-os/managed-state-antigravity.json` | `~/.ai-os/managed-state-codex.json` |
| Backup | `~/.ai-os/backups/` | `~/.ai-os/backups-antigravity/` | `~/.ai-os/backups-codex/` |

Mỗi runtime sync và rollback độc lập. Profile `both` có từ trước không tự cài thêm Codex.
Engine giữ nguyên `CLAUDE.md`, `GEMINI.md`, `AGENTS.md`, `~/.codex/config.toml`, `~/.codex/hooks.json` và mọi skill cá nhân chưa được quản lý. Với Antigravity, thêm
`@~/.gemini/ba-ai-os/safety-floor.md` vào hướng dẫn cá nhân nếu cần. Adapter Antigravity
và Codex không khai báo hook support nên pack cần write guard được hạ xuống chỉ đọc.

Codex đọc skill cá nhân ở `~/.agents/skills/`, kể cả khi đặt `CODEX_HOME` khác. Từ bản 0.176, Codex CLI
mặc định chỉ đưa tên skill cho model, không kèm mô tả. Nếu Codex không tự chọn đúng skill, gọi thẳng
bằng `$tên-skill` (ví dụ `$ba-backlog-audit`), hoặc tự thêm vào `~/.codex/config.toml`:

```toml
[features]
omit_skill_descriptions = false
```

Thư mục `local/` được gitignore. Đặt pack riêng trong `local/packs/<name>/` với
`pack.json` và adapter cho từng runtime đã chọn, hoặc skill riêng trong
`local/skills/<name>/SKILL.md`, rồi khai báo trong profile:

```toml
runtime = "all"
sync_mode = "copy"
enabled_packs = ["local-memory", "test-data-factory", "csv-json-tracker", "office-docs", "spec-validators", "control-panel"]
local_packs = ["personal-tools"]
local_skills = ["personal-notes"]
```

Pack riêng được cài vào `<base_dir>/local-packs/<name>/`, tách khỏi pack mặc định.
Chỉ overlay cá nhân được dùng license khác MIT và provenance `original`, `local`,
`internal`, `third-party`; schema và write guard vẫn được kiểm tra. Tên không được
chứa `/`, `\`, `..`, skill không được trùng `CORE_SKILLS`, và symlink bị từ chối.
Skill riêng có cùng kiểm tra SHA-256, collision và rollback như core skill, kể cả
khi dùng `--force`. `init --upgrade-profile` giữ runtime, overlay và comment.

Xem thêm [cách engine cài, giữ và khôi phục file](../core/README.md).
