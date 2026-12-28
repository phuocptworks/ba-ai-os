# SPDX-License-Identifier: MIT
"""Tạo và gỡ biểu tượng mở bảng điều khiển. Có sổ riêng, không thuộc sổ cài của agent nào."""
import ast
import functools
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from inventory import AGENT_ENV, is_link, read_json

HERE = Path(__file__).resolve().parent
NAME = 'Bảng điều khiển BA'
ENTRY = 'ba-control-panel.desktop'
NAMES = (NAME+'.lnk', ENTRY)


class LauncherError(ValueError):
    pass


def folder(home):
    return Path(home)/'.ai-os/panel'


def log(home, reason):
    try:
        (folder(home)/'panel.log').write_text(time.strftime('%Y-%m-%d %H:%M:%S ')+reason+'\n', encoding='utf-8')
    except OSError:
        pass


def write(path, content):
    """Ghi trọn vẹn rồi mới thay, nên không để lại file dở và không ghi xuyên qua liên kết."""
    handle, temporary = tempfile.mkstemp(prefix='.panel', dir=path.parent)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(content)
        for left in range(9, -1, -1):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:  # Windows: phần mềm diệt virus hoặc Explorer đang giữ file.
                if not left:
                    raise
                time.sleep(.05)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def recorded(home):
    """Biểu tượng đã ghi trong sổ, kèm mã băm nội dung."""
    data, _ = read_json(folder(home)/'launcher.json')
    files = (data or {}).get('files')
    return {f: h for f, h in files.items() if Path(f).is_absolute() and Path(f).name in NAMES} if isinstance(files, dict) else {}


def content(path):
    try:
        return path.read_bytes() if path.is_file() and not is_link(path) and path.stat().st_size < 1024*1024 else None
    except OSError:
        return None


def own(home, path):
    """Biểu tượng là của bảng này khi còn đúng nội dung đã ghi, hoặc vẫn mở launch.py của bảng.

    Nhờ vậy sổ hỏng không làm mất dấu biểu tượng, và file người dùng đặt đè lên không bị xóa.
    """
    data = content(Path(path))
    if data is None:
        return False
    script = str(folder(home)/'launch.py')
    return (hashlib.sha256(data).hexdigest() == recorded(home).get(str(path)) or
            script.encode('utf-16-le') in data or quoted(script).replace('\\', '\\\\').encode() in data)


def icons(home, platform):
    """Biểu tượng đang có của bảng, lấy từ sổ và từ vị trí mặc định."""
    try:
        usual = [str(p) for p in targets(home, platform)]
    except (OSError, ValueError):
        usual = []
    return [f for f in dict.fromkeys([*recorded(home), *usual]) if own(home, f)]


def status(home, platform=sys.platform):
    files = icons(home, platform)
    supported = platform == 'win32' or platform.startswith('linux')
    return {'supported': supported, 'created': bool(files), 'files': files, 'desktop': platform == 'win32',
            'dock': platform.startswith('linux') and Path(home) == Path.home() and favorites() is not None,
            'tray': tray_wanted(home, platform), 'tray_supported': supported and tray_program(platform) is not None}


def known_folder(identifier):
    """Hỏi Windows vị trí thật, vì OneDrive hay chuyển Desktop đi nơi khác."""
    import ctypes
    from ctypes import wintypes
    import uuid
    guid = (ctypes.c_byte*16).from_buffer_copy(uuid.UUID(identifier).bytes_le)
    pointer = ctypes.c_wchar_p()
    call = ctypes.windll.shell32.SHGetKnownFolderPath
    call.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    call.restype = ctypes.c_long
    if call(ctypes.byref(guid), 0, None, ctypes.byref(pointer)) != 0:
        raise OSError('Không hỏi được vị trí thư mục Windows')
    try:
        return Path(pointer.value)
    finally:
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = None
        free(pointer)


def write_shortcut(target, program, arguments, icon, workdir):
    """Ghi .lnk qua IShellLinkW bằng ctypes: không cần PowerShell hay thư viện ngoài."""
    import ctypes
    from ctypes import wintypes
    import uuid

    def guid(text):
        return (ctypes.c_byte*16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def method(pointer, index, *types):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])

    def check(code):
        if code < 0:
            raise OSError('Windows từ chối tạo biểu tượng (mã 0x%08X)' % (code & 0xFFFFFFFF))

    ole = ctypes.WinDLL('ole32')
    ole.CoInitialize.argtypes = [ctypes.c_void_p]
    ole.CoInitialize.restype = ctypes.c_long
    ole.CoUninitialize.restype = None
    ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    ole.CoCreateInstance.restype = ctypes.c_long
    started = ole.CoInitialize(None) >= 0
    link = ctypes.c_void_p(); file = ctypes.c_void_p()
    try:
        check(ole.CoCreateInstance(guid('00021401-0000-0000-C000-000000000046'), None, 1,
                                   guid('000214F9-0000-0000-C000-000000000046'), ctypes.byref(link)))
        # Thứ tự hàm trong bảng của IShellLinkW (ShObjIdl_core.h).
        for index, value in ((20, program), (11, arguments), (9, workdir), (7, NAME)):
            check(method(link, index, ctypes.c_wchar_p)(link, value))
        check(method(link, 17, ctypes.c_wchar_p, ctypes.c_int)(link, icon, 0))
        check(method(link, 0, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            link, guid('0000010B-0000-0000-C000-000000000046'), ctypes.byref(file)))
        check(method(file, 6, ctypes.c_wchar_p, wintypes.BOOL)(file, str(target), True))
    finally:
        for pointer in (file, link):
            if pointer:
                method(pointer, 2)(pointer)
        if started:
            ole.CoUninitialize()


def suitable(pyw):
    """pyw có thể chọn một Python cũ hơn bản đang chạy trang này; khi đó biểu tượng sẽ không mở được."""
    try:
        return subprocess.run([pyw, '-3', '-c', 'import sys; sys.exit(sys.version_info < (3, 11))'], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def windows_program():
    """Ưu tiên pyw: nó tự chọn Python mới nhất nên biểu tượng sống qua lần nâng cấp Python."""
    pyw = shutil.which('pyw')
    if pyw and suitable(pyw):
        return pyw, '-3 '
    quiet = Path(sys.executable).with_name('pythonw.exe')
    return str(quiet if quiet.is_file() else sys.executable), ''


def quoted(value):
    # Quy tắc Exec của Desktop Entry: thoát \\ " ` $ trong nháy kép, rồi nhân đôi % và \\.
    for c in '\\"`$':
        value = value.replace(c, '\\'+c)
    return '"' + value.replace('%', '%%') + '"'


def desktop_entry(home, script, icon, program=None, tray=False):
    program = program or sys.executable
    if any(ord(c) < 32 for c in f'{program}{script}{icon}'):
        raise LauncherError('Đường dẫn thư mục cá nhân có ký tự xuống dòng nên không tạo được biểu tượng.')
    command = f'{quoted(program)} -B {quoted(str(script))}' + (' tray' if tray else '')
    command = command.replace('\\', '\\\\')
    return ('[Desktop Entry]\nType=Application\nName=' + NAME + '\nComment=Xem tình trạng bộ ba-ai-os và mở bộ nhớ dự án\n'
            'Exec=' + command + '\nIcon=' + str(icon).replace('\\', '\\\\') + '\nTerminal=false\n' +
            ('X-GNOME-Autostart-enabled=true\n' if tray else 'Categories=Office;\nStartupWMClass=127.0.0.1__ba-control-panel\n'
             'Keywords=BA;skill;bo nho;bảng điều khiển;\n'))


def favorites(change=None):
    """Danh sách ghim trên dock của GNOME; None khi máy không dùng GNOME."""
    if 'gnome' not in os.environ.get('XDG_CURRENT_DESKTOP', '').casefold() or not shutil.which('gsettings'):
        return None
    try:
        key = ['org.gnome.shell', 'favorite-apps']
        done = subprocess.run(['gsettings', 'get', *key], capture_output=True, encoding='utf-8', timeout=10)
        found = ast.literal_eval(done.stdout.strip().removeprefix('@as ')) if done.returncode == 0 else None
        if not isinstance(found, list) or not all(isinstance(f, str) for f in found):
            return None
        wanted = [f for f in found if f != ENTRY] if change == 'remove' else found if ENTRY in found else [*found, ENTRY]
        if change and wanted != found:
            subprocess.run(['gsettings', 'set', *key, str(wanted)], capture_output=True, timeout=10)
        return found
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        return None


@functools.lru_cache(maxsize=None)
def tray_program(platform):
    """Chương trình chạy được khay hệ thống, kèm tham số; None khi máy chưa hỗ trợ."""
    if platform == 'win32':
        return windows_program()
    if not platform.startswith('linux') or not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return None
    # Thư viện khay đi kèm hệ điều hành thường chỉ có trong Python của hệ thống.
    probe = ('import sys, gi\ngi.require_version("Gtk", "3.0")\ntry: gi.require_version("AyatanaAppIndicator3", "0.1")\n'
             'except ValueError: gi.require_version("AppIndicator3", "0.1")\nsys.exit(sys.version_info < (3, 11))')
    for program in dict.fromkeys((sys.executable, '/usr/bin/python3')):
        try:
            if subprocess.run([program, '-B', '-c', probe], capture_output=True, timeout=20).returncode == 0:
                return program, ''
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def tray_target(home, platform=sys.platform):
    """Mục tự chạy lúc đăng nhập. Còn mục này thì khay còn chạy."""
    if platform == 'win32':
        return known_folder('B97D20BB-F46A-4C97-BA10-5E3608430854')/(NAME+'.lnk')
    if not platform.startswith('linux'):
        raise LauncherError('Bản này chưa có biểu tượng khay trên hệ điều hành của bạn.')
    config = os.environ.get('XDG_CONFIG_HOME')
    base = Path(config) if config and Path(config).is_absolute() and Path(home) == Path.home() else Path(home)/'.config'
    return base/'autostart/ba-control-panel-tray.desktop'


def tray_wanted(home, platform=sys.platform):
    try:
        return own(home, tray_target(home, platform))
    except (OSError, ValueError):
        return False


def place(home, path, platform, program, prefix='', tray=False):
    """Đặt một biểu tượng rồi kiểm tra nó thật sự nằm ở đó."""
    root = folder(home)
    if platform == 'win32':
        write_shortcut(path, program, prefix + f'-B "{root/"launch.py"}"' + (' tray' if tray else ''), str(root/'icon.ico'), str(root))
        # App đóng gói (Claude Desktop, Python của Store) có thể chuyển file sang vùng riêng của nó.
        if '\\packages\\' in os.path.realpath(path).casefold():
            path.unlink(missing_ok=True)
            raise OSError('Windows chuyển biểu tượng vào vùng riêng của ứng dụng')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        write(path, desktop_entry(home, root/'launch.py', root/'icon.svg', program, tray).encode())
    if not path.is_file():
        raise OSError('Không thấy biểu tượng sau khi tạo')


def prepare(home, wanted, platform):
    """Kiểm tra trước, rồi chép điểm mở và hình biểu tượng vào ~/.ai-os/panel."""
    root = folder(home)
    for path in wanted:
        if os.path.lexists(path) and not own(home, path):
            raise LauncherError(f'Đã có sẵn "{path.name}" không do bảng này tạo, nên không ghi đè. Hãy đổi tên file đó rồi thử lại.')
    if is_link(root) or is_link(root.parent):
        raise LauncherError('Không ghi qua thư mục là liên kết: ~/.ai-os.')
    root.mkdir(parents=True, exist_ok=True)
    icon = 'icon.ico' if platform == 'win32' else 'icon.svg'
    for source, target in ((HERE/'launch.py', root/'launch.py'), (HERE/'ui'/icon, root/icon)):
        if is_link(target):
            raise LauncherError('Không ghi qua file là liên kết trong ~/.ai-os/panel.')
        write(target, source.read_bytes())


def record(home, files):
    write(folder(home)/'launcher.json', json.dumps({
        'schema': 1, 'source': str(HERE),
        'files': {f: hashlib.sha256(content(Path(f)) or b'').hexdigest() for f in files}}, ensure_ascii=False, indent=2).encode())


def tray_on(home, platform=sys.platform):
    """Hiện biểu tượng khay ngay và ở mỗi lần đăng nhập sau."""
    home = Path(home)
    found = tray_program(platform)
    if not found:
        raise LauncherError('Máy này chưa có thư viện khay hệ thống (AppIndicator) nên chưa bật được.')
    path = tray_target(home, platform)
    prepare(home, [path], platform)
    record(home, icons(home, platform))
    try:
        place(home, path, platform, *found, tray=True)
    except OSError as exc:
        raise LauncherError(f'Chưa bật được biểu tượng khay: {exc}.') from None
    # Khay sống lâu hơn agent đã mở trang, nên không mang theo dấu hiệu của agent đó.
    environ = {k: v for k, v in os.environ.items() if k not in {n for names in AGENT_ENV.values() for n in names}}
    program, prefix = found
    subprocess.Popen([program, *prefix.split(), '-B', str(folder(home)/'launch.py'), 'tray'], env=environ, cwd=str(folder(home)),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return status(home, platform)


def tray_off(home, platform=sys.platform):
    """Gỡ mục tự chạy; khay đang chạy tự thấy và thoát sau vài giây."""
    path = tray_target(home, platform)
    if own(home, path):
        path.unlink()
    return status(home, platform)


def targets(home, platform=sys.platform):
    if platform == 'win32':
        return [known_folder('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')/(NAME+'.lnk'),
                known_folder('A77F5D77-2E2B-44C3-A6A2-ABA601054A51')/(NAME+'.lnk')]
    if platform.startswith('linux'):
        data = os.environ.get('XDG_DATA_HOME')
        base = Path(data) if data and Path(data).is_absolute() and Path(home) == Path.home() else Path(home)/'.local/share'
        return [base/'applications'/ENTRY]
    raise LauncherError('Bản này chưa tạo được biểu tượng trên hệ điều hành của bạn. Hãy nhắn agent: "Mở bảng điều khiển."')


def create(home, platform=sys.platform):
    home = Path(home)
    wanted = targets(home, platform)
    prepare(home, wanted, platform)
    done = []; problem = None
    program, prefix = windows_program() if platform == 'win32' else (sys.executable, '')
    for path in wanted:
        try:
            place(home, path, platform, program, prefix)
            done.append(str(path))
        except OSError as exc:
            problem = exc
    if not done:
        raise LauncherError(f'Chưa tạo được biểu tượng: {problem}. Bạn vẫn mở được bằng cách nhắn agent: "Mở bảng điều khiển."')
    record(home, dict.fromkeys(done+icons(home, platform)))
    if platform.startswith('linux') and home == Path.home():
        if shutil.which('update-desktop-database'):
            try:
                subprocess.run(['update-desktop-database', str(wanted[0].parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            except (OSError, subprocess.SubprocessError):
                pass  # Chỉ để menu cập nhật sớm hơn; biểu tượng đã tạo xong.
        favorites('add')
    return dict(status(home, platform), partial=str(problem) if problem else None)


def remove(home, platform=sys.platform):
    """Chỉ xóa biểu tượng của bảng này; file khác nằm cùng chỗ được giữ nguyên."""
    root = folder(home)
    if is_link(root) or is_link(root.parent):
        raise LauncherError('Không xóa qua thư mục là liên kết: ~/.ai-os.')
    left = []
    for path in map(Path, icons(home, platform)):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            left.append(str(path))
    if left:
        raise LauncherError('Chưa gỡ được: ' + ', '.join(left))
    if platform.startswith('linux') and Path(home) == Path.home():
        if not os.path.lexists(targets(home, platform)[0]):  # File cùng tên của người khác thì giữ cả mục ghim.
            favorites('remove')
    if tray_wanted(home, platform):
        return status(home, platform)  # Khay còn dùng điểm mở và hình biểu tượng.
    for name in ('launch.py', 'icon.svg', 'icon.ico', 'panel.log', 'khong-mo-duoc.html', 'launcher.json', 'tray.lock'):
        try:
            (root/name).unlink(missing_ok=True)
        except OSError:
            pass  # File phụ đang bị giữ: vô hại khi không còn biểu tượng, lần gỡ hoặc tạo sau sẽ dọn.
    return status(home, platform)
