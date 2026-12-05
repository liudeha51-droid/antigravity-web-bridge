import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
KEYEVENTF_KEYUP = 0x0002
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

def find_musework_hwnd():
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    found = []

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if "musework" in buf.value.lower():
                    found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found[0] if found else (None, "")

def set_clipboard(text: str) -> bool:
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(0):
        return False
    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)
        user32.SetClipboardData(CF_UNICODETEXT, h_mem)
        return True
    finally:
        user32.CloseClipboard()

def press_vk(vk: int):
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)

def press_combo(mod_vk: int, key_vk: int):
    user32.keybd_event(mod_vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(key_vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(key_vk, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)
    user32.keybd_event(mod_vk, 0, KEYEVENTF_KEYUP, 0)

def send_to_musework(text: str) -> str:
    hwnd, title = find_musework_hwnd()
    if not hwnd:
        raise RuntimeError("未找到正在运行的 MuseWork 桌面窗口，请先在本机打开 MuseWork 并保持桌面解锁。")

    # Restore and bring MuseWork window to foreground
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)

    # Click near bottom-center of the MuseWork window to focus its chat input box
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    cx = int((rect.left + rect.right) / 2)
    cy = int(rect.bottom - 90)
    user32.SetCursorPos(cx, cy)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.02)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.15)

    if not set_clipboard(text):
        raise RuntimeError("写入剪贴板失败，无法向 MuseWork 粘贴消息。")
    time.sleep(0.05)
    press_combo(0x11, 0x56)  # Ctrl+V
    time.sleep(0.08)
    press_vk(0x0D)  # Enter

    return f"已将消息发送到本机 MuseWork 窗口（{title}），请在 MuseWork 桌面窗口查看实时生成结果。"
