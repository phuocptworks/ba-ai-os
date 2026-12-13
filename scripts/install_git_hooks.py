# SPDX-License-Identifier: MIT
import subprocess
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    hook = root / '.githooks/pre-push'
    hook.chmod(hook.stat().st_mode | 0o111)
    result = subprocess.run(['git', '-C', str(root), 'config', '--local', 'core.hooksPath', '.githooks'])
    if result.returncode:
        print('LỖI: không cấu hình được Git hooks; cần .git có quyền ghi.')
    else:
        print('OK: core.hooksPath = .githooks')
    return result.returncode

if __name__ == '__main__':
    raise SystemExit(main())
