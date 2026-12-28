# SPDX-License-Identifier: MIT
"""Mở bảng điều khiển thành một cửa sổ riêng như ứng dụng, khi trình duyệt mặc định làm được."""
import os
import shutil
import subprocess
import sys
import webbrowser

# Nhóm Chromium có chế độ --app: cửa sổ không có thanh địa chỉ và có biểu tượng riêng trên dock, taskbar.
LINUX = {'microsoft-edge': ('microsoft-edge', 'microsoft-edge-stable'), 'com.microsoft.edge': ('microsoft-edge', 'microsoft-edge-stable'),
         'google-chrome': ('google-chrome', 'google-chrome-stable'), 'com.google.chrome': ('google-chrome', 'google-chrome-stable'),
         'brave-browser': ('brave-browser',), 'com.brave.browser': ('brave-browser',), 'chromium-browser': ('chromium-browser', 'chromium'), 'chromium': ('chromium',)}
WINDOWS = {'MSEdgeHTM': 'msedge.exe', 'ChromeHTML': 'chrome.exe', 'BraveHTML': 'brave.exe'}


def windows_browser():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice') as key:
        chosen = winreg.QueryValueEx(key, 'ProgId')[0]
    program = next((exe for prefix, exe in WINDOWS.items() if str(chosen).startswith(prefix)), None)
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE) if program else ():
        try:
            path = winreg.QueryValue(root, 'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\'+program)
            path = os.path.expandvars(path.strip().strip('"'))
        except OSError:
            continue
        if os.path.isfile(path):
            return path
    return None


def app_browser(platform=sys.platform):
    """Trình duyệt mặc định nếu mở được dạng ứng dụng; không tự đổi sang trình duyệt khác."""
    try:
        if platform == 'win32':
            return windows_browser()
        if platform.startswith('linux'):
            name = subprocess.run(['xdg-settings', 'get', 'default-web-browser'], capture_output=True, encoding='utf-8', timeout=5).stdout
            return next((p for p in map(shutil.which, LINUX.get(name.strip().casefold().removesuffix('.desktop'), ())) if p), None)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def show(url):
    """True khi đã nhờ được trình duyệt mở trang."""
    program = app_browser()
    if program:
        try:
            subprocess.Popen([program, '--app='+url, '--window-size=1280,880'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError:
            pass
    try:
        return webbrowser.open(url)
    except (webbrowser.Error, OSError):
        return False
