# SPDX-License-Identifier: MIT
"""Đọc lịch sử agent hiện tại của chính người dùng để tìm việc lặp lại.

Script lọc câu người dùng gõ và đếm ngày theo giờ địa phương; mô hình chỉ gom ID.
Không lưu nội dung chat ngoài thư mục tạm của từng lần quét.
"""
import argparse
import fnmatch
import hashlib
import heapq
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DAYS = 30
THRESHOLD = 3
LATER_DAYS = 30
TEXT_LIMIT = 280
# Vượt trần thì rút ngắn từng câu theo các bậc này trước, sau đó mới bỏ câu.
TEXT_STEPS = (TEXT_LIMIT, 200, 140, 100)
OUTPUT_LIMIT = 200 * 1024
SAMPLE_LIMIT = 30 * 1024
EARLIER_TURNS = 12
EARLIER_SHARE = 12 * 1024
LATER_TURNS = 30
TOPIC_GAP = timedelta(hours=4)
PROMPT_CLIP = 8000
TURN_CLIP = 4000
SCAN_PREFIX = 'ba-habit-scan-'
SCAN_TTL = 24 * 60 * 60
RUNTIMES = ('claude-code', 'codex', 'antigravity')
AGENT_NAMES = {'claude-code': 'Claude Code', 'codex': 'Codex', 'antigravity': 'Antigravity'}
AGENT_ENV = {'claude-code': ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT'),
             'codex': ('CODEX_THREAD_ID', 'CODEX_INTERNAL_ORIGINATOR_OVERRIDE'),
             'antigravity': ('ANTIGRAVITY_CONVERSATION_ID', 'GEMINI_HOME')}
NOTICE = ('Khi bạn đồng ý, các câu bạn gõ (đã che bí mật, cắt ngắn) và sau đó vài đoạn hội thoại mẫu '
          'sẽ được gửi tới nhà cung cấp mô hình của agent đang chạy.')

# Loại bản ghi không phải hội thoại đã biết. Loại lạ làm file bị báo unrecognised.
OTHER_TYPES = {'summary', 'system', 'file-history-snapshot', 'file-history-delta', 'queue-operation',
               'attachment', 'progress', 'custom-title', 'ai-title', 'last-prompt', 'permission-mode',
               'mode', 'agent-name', 'agent-setting', 'agent-color', 'tag', 'pr-link', 'worktree-state'}
NOT_TYPED_PREFIXES = ('<command-', '<local-command-', '<task-notification>', 'Caveat:',
                      '[Request interrupted', 'Stop hook', 'Base directory for this skill',
                      'This session is being continued', '# AGENTS.md instructions', '<environment_context>',
                      '<permissions instructions>', '<INSTRUCTIONS>', '<turn_aborted>', '<context_summary>', '<summary>',
                      'The following is a summary', 'A different language model',
                      'You are a coding agent', 'You are Codex')
DISPATCH_MARKS = ('──── From', 'AG_ROLE')
BASH_PREFIXES = ('<bash-input', '<bash-stdout', '<bash-stderr')
RELAY_PREFIXES = ('You are working inside Orca', 'Background from the session', 'Task from the session',
                  'Conversation context carrie')
# Danh sách đóng, so cả câu đã chuẩn hóa. Chỉ loại khỏi "extract"; "samples" vẫn giữ.
ACKNOWLEDGEMENTS = frozenset({
    'ok', 'oke', 'okie', 'okay', 'ok em', 'ok anh', 'ok nhé', 'ok em nhé', 'oke em', 'yes', 'đồng ý',
    'được', 'được rồi', 'duyệt', 'làm đi', 'làm đi em', 'tiếp đi', 'tiếp đi em', 'tiếp tục',
    'tiếp tục đi', 'continue', 'handoff'})
PASTED = re.compile(r'<pasted_content\b[^>]*>(.*?)(?:</pasted_content\b[^>]*>|\Z)', re.S)
REMINDER = re.compile(r'<system-reminder>.*?</system-reminder>', re.S)
SKILL_NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')

# Lookbehind ở đầu mẫu giữ thời gian tuyến tính trên đoạn dán rất dài.
REDACTIONS = (
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)', re.S), '[KEY]'),
    (re.compile(r'(?<![a-zA-Z0-9+.\-])([a-zA-Z][a-zA-Z0-9+.\-]*://)[^/\s:@]+:[^/\s@]+@'), r'\1[SECRET]@'),
    (re.compile(r'(?<![a-zA-Z0-9+.\-])([a-zA-Z][a-zA-Z0-9+.\-]*://[^\s?#"\'<>]*)[?#][^\s"\'<>)\]]+'), r'\1?[QUERY]'),
    (re.compile(r'(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+'), '[EMAIL]'),
    (re.compile(r'\b(?:sk-|ghp_|gho_|ghs_|github_pat_|glpat-|xox[abprs]-|AKIA|AIza|ya29\.)[A-Za-z0-9_\-.]{8,}'), '[SECRET]'),
    (re.compile(r'\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]*'), '[SECRET]'),
    (re.compile(r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}'), r'\1 [SECRET]'),
    (re.compile(r'(?i)((?:password|passwd|pwd|secret|token|api[_\- ]?key|mật khẩu|mat khau)[\w\-]{0,30}["\']?'
                r'\s*(?:[:=]|là)\s*["\']?)[^\s"\',;]+'), r'\1[SECRET]'),
    (re.compile(r'(?<![\w.\-])(?:\+\d{1,3}[ .\-]?(?:\(\d{1,4}\)[ .\-]?)?\d(?:[ .\-]?\d){6,11}'
                r'|0\d(?:[ .\-]?\d){7,9}|\(\d{3}\)[ .\-]?\d{3}[ .\-]?\d{4}|\d{3}[.\-]\d{3}[.\-]\d{4})(?![\w])'), '[PHONE]'),
)
LONG_TOKEN = re.compile(r'(?<![A-Za-z0-9_+=\-])(?=[A-Za-z0-9_+=\-]*\d)(?=[A-Za-z0-9_+=\-]*[A-Za-z])'
                        r'[A-Za-z0-9_+=\-]{32,}')
USER_DIRS = (re.compile(r'(?<![\w.])/(?:home|Users)/[^/\s"\'`]+'),
             re.compile(r'[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s"\'`]+'))


class HabitError(Exception):
    """Lỗi có thông báo tiếng Việt cho người dùng."""


# ---------- tiện ích ----------

def redact(text, long_tokens=True):
    text = text.encode('utf-8', 'replace').decode('utf-8')
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    if long_tokens:
        text = LONG_TOKEN.sub('[TOKEN]', text)
    for pattern in USER_DIRS:
        text = pattern.sub('~', text)
    return text


def clip(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + '…'


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def render(result):
    """JSON mỗi phần tử danh sách một dòng để agent đọc từng đoạn."""
    fields = []
    for key, value in result.items():
        if isinstance(value, list) and value:
            fields.append(dump(key) + ':[\n' + ',\n'.join(dump(v) for v in value) + '\n]')
        else:
            fields.append(dump(key) + ':' + dump(value))
    return '{' + ',\n'.join(fields) + '}'


def is_link(path):
    """Symlink, hoặc junction trên Windows."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) in {0xA000000C, 0xA0000003}


def refuse_links(boundary, target):
    current = target
    while current != boundary and current != current.parent:
        if is_link(current):
            raise HabitError(f'Không ghi hoặc xóa qua symlink: {current}')
        current = current.parent


def write_private(path, text):
    """Ghi nguyên tử, quyền 0600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + path.name + '.' + secrets.token_hex(4))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
        stream.write(text)
    os.replace(temporary, path)


def normalise_text(text):
    return unicodedata.normalize('NFC', ' '.join(text.split())).casefold()


def is_acknowledgement(text):
    return normalise_text(text).strip(' .!,…~:;') in ACKNOWLEDGEMENTS


def unwrap(text, words_first=False):
    """Bỏ thẻ <pasted_content>; words_first đưa lời của người dùng lên trước phần dán."""
    if '<pasted_content' not in text:
        return text
    if not words_first:
        return PASTED.sub(lambda m: '\n' + m[1].strip() + '\n', text).strip()
    parts = [PASTED.sub(' ', text), *PASTED.findall(text)]
    return '\n'.join(p.strip() for p in parts if p.strip())


def normalise_name(name):
    value = unicodedata.normalize('NFC', redact(name)).casefold()
    return re.sub(r'[\W_]+', '-', value).strip('-')[:80]


def today():
    return datetime.now().astimezone().date()


def choose_agent(agent, script=None):
    """Vị trí cài là thẩm quyền; biến môi trường chỉ kiểm tra chéo."""
    parts = Path(script or __file__).resolve().parts
    installed = None
    for folder, runtime in (('.claude', 'claude-code'), ('.codex', 'codex'), ('.gemini', 'antigravity')):
        if any(parts[i:i + 3] == (folder, 'ba-ai-os', 'packs') for i in range(len(parts) - 2)):
            installed = runtime
    if installed and agent and agent != installed:
        raise HabitError('--agent mâu thuẫn với vị trí cài ' + AGENT_NAMES[installed] + '.')
    agent = installed or agent
    if not agent:
        raise HabitError('Chạy từ repository cần --agent claude-code|codex|antigravity.')
    detected = {r for r, keys in AGENT_ENV.items() if any(os.environ.get(k) for k in keys)}
    if detected and agent not in detected:
        raise HabitError('Biến môi trường của agent đang chạy không khớp ' + AGENT_NAMES[agent] + '.')
    # GEMINI_HOME có thể là cấu hình thường trực, không chứng minh phiên lồng nhau.
    foreign = {r for r, keys in AGENT_ENV.items() if r != agent
               and any(os.environ.get(k) for k in keys if k != 'GEMINI_HOME')}
    if foreign:
        raise HabitError('Phát hiện một agent được khởi chạy bên trong agent khác. '
                         'Hãy chạy yêu cầu trong phiên trực tiếp của ' + AGENT_NAMES[agent] + '.')
    return agent


class Context:
    def __init__(self, home, agent='claude-code'):
        self.agent = agent
        self.name = AGENT_NAMES[agent]
        self.home = Path(home or Path.home()).resolve()
        def config(variable, fallback):
            override = os.environ.get(variable) if home is None else None
            return Path(override).resolve() if override else self.home / fallback
        self.claude = config('CLAUDE_CONFIG_DIR', '.claude')
        self.codex = config('CODEX_HOME', '.codex')
        self.gemini = config('GEMINI_HOME', '.gemini')
        self.projects = self.claude / 'projects'
        self.history_roots = [self.projects]
        if agent == 'codex':
            self.history_roots = [self.codex / 'sessions', self.codex / 'archived_sessions']
        elif agent == 'antigravity':
            self.history_roots = [self.home / '.gemini' / n / 'brain'
                                  for n in ('antigravity', 'antigravity-cli', 'antigravity-ide')]
            if home is None and os.environ.get('GEMINI_HOME'):
                self.history_roots.insert(0, self.gemini / 'brain')
            bases = [self.home / '.config/orca']
            if home is None:
                if os.environ.get('ORCA_USER_DATA_PATH'):
                    bases.append(Path(os.environ['ORCA_USER_DATA_PATH']))
                if os.environ.get('APPDATA'):
                    bases.append(Path(os.environ['APPDATA']) / 'orca')
            for base in bases:
                sessions = base / 'agy-sessions'
                if sessions.is_dir():
                    self.history_roots.extend(p / 'brain' for p in sorted(sessions.iterdir()) if p.is_dir())
        self.state_base = self.home / '.ai-os' / 'habit-to-skill'
        self.state_dir = self.state_base / agent
        self.state_file = self.state_dir / 'state.json'
        self.user_skills = self.home / '.ai-os' / 'user-skills'


# ---------- trạng thái ----------

def load_state(context):
    refuse_links(context.home, context.state_file)
    legacy = context.state_base / 'state.json'
    if context.agent == 'claude-code' and not context.state_file.exists() and legacy.exists():
        refuse_links(context.home, legacy)
        try:
            state = json.loads(legacy.read_text(encoding='utf-8'))
            if state.get('schema') != 1 or not isinstance(state.get('decisions', {}), dict):
                raise ValueError
        except (ValueError, AttributeError):
            raise HabitError('state.json hỏng; chạy "consent off --purge" rồi bật lại.') from None
        save_state(context, state)
        legacy.unlink()
    if not context.state_file.exists():
        return {'schema': 2, 'agent': context.agent, 'consent': False, 'decisions': {}}
    try:
        state = json.loads(context.state_file.read_text(encoding='utf-8'))
        if not isinstance(state, dict) or not isinstance(state.get('decisions', {}), dict) \
                or state.get('agent') != context.agent:
            raise ValueError
    except ValueError:
        raise HabitError('state.json hỏng; chạy "consent off --purge" rồi bật lại.') from None
    state.setdefault('decisions', {})
    return state


def save_state(context, state):
    state.update(schema=2, agent=context.agent)
    refuse_links(context.home, context.state_file)
    write_private(context.state_file, dump(state) + '\n')
    os.chmod(context.state_file, 0o600)


def require_consent(context):
    state = load_state(context)
    if state.get('consent') is not True:
        raise HabitError(f'Chưa có đồng ý đọc lịch sử {context.name}. Chạy "preview", hỏi người dùng, rồi "consent on".')
    return state


def suppressed_list(state):
    result = []
    for name, record in sorted(state['decisions'].items()):
        answer, when = record.get('answer'), record.get('date', '')
        if answer == 'never' or answer == 'later' and (today() - date.fromisoformat(when)).days < LATER_DAYS:
            result.append({'name': name, 'answer': answer, 'date': when})
    return result


# ---------- đọc lịch sử ----------

def read_records(path):
    """Trả (danh sách (số dòng, object), số dòng hỏng, số dòng không trống)."""
    with open(path, 'rb') as stream:
        lines = stream.read().decode('utf-8', errors='replace').split('\n')
    records, bad, total = [], 0, 0
    for number, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            # Dòng cuối chưa có ký tự xuống dòng là phiên đang ghi dở.
            if number != len(lines) - 1:
                bad += 1
                total += 1
            continue
        total += 1
        if isinstance(value, dict):
            records.append((number, value))
        else:
            bad += 1
    return records, bad, total


def timestamp(record):
    value = record.get('timestamp')
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone()
    except (ValueError, OverflowError, OSError):
        return None


def content_of(record):
    message = record.get('message')
    content = message.get('content') if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{'type': 'text', 'text': content}]
    if isinstance(content, list) and all(isinstance(b, dict) and isinstance(b.get('type'), str) for b in content):
        return content
    return None


def classify(records, bad, total):
    good, users, unknown, assistants = 0, 0, 0, 0
    for _, record in records:
        kind = record.get('type')
        if kind in ('user', 'assistant'):
            users += kind == 'user'
            if content_of(record) is None or timestamp(record) is None:
                bad += 1
            else:
                good += 1
                assistants += kind == 'assistant'
        elif not isinstance(kind, str) or kind not in OTHER_TYPES:
            unknown += 1
    if not total:
        return 'empty'
    if bad > good or not good and (bad or unknown) or assistants and unknown and not users:
        return 'unrecognised'
    return 'readable' if good else 'empty'


def text_of(blocks):
    return '\n'.join(b['text'] for b in blocks if b['type'] == 'text' and isinstance(b.get('text'), str))


def typed_text(record):
    """Trả (câu người dùng gõ, None) hoặc (None, lý do loại)."""
    if record.get('_skip'):
        return None, record['_skip']
    for key in ('isMeta', 'isSidechain', 'isCompactSummary'):
        if record.get(key):
            return None, key
    if record.get('entrypoint') == 'sdk-cli':
        return None, 'sdk-cli'
    origin = record.get('origin')
    if origin:
        kind = origin.get('kind') if isinstance(origin, dict) else origin
        if kind not in (None, 'human'):
            return None, 'origin'
    blocks = content_of(record)
    if blocks is None:
        return None, 'shape'
    if any(b['type'] == 'tool_result' for b in blocks):
        return None, 'tool_result'
    text = REMINDER.sub('', text_of(blocks)).strip()
    if not text:
        return None, 'no_text'
    if text.startswith(NOT_TYPED_PREFIXES):
        return None, 'generated'
    if text.startswith(BASH_PREFIXES):
        return None, 'bash_io'
    if text.startswith(RELAY_PREFIXES):
        return None, 'session_relay'
    if 'side-sessions-event' in text:
        return None, 'side_sessions_event'
    if any(mark in text for mark in DISPATCH_MARKS) or 'task packet' in text.casefold():
        return None, 'dispatch'
    return text, None


def project_label(record):
    cwd = record.get('cwd')
    if not isinstance(cwd, str) or not cwd.strip('\\/'):
        return 'unknown'
    return clip(redact(re.split(r'[\\/]+', cwd.rstrip('\\/'))[-1]), 60)


def excluded(patterns, cwd, slug):
    targets = [v.replace('\\', '/').casefold() for v in (cwd, slug) if isinstance(v, str) and v]
    for pattern in patterns:
        wanted = pattern.replace('\\', '/').casefold()
        for target in targets:
            if any(c in wanted for c in '*?['):
                if fnmatch.fnmatchcase(target, wanted) or fnmatch.fnmatchcase(target, '*' + wanted + '*'):
                    return True
            elif wanted and wanted in target:
                return True
    return False


def claude_history_files(context, since):
    """File JSONL cấp phiên còn có thể chứa nội dung trong cửa sổ, cũ trước."""
    cutoff = datetime.combine(since - timedelta(days=1), datetime.min.time()).timestamp()
    found, errors = [], []
    if not context.projects.is_dir():
        return found, errors
    for folder in sorted(context.projects.iterdir()):
        try:
            if not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if path.suffix == '.jsonl' and path.is_file():
                    modified = path.stat().st_mtime
                    if modified >= cutoff:
                        found.append((modified, path))
        except OSError:
            errors.append(folder)
    return [p for _, p in sorted(found, key=lambda item: (item[0], str(item[1])))], errors


def history_files(context, since):
    if context.agent == 'claude-code':
        return claude_history_files(context, since)
    cutoff = datetime.combine(since - timedelta(days=1), datetime.min.time()).timestamp()
    found, errors, conversations = [], [], {}
    for root in context.history_roots:
        if not root.is_dir():
            continue
        try:
            paths = root.rglob('*.jsonl') if context.agent == 'codex' else root.glob('*/.system_generated/logs/transcript*.jsonl')
            for path in paths:
                if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                    continue
                if context.agent == 'antigravity':
                    if path.name not in ('transcript.jsonl', 'transcript_full.jsonl'):
                        continue
                    full = path.with_name('transcript_full.jsonl')
                    if path.name == 'transcript.jsonl' and full.is_file():
                        continue
                modified = path.stat().st_mtime
                if modified < cutoff:
                    continue
                if context.agent == 'antigravity':
                    key = path.parents[2].name
                    rank = (path.name == 'transcript_full.jsonl', modified)
                    if key not in conversations or rank > conversations[key][0]:
                        conversations[key] = (rank, path)
                else:
                    found.append((modified, path))
        except OSError:
            errors.append(root)
    found.extend((rank[1], path) for rank, path in conversations.values())
    return [p for _, p in sorted(found, key=lambda item: (item[0], str(item[1])))], errors


def path_arguments(value):
    """Lấy đường dẫn từ mọi đối số tool, kể cả chuỗi lệnh và JSON lồng nhau."""
    if isinstance(value, dict):
        paths = []
        for key, argument in value.items():
            if isinstance(argument, str) and argument and any(
                    word in key.casefold() for word in ('path', 'file', 'directory', 'folder', 'cwd')):
                paths.append(argument)
            paths.extend(path_arguments(argument))
        return paths
    if isinstance(value, list):
        return [p for v in value for p in path_arguments(v)]
    if not isinstance(value, str):
        return []
    # Giữ cả đường dẫn có dấu cách khi đối số là một đường dẫn hoàn chỉnh.
    complete = [value] if re.match(r'^(?:[A-Za-z]:[\\/]|/|\.\.?[\\/]|~[\\/])', value) else []
    # Gồm đường dẫn tuyệt đối, tương đối và tên file có phần mở rộng.
    return complete + re.findall(r"(?:[A-Za-z]:[\\/]|/|\.\.?[\\/]|~[\\/])[^\s\"'<>|;]+|[\w.-]+(?:[\\/][\w. -]+)+|[\w.-]+\.[A-Za-z][\w.-]*", value)


def normal_record(record, role, text, blocks=(), **extra):
    if not isinstance(text, str):
        return {'type': '__unknown__'}
    return dict(type=role, timestamp=record.get('timestamp', record.get('created_at')),
                message={'content': ([{'type': 'text', 'text': text}] if text else []) + list(blocks)}, **extra)


def read_history(context, path):
    """Đọc một lần rồi chuẩn hóa về bản ghi dùng chung với Claude Code."""
    records, bad, total = read_records(path)
    if context.agent == 'claude-code':
        return records, bad, total
    converted = []
    if context.agent == 'antigravity':
        for line, r in records:
            kind = r.get('type')
            text = r.get('content', '')
            if kind == 'USER_INPUT':
                match = re.search(r'<USER_REQUEST\b[^>]*>(.*?)</USER_REQUEST>', text, re.S) if isinstance(text, str) else None
                if match:
                    text = match[1].strip()
                elif isinstance(text, str):
                    text = re.sub(r'<([A-Z_]+)\b[^>]*>.*?</\1>', '', text, flags=re.S).strip()
                item = normal_record(r, 'user', text)
                item['_incomplete'] = bool(r.get('truncated_fields'))
            elif kind == 'PLANNER_RESPONSE':
                blocks = []
                paths = []
                tools = r.get('tool_calls', [])
                if not isinstance(tools, list) or not all(isinstance(t, dict) for t in tools):
                    converted.append((line, {'type': '__unknown__'}))
                    continue
                for tool in tools:
                    args = tool.get('args', {})
                    paths.extend(path_arguments(args))
                    if tool.get('name') in ('write_file', 'edit_file') and isinstance(args, dict) and isinstance(args.get('Path'), str):
                        blocks.append({'type': 'tool_use', 'name': 'Write', 'input': {'file_path': args['Path']}})
                item = normal_record(r, 'assistant', text, blocks)
                item['_paths'] = paths
            elif kind in ('SYSTEM_MESSAGE', 'GENERIC', 'CHECKPOINT'):
                item = {'type': 'system'}
                if kind in ('SYSTEM_MESSAGE', 'CHECKPOINT'):
                    item = normal_record(r, 'user', '', _skip='compaction' if kind == 'CHECKPOINT' else 'system')
            else:
                item = {'type': '__unknown__'}
            converted.append((line, item))
        return converted, bad, total
    meta = next((r['payload'] for _, r in records if r.get('type') == 'session_meta'
                 and isinstance(r.get('payload'), dict)), {})
    source = meta.get('source')
    skip = ('subagent' if (isinstance(source, dict) and 'subagent' in source) or source == 'subagent' or meta.get('parent_thread_id')
            else 'codex_exec' if source in ('exec', 'codex_exec') or meta.get('originator') == 'codex_exec' else None)
    cwd = meta.get('cwd')
    # Một yêu cầu có thể được ghi ở response_item và event_msg. Ghép theo số lần xuất hiện,
    # giữ nguyên hai câu giống nhau do người dùng thực sự gửi hai lần.
    response_texts = Counter()
    for _, r in records:
        payload = r.get('payload', {})
        if not isinstance(payload, dict):
            continue
        if r.get('type') == 'response_item' and payload.get('type') == 'message' and payload.get('role') == 'user':
            content = payload.get('content')
            if isinstance(content, list):
                response_texts['\n'.join(b['text'] for b in content
                                         if isinstance(b, dict) and isinstance(b.get('text'), str))] += 1
    for line, r in records:
        kind, payload = r.get('type'), r.get('payload', {})
        if not isinstance(payload, dict):
            converted.append((line, {'type': '__unknown__'}))
            continue
        if kind == 'turn_context':
            cwd = payload.get('cwd', cwd)
        item = {'type': 'system'}
        if kind == 'response_item' and payload.get('type') == 'message':
            role = payload.get('role')
            content = payload.get('content')
            if not isinstance(content, list) or not all(isinstance(b, dict) for b in content):
                converted.append((line, {'type': '__unknown__'}))
                continue
            text = '\n'.join(b['text'] for b in content if isinstance(b.get('text'), str))
            if role in ('user', 'assistant'):
                item = normal_record(r, role, text, cwd=cwd)
                if role == 'user' and skip:
                    item['_skip'] = skip
            elif role in ('developer', 'system'):
                item = normal_record(r, 'user', '', _skip='instructions', cwd=cwd)
            else:
                item = {'type': '__unknown__'}
        elif kind == 'event_msg' and payload.get('type') == 'user_message':
            text = payload.get('message', '')
            if isinstance(text, str) and response_texts[text]:
                response_texts[text] -= 1
                item = normal_record(r, 'user', '', _skip='duplicate_record', cwd=cwd)
            else:
                item = normal_record(r, 'user', text, cwd=cwd)
                if skip:
                    item['_skip'] = skip
        elif kind == 'response_item' and payload.get('type') == 'agent_message':
            # Nội dung chuyển từ agent/tool có thể chép lời người dùng, không phải lượt gõ mới.
            item = normal_record(r, 'user', '', _skip='agent_message', cwd=cwd)
        elif kind == 'compacted' or kind == 'event_msg' and payload.get('type') in ('compaction', 'context_compacted') \
                or kind == 'response_item' and payload.get('type') == 'compaction':
            item = normal_record(r, 'user', '', _skip='compaction', cwd=cwd)
        elif kind == 'response_item' and payload.get('type') in ('function_call', 'custom_tool_call'):
            name = payload.get('name', '')
            raw = payload.get('arguments', payload.get('input', ''))
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                args = {}
            paths = []
            if isinstance(args, dict) and name in ('write_file', 'edit_file', 'Write', 'Edit'):
                value = args.get('file_path', args.get('path', args.get('Path')))
                if isinstance(value, str):
                    paths.append(value)
            if name == 'apply_patch' and isinstance(raw, str):
                paths += re.findall(r'^\*\*\* (?:Add|Update|Delete) File: (.+)$', raw, re.M)
            blocks = [{'type': 'tool_use', 'name': 'Write', 'input': {'file_path': p}} for p in paths]
            item = normal_record(r, 'assistant', '', blocks, cwd=cwd)
        elif kind == 'response_item' and payload.get('type') not in (
                'reasoning', 'function_call_output', 'custom_tool_call_output', 'web_search_call',
                'local_shell_call', 'image_generation_call', 'ghost_snapshot',
                'additional_tools', 'configuration_update'):
            item = {'type': '__unknown__'}
        elif kind not in ('session_meta', 'turn_context', 'event_msg', 'response_item',
                           'token_usage_record', 'world_state', 'inter_agent_communication_metadata'):
            item = {'type': '__unknown__'}
        if skip:
            item['isSidechain'] = True if item.get('type') == 'assistant' else False
        converted.append((line, item))
    return converted, bad, total


def excluded_conversation(context, records, patterns):
    if context.agent != 'antigravity' or not patterns:
        return None
    paths = [p for _, r in records for p in r.get('_paths', [])]
    if not paths:
        return 'excluded_no_path'
    return 'excluded_file' if any(excluded(patterns, p, '') for p in paths) else None


def scan_history(context, days, patterns):
    if not 1 <= days <= 365:
        raise HabitError('--days phải từ 1 đến 365.')
    until = today()
    since = until - timedelta(days=days - 1)
    files, errors = history_files(context, since)
    counts = Counter(readable=0, empty=0, unrecognised=0)
    groups, reasons, seen, prompts = {}, Counter(), set(), []
    unreadable, used = len(errors), 0
    for path in files:
        try:
            records, bad, total = read_history(context, path)
        except OSError:
            unreadable += 1
            continue
        slug = path.parent.name if context.agent == 'claude-code' else ''
        cwd = next((r['cwd'] for _, r in records if isinstance(r.get('cwd'), str)), None)
        exclusion = excluded_conversation(context, records, patterns)
        if exclusion or excluded(patterns, cwd, slug):
            reasons[exclusion or 'excluded_file'] += 1
            continue
        used += 1
        status = classify(records, bad, total)
        if context.agent != 'claude-code' and any(r.get('type') == '__unknown__' for _, r in records):
            status = 'unrecognised'
        counts[status] += 1
        label = next((project_label(r) for _, r in records if isinstance(r.get('cwd'), str)), 'unknown')
        groups.setdefault(label, {'readable': 0, 'empty': 0, 'unrecognised': 0})[status] += 1
        for line, record in records:
            if record.get('type') != 'user':
                continue
            moment = timestamp(record)
            if moment is None or not since <= moment.date() <= until:
                continue
            if excluded(patterns, record.get('cwd'), slug):
                reasons['excluded_project'] += 1
                continue
            if record.get('_incomplete'):
                reasons['possibly_incomplete'] += 1
            text, reason = typed_text(record)
            if text is not None:
                text = unwrap(text, words_first=True)
                reason = None if text else 'no_text'
            if reason:
                reasons[reason] += 1
                continue
            uuid = record.get('uuid') if isinstance(record.get('uuid'), str) else None
            if uuid:
                if uuid in seen:
                    continue
                seen.add(uuid)
            if is_acknowledgement(text):
                reasons['acknowledgement'] += 1
                continue
            digest = hashlib.sha256(normalise_text(text).encode('utf-8', 'replace')).digest()
            prompts.append({'moment': moment, 'file': str(path), 'line': line, 'uuid': uuid, 'digest': digest,
                            'date': moment.date().isoformat(), 'time': moment.strftime('%H:%M'),
                            'session': (path.stem[:8] if context.agent == 'claude-code' else
                                        hashlib.sha256(str(path).encode('utf-8', 'replace')).hexdigest()[:8]),
                            'project': ' '.join(project_label(record).split()),
                            'text': clip(' '.join(redact(text).split()), TEXT_LIMIT)})
    prompts.sort(key=lambda p: (p['moment'], p['file'], p['line']))
    repeated, unique = set(), []
    for prompt in prompts:
        key = (prompt['date'], prompt.pop('digest'))
        if key in repeated:
            reasons['duplicate_same_day'] += 1
            continue
        repeated.add(key)
        unique.append(prompt)
    prompts = unique
    health = dict(counts, unreadable=unreadable, excluded_records=dict(sorted(reasons.items())),
                  groups=dict(sorted(groups.items())), warnings=[])
    if not any(p.is_dir() for p in context.history_roots):
        health['warnings'].append(f'Không thấy thư mục lịch sử {context.name}.')
    if context.agent == 'antigravity':
        health['warnings'].append('Antigravity không phân biệt được người gõ với dispatcher; chỉ lọc theo văn bản. '
                                  'Dự án là unknown; --exclude xét đường dẫn trong đối số tool và bỏ hội thoại không có đường dẫn.')
        if reasons['possibly_incomplete']:
            health['warnings'].append('Bản transcript dự phòng có câu bị cắt, có thể không đầy đủ.')
    if counts['unrecognised'] or unreadable:
        health['warnings'].append('Có file không đọc được hoặc lạ định dạng; kết quả có thể thiếu, '
                                  'không kết luận là không có việc lặp lại.')
    if used and not prompts:
        health['warnings'].append('Không thấy câu người dùng gõ trong cửa sổ; kiểm tra định dạng lịch sử.')
    return {'since': since, 'until': until, 'files': used, 'unreadable': unreadable,
            'prompts': prompts, 'health': health}


def header_of(prompt):
    return f"## {prompt['date']} {prompt['session']} {prompt['project']}"


def line_of(identifier, prompt, limit):
    return f"{identifier} {prompt['time']} {clip(prompt['text'], limit)}"


def encoded_size(line):
    """Byte của một dòng khi nằm trong chuỗi JSON, gồm cả ký tự xuống dòng đã escape."""
    return len(dump(line).encode('utf-8'))


def fit_prompts(prompts, budget):
    """Trả (câu giữ lại, giới hạn chữ, số câu bỏ).

    Rút ngắn chữ trước. Nếu ở bậc thấp nhất vẫn vượt, bỏ câu cũ nhất của ngày đông nhất và luôn
    chừa lại ít nhất một câu cho mỗi ngày.
    """
    headers = Counter(header_of(p) for p in prompts)
    for limit in TEXT_STEPS:
        sizes = [encoded_size(line_of('p00000', p, limit)) for p in prompts]
        total = sum(sizes) + sum(encoded_size(h) for h in headers)
        if total <= budget:
            return prompts, limit, 0
    days = {}
    for index, prompt in enumerate(prompts):
        days.setdefault(prompt['date'], []).append(index)
    heap = [(-len(indexes), day, indexes[::-1]) for day, indexes in days.items() if len(indexes) > 1]
    heapq.heapify(heap)
    dropped = set()
    while total > budget and heap:
        _, day, indexes = heapq.heappop(heap)
        index = indexes.pop()
        dropped.add(index)
        total -= sizes[index]
        header = header_of(prompts[index])
        headers[header] -= 1
        if not headers[header]:
            total -= encoded_size(header)
        if len(indexes) > 1:
            heapq.heappush(heap, (-len(indexes), day, indexes))
    return [p for i, p in enumerate(prompts) if i not in dropped], limit, len(dropped)


def compose(prompts, limit):
    """Trả (văn bản nhóm theo ngày, phiên, dự án; {ID: câu}). ID tăng theo thời gian."""
    groups, identified = {}, {}
    for number, prompt in enumerate(prompts, 1):
        identifier = f'p{number:05d}'
        identified[identifier] = prompt
        groups.setdefault(header_of(prompt), []).append(line_of(identifier, prompt, limit))
    return '\n'.join('\n'.join([header, *lines]) for header, lines in groups.items()), identified


def list_budget(suppressed, health):
    """Số byte còn lại cho danh sách câu sau phần metadata của "extract"."""
    frame = {'scan_id': '0' * 16, 'work_dir': str(scan_directory('0' * 16)), 'prompts': '',
             'prompt_count': 999999, 'text_limit': TEXT_LIMIT, 'truncated': 999999,
             'suppressed': suppressed, 'health': health}
    return OUTPUT_LIMIT - len(render(frame).encode('utf-8')) - 256


# ---------- thư mục tạm của một lần quét ----------

def temp_root():
    return Path(tempfile.gettempdir())


def owned_directory(path):
    if is_link(path) or not path.is_dir():
        return False
    return not hasattr(os, 'getuid') or path.stat().st_uid == os.getuid()


def scan_directory(scan_id):
    if not re.fullmatch(r'[0-9a-f]{16}', scan_id or ''):
        raise HabitError('Scan ID không hợp lệ.')
    return temp_root() / (SCAN_PREFIX + scan_id)


def load_scan(context, scan_id):
    directory = scan_directory(scan_id)
    if not owned_directory(directory) or is_link(directory / 'map.json') or not (directory / 'map.json').is_file():
        raise HabitError('Không tìm thấy lần quét này; chạy "extract" lại.')
    data = json.loads((directory / 'map.json').read_text(encoding='utf-8'))
    if data.get('agent', 'claude-code') != context.agent:
        raise HabitError(f'Lần quét này không thuộc {context.name}.')
    if data.get('home') != str(context.home):
        raise HabitError('Lần quét này thuộc home khác.')
    return directory, data


def remove_scans(match):
    removed = 0
    for directory in temp_root().glob(SCAN_PREFIX + '*'):
        try:
            if owned_directory(directory) and match(directory):
                shutil.rmtree(directory)
                removed += 1
        except OSError:
            continue
    return removed


def stale(directory):
    return time.time() - directory.stat().st_mtime > SCAN_TTL


def belongs_to(context):
    def match(directory):
        try:
            data = json.loads((directory / 'map.json').read_text(encoding='utf-8'))
            return data.get('home') == str(context.home) and data.get('agent', 'claude-code') == context.agent
        except (OSError, ValueError, AttributeError):
            return False
    return match


# ---------- lệnh ----------

def command_consent(context, args):
    if args.purge and args.action != 'off':
        raise HabitError('--purge chỉ đi cùng "consent off".')
    if args.action == 'status':
        state = load_state(context)
        return {'agent': context.agent, 'consent': state.get('consent') is True, 'since': state.get('consent_date'),
                'state_file': str(context.state_file)}
    if args.action == 'on':
        state = load_state(context)
        state.update(consent=True, consent_date=today().isoformat())
        save_state(context, state)
        return {'agent': context.agent, 'consent': True, 'since': state['consent_date'], 'state_file': str(context.state_file)}
    removed = remove_scans(belongs_to(context))
    if args.purge:
        refuse_links(context.home, context.state_dir)
        if context.state_dir.exists():
            shutil.rmtree(context.state_dir)
        if context.agent == 'claude-code':
            legacy = context.state_base / 'state.json'
            refuse_links(context.home, legacy)
            if legacy.exists():
                legacy.unlink()
        return {'agent': context.agent, 'consent': False, 'purged': True, 'removed_scans': removed}
    state = load_state(context)
    state.update(consent=False)
    state.pop('consent_date', None)
    save_state(context, state)
    return {'agent': context.agent, 'consent': False, 'purged': False, 'removed_scans': removed}


def command_preview(context, args):
    found = scan_history(context, args.days, args.exclude)
    prompts = found['prompts']
    try:
        suppressed = suppressed_list(load_state(context))
    except HabitError:
        suppressed = []
    kept, limit, dropped = fit_prompts(prompts, list_budget(suppressed, found['health']))
    text = compose(kept, limit)[0]
    health = {k: found['health'][k]
              for k in ('readable', 'empty', 'unrecognised', 'unreadable', 'excluded_records', 'warnings')}
    return {'days': args.days, 'window_from': found['since'].isoformat(), 'window_to': found['until'].isoformat(),
            'files': found['files'], 'prompts': len(prompts),
            'first_date': prompts[0]['date'] if prompts else None,
            'last_date': prompts[-1]['date'] if prompts else None,
            'projects': len({p['project'] for p in prompts}), 'unreadable_files': found['unreadable'],
            'approx_chars_to_send': len(text), 'approx_bytes_to_send': len(text.encode('utf-8')),
            'text_limit': limit, 'prompts_over_cap': dropped,
            'sample_note': f'Mỗi mẫu hội thoại gửi thêm tối đa {SAMPLE_LIMIT // 1024} KB.',
            'agent': context.agent, 'notice': context.name + ': ' + NOTICE, 'health': health}


def command_extract(context, args):
    state = require_consent(context)
    remove_scans(lambda directory: stale(directory) and belongs_to(context)(directory))
    found = scan_history(context, args.days, args.exclude)
    scan_id = secrets.token_hex(8)
    directory = scan_directory(scan_id)
    suppressed = suppressed_list(state)
    kept, limit, dropped = fit_prompts(found['prompts'], list_budget(suppressed, found['health']))
    text, identified = compose(kept, limit)
    locations = {i: {k: p[k] for k in ('file', 'line', 'uuid', 'date')} for i, p in identified.items()}
    os.mkdir(directory, 0o700)
    write_private(directory / 'map.json', dump({'home': str(context.home), 'agent': context.agent, 'exclude': args.exclude,
                                                 'ids': locations}))
    result = {'scan_id': scan_id, 'work_dir': str(directory)}
    if args.to_file:
        write_private(directory / 'prompts.txt', text + '\n')
        result['file'] = str(directory / 'prompts.txt')
    else:
        result['prompts'] = text
    result.update(prompt_count=len(kept), text_limit=limit, truncated=dropped, suppressed=suppressed,
                  health=found['health'])
    return result


def load_groups(path, locations):
    value = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    shape = 'File nhóm phải có dạng [{"name": "...", "episodes": [{"id": "p00001", "continues": null}]}].'
    if not isinstance(value, list):
        raise HabitError(shape)
    used, names, groups = set(), set(), []
    for group in value:
        if not isinstance(group, dict) or not isinstance(group.get('name'), str) \
                or not isinstance(group.get('episodes'), list) or not normalise_name(group['name']):
            raise HabitError(shape)
        key = normalise_name(group['name'])
        if key in names:
            raise HabitError('Hai nhóm trùng tên: ' + key)
        names.add(key)
        episodes = []
        for episode in group['episodes']:
            if not isinstance(episode, dict) or not isinstance(episode.get('id'), str):
                raise HabitError(shape)
            identifier, previous = episode['id'], episode.get('continues')
            if identifier not in locations:
                raise HabitError('ID không có trong lần quét: ' + identifier)
            if identifier in used:
                raise HabitError('ID bị dùng hai lần: ' + identifier)
            used.add(identifier)
            if previous is not None:
                if not isinstance(previous, str) or previous not in locations:
                    raise HabitError('"continues" trỏ tới ID không có trong lần quét.')
                if previous >= identifier:
                    raise HabitError('"continues" phải trỏ tới câu có trước: ' + identifier)
            episodes.append({'id': identifier, 'continues': previous})
        groups.append({'name': group['name'], 'key': key, 'episodes': episodes})
    return groups


def command_count(context, args):
    state = require_consent(context)
    directory, data = load_scan(context, args.scan)
    groups = load_groups(args.groups, data['ids'])
    suppressed = {item['name']: item['answer'] for item in suppressed_list(state)}
    result = []
    for group in groups:
        evidence = sorted(e['id'] for e in group['episodes'] if e['continues'] is None)
        dates = sorted({data['ids'][i]['date'] for i in evidence})
        repeat_days = max(len(dates) - 1, 0)
        result.append({'name': group['name'], 'dates': dates, 'repeat_days': repeat_days,
                       'eligible': repeat_days >= THRESHOLD, 'evidence': evidence,
                       'suppressed': suppressed.get(group['key'])})
    result.sort(key=lambda g: (not g['eligible'], -g['repeat_days'], g['name']))
    # Chỉ lưu ID để "samples" biết chủ đề kết thúc ở đâu.
    write_private(directory / 'episodes.json', dump([e for g in groups for e in g['episodes']]))
    return {'scan_id': args.scan, 'threshold': THRESHOLD, 'groups': result}


def session_turns(context, location, patterns):
    """Trả các lượt hội thoại của một phiên, theo thứ tự trong file."""
    path = Path(location['file'])
    if not any(path.resolve().is_relative_to(root.resolve()) for root in context.history_roots):
        raise HabitError('File nguồn nằm ngoài thư mục lịch sử.')
    cache = getattr(context, '_sample_cache', {})
    if path not in cache:
        cache[path] = read_history(context, path)
    records, _, _ = cache[path]
    if excluded_conversation(context, records, patterns):
        return []
    turns = []
    for line, record in records:
        kind = record.get('type')
        moment = timestamp(record)
        if kind not in ('user', 'assistant') or moment is None or record.get('isSidechain') \
                or excluded(patterns, record.get('cwd'), path.parent.name if context.agent == 'claude-code' else ''):
            continue
        if kind == 'user':
            text, _ = typed_text(record)
            text = unwrap(text) if text else text
            if not text:
                continue
            turns.append({'role': 'user', 'text': text, 'files': [], 'line': line, 'ack': is_acknowledgement(text),
                          'uuid': record.get('uuid'), 'moment': moment, 'project': project_label(record),
                          'incomplete': record.get('_incomplete', False)})
            continue
        blocks = content_of(record)
        if blocks is None or record.get('isMeta'):
            continue
        files = [(b['input']['file_path'], moment) for b in blocks
                 if b['type'] == 'tool_use' and b.get('name') in ('Write', 'Edit')
                 and isinstance(b.get('input'), dict) and isinstance(b['input'].get('file_path'), str)]
        text = text_of(blocks).strip()
        if turns and turns[-1]['role'] == 'assistant':
            last = turns[-1]
            last['text'] = '\n'.join(t for t in (last['text'], text) if t)
            last['files'] += files
            last['moment'] = moment
        elif text or files:
            turns.append({'role': 'assistant', 'text': text, 'files': files, 'line': line, 'moment': moment})
    return turns


def turn_output(turn, flags, limit=TURN_CLIP):
    text = redact(turn['text'])
    if len(text) > limit:
        flags['clipped'] += 1
    return {'role': turn['role'], 'text': clip(text, limit)}


def size(value):
    return len(dump(value).encode('utf-8')) + 1


def fit(turns, budget, flags):
    """Chọn lần lượt tới khi hết ngân sách; câu xác nhận được giữ chỗ trước. Trả (kết quả, số bị bỏ)."""
    chosen = {}
    for index, turn in enumerate(turns):
        if turn.get('ack'):
            item = turn_output(turn, flags)
            if size(item) <= budget:
                budget -= size(item)
                chosen[index] = item
    for index, turn in enumerate(turns):
        if index in chosen:
            continue
        item = turn_output(turn, flags)
        if size(item) > budget:
            break
        budget -= size(item)
        chosen[index] = item
    return [chosen[i] for i in sorted(chosen)], len(turns) - len(chosen)


def build_sample(context, identifier, location, episodes, ids, patterns):
    turns = session_turns(context, location, patterns)
    index = next((i for i, t in enumerate(turns) if t['role'] == 'user'
                  and (t['uuid'] == location['uuid'] if location['uuid'] else t['line'] == location['line'])), None)
    if index is None:
        return {'id': identifier, 'error': 'Không còn thấy câu này trong file lịch sử.',
                'incomplete': ['prompt_missing']}
    prompt = turns[index]
    by_line = {v['line']: k for k, v in ids.items() if v['file'] == location['file']}
    later, previous, end_reason = [], prompt['moment'], 'session_end'
    for turn in turns[index + 1:]:
        episode = episodes.get(by_line.get(turn['line'])) if turn['role'] == 'user' else None
        continuation = episode is not None and episode['continues'] is not None
        if episode is not None and not continuation:
            end_reason = 'next_episode'
            break
        if turn['role'] == 'user' and not continuation and not turn['ack'] and turn['moment'] - previous > TOPIC_GAP:
            end_reason = 'time_gap'
            break
        if len(later) >= LATER_TURNS:
            end_reason = 'turn_limit'
            break
        later.append(turn)
        previous = turn['moment']
    written = {}
    for turn in later:
        for name, moment in turn['files']:
            written[name] = moment
    files = []
    for name, moment in list(written.items())[:30]:
        try:
            exists = Path(name).exists()
            changed = exists and Path(name).stat().st_mtime > moment.timestamp() + 120
        except (OSError, ValueError):
            exists, changed = False, False
        # Giữ nguyên tên file để agent mở được; chỉ che thư mục người dùng và bí mật rõ ràng.
        files.append({'path': redact(name, long_tokens=False), 'exists': exists, 'changed_since': changed})
    flags = Counter(clipped=0)
    sample = {'id': identifier, 'date': prompt['moment'].date().isoformat(),
              'time': prompt['moment'].strftime('%H:%M'), 'project': prompt['project'],
              'earlier': [], 'prompt': turn_output(prompt, flags, PROMPT_CLIP)['text'], 'later': [],
              'files': files, 'end_reason': end_reason}
    while size(sample) > SAMPLE_LIMIT - 512 and sample['files']:
        sample['files'].pop()
    while size(sample) > SAMPLE_LIMIT - 512:
        sample['prompt'] = clip(sample['prompt'], len(sample['prompt']) // 2)
    budget = SAMPLE_LIMIT - 512 - size(sample)
    before = turns[max(0, index - EARLIER_TURNS):index]
    reserve = min(EARLIER_SHARE, budget, sum(size(turn_output(t, Counter())) for t in before))
    sample['later'], later_omitted = fit(later, budget - reserve, flags)
    budget -= sum(size(t) for t in sample['later'])
    earlier, earlier_omitted = fit(before[::-1], budget, flags)
    sample['earlier'] = earlier[::-1]
    incomplete = []
    if prompt.get('incomplete'):
        incomplete.append('possibly_incomplete')
    if any(not f['exists'] for f in files):
        incomplete.append('file_missing')
    if any(f['changed_since'] for f in files):
        incomplete.append('file_changed_since')
    if not any(t['role'] == 'assistant' for t in sample['later']):
        incomplete.append('no_reply')
    if later_omitted or earlier_omitted or flags['clipped'] or len(sample['files']) < len(written):
        incomplete.append('truncated')
    sample.update(omitted={'earlier': earlier_omitted, 'later': later_omitted},
                  clipped=flags['clipped'], incomplete=incomplete)
    return sample


def command_samples(context, args):
    require_consent(context)
    context._sample_cache = {}
    directory, data = load_scan(context, args.scan)
    identifiers = [i for value in args.ids for i in value.split(',') if i]
    unknown = [i for i in identifiers if i not in data['ids']]
    if unknown or not identifiers:
        raise HabitError('ID không có trong lần quét: ' + ', '.join(unknown))
    episodes = {}
    if (directory / 'episodes.json').is_file():
        episodes = {e['id']: e for e in json.loads((directory / 'episodes.json').read_text(encoding='utf-8'))}
    samples = []
    for identifier in identifiers:
        try:
            samples.append(build_sample(context, identifier, data['ids'][identifier], episodes,
                                        data['ids'], data['exclude']))
        except OSError:
            samples.append({'id': identifier, 'error': 'Không đọc được file lịch sử.',
                            'incomplete': ['prompt_missing']})
    result = {'scan_id': args.scan, 'samples': samples}
    if args.to_file:
        target = directory / f'samples-{secrets.token_hex(4)}.json'
        write_private(target, render(result) + '\n')
        return {'scan_id': args.scan, 'file': str(target), 'samples': len(samples)}
    return result


def command_decide(context, args):
    state = require_consent(context)
    name = normalise_name(args.name)
    if not name:
        raise HabitError('Tên không hợp lệ.')
    state['decisions'][name] = {'answer': args.answer, 'date': today().isoformat()}
    save_state(context, state)
    return {'name': name, 'answer': args.answer, 'date': state['decisions'][name]['date']}


# ---------- cài skill ----------

def tree(directory):
    """Trả {đường dẫn tương đối: bytes}; từ chối symlink và file đặc biệt."""
    if is_link(directory) or not directory.is_dir():
        raise HabitError(f'Cần thư mục thật, không phải symlink: {directory}')
    files = {}

    def failed(error):
        raise error

    for current, folders, names in os.walk(directory, onerror=failed, followlinks=False):
        folders[:] = sorted(f for f in folders if f != '__pycache__')
        for name in folders + sorted(names):
            path = Path(current) / name
            if is_link(path):
                raise HabitError(f'Từ chối symlink: {path}')
        for name in sorted(names):
            path = Path(current) / name
            if not stat.S_ISREG(os.lstat(path).st_mode):
                raise HabitError(f'Từ chối file đặc biệt: {path}')
            files[path.relative_to(directory).as_posix()] = path.read_bytes()
    return files


def digests(files):
    return {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}


def frontmatter_name(data):
    lines = data.decode('utf-8-sig', errors='replace').splitlines()
    if not lines or lines[0].strip() != '---':
        return None
    found = None
    for line in lines[1:]:
        if line.strip() == '---':
            return found
        match = re.fullmatch(r'name:\s*(["\']?)([^"\']*)\1\s*', line)
        if match:
            found = match[2].strip()
    return None


def write_tree(files, directory):
    for name, data in files.items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def replace_directory(files, target, stage_parent):
    """Dựng bản mới ở thư mục tạm cạnh đích rồi đổi tên, để đích không dở dang."""
    stage_parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.ba-habit-stage-', dir=stage_parent))
    try:
        write_tree(files, stage / 'new')
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            os.rename(target, stage / 'old')
        try:
            os.rename(stage / 'new', target)
        except OSError:
            if (stage / 'old').exists():
                os.rename(stage / 'old', target)
            raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def skill_roots(context):
    """Mỗi agent: (thư mục cài, thư mục agent cũng đọc nên phải tránh trùng tên, dấu hiệu agent có trên máy)."""
    home = context.home
    return {'claude-code': (context.claude / 'skills', (), (context.claude,)),
            # Codex đọc skill người dùng ở ~/.agents/skills, giống core/engine.py.
            'codex': (home / '.agents' / 'skills', (home / '.codex' / 'skills',), (home / '.codex',)),
            'antigravity': (home / '.gemini' / 'config' / 'skills', (), (home / '.gemini',))}


def same_name(directory, name):
    if not directory.is_dir():
        return []
    return [e for e in directory.iterdir() if e.name.casefold() == name.casefold()]


def load_manifest(path):
    if not path.is_file():
        return None
    manifest = json.loads(path.read_text(encoding='utf-8'))
    # Bản đầu chỉ ghi một agent ở trường "runtime".
    manifest.setdefault('runtimes', [manifest.get('runtime', 'claude-code')])
    return manifest


def swap_all(files, directories, commit):
    """Thay mọi thư mục rồi gọi commit; hỏng giữa chừng thì trả tất cả về như trước."""
    before = [(d, tree(d) if d.exists() else None) for d in directories]
    done = []
    try:
        for directory, old in before:
            if old != files:
                # Thư mục tạm nằm ngoài thư mục skills để agent không đọc nhầm bản dở dang.
                replace_directory(files, directory, directory.parent.parent)
                done.append((directory, old))
        commit()
    except OSError:
        for directory, old in reversed(done):
            if old is None:
                shutil.rmtree(directory, ignore_errors=True)
            else:
                replace_directory(old, directory, directory.parent.parent)
        raise


def command_install(context, args):
    name = args.name
    if len(name) > 64 or not SKILL_NAME.fullmatch(name):
        raise HabitError('Tên skill chỉ gồm chữ thường a-z, số và dấu gạch ngang (tối đa 64 ký tự).')
    if name.startswith('ba-'):
        raise HabitError('Tiền tố "ba-" dành cho skill của bộ kit; chọn tên khác.')
    if args.replace and args.draft is None:
        raise HabitError('--replace cần --draft với nội dung mới đã được duyệt.')
    roots = skill_roots(context)
    master = context.user_skills / name
    manifest_file = context.user_skills / '.installed' / (name + '.json')
    versions = context.user_skills / '.versions' / name
    for path in (master, manifest_file, versions):
        refuse_links(context.home, path)
    manifest = load_manifest(manifest_file)
    known = manifest['runtimes'] if manifest else []
    if args.runtime == 'all':
        wanted = [r for r in RUNTIMES if r == 'claude-code' or any(p.is_dir() for p in roots[r][2])]
    else:
        wanted = [args.runtime]
    # Agent đã cài luôn được cập nhật cùng, để các bản không lệch nhau.
    chosen = [r for r in RUNTIMES if r in wanted or r in known]
    targets = {r: roots[r][0] / name for r in chosen}
    for runtime, target in targets.items():
        refuse_links(context.claude.parent if runtime == 'claude-code' else context.home, target)
    if args.draft is not None:
        draft = Path(args.draft)
        files = tree(draft)
        resolved = draft.resolve()
        if any(resolved.is_relative_to(p.resolve())
               for p in (context.user_skills, *(root for root, _, _ in roots.values()))):
            raise HabitError('Thư mục nháp phải nằm ngoài thư mục skills và user-skills.')
        if 'SKILL.md' not in files or frontmatter_name(files['SKILL.md']) != name:
            raise HabitError(f'Bản nháp cần SKILL.md có frontmatter "name: {name}".')
    elif manifest is None:
        raise HabitError('Skill này chưa được công cụ cài; cần --draft.')
    for runtime in chosen:
        root, also_read, _ = roots[runtime]
        clash = [e for e in same_name(root, name) if runtime not in known or e.name != name]
        clash += [e for directory in also_read for e in same_name(directory, name)]
        if clash:
            raise HabitError(f'Thư mục skills đã có skill cùng tên không do công cụ này ghi: {clash[0]}')
    if manifest is None:
        if args.replace:
            raise HabitError('--replace chỉ dùng cho skill do công cụ này đã cài.')
        if master.exists():
            raise HabitError(f'user-skills đã có "{name}" không do công cụ này ghi.')
    else:
        if args.draft is not None and not args.replace:
            raise HabitError('Skill này đã được công cụ cài; dùng --replace để cập nhật, '
                             'hoặc bỏ --draft để cài thêm cho agent khác.')
        installed = [targets[r] for r in known if targets[r].exists()]
        if not master.is_dir() or any(digests(tree(d)) != manifest['files'] for d in (master, *installed)):
            raise HabitError('Skill đã được bạn chỉnh sửa sau khi cài; không ghi đè.')
    if args.draft is None:
        files = tree(master)
    previous = None
    if args.replace:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        previous, number = versions / stamp, 1
        while previous.exists():
            number += 1
            previous = versions / f'{stamp}-{number}'
        write_tree(tree(master), previous)
    record = {'name': name, 'runtimes': chosen, 'date': today().isoformat(), 'files': digests(files)}
    swap_all(files, [master, *targets.values()], lambda: write_private(manifest_file, dump(record)))
    return {'name': name, 'runtimes': chosen, 'not_installed': [r for r in RUNTIMES if r not in chosen],
            'master': str(master), 'installed': {r: str(t) for r, t in targets.items()},
            'previous_version': str(previous) if previous else None, 'files': sorted(files)}


def command_cleanup(context, args):
    directory = scan_directory(args.scan)
    if directory.exists():
        load_scan(context, args.scan)
    if not directory.exists() and not is_link(directory):
        return {'scan_id': args.scan, 'removed': False}
    if not owned_directory(directory):
        raise HabitError('Thư mục quét không an toàn để xóa.')
    shutil.rmtree(directory)
    return {'scan_id': args.scan, 'removed': True}


# ---------- CLI ----------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f'LỖI: tham số không hợp lệ ({message}). Xem --help.\n')


def build_parser():
    shared = Parser(add_help=False)
    shared.add_argument('--agent', choices=RUNTIMES, default=argparse.SUPPRESS, help='Agent hiện tại khi chạy từ repository')
    shared.add_argument('--home', default=argparse.SUPPRESS, help='Thư mục home thay thế (dùng khi kiểm thử)')
    window = Parser(add_help=False)
    window.add_argument('--days', type=int, default=DEFAULT_DAYS)
    window.add_argument('--exclude', nargs='+', action='extend', default=[], metavar='PATTERN',
                        help='Bỏ dự án có đường dẫn khớp mẫu')
    parser = Parser(description='Tìm việc lặp lại trong lịch sử agent hiện tại.', parents=[shared])
    commands = parser.add_subparsers(dest='command', required=True, parser_class=Parser)

    def add(name, *parents):
        return commands.add_parser(name, parents=[shared, *parents])

    sub = add('consent')
    sub.add_argument('action', choices=['status', 'on', 'off'])
    sub.add_argument('--purge', action='store_true')
    add('preview', window)
    add('extract', window).add_argument('--to-file', action='store_true',
                                        help='Ghi danh sách câu vào prompts.txt trong thư mục quét')
    sub = add('count')
    sub.add_argument('--scan', required=True)
    sub.add_argument('--groups', required=True)
    sub = add('samples')
    sub.add_argument('--scan', required=True)
    sub.add_argument('--ids', required=True, nargs='+')
    sub.add_argument('--to-file', action='store_true', help='Ghi JSON vào thư mục quét')
    sub = add('decide')
    sub.add_argument('--name', required=True)
    sub.add_argument('--answer', required=True, choices=['build', 'later', 'never'])
    sub = add('install')
    sub.add_argument('--draft', help='Bỏ trống để cài bản đã duyệt trong user-skills cho agent còn thiếu')
    sub.add_argument('--name', required=True)
    sub.add_argument('--runtime', choices=('all', *RUNTIMES), default='all',
                     help='all: mọi agent có trên máy')
    sub.add_argument('--replace', action='store_true')
    add('cleanup').add_argument('--scan', required=True)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    args = build_parser().parse_args(argv)
    handler = globals()['command_' + args.command]
    try:
        chosen = choose_agent(getattr(args, 'agent', None))
        print(render(handler(Context(getattr(args, 'home', None), chosen), args)))
        return 0
    except HabitError as exc:
        print(f'LỖI: {exc}', file=sys.stderr)
    except OSError as exc:
        print(f'LỖI: không đọc hoặc ghi được file ({exc}).', file=sys.stderr)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f'LỖI: dữ liệu không hợp lệ ({type(exc).__name__}: {exc}).', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
