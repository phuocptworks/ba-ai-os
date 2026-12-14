# SPDX-License-Identifier: MIT
"""Hook opt-in: hướng Read tài liệu sang Markdown cache trước."""
import sys
sys.dont_write_bytecode = True
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

import json
import shlex
from pathlib import Path

BLOCKED = {'.pdf', '.docx', '.doc', '.xlsx', '.xls', '.xlsb', '.pptx', '.ppt',
           '.html', '.htm', '.epub', '.rtf', '.odt', '.msg'}


def decision(event):
    if not isinstance(event, dict) or event.get('tool_name') != 'Read':
        return None
    tool_input = event.get('tool_input')
    path = tool_input.get('file_path') if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or Path(path).suffix.lower() not in BLOCKED:
        return None
    command_path = shlex.quote(path)
    reason = ('Convert-Before-Read tiết kiệm token: chạy python3 -B '
              '~/.claude/ba-ai-os/packs/office-docs/office_docs.py to-md ' + command_path +
              ' trước, rồi Read file .md được trả về dưới ./.ba-os/converted/. '
              'Chỉ bỏ qua hook khi người dùng yêu cầu rõ raw binary/HTML source; '
              'hook không tự suy ra ngoại lệ từ nội dung file.')
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse',
            'permissionDecision': 'deny', 'permissionDecisionReason': reason}}


def main():
    try:
        result = decision(json.load(sys.stdin))
    except (ValueError, OSError):
        print('Hook input không hợp lệ; cần JSON Claude Code.', file=sys.stderr)
        return 1
    if result:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
