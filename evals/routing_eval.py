# SPDX-License-Identifier: MIT
"""Đánh giá routing offline hoặc CLI cô lập; report không chứa transcript."""
import sys
sys.dont_write_bytecode = True

import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.engine import CORE_SKILLS

INVALID = 'INVALID'
BUILTIN_CLAUDE_SKILLS = frozenset({
    'deep-research', 'design', 'design-sync', 'dataviz', 'update-config',
    'verify', 'debug', 'code-review', 'simplify', 'batch',
    'fewer-permission-prompts', 'doctor', 'claude-approvals', 'loop',
    'schedule', 'claude-api', 'workflow-authoring', 'run',
    'run-skill-generator', 'plugin-authoring', 'eval-builder',
})
MIN_POSITIVES = {'dev': 6, 'held_out': 5}
MIN_REPEATS = 2
ROUTING_INSTRUCTION = (
    "Route the request only. The sole available tool is Skill. "
    "If an installed skill matches the requested deliverable, call Skill immediately "
    "without a preamble. Otherwise reply with just NONE. "
    "Do not perform the task or attempt to use other tools."
)

AUTH_MARKERS = ('authentication_error', 'authentication failed', 'not logged in',
                'invalid api key', 'invalid_api_key', 'please log in', 'oauth token expired')
RATE_LIMIT_MARKERS = ("you've hit your 5-hour limit", "you've hit your limit",
                      'rate_limit_error', 'rate limit exceeded', 'hit your 5-hour limit')


def has_error(value):
    if isinstance(value, dict):
        return value.get('is_error') is True or any(has_error(v) for v in value.values())
    if isinstance(value, list):
        return any(has_error(v) for v in value)
    return False


def parse_stream(stream, returncode=0, timed_out=False, terminated_early=False):
    """Hàm thuần; ưu tiên lỗi dù stream trước đó đã có dự đoán."""
    def invalid(reason):
        return {'valid': False, 'prediction': INVALID, 'reason': reason}
    if timed_out:
        return invalid('timeout')
    if not isinstance(stream, str) or not stream.strip():
        return invalid('malformed')
    init = None
    prediction = None
    boundary = False
    result_seen = False
    try:
        for line in stream.splitlines():
            event = json.loads(line)
            if not isinstance(event, dict) or not isinstance(event.get('type'), str):
                return invalid('malformed')
            kind = event['type']
            if has_error(event) or kind == 'error':
                return invalid('auth' if any(s in json.dumps(event).casefold() for s in AUTH_MARKERS) else 'error')
            if kind == 'system' and event.get('subtype') == 'init':
                if init is not None or boundary:
                    return invalid('malformed')
                loaded = event.get('skills', event.get('loaded_skills'))
                if not isinstance(loaded, list):
                    return invalid('skills_mismatch')
                names = [s if isinstance(s, str) else s.get('name') if isinstance(s, dict) else None for s in loaded]
                if any(not isinstance(n, str) for n in names) or len(names) != len(set(names)):
                    return invalid('skills_mismatch')
                name_set = set(names)
                if not set(CORE_SKILLS) <= name_set or not (name_set - set(CORE_SKILLS)) <= BUILTIN_CLAUDE_SKILLS:
                    return invalid('skills_mismatch')
                if not isinstance(event.get('model'), str) or not event['model'] or not isinstance(event.get('apiKeySource'), str) or not event['apiKeySource']:
                    return invalid('malformed_init')
                init = {'loaded_skills': names, 'model': event['model'], 'apiKeySource': event['apiKeySource']}
            elif kind == 'assistant':
                if result_seen:
                    return invalid('malformed')
                if init is None:
                    return invalid('missing_init')
                message = event.get('message')
                content = message.get('content') if isinstance(message, dict) else None
                if not isinstance(content, list) or not content or any(not isinstance(c, dict) for c in content):
                    return invalid('malformed')
                text_blob = json.dumps(content, ensure_ascii=False).casefold()
                if any(s in text_blob for s in AUTH_MARKERS):
                    return invalid('auth')
                if any(s in text_blob for s in RATE_LIMIT_MARKERS):
                    return invalid('rate_limit')
                tools = [c for c in content if c.get('type') == 'tool_use']
                if any(tool.get('name') != 'Skill' for tool in tools):
                    return invalid('unexpected_tool')
                if not boundary:
                    if tools:
                        tool = tools[0]
                        inputs = tool.get('input')
                        if not isinstance(inputs, dict):
                            return invalid('malformed')
                        label = inputs.get('skill', inputs.get('command'))
                        if not isinstance(label, str) or not label.strip():
                            return invalid('malformed')
                        label = label.strip().lstrip('/').split()[0]
                        prediction = label if label in CORE_SKILLS else 'UNRECOGNIZED'
                        boundary = True
                    else:
                        if all(c.get('type') in {'thinking', 'redacted_thinking'} for c in content):
                            continue
                        if not any(c.get('type') == 'text' and isinstance(c.get('text'), str) and c['text'].strip() for c in content):
                            return invalid('malformed')
                        boundary = True
            elif kind == 'result':
                if init is None or result_seen:
                    return invalid('malformed')
                result_blob = json.dumps(event, ensure_ascii=False).casefold()
                if any(s in result_blob for s in AUTH_MARKERS):
                    return invalid('auth')
                if any(s in result_blob for s in RATE_LIMIT_MARKERS):
                    return invalid('rate_limit')
                if event.get('subtype', 'success') != 'success':
                    return invalid('error')
                result_seen = True
    except (ValueError, TypeError):
        return invalid('malformed')
    if init is None or not boundary:
        return invalid('incomplete')
    if returncode != 0 and not result_seen and not terminated_early:
        return invalid('exit')
    return {'valid': True, 'prediction': prediction, **init}


def validate_dataset(data):
    if not isinstance(data, dict) or set(data) != {'dev', 'held_out'}:
        raise ValueError('Dataset cần đúng hai split dev và held_out')
    ids, texts = set(), set()
    for split, positives in MIN_POSITIVES.items():
        prompts = data[split]
        if not isinstance(prompts, list) or len(prompts) < positives * len(CORE_SKILLS) + 1:
            raise ValueError('Sai số prompt: ' + split)
        counts = Counter()
        for p in prompts:
            if not isinstance(p, dict) or set(p) != {'id', 'split', 'prompt', 'expected_skill', 'rationale'}:
                raise ValueError('Sai cấu trúc prompt')
            if p['split'] != split or not isinstance(p['id'], str) or not p['id'] or p['id'] in ids:
                raise ValueError('ID trùng hoặc sai split')
            if any(not isinstance(p[k], str) or not p[k].strip() for k in ['prompt', 'rationale']):
                raise ValueError('Prompt/rationale rỗng')
            if p['expected_skill'] is not None and p['expected_skill'] not in CORE_SKILLS:
                raise ValueError('Skill label không hợp lệ')
            normalized = p['prompt'].strip().casefold()
            if normalized in texts:
                raise ValueError('Prompt trùng giữa các split')
            texts.add(normalized)
            ids.add(p['id'])
            counts[p['expected_skill']] += 1
        if not counts[None] or any(counts[s] < positives for s in CORE_SKILLS):
            raise ValueError('Sai phân bố label: ' + split)
    return True


def score(rows, require_dev_gate=False, *, prompts=None, repeats=MIN_REPEATS):
    total = len(rows)
    invalid = sum(r['predicted'] == INVALID for r in rows)
    correct = sum(r['predicted'] != INVALID and r['predicted'] == r['expected'] for r in rows)
    per_skill = {}
    for skill in CORE_SKILLS:
        subset = [r for r in rows if r['expected'] == skill]
        hits = sum(r['predicted'] == skill for r in subset)
        per_skill[skill] = {'total': len(subset), 'correct': hits, 'accuracy': hits / len(subset) if subset else 0}
    negative = [r for r in rows if r['expected'] is None]
    fp = sum(r['predicted'] not in {None, INVALID} for r in negative)
    fp_rate = fp / len(negative) if negative else 0
    invalid_rate = invalid / total if total else 1
    passed = (bool(total) and invalid == 0
              and correct / total >= .9 and all(s['accuracy'] >= .8 for s in per_skill.values())
              and bool(negative) and fp_rate <= .1)
    if require_dev_gate:
        if prompts is None:
            prompts = json.loads(Path(__file__).with_name('routing_prompts.json').read_text(encoding='utf-8'))['dev']
        expected_runs = Counter((p['id'], p['expected_skill']) for p in prompts)
        expected_runs = Counter({key: count * repeats for key, count in expected_runs.items()})
        actual_runs = Counter((r.get('id'), r['expected']) for r in rows)
        passed = passed and repeats >= MIN_REPEATS and actual_runs == expected_runs
    return {'total': total, 'correct': correct, 'accuracy': correct / total if total else 0,
            'invalid_count': invalid, 'invalid_rate': invalid_rate, 'abort': invalid > 0,
            'invalid_policy': 'zero',
            'per_skill': per_skill, 'negative_total': len(negative), 'negative_false_positives': fp,
            'negative_false_positive_rate': fp_rate, 'gate_pass': passed}


def self_check():
    init = {'type': 'system', 'subtype': 'init', 'skills': list(CORE_SKILLS), 'model': 'synthetic-model', 'apiKeySource': 'env'}
    def stream(content):
        return '\n'.join(json.dumps(e) for e in [init, {'type': 'assistant', 'message': {'content': content}}])
    for key in ['skill', 'command']:
        assert parse_stream(stream([{'type': 'tool_use', 'name': 'Skill', 'input': {key: CORE_SKILLS[0]}}]))['prediction'] == CORE_SKILLS[0]
    assert parse_stream(stream([{'type': 'text', 'text': 'Xin chào'}]))['prediction'] is None
    assert parse_stream(stream([{'type': 'tool_use', 'name': 'Bash', 'input': {}}]))['reason'] == 'unexpected_tool'
    assert not parse_stream('{')['valid']
    assert not parse_stream(stream([{'type': 'text', 'text': 'Xin chào'}]), timed_out=True)['valid']
    assert not parse_stream(stream([{'type': 'text', 'text': 'Xin chào'}]), returncode=1)['valid']
    prompts = json.loads(Path(__file__).with_name('routing_prompts.json').read_text(encoding='utf-8'))['dev']
    rows = [{'id': p['id'], 'expected': p['expected_skill'], 'predicted': p['expected_skill']}
            for p in prompts for _ in range(MIN_REPEATS)]
    assert score(rows, True, prompts=prompts)['gate_pass']
    rows[0]['predicted'] = INVALID
    assert not score(rows, True, prompts=prompts)['gate_pass']
    return True


def isolated_stage(base, isolation):
    """Chỉ đọc nguồn repo, mọi cấu hình/skill nằm trong HOME tạm."""
    project, home = base / 'project', base / 'home'
    home.mkdir(parents=True)
    source = ROOT / 'sample-project'
    if any(p.is_symlink() for p in source.rglob('*')):
        raise ValueError('Sample chứa symlink')
    shutil.copytree(source, project)
    skill_root = (project if isolation in {'project-sources', 'host-auth-project'} else home) / '.claude/skills'
    for name in CORE_SKILLS:
        shutil.copytree(ROOT / 'core/skills' / name, skill_root / name)
    installed = home / '.claude/ba-ai-os'
    installed.mkdir(parents=True)
    shutil.copyfile(ROOT / 'core/safety-floor.md', installed / 'safety-floor.md')
    shutil.copytree(ROOT / 'packs/tools', installed / 'packs', ignore=shutil.ignore_patterns('__pycache__'))
    # Không kế thừa đường dẫn config/plugin của phiên làm việc thật.
    env = dict(os.environ)
    for key in list(env):
        if key.startswith('CLAUDE') and key not in {'CLAUDE_CODE_OAUTH_TOKEN'}:
            env.pop(key)
    if isolation == 'host-auth-project':
        env.update(BA_AI_OS_HOME=str(home))
    else:
        env.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / '.claude'),
                   XDG_CONFIG_HOME=str(home / '.config'), BA_AI_OS_HOME=str(home))
    return project, env


def auth_preflight(project, env):
    try:
        result = subprocess.run(['claude', 'auth', 'status', '--json'], cwd=project,
                                env=env, capture_output=True, text=True, timeout=20)
        if result.returncode:
            return False
        value = json.loads(result.stdout)
        return isinstance(value, dict) and value.get('loggedIn') is True
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def collect_first(command, project, env, timeout=45):
    """Dừng ở boundary; queue cho timeout hoạt động cả khi stdout im lặng."""
    lines, size = [], 0
    timed_out, intentional = False, False
    try:
        process = subprocess.Popen(command, cwd=project, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace')
    except OSError:
        return parse_stream('', returncode=1)
    events = queue.Queue(maxsize=256)
    stop = threading.Event()
    def read():
        try:
            for line in iter(lambda: process.stdout.readline(262145), ''):
                while not stop.is_set():
                    try:
                        events.put(line, timeout=.1)
                        break
                    except queue.Full:
                        pass
                if stop.is_set():
                    break
        finally:
            while not stop.is_set():
                try:
                    events.put(None, timeout=.1)
                    break
                except queue.Full:
                    pass
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            try:
                line = events.get(timeout=remaining)
            except queue.Empty:
                timed_out = True
                break
            if line is None:
                break
            size += len(line)
            lines.append(line)
            if size > 2_000_000 or len(line) > 262144:
                return parse_stream('malformed')
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    break
                # Lỗi init phải chặn ngay, trước khi CLI có thể thực hiện tool tiếp.
                if event.get('type') == 'system' and event.get('subtype') == 'init':
                    probe = parse_stream(''.join(lines))
                    if probe.get('reason') != 'incomplete':
                        break
                if event.get('type') == 'assistant':
                    probe = parse_stream(''.join(lines))
                    if probe['valid'] or probe.get('reason') != 'incomplete':
                        intentional = probe['valid']
                        break
                if event.get('type') in {'result', 'error'}:
                    break
            except ValueError:
                break
    finally:
        stop.set()
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        reader.join(timeout=2)
        process.stdout.close()
    return parse_stream(''.join(lines), process.returncode, timed_out, intentional)


def live_trial(prompt, args, budget):
    with tempfile.TemporaryDirectory(prefix='ba-routing-') as tmp:
        project, env = isolated_stage(Path(tmp), args.isolation)
        if not auth_preflight(project, env):
            return {'valid': False, 'prediction': INVALID, 'reason': 'auth'}
        command = ['claude', '--print', '--verbose', '--output-format', 'stream-json',
                   '--no-session-persistence', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                   '--model', args.model, '--tools', 'Skill',
                   '--append-system-prompt', ROUTING_INSTRUCTION,
                   '--setting-sources', 'project' if args.isolation in {'project-sources', 'host-auth-project'} else 'user,project']
        if args.isolation != 'host-auth-project':
            command.extend(['--max-budget-usd', str(budget)])
        command.extend(['--', prompt['prompt']])
        result = collect_first(command, project, env)
        if result['valid'] and result.get('model') != args.model:
            return {'valid': False, 'prediction': INVALID, 'reason': 'model_mismatch'}
        return result


def run_live(prompts, args):
    selected = prompts[:args.pilot] if args.pilot else prompts
    repeats = getattr(args, 'repeats', getattr(args, 'runs', MIN_REPEATS))
    jobs = [p for _ in range(repeats) for p in selected]
    rows = []
    reasons = Counter()
    fatal_init = False
    budget = args.max_budget_usd / len(jobs)
    def execute(prompt):
        try:
            return live_trial(prompt, args, budget)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {'valid': False, 'prediction': INVALID, 'reason': 'runtime'}
    # Dừng ở nhóm đầu có INVALID; không dùng lỗi runtime như nhãn negative.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for start in range(0, len(jobs), args.workers):
            batch = jobs[start:start + args.workers]
            results = list(pool.map(execute, batch))
            for p, result in zip(batch, results):
                rows.append({'id': p['id'], 'expected': p['expected_skill'], 'predicted': result['prediction']})
                if not result['valid']:
                    reasons[result['reason']] += 1
            fatal_init = any(r.get('reason') in {'skills_mismatch', 'model_mismatch'} for r in results)
            if fatal_init or score(rows)['abort']:
                break
    metrics = score(rows, require_dev_gate=True, prompts=prompts, repeats=repeats)
    metrics['abort'] = metrics['abort'] or fatal_init
    metrics['planned_total'] = len(jobs)
    metrics['completed'] = len(rows) == len(jobs)
    metrics['invalid_counts_by_reason'] = dict(reasons)
    if not metrics['completed'] or args.pilot:
        metrics['gate_pass'] = False
    return {'metrics': metrics, 'results': rows}


def main(argv=None):
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--offline-check', action='store_true')
    modes.add_argument('--live', action='store_true')
    parser.add_argument('--split', choices=['dev', 'held_out'], default='dev')
    parser.add_argument('--model')
    parser.add_argument('--repeats', '--runs', dest='repeats', type=int, default=MIN_REPEATS)
    parser.add_argument('--pilot', type=int)
    parser.add_argument('--isolation', choices=['oauth-env', 'project-sources', 'host-auth-project'], default='oauth-env')
    parser.add_argument('--max-budget-usd', type=float, default=1.0)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=1)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    data = json.loads(Path(__file__).with_name('routing_prompts.json').read_text(encoding='utf-8'))
    validate_dataset(data)
    if args.offline_check:
        self_check()
        sizes = ', '.join(f'{split} {len(prompts)}' for split, prompts in data.items())
        print(f'Routing offline: PASS ({len(CORE_SKILLS)} skills; {sizes}; parser/scoring PASS).')
        return 0
    if not args.model or args.repeats < 1 or not 0 < args.max_budget_usd < float('inf') or (args.pilot is not None and not 1 <= args.pilot <= len(data[args.split])):
        parser.error('Live cần model, repeats >= 1, budget hữu hạn > 0, pilot trong phạm vi split')
    report = run_live(data[args.split], args)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['metrics'], ensure_ascii=False))
    return int(not report['metrics']['gate_pass'])


if __name__ == '__main__':
    raise SystemExit(main())
