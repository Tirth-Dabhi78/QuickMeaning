"""WordPop: select a word in any Windows app and see its meaning."""
import ctypes
import os
import queue
import threading
import time
import tkinter as tk
from ctypes import wintypes

import pyperclip
from pynput import keyboard, mouse

from lookup import clean_word, meanings

user32 = ctypes.windll.user32
try:  # keep mouse and window coordinates the same on scaled screens
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

# Never send Ctrl+C here: terminals, desktop and File Explorer
SKIP = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "mintty",
        "VirtualConsoleClass", "PuTTY", "Progman", "WorkerW",
        "CabinetWClass", "Shell_TrayWnd"}


def safe_to_copy():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, name, 256)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return name.value not in SKIP and pid.value != os.getpid()


def selected_text():
    """Copy the selection, then put the old text clipboard back."""
    # An image or file on the clipboard cannot be restored, so leave it alone
    if user32.CountClipboardFormats() and not user32.IsClipboardFormatAvailable(13):
        return None
    old = pyperclip.paste()
    before = user32.GetClipboardSequenceNumber()
    kb = keyboard.Controller()
    c_key = keyboard.KeyCode.from_vk(0x43)
    with kb.pressed(keyboard.Key.ctrl):
        kb.press(c_key)
        kb.release(c_key)
    for _ in range(30):
        time.sleep(0.02)
        if user32.GetClipboardSequenceNumber() != before:
            time.sleep(0.03)
            try:
                return pyperclip.paste()
            finally:
                pyperclip.copy(old)
    return None  # nothing was copied


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("WordPop")
        self.root.geometry("260x130")
        self.root.resizable(False, False)
        self.button = tk.Button(self.root, font=("Segoe UI", 16, "bold"),
                                fg="white", command=self.toggle)
        self.button.pack(expand=True, fill="both", padx=20, pady=(20, 5))
        tk.Label(self.root, text="Double-click a word while On").pack(pady=(0, 8))

        self.popup = tk.Toplevel(self.root)
        self.popup.overrideredirect(True)
        self.popup.geometry("+-10000+-10000")  # "hidden" means off screen
        self.label = tk.Label(self.popup, font=("Segoe UI", 11), justify="left",
                              wraplength=360, bg="#fffbe6", fg="#222",
                              padx=12, pady=8, relief="solid", borderwidth=1)
        self.label.pack()
        self.popup.update()
        self.hwnd = user32.GetAncestor(self.popup.winfo_id(), 2)
        style = user32.GetWindowLongW(self.hwnd, -20)
        # no focus stealing, no taskbar entry
        user32.SetWindowLongW(self.hwnd, -20, style | 0x08000000 | 0x00000080)

        self.enabled = False
        self.visible = False
        self.listeners = []
        self.events = queue.Queue()
        self.down = (0, 0)
        self.last_click = (0.0, 0, 0)
        self.button_text()
        threading.Thread(target=meanings, args=("book",), daemon=True).start()  # preload
        self.root.after(30, self.poll)

    def button_text(self):
        self.button.config(text="ON" if self.enabled else "OFF",
                           bg="#2e7d32" if self.enabled else "#777")

    def toggle(self):
        self.enabled = not self.enabled
        if self.enabled:
            self.listeners = [
                mouse.Listener(on_click=self.on_click),
                keyboard.Listener(on_press=self.on_key),
            ]
            for listener in self.listeners:
                listener.start()
        else:
            for listener in self.listeners:
                listener.stop()
            self.hide()
        self.button_text()

    # Listener threads only add to the queue, so the mouse never lags
    def on_click(self, x, y, button, pressed, *_):
        if button == mouse.Button.left:
            self.events.put(("down" if pressed else "up", x, y))

    def on_key(self, key, *_):
        if key == keyboard.Key.esc:
            self.events.put(("esc", 0, 0))

    def poll(self):
        while not self.events.empty():
            kind, x, y = self.events.get()
            if kind == "esc":
                self.hide()
            elif not self.enabled:
                continue
            elif kind == "down":
                self.down = (x, y)
                if not self.inside(x, y):
                    self.hide()
            elif not self.inside(x, y):
                self.released(x, y)
        self.root.after(30, self.poll)

    def released(self, x, y):
        now = time.time()
        then, lx, ly = self.last_click
        dragged = abs(x - self.down[0]) > 8
        double = now - then < 0.5 and abs(x - lx) < 5 and abs(y - ly) < 5
        self.last_click = (now, x, y)
        if dragged or double:
            self.root.after(120, self.look_up, x, y)

    def look_up(self, x, y):
        if not self.enabled or not safe_to_copy():
            return
        try:
            word = clean_word(selected_text() or "")
        except pyperclip.PyperclipException:
            return
        if not word:
            return
        try:
            found = meanings(word)
            lines = [f"({pos}) {base}: {text}" for pos, base, text in found]
            body = "\n".join(lines) or "No meaning found"
        except LookupError:
            body = "Dictionary data missing. Run: python download_data.py"
        self.show(f"{word}\n{body}", x, y)

    def show(self, text, x, y):
        self.label.config(text=text)
        self.popup.update_idletasks()
        w, h = self.label.winfo_reqwidth(), self.label.winfo_reqheight()
        # edges of the whole desktop, including extra monitors
        left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        px = max(left, min(x + 10, left + width - w))
        py = y + 20 if y + 20 + h < top + height - 50 else y - h - 20
        self.popup.geometry(f"+{px}+{py}")
        self.popup.update_idletasks()
        user32.SetWindowPos(self.hwnd, wintypes.HWND(-1), px, py, 0, 0, 0x0011)
        self.visible = True

    def hide(self):
        self.popup.geometry("+-10000+-10000")
        self.visible = False

    def inside(self, x, y):
        if not self.visible:
            return False
        px, py = self.popup.winfo_rootx(), self.popup.winfo_rooty()
        return (px <= x <= px + self.popup.winfo_width()
                and py <= y <= py + self.popup.winfo_height())


if __name__ == "__main__":
    App().root.mainloop()
