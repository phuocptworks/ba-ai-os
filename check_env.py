# SPDX-License-Identifier: MIT
"""Preflight chỉ đọc; không cài package hoặc tạo thư mục cấu hình."""
import sys
sys.dont_write_bytecode = True

import argparse
import importlib.util
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


CONFIG_ROOTS = {'claude-code': ('.claude',), 'antigravity': ('.gemini',), 'codex': ('.codex', '.agents')}


def cli_version(name):
    cli = shutil.which(name)
    if not cli:
        return None
    try:
        result = subprocess.run([cli, '--version'], capture_output=True, text=True, timeout=15)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def claude_version():
    return cli_version('claude')


def agy_version():
    return cli_version('agy')


def codex_version():
    return cli_version('codex')


def office_toolkit_ready(home):
    """Skill của toolkit đã cài; link hỏng được tính là chưa cài."""
    return any((home / base / 'agent-office-toolkit' / 'SKILL.md').is_file()
               for base in ('.claude/skills', '.gemini/config/skills', '.agents/skills'))


def writable(path):
    while not path.exists() and path != path.parent:
        path = path.parent
    return path.is_dir() and os.access(path, os.W_OK)


def check_environment(home=None, runtime='claude-code'):
    home = Path(home or os.environ.get('BA_AI_OS_HOME') or Path.home()).resolve()
    system = platform.system()
    python_ok = sys.version_info >= (3, 11)
    version = claude_version()
    quote = (lambda s: '"' + s.replace('"', '""') + '"') if system == 'Windows' else shlex.quote
    command = f'python check_env.py --home {quote(str(home))}'
    checks = [
        {'name': 'python', 'ok': python_ok, 'optional': False,
         'message': 'Python >= 3.11' if python_ok else 'Cần Python >= 3.11',
         'fix': 'winget install -e --id Python.Python.3.11' if system == 'Windows' else 'python3.11 --version'},
        {'name': 'claude', 'ok': bool(version), 'optional': runtime != 'claude-code',
         'message': 'Claude Code: ' + (version or 'chưa có hoặc bị chặn'), 'fix': '$env:Path = \"$env:USERPROFILE\\.local\\bin;$env:Path\"; claude --version' if system == 'Windows' else 'export PATH=\"$HOME/.local/bin:$PATH\"; claude --version'},
        {'name': 'os', 'ok': system in {'Windows', 'Linux'}, 'optional': False,
         'message': 'Hệ điều hành: ' + system, 'fix': 'python check_env.py --json'},
        {'name': 'agy', 'ok': bool(shutil.which('agy')), 'optional': True,
         'message': 'Antigravity CLI (agy): ' + (agy_version() or 'chưa có hoặc chưa đọc được phiên bản'),
         'fix': 'agy --version'},
        {'name': 'codex', 'ok': bool(shutil.which('codex')), 'optional': True,
         'message': 'Codex CLI (codex): ' + (codex_version() or 'chưa có hoặc chưa đọc được phiên bản'),
         'fix': 'codex --version'},
        {'name': 'config_write', 'ok': all(writable(home / x) for x in (*CONFIG_ROOTS[runtime], '.ai-os')), 'optional': False,
         'message': 'Quyền ghi thư mục cấu hình', 'fix': command},
        {'name': 'markitdown', 'ok': bool(shutil.which('markitdown')) or importlib.util.find_spec('markitdown') is not None, 'optional': True,
         'message': 'MarkItDown tùy chọn; thiếu vẫn chuyển OOXML/HTML/CSV/JSON bằng stdlib',
         'fix': 'pip install --user "markitdown[pdf,docx,xlsx,pptx]"'},
        {'name': 'agent-office-toolkit', 'ok': office_toolkit_ready(home), 'optional': True,
         'message': 'Agent Office Toolkit tùy chọn; thiếu vẫn đọc/ghi Office bằng stdlib',
         'fix': 'https://github.com/phuocptworks/agent-office-toolkit#install'},
        {'name': 'faker', 'ok': importlib.util.find_spec('faker') is not None, 'optional': True,
         'message': 'Faker tùy chọn; thiếu vẫn dùng bộ sinh vi_VN stdlib', 'fix': 'python packs/tools/test-data-factory/factory.py --help'},
    ]
    ticket = ('Đề nghị IT cấp Python 3.11+ và Claude Code qua kênh phần mềm được duyệt; '
              'kiểm tra proxy/chính sách cho claude --version và kết nối Anthropic. '
              'Không yêu cầu quyền Admin cho ba-ai-os.') if not python_ok or (runtime == 'claude-code' and not version) else ''
    return {'ok': all(c['ok'] or c['optional'] for c in checks), 'checks': checks, 'it_ticket': ticket}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--home')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args()
    try:
        result = check_environment(args.home)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            for item in result['checks']:
                print(('OK' if item['ok'] else 'TÙY CHỌN' if item['optional'] else 'LỖI') + ': ' + item['message'])
                if not item['ok']:
                    print('Khắc phục: ' + item['fix'])
            if result['it_ticket']:
                print('Mẫu yêu cầu IT: ' + result['it_ticket'])
        return 0 if result['ok'] else 1
    except Exception as exc:
        if args.verbose:
            raise
        print('LỖI kiểm tra môi trường: ' + str(exc))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
