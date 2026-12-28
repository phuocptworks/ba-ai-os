# SPDX-License-Identifier: MIT
"""Báo cáo lỗi để gửi người hỗ trợ. Không gửi đi đâu, không chép nguyên văn dữ liệu đọc được từ máy.

Nguyên tắc: báo cáo chỉ ghép từ chữ có sẵn trong file này, tên trong danh mục của bộ cài, số đếm,
và giá trị đúng khuôn (phiên bản, thời điểm, mã lỗi). Thứ gì không nhận ra thì chỉ được đếm.
Nhờ vậy một trường mới trong kiểm kê không tự lọt vào báo cáo.
"""
import builtins
from datetime import datetime
import os
from pathlib import Path
import platform
import re
import sys

from inventory import AGENTS, SKIPPED, Inventory, head, read_json
import launcher
import opener
from projects import Projects

HERE = Path(__file__).resolve().parent
VERSION = re.compile(r'\d{1,4}(?:\.\d{1,4}){1,3}(?:[-.]?(?:rc|beta|alpha|dev)[-.]?\d{0,4})?')
MOMENT = re.compile(r'(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)')
# Chương trình của bộ cài có thể nằm trong dấu vết lỗi; file khác chỉ được đếm.
PROGRAMS = {'panel.py', 'inventory.py', 'projects.py', 'launcher.py', 'window.py', 'opener.py', 'tray.py', 'report.py', 'launch.py',
            'memory_ui.py', 'local_memory.py', 'habit_scan.py'}
ERRORS = {'Refused', 'LauncherError', 'OpenError', 'ProjectError', 'JSONDecodeError', 'TimeoutExpired', 'CalledProcessError',
          'OperationalError', 'DatabaseError', 'ArgumentError', 'Empty'}
FILES = {'SKILL.md', 'README.md', 'pack.json', 'safety-floor.md'}
FOLDERS = {'references', 'adapters', 'ui', 'vendor', 'assets', 'scripts', 'templates'}
SUFFIXES = {'.md', '.py', '.json', '.js', '.css', '.html', '.svg', '.ico', '.bin', '.txt'}
LINUX = {'ubuntu': 'Ubuntu', 'debian': 'Debian', 'fedora': 'Fedora', 'linuxmint': 'Linux Mint', 'pop': 'Pop!_OS', 'zorin': 'Zorin OS', 'arch': 'Arch',
         'manjaro': 'Manjaro', 'rhel': 'RHEL', 'centos': 'CentOS', 'rocky': 'Rocky Linux', 'almalinux': 'AlmaLinux', 'opensuse-leap': 'openSUSE Leap', 'opensuse-tumbleweed': 'openSUSE Tumbleweed'}
MACHINES = {'x86_64', 'AMD64', 'arm64', 'ARM64', 'aarch64'}
DESKTOPS = {'GNOME', 'KDE', 'XFCE', 'X-Cinnamon', 'MATE', 'LXQt', 'Unity'}
REASONS = ('Không tìm thấy bảng điều khiển trong bộ cài.', 'Bảng điều khiển dừng với lỗi.', 'Bảng điều khiển gặp lỗi', 'Không mở được trình duyệt mặc định.',
           'Khay hệ thống: không mở được trình duyệt mặc định.', 'Khay hệ thống:')


def version(value):
    return value if isinstance(value, str) and VERSION.fullmatch(value) else 'chưa rõ'


def moment(value):
    match = MOMENT.match(value) if isinstance(value, str) else None
    return f'{match[1]} {match[2]}' if match else 'chưa rõ'


def error_name(name):
    known = getattr(builtins, name, None)
    return name if name in ERRORS or isinstance(known, type) and issubclass(known, BaseException) else 'lỗi loại khác'


def trace(text):
    """Rút gọn dấu vết lỗi: loại lỗi, mã lỗi, và dòng nào trong chương trình của bộ cài. Lời báo lỗi bị bỏ vì hay chứa đường dẫn."""
    frames = []; others = 0; last = None
    for line in text.splitlines():
        place = re.match(r'  File "(.*)", line (\d{1,6})(?:, in |$)', line)
        if place:
            name = re.split(r'[\\/]', place[1])[-1]
            if name in PROGRAMS:
                frames.append(f'{name}:{place[2]}')
            else:
                others += 1
        else:
            failed = re.match(r'(?:\w+\.)*([A-Za-z]\w*)(?::|$)', line, re.ASCII)
            if failed and (error_name(failed[1]) == failed[1] or failed[1].endswith(('Error', 'Exception'))):
                code = re.search(r'\[(Errno|WinError) (\d{1,6})\]', line)
                last = error_name(failed[1]) + (f' ({code[1]} {code[2]})' if code else '')
    parts = [last or 'chưa rõ loại lỗi']
    if frames:
        parts.append('tại ' + ' > '.join(frames[-8:]))
    if others:
        parts.append(f'{others} dòng ngoài bộ cài')
    return ', '.join(parts)


def startup_log(home):
    text = head(launcher.folder(home)/'panel.log')
    if not text or not text.strip():
        return 'không có'
    first, _, detail = text.partition('\n')
    reason = next((r for r in REASONS if r in first), None)
    old = re.search(r'Máy đang dùng Python (\d{1,2}\.\d{1,3})\.', first)
    said = f'Máy đang dùng Python {old[1]}, cần 3.11 trở lên' if old else (reason or 'nội dung không nhận ra').rstrip('.:')
    # Lỗi khởi động ghi tên loại lỗi ngay ở dòng đầu.
    named = re.search(r'(?:gặp lỗi|Khay hệ thống:) ([A-Za-z]\w*)\.?$', first.strip(), re.ASCII)
    if detail.strip():
        said += '; ' + trace(detail)
    elif named:
        said += '; ' + error_name(named[1])
    return f'{moment(first)}, {said}'


def system():
    machine = platform.machine() if platform.machine() in MACHINES else 'loại máy khác'
    if sys.platform == 'win32':
        build = platform.version()
        return ', '.join(['Windows ' + (build if re.fullmatch(r'\d+(\.\d+){1,3}', build) else 'chưa rõ bản'), machine])
    if sys.platform == 'darwin':
        return ', '.join(['macOS ' + version(platform.mac_ver()[0]), machine])
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    number = release.get('VERSION_ID', '')
    parts = [LINUX.get(release.get('ID'), 'Linux khác') + (' ' + number if re.fullmatch(r'\d{1,8}(\.\d{1,4})*', number) else ''), machine]
    parts += [d for d in os.environ.get('XDG_CURRENT_DESKTOP', '').split(':') if d in DESKTOPS][:1]
    return ', '.join(parts + [s for s in [os.environ.get('XDG_SESSION_TYPE')] if s in ('x11', 'wayland')])


def file_label(relative, layout, catalog):
    """Tên ngắn của một file thuộc bộ cài; None khi không thuộc danh mục, ví dụ skill riêng được cài kèm."""
    rest = None
    if relative == layout['base']+'/safety-floor.md':
        return 'safety-floor.md'
    for prefix, names in ((layout['base']+'/packs/', catalog['packs']), (layout['skills']+'/', catalog['skills'])):
        if relative.startswith(prefix):
            owner, _, rest = relative[len(prefix):].partition('/')
            if owner not in names or not rest:
                return None
            break
    if rest is None:
        return None
    parts = rest.split('/')
    if len(parts) == 1 and rest in FILES or len(parts) == 1 and rest in PROGRAMS:
        return f'{owner}/{rest}'
    # Tên file khác có thể do người dùng thêm vào, nên chỉ nói thư mục và loại.
    kind = Path(rest).suffix
    where = owner + ('/'+parts[0] if len(parts) > 1 and parts[0] in FOLDERS else '')
    return f'{where} (một file {kind})' if kind in SUFFIXES else f'{where} (một file)'


def counted(labels):
    """Gộp nhãn trùng và đếm phần không có trong danh mục."""
    known = {}
    for label in labels:
        known[label] = known.get(label, 0) + 1
    hidden = known.pop(None, 0)
    rows = [f'{label} x{n}' if n > 1 else label for label, n in sorted(known.items())]
    return ', '.join(rows[:30] + ([f'và {len(rows)-30} mục nữa'] if len(rows) > 30 else []) + ([f'{hidden} mục ngoài danh mục'] if hidden else []))


def agent_lines(a, catalog, opening):
    layout = AGENTS[a['id']]
    if a['orphan']:
        return [f'- {layout["name"]}: còn file nhưng mất sổ cài đặt']
    if not a['installed']:
        return [f'- {layout["name"]}: chưa cài']
    if not a['readable']:
        return [f'- {layout["name"]}: không đọc được sổ cài đặt']
    files = a['files']
    rows = [f'- {layout["name"]}: bản {version(a["version"])}, cài lúc {moment(a["installed_at"])}, {files["ok"]}/{files["total"]} file nguyên vẹn']
    for key, title in (('missing', 'Thiếu'), ('modified', 'Khác lúc cài'), ('unknown', 'Chưa kiểm tra được'), ('accepted', 'Người dùng tự sửa')):
        if files[key]:
            rows.append(f'  {title} ({len(files[key])}): ' + counted(file_label(f, layout, catalog) for f in files[key]))
    rows.append('  Công cụ: ' + (counted(f'{p["name"]} {version(p["version"])}' if p['name'] in catalog['packs'] else None for p in a['packs']) or 'không có'))
    if a['unmanaged_packs']:
        rows.append('  Công cụ bộ cài không quản lý: ' + counted(n if n in catalog['packs'] else None for n in a['unmanaged_packs']))
    if a['skipped']:
        reasons = set(SKIPPED.values())
        rows.append('  Skill chưa cập nhật: ' + counted(f'{n} ({r if r in reasons else "chưa rõ lý do"})' if n in catalog['skills'] else None for n, r in a['skipped'].items()))
    company = a['company']
    if company:
        own = company['files']
        rows.append('  Phần của công ty: ' + (f'{own["ok"]}/{own["total"]} file nguyên vẹn, {len(own["missing"])} thiếu, {len(own["modified"])} khác lúc cài, {len(own["unknown"])} chưa kiểm tra được, {len(own["accepted"])} tự sửa'
                                              if company['readable'] and own else 'không đọc được sổ cài đặt'))
    way = opening.get(a['id'])
    rows.append(f'  Bản lưu để quay lại: {"có" if a["restore"] else "không"}; mở từ bảng: ' + ({'app': 'ứng dụng', 'terminal': 'terminal'}.get(way['place'], 'có') if way else 'không được'))
    return rows


def build(home, faults=()):
    """Nội dung báo cáo dạng chữ. faults: (thời điểm, chức năng, dấu vết đã rút gọn) của lần mở bảng này."""
    found = Inventory(home)
    data = found.collect()
    catalog = found.catalog
    icons = launcher.status(home)
    projects = Projects(home)
    states = [p['state'] for p in projects.list()]
    own = version((read_json(HERE/'pack.json')[0] or {}).get('version'))
    installed = any(HERE.is_relative_to((Path(home)/a['base']).resolve()) for a in AGENTS.values())
    places = [p for s in data['skills'] for p in s['places']]
    sources = [s['source'] for s in data['skills']]
    tokens = data['tokens']
    yes = lambda value: 'có' if value else 'không'
    count = lambda values, wanted: sum(v == wanted for v in values)
    rows = ['BÁO LỖI BỘ CÀI BA-AI-OS', 'Tạo lúc: ' + datetime.now().strftime('%Y-%m-%d %H:%M'), '',
            'Máy', '- Hệ điều hành: ' + system(), '- Python: %d.%d.%d' % sys.version_info[:3],
            f'- Bảng điều khiển: {own}, chạy từ {"bản đã cài" if installed else "thư mục tải về"}',
            f'- Biểu tượng: {yes(icons["created"])}; khay hệ thống: {"bật" if icons["tray"] else "tắt"}{"" if icons["tray_supported"] else " (máy thiếu thư viện)"}', '', 'Agent']
    opening = opener.ways(home)
    for a in data['agents']:
        rows += agent_lines(a, catalog, opening)
    rows += ['', 'Dữ liệu khác (chỉ đếm)',
             f'- Skill: {count(sources, "kit")} của bộ cài, {count(sources, "company")} của công ty, {count(sources, "habit")} tạo từ thói quen, {count(sources, "external")} ngoài bộ cài; {count([p["condition"] for p in places], "broken")} liên kết hỏng',
             f'- Dự án: {len(states)}, gồm {count(states, "missing")} không tìm thấy, {count(states, "unreadable")} không vào được, {count(states, "empty")} chưa có bộ nhớ; {projects.damaged} mục hỏng trong danh sách',
             f'- Khóa truy cập: {len(tokens)} khai báo, {sum(not t["exists"] for t in tokens)} chưa có file, {sum(bool(t["warnings"]) for t in tokens)} có cảnh báo',
             f'- Quyền đọc lịch sử chat: {sum(not c["readable"] for c in data["consent"])} agent bị hỏng trạng thái',
             f'- Danh mục của bảng: {"đọc được" if catalog["skills"] else "không đọc được"}; khai báo của công ty: {"không đọc được" if found.company().get("broken") else "bình thường"}',
             '', 'Lỗi đã ghi', '- Lần khởi động lỗi gần nhất: ' + startup_log(home)]
    rows += [f'- {at}, {action}: {what}' for at, action, what in faults] or ['- Trong lần mở này: không có']
    return '\n'.join(rows) + '\n'
