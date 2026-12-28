# SPDX-License-Identifier: MIT
"""Tạo và gỡ biểu tượng mở bảng điều khiển. Có sổ riêng, không thuộc sổ cài của agent nào."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from inventory import is_link, read_json

HERE = Path(__file__).resolve().parent
NAME = 'Bảng điều khiển BA'


class LauncherError(ValueError):
    pass


def folder(home):
    return Path(home)/'.ai-os/panel'


def recorded(home):
    data, _ = read_json(folder(home)/'launcher.json')
    files = (data or {}).get('files')
    return [f for f in files if isinstance(f, str) and Path(f).is_absolute()] if isinstance(files, list) else []


def status(home, platform=sys.platform):
    files = [f for f in recorded(home) if os.path.lexists(f)]
    return {'supported': platform == 'win32' or platform.startswith('linux'), 'created': bool(files), 'files': files,
            'desktop': platform == 'win32'}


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

    ole = ctypes.windll.ole32
    ole.CoInitialize.argtypes = [ctypes.c_void_p]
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


def windows_program():
    """Ưu tiên pyw: nó tự chọn Python mới nhất nên biểu tượng sống qua lần nâng cấp Python."""
    pyw = shutil.which('pyw')
    if pyw:
        return pyw, '-3 '
    quiet = Path(sys.executable).with_name('pythonw.exe')
    return str(quiet if quiet.is_file() else sys.executable), ''


def desktop_entry(home, script, icon):
    def quoted(value):
        # Quy tắc Exec của Desktop Entry: thoát \\ " ` $ trong nháy kép, rồi nhân đôi % và \\.
        for c in '\\"`$':
            value = value.replace(c, '\\'+c)
        return '"' + value.replace('%', '%%') + '"'
    command = f'{quoted(sys.executable)} -B {quoted(str(script))}'.replace('\\', '\\\\')
    return ('[Desktop Entry]\nType=Application\nName=' + NAME + '\nComment=Xem tình trạng bộ ba-ai-os và mở bộ nhớ dự án\n'
            'Exec=' + command + '\nIcon=' + str(icon).replace('\\', '\\\\') + '\nTerminal=false\nCategories=Office;\n'
            'Keywords=BA;skill;bo nho;bảng điều khiển;\n')


def targets(home, platform=sys.platform):
    if platform == 'win32':
        return [known_folder('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')/(NAME+'.lnk'),
                known_folder('A77F5D77-2E2B-44C3-A6A2-ABA601054A51')/(NAME+'.lnk')]
    if platform.startswith('linux'):
        data = os.environ.get('XDG_DATA_HOME')
        base = Path(data) if data and Path(data).is_absolute() and Path(home) == Path.home() else Path(home)/'.local/share'
        return [base/'applications/ba-control-panel.desktop']
    raise LauncherError('Bản này chưa tạo được biểu tượng trên hệ điều hành của bạn. Hãy nhắn agent: "Mở bảng điều khiển."')


def create(home, platform=sys.platform):
    home = Path(home)
    root = folder(home)
    old = recorded(home)
    wanted = targets(home, platform)
    for path in wanted:
        if os.path.lexists(path) and str(path) not in old:
            raise LauncherError(f'Đã có sẵn "{path.name}" không do bảng này tạo, nên không ghi đè. Hãy đổi tên file đó rồi thử lại.')
    if is_link(root) or is_link(root.parent):
        raise LauncherError('Không ghi qua thư mục là liên kết: ~/.ai-os.')
    root.mkdir(parents=True, exist_ok=True)
    icon = root/('icon.ico' if platform == 'win32' else 'icon.svg')
    for source, target in ((HERE/'launch.py', root/'launch.py'), (HERE/'ui'/icon.name, icon)):
        if is_link(target):
            raise LauncherError('Không ghi qua file là liên kết trong ~/.ai-os/panel.')
        shutil.copyfile(source, target)
    done = []; problem = None
    for path in wanted:
        try:
            if platform == 'win32':
                program, prefix = windows_program()
                write_shortcut(path, program, prefix + f'-B "{root/"launch.py"}"', str(icon), str(root))
                # App đóng gói (Claude Desktop, Python của Store) có thể chuyển file sang vùng riêng của nó.
                if '\\packages\\' in os.path.realpath(path).casefold():
                    path.unlink(missing_ok=True)
                    raise OSError('Windows chuyển biểu tượng vào vùng riêng của ứng dụng')
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(desktop_entry(home, root/'launch.py', icon), encoding='utf-8')
            if not path.is_file():
                raise OSError('Không thấy biểu tượng sau khi tạo')
            done.append(str(path))
        except OSError as exc:
            problem = exc
    kept = [f for f in old if f not in done and os.path.lexists(f)]
    if done:
        (root/'launcher.json').write_text(json.dumps({'schema': 1, 'files': done+kept}, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        raise LauncherError(f'Chưa tạo được biểu tượng: {problem}. Bạn vẫn mở được bằng cách nhắn agent: "Mở bảng điều khiển."')
    if platform.startswith('linux') and shutil.which('update-desktop-database') and home == Path.home():
        subprocess.run(['update-desktop-database', str(wanted[0].parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return dict(status(home, platform), partial=str(problem) if problem else None)


def remove(home, platform=sys.platform):
    """Chỉ xóa đúng file đã ghi trong sổ của mình."""
    left = []
    for path in map(Path, recorded(home)):
        if path.name not in (NAME+'.lnk', 'ba-control-panel.desktop'):
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            left.append(str(path))
    if left:
        raise LauncherError('Chưa gỡ được: ' + ', '.join(left))
    for name in ('launcher.json', 'launch.py', 'icon.svg', 'icon.ico', 'panel.log', 'khong-mo-duoc.html'):
        (folder(home)/name).unlink(missing_ok=True)
    return status(home, platform)
