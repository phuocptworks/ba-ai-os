# SPDX-License-Identifier: MIT
"""Kiểm kê mặc định từ chối; self-hash của manifest dùng giá trị 0 thay thế."""
import argparse
import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {'.git', '.agents', '.codex', '.aws', '__pycache__', '.venv', '.pytest_cache', 'local', '.ba-os'}

# Hai gói JavaScript gộp nhiều thư viện; dompurify được dùng theo lựa chọn Apache-2.0.
BUNDLE_LICENSE = 'MIT AND ISC AND BSD-3-Clause AND Apache-2.0'
UI_VENDOR = 'packs/tools/local-memory/ui/vendor/'
THIRD_PARTY = {'packs/tools/local-memory/memory_model.bin': 'MIT',
               **{UI_VENDOR + name: BUNDLE_LICENSE for name in ('force-graph.min.js', '3d-force-graph.min.js', 'NOTICES.txt')}}

SAMPLE_FIXTURES = {'sample-project/.ba-os/STATUS.md', 'sample-project/.ba-os/facts.md',
                   'sample-project/.ba-os/decisions/ADR-001.md'}


def working_inventory(root):
    paths = []
    for p in root.rglob('*'):
        relative = p.relative_to(root)
        excluded = set(relative.parts) & EXCLUDED
        if relative.as_posix() in SAMPLE_FIXTURES:
            excluded.discard('.ba-os')
        if p.is_file() and not excluded and p.suffix != '.pyc' and not any(x.endswith('.egg-info') for x in p.parts):
            paths.append(relative.as_posix())
    return sorted(paths)


def inventory(root):
    result = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'], capture_output=True)
    if result.returncode == 0:
        return sorted(x for x in result.stdout.decode().split('\0') if x)
    return working_inventory(root)

def digest(path, data):
    if path == 'allowlist.toml':
        text = data.decode('utf-8')
        text = re.sub(r'(\[files\."allowlist\.toml"\]\nprovenance = "original"\nlicense = "MIT"\nsha256 = ")[a-f0-9]{64}',
                      lambda m: m[1] + '0' * 64, text)
        data = text.encode('utf-8')
    return hashlib.sha256(data).hexdigest()

def generate(root=ROOT):
    paths = sorted(set(inventory(root)) | {'allowlist.toml'})
    chunks = ['# SPDX-License-Identifier: MIT\n# Self-hash: thay sha256 của chính manifest bằng 64 số 0.\nschema_version = 1\n']
    for path in paths:
        if (root / path).is_symlink() or Path(path).is_absolute() or '..' in Path(path).parts:
            raise ValueError('Đường dẫn không hợp lệ: ' + path)
        value = '0' * 64 if path == 'allowlist.toml' else digest(path, (root / path).read_bytes())
        provenance = 'third-party' if path in THIRD_PARTY else 'original'
        license = THIRD_PARTY.get(path, 'MIT')
        chunks.append(f'\n[files.{json.dumps(path)}]\nprovenance = "{provenance}"\nlicense = "{license}"\nsha256 = "{value}"\n')
    data = ''.join(chunks)
    own = digest('allowlist.toml', data.encode())
    data = data.replace('sha256 = "' + '0' * 64 + '"', 'sha256 = "' + own + '"')
    (root / 'allowlist.toml').write_text(data, encoding='utf-8', newline='\n')
    return len(paths)

def verify(root=ROOT):
    manifest = tomllib.loads((root / 'allowlist.toml').read_text(encoding='utf-8'))
    entries = manifest['files']
    if set(entries) != set(inventory(root)):
        raise ValueError('Danh sách file không khớp allowlist; chạy --generate sau git add.')
    for name, record in entries.items():
        path = root / name
        if Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink():
            raise ValueError(f'Đường dẫn không hợp lệ: {name}')
        if record != {'provenance': 'third-party' if name in THIRD_PARTY else 'original', 'license': THIRD_PARTY.get(name, 'MIT'), 'sha256': digest(name, path.read_bytes())}:
            raise ValueError(f'Provenance hoặc SHA-256 không khớp: {name}')
    return len(entries)

def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--generate', action='store_true')
    group.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    try:
        count = generate() if args.generate else verify()
        print(f'OK: {count} file; allowlist ' + ('đã tạo.' if args.generate else 'khớp.'))
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f'LỖI: {exc}')
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
