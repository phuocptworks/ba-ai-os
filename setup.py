# SPDX-License-Identifier: MIT
"""Entry point của ba-ai-os; không cần cài package."""
import sys
sys.dont_write_bytecode = True
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8')

from core.engine import main

if __name__ == '__main__':
    raise SystemExit(main())
