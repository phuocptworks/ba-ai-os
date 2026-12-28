# SPDX-License-Identifier: MIT
"""Biểu tượng ở khay hệ thống: mở bảng điều khiển và các dự án gần đây.

Máy chủ của bảng chỉ chạy khi người dùng bấm mở và vẫn tự tắt khi không dùng; phần luôn chạy chỉ là biểu tượng.
"""
import sys
sys.dont_write_bytecode = True

import os
from pathlib import Path
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import launcher  # noqa: E402
import panel  # noqa: E402
from projects import Projects  # noqa: E402
import window  # noqa: E402

RECENT = 5
CHECK_SECONDS = 2


class Tray:
    def __init__(self, home=None, idle_seconds=900):
        self.home = Path(home or Path.home()).absolute()
        self.idle = idle_seconds
        self.lock = threading.Lock()
        self.server = self.thread = None

    def running(self):
        """Máy chủ đang chạy, hoặc máy chủ mới; gọi khi đang giữ self.lock."""
        url = self.server.renew() if self.server else None
        if not url:
            self.server = panel.Server(self.home, self.idle)
            self.thread = threading.Thread(target=self.server.serve)
            self.thread.start()
            url = self.server.url
        return url

    def open(self, key=None):
        """Chạy ở luồng riêng để menu không đứng khi mở lâu."""
        threading.Thread(target=self.launch, args=(key,), daemon=True).start()

    def launch(self, key=None):
        try:
            with self.lock:
                url = self.running()
                if key:
                    with self.server.working(), self.server.lock:
                        url = self.server.open_project(key)
            if not window.show(url):
                launcher.log(self.home, 'Khay hệ thống: không mở được trình duyệt mặc định.')
        except Exception as exc:  # Không có cửa sổ để báo lỗi; ghi lại và giữ biểu tượng sống.
            launcher.log(self.home, 'Khay hệ thống: ' + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__))
            if key:
                self.launch()

    def projects(self):
        try:
            return [(p['id'], p['name']) for p in Projects(self.home).list() if p['state'] == 'ok'][:RECENT]
        except (OSError, ValueError):
            return []

    def wanted(self):
        return launcher.tray_wanted(self.home)

    def close(self, now=False):
        """now: người dùng chọn Thoát. Ngược lại thì trang đang mở vẫn dùng tiếp tới khi tự tắt."""
        with self.lock:
            if self.server and now:
                self.server.closing = True
                self.server.close_memory()
        if self.thread:
            self.thread.join()


def linux(tray):
    import gi
    gi.require_version('Gtk', '3.0')
    try:
        gi.require_version('AyatanaAppIndicator3', '0.1')
        from gi.repository import AyatanaAppIndicator3 as Indicator
    except (ValueError, ImportError):
        gi.require_version('AppIndicator3', '0.1')
        from gi.repository import AppIndicator3 as Indicator
    from gi.repository import GLib, Gtk
    import signal
    icon = Indicator.Indicator.new('ba-control-panel', str(launcher.folder(tray.home)/'icon.svg'), Indicator.IndicatorCategory.APPLICATION_STATUS)
    icon.set_title(launcher.NAME)
    icon.set_status(Indicator.IndicatorStatus.ACTIVE)
    result = {'now': False, 'projects': None}

    def item(text, action=None):
        entry = Gtk.MenuItem(label=text)
        if action:
            entry.connect('activate', lambda _: action())
        else:
            entry.set_sensitive(False)
        return entry

    def leave(now):
        result['now'] = now
        Gtk.main_quit()

    def refresh():
        # Chỉ dựng lại menu khi danh sách đổi, để menu đang mở không tự đóng.
        found = tray.projects()
        if found == result['projects']:
            return
        result['projects'] = found
        menu = Gtk.Menu()
        menu.append(item('Mở bảng điều khiển', tray.open))
        if found:
            menu.append(Gtk.SeparatorMenuItem())
            menu.append(item('Bộ nhớ dự án'))
            for key, name in found:
                menu.append(item(name, lambda key=key: tray.open(key)))
        menu.append(Gtk.SeparatorMenuItem())
        menu.append(item('Thoát', lambda: leave(True)))
        menu.show_all()
        icon.set_menu(menu)

    def tick():
        if not tray.wanted():
            leave(False)
            return False
        return True

    def slow():
        refresh()
        return True
    refresh()
    GLib.timeout_add_seconds(CHECK_SECONDS, tick)
    GLib.timeout_add_seconds(30, slow)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: leave(True))
    Gtk.main()
    icon.set_status(Indicator.IndicatorStatus.PASSIVE)
    while Gtk.events_pending():
        Gtk.main_iteration()
    return result['now']


def windows(tray):
    """Shell_NotifyIcon qua ctypes, không cần thư viện ngoài."""
    import ctypes
    from ctypes import wintypes
    LRESULT = ctypes.c_ssize_t
    PROCEDURE = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class Class(ctypes.Structure):
        _fields_ = [('style', wintypes.UINT), ('procedure', PROCEDURE), ('extra', ctypes.c_int), ('window_extra', ctypes.c_int),
                    ('instance', wintypes.HINSTANCE), ('icon', wintypes.HANDLE), ('cursor', wintypes.HANDLE), ('brush', wintypes.HANDLE),
                    ('menu', wintypes.LPCWSTR), ('name', wintypes.LPCWSTR)]

    class Data(ctypes.Structure):  # NOTIFYICONDATAW
        _fields_ = [('size', wintypes.DWORD), ('window', wintypes.HWND), ('id', wintypes.UINT), ('flags', wintypes.UINT),
                    ('message', wintypes.UINT), ('icon', wintypes.HANDLE), ('tip', wintypes.WCHAR*128), ('state', wintypes.DWORD),
                    ('mask', wintypes.DWORD), ('info', wintypes.WCHAR*256), ('version', wintypes.UINT), ('info_title', wintypes.WCHAR*64),
                    ('info_flags', wintypes.DWORD), ('guid', ctypes.c_byte*16), ('balloon', wintypes.HANDLE)]

    user = ctypes.WinDLL('user32', use_last_error=True); shell = ctypes.WinDLL('shell32'); kernel = ctypes.WinDLL('kernel32')

    def declare(library, name, result, *arguments):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
        return function
    H, U, P = wintypes.HWND, wintypes.UINT, ctypes.c_void_p
    default = declare(user, 'DefWindowProcW', LRESULT, H, U, wintypes.WPARAM, wintypes.LPARAM)
    register = declare(user, 'RegisterClassW', wintypes.ATOM, ctypes.POINTER(Class))
    create = declare(user, 'CreateWindowExW', H, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                     ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, H, wintypes.HANDLE, wintypes.HINSTANCE, P)
    destroy = declare(user, 'DestroyWindow', wintypes.BOOL, H)
    quit_loop = declare(user, 'PostQuitMessage', None, ctypes.c_int)
    get = declare(user, 'GetMessageW', ctypes.c_int, ctypes.POINTER(wintypes.MSG), H, U, U)
    dispatch = declare(user, 'DispatchMessageW', LRESULT, ctypes.POINTER(wintypes.MSG))
    post = declare(user, 'PostMessageW', wintypes.BOOL, H, U, wintypes.WPARAM, wintypes.LPARAM)
    timer = declare(user, 'SetTimer', ctypes.c_size_t, H, ctypes.c_size_t, U, P)
    registered = declare(user, 'RegisterWindowMessageW', U, wintypes.LPCWSTR)
    metric = declare(user, 'GetSystemMetrics', ctypes.c_int, ctypes.c_int)
    load = declare(user, 'LoadImageW', wintypes.HANDLE, wintypes.HINSTANCE, wintypes.LPCWSTR, U, ctypes.c_int, ctypes.c_int, U)
    new_menu = declare(user, 'CreatePopupMenu', wintypes.HANDLE)
    append = declare(user, 'AppendMenuW', wintypes.BOOL, wintypes.HANDLE, U, ctypes.c_size_t, wintypes.LPCWSTR)
    main_item = declare(user, 'SetMenuDefaultItem', wintypes.BOOL, wintypes.HANDLE, U, U)
    track = declare(user, 'TrackPopupMenu', ctypes.c_int, wintypes.HANDLE, U, ctypes.c_int, ctypes.c_int, ctypes.c_int, H, P)
    free_menu = declare(user, 'DestroyMenu', wintypes.BOOL, wintypes.HANDLE)
    front = declare(user, 'SetForegroundWindow', wintypes.BOOL, H)
    cursor = declare(user, 'GetCursorPos', wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
    notify = declare(shell, 'Shell_NotifyIconW', wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(Data))
    module = declare(kernel, 'GetModuleHandleW', wintypes.HINSTANCE, wintypes.LPCWSTR)

    DESTROY, TIMER, CALLBACK, LEFT, RIGHT = 0x0002, 0x0113, 0x8001, 0x0202, 0x0205
    restarted = registered('TaskbarCreated')  # Explorer khởi động lại thì phải thêm lại biểu tượng.
    data = Data(); result = {'now': False}

    def show_menu(handle):
        found = tray.projects(); menu = new_menu()
        append(menu, 0, 1, 'Mở bảng điều khiển')
        main_item(menu, 1, 0)
        if found:
            append(menu, 0x800, 0, None)
            append(menu, 0x3, 0, 'Bộ nhớ dự án')
            for number, (_, name) in enumerate(found):
                append(menu, 0, 10+number, name.replace('&', '&&'))
        append(menu, 0x800, 0, None)
        append(menu, 0, 2, 'Thoát')
        point = wintypes.POINT(); cursor(ctypes.byref(point))
        front(handle)  # Thiếu bước này thì bấm ra ngoài menu không đóng.
        chosen = track(menu, 0x0102, point.x, point.y, 0, handle, None)
        post(handle, 0, 0, 0)
        free_menu(menu)
        if chosen == 1:
            tray.open()
        elif chosen == 2:
            result['now'] = True
            destroy(handle)
        elif chosen >= 10:
            tray.open(found[chosen-10][0])

    def procedure(handle, message, wide, long):
        if message == CALLBACK and long & 0xFFFF == LEFT:
            tray.open()
        elif message == CALLBACK and long & 0xFFFF == RIGHT:
            show_menu(handle)
        elif message == restarted:
            notify(0, ctypes.byref(data))
        elif message == TIMER:
            if not tray.wanted():
                destroy(handle)
        elif message == DESTROY:
            notify(2, ctypes.byref(data))
            quit_loop(0)
        else:
            return default(handle, message, wide, long)
        return 0

    kept = PROCEDURE(procedure)  # Giữ tham chiếu, nếu không Python sẽ dọn hàm khi Windows còn gọi.
    instance = module(None)
    kind = Class(procedure=kept, instance=instance, name='BaControlPanelTray')
    if not register(ctypes.byref(kind)):
        raise OSError('Không tạo được cửa sổ khay')
    handle = create(0, kind.name, launcher.NAME, 0, 0, 0, 0, 0, None, None, instance, None)
    if not handle:
        raise OSError('Không tạo được cửa sổ khay')
    picture = load(None, str(launcher.folder(tray.home)/'icon.ico'), 1, metric(49), metric(50), 0x10)
    data.size, data.window, data.id, data.flags, data.message, data.icon, data.tip = ctypes.sizeof(Data), handle, 1, 7, CALLBACK, picture, launcher.NAME
    notify(0, ctypes.byref(data))  # Lúc mới đăng nhập Explorer có thể chưa sẵn sàng; TaskbarCreated sẽ thêm lại.
    timer(handle, 1, CHECK_SECONDS*1000, None)
    message = wintypes.MSG()
    while get(ctypes.byref(message), None, 0, 0) > 0:
        dispatch(ctypes.byref(message))
    return result['now']


def single(home):
    """Khóa để mỗi người dùng chỉ có một biểu tượng; hệ điều hành tự nhả khóa khi tiến trình dừng."""
    stream = open(launcher.folder(home)/'tray.lock', 'a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        return None
    return stream


def main(home=None):
    home = Path(home or Path.home()).absolute()
    if not launcher.tray_wanted(home):
        return 0
    lock = single(home)
    if not lock:
        return 0
    try:
        tray = Tray(home)
        now = windows(tray) if sys.platform == 'win32' else linux(tray)
    finally:
        lock.close()  # Nhả trước khi chờ trang đang mở, để bật lại khay thì biểu tượng mới hiện ngay.
    tray.close(now)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
