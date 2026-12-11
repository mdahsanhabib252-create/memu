import ctypes
import os
import re
import shutil
import string
import subprocess
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    import winreg
except ImportError:
    winreg = None

DESKTOP_DIR = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Desktop")
LOG_FILE = os.path.join(DESKTOP_DIR, "vm_automation.log")
TARGET_LINK = "https://t.me/ahasan24"
MAX_VM_COUNT = 6


class SilentMessageBox:
    """কোনো উইন্ডোজ সিস্টেম সাউন্ড ছাড়াই ক্লিন ডার্ক-থিম পপআপ দেখায়।"""

    @staticmethod
    def _show(title, message, kind="info", yes_no=False):
        parent = tk._default_root
        if parent is None or not parent.winfo_exists():
            return False if yes_no else None

        palette = {
            "info": ("#38BDF8", "#0EA5E9", "ℹ"),
            "warning": ("#FBBF24", "#D97706", "⚠"),
            "error": ("#F87171", "#DC2626", "✖"),
            "question": ("#A78BFA", "#7C3AED", "❓"),
        }
        accent, btn_bg, icon = palette.get(kind, palette["info"])

        dlg = tk.Toplevel(parent)
        dlg.title(title)
        dlg.configure(bg="#0F172A")
        dlg.resizable(False, False)
        dlg.transient(parent)

        result = {"val": False}

        outer = tk.Frame(dlg, bg=accent, padx=1, pady=1)
        outer.pack(fill="both", expand=True, padx=10, pady=10)
        body = tk.Frame(outer, bg="#162033", padx=16, pady=14)
        body.pack(fill="both", expand=True)

        head = tk.Frame(body, bg="#162033")
        head.pack(fill="x", pady=(0, 8))
        tk.Label(head, text=icon, bg="#162033", fg=accent, font=("Segoe UI", 13, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg="#162033", fg="#FFFFFF", font=("Segoe UI", 10, "bold")).pack(side="left")

        tk.Label(
            body,
            text=message,
            bg="#162033",
            fg="#E2E8F0",
            font=("Segoe UI", 9),
            justify="left",
            wraplength=360,
        ).pack(anchor="w", pady=(0, 14))

        btn_row = tk.Frame(body, bg="#162033")
        btn_row.pack(fill="x")

        def close_with(val):
            result["val"] = val
            try:
                dlg.grab_release()
            except Exception:
                pass
            dlg.destroy()

        if yes_no:
            tk.Button(
                btn_row, text="না (No)", font=("Segoe UI", 9, "bold"),
                bg="#334155", fg="#E2E8F0", activebackground="#475569", activeforeground="#FFFFFF",
                relief="flat", bd=0, padx=14, pady=5, cursor="hand2",
                command=lambda: close_with(False),
            ).pack(side="right", padx=(8, 0))
            tk.Button(
                btn_row, text="হ্যাঁ (Yes)", font=("Segoe UI", 9, "bold"),
                bg=btn_bg, fg="#FFFFFF", activebackground=accent, activeforeground="#FFFFFF",
                relief="flat", bd=0, padx=14, pady=5, cursor="hand2",
                command=lambda: close_with(True),
            ).pack(side="right")
        else:
            tk.Button(
                btn_row, text="OK", font=("Segoe UI", 9, "bold"),
                bg=btn_bg, fg="#FFFFFF", activebackground=accent, activeforeground="#FFFFFF",
                relief="flat", bd=0, padx=20, pady=5, cursor="hand2",
                command=lambda: close_with(True),
            ).pack(side="right")

        dlg.protocol("WM_DELETE_WINDOW", lambda: close_with(False))
        dlg.bind("<Escape>", lambda _e: close_with(False))
        dlg.bind("<Return>", lambda _e: close_with(True))

        dlg.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        dw = dlg.winfo_reqwidth()
        dh = dlg.winfo_reqheight()
        x = px + max(0, (pw - dw) // 2)
        y = py + max(0, (ph - dh) // 2)
        dlg.geometry(f"+{x}+{y}")

        dlg.grab_set()
        dlg.focus_force()
        parent.wait_window(dlg)
        return result["val"] if yes_no else "ok"

    @classmethod
    def showinfo(cls, title, message):
        return cls._show(title, message, kind="info", yes_no=False)

    @classmethod
    def showwarning(cls, title, message):
        return cls._show(title, message, kind="warning", yes_no=False)

    @classmethod
    def showerror(cls, title, message):
        return cls._show(title, message, kind="error", yes_no=False)

    @classmethod
    def askyesno(cls, title, message):
        return cls._show(title, message, kind="question", yes_no=True)


# সব পপআপ সাইলেন্ট (সাউন্ড ছাড়া) করতে messagebox-কে SilentMessageBox দিয়ে রিপ্লেস করা হলো
messagebox = SilentMessageBox


class AutomationStoppedError(Exception):
    """ব্যবহারকারী Stop Automation বাটন চাপলে অটোমেশন থামানোর জন্য কাস্টম এক্সেপশন।"""


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def get_window_rect(hwnd):
    """Win32 API দিয়ে উইন্ডোর স্ক্রিন পজিশন (left, top) বের করে।"""
    if not hwnd or hwnd <= 0:
        return (99999, 99999)
    try:
        rect = RECT()
        if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return (rect.left, rect.top)
    except Exception:
        pass
    return (99999, 99999)


def get_window_full_rect(hwnd):
    """Win32 API দিয়ে উইন্ডোর (left, top, right, bottom) বের করে।"""
    if not hwnd or hwnd <= 0:
        return None
    try:
        rect = RECT()
        if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        pass
    return None


def get_work_area():
    """টাস্কবার বাদে স্ক্রিনের কাজ করার এরিয়া (left, top, right, bottom) বের করে।"""
    SPI_GETWORKAREA = 0x0030
    rect = RECT()
    try:
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        pass
    return (0, 0, 1920, 1040)


def move_window_position(hwnd, x, y):
    """Win32 API দিয়ে উইন্ডোর সাইজ ঠিক রেখে নির্দিষ্ট (x, y) পজিশনে বসায়।"""
    if not hwnd or hwnd <= 0:
        return False
    try:
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        return bool(user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE))
    except Exception:
        return False


def set_windows_clipboard(text):
    """
    সরাসরি Win32 API দিয়ে উইন্ডোজ ক্লিপবোর্ড সম্পূর্ণ খালি করে শুধু নির্দিষ্ট টেক্সট কপি করে।
    এতে Email আর Password কখনো একসাথে পেস্ট হওয়ার সম্ভাবনা থাকে না।
    """
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    data = (text + "\0").encode("utf-16-le")
    for _ in range(5):
        if user32.OpenClipboard(0):
            try:
                user32.EmptyClipboard()
                h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                if not h_mem:
                    return False
                ptr = kernel32.GlobalLock(h_mem)
                if not ptr:
                    return False
                try:
                    ctypes.memmove(ptr, data, len(data))
                finally:
                    kernel32.GlobalUnlock(h_mem)
                user32.SetClipboardData(CF_UNICODETEXT, h_mem)
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.04)
    return False


def focus_window(hwnd):
    """নির্দিষ্ট MEmu VM উইন্ডোকে সামনে (Foreground) আনে যাতে উইন্ডোজ ক্লিপবোর্ড সাথে সাথে MEmu-তে সিঙ্ক হয়।"""
    if not hwnd or hwnd <= 0:
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        SW_RESTORE = 9

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)

        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False


def find_hwnd_by_title(title_hint):
    """listvms থেকে hwnd না পাওয়া গেলে উইন্ডোর টাইটেল দিয়ে MEmu উইন্ডো খুঁজে বের করে।"""
    if not title_hint:
        return 0
    matched = []
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def callback(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if title_hint.lower() in buf.value.lower():
                        matched.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(callback), 0)
    except Exception:
        return 0
    return matched[0] if matched else 0


def is_process_running(exe_name):
    """নির্দিষ্ট প্রসেস (যেমন MEmuConsole.exe) আগে থেকেই চালু আছে কিনা তা যাচাই করে।"""
    try:
        res = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return exe_name.lower() in (res.stdout or "").lower()
    except Exception:
        return False


def find_memu_dir():
    """যেকোনো পিসির রেজিস্ট্রি বা ড্রাইভ থেকে অটোমেটিক MEmu ফোল্ডার খুঁজে বের করে।"""
    def is_valid(path):
        return bool(path) and os.path.isfile(os.path.join(path, "memuc.exe")) and os.path.isfile(os.path.join(path, "MEmuConsole.exe"))

    if is_valid(r"C:\Microvirt\MEmu"):
        return r"C:\Microvirt\MEmu"

    memuc_in_path = shutil.which("memuc.exe")
    if memuc_in_path and is_valid(os.path.dirname(memuc_in_path)):
        return os.path.dirname(memuc_in_path)

    if winreg is not None:
        reg_paths = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MEmu"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\MEmu"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MEmu"),
        ]
        for hive, subkey in reg_paths:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    for val_name in ("InstallLocation", "DisplayIcon"):
                        try:
                            val, _ = winreg.QueryValueEx(key, val_name)
                            if not val:
                                continue
                            clean = val.strip().strip('"')
                            if clean.lower().endswith(".exe"):
                                clean = os.path.dirname(clean)
                            for cand in (clean, os.path.join(clean, "MEmu")):
                                if is_valid(cand):
                                    return cand
                        except OSError:
                            continue
            except OSError:
                continue

    subpaths = [
        os.path.join("Microvirt", "MEmu"),
        os.path.join("Program Files", "Microvirt", "MEmu"),
        os.path.join("Program Files (x86)", "Microvirt", "MEmu"),
        "MEmu",
    ]
    for letter in string.ascii_uppercase:
        root_dir = f"{letter}:\\"
        if not os.path.exists(root_dir):
            continue
        for sp in subpaths:
            cand = os.path.join(root_dir, sp)
            if is_valid(cand):
                return cand
    return ""


def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def blend_hex(c1, c2, ratio):
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * ratio)
    g = int(g1 + (g2 - g1) * ratio)
    b = int(b1 + (b2 - b1) * ratio)
    return f"#{r:02x}{g:02x}{b:02x}"


class SmoothHoverButton:
    """
    জিরো-শিফট জুম-ইন + ডুয়াল-লেয়ার নিওন গ্লোয়িং + কালার ওয়েভ বাটন।
    wrapper ফ্রেমের সাইজ স্থায়ীভাবে লক (propagate=False) থাকে, তাই বাটন জুম-ইন/আউট হলে
    নিচের বা পাশের কোনো এলিমেন্ট এক পিক্সেলও নড়াচড়া করবে না।
    """
    _instances = []

    def __init__(self, parent, text, command, normal_bg, hover_bg, normal_border, hover_border,
                 fg="#FFFFFF", font=("Segoe UI", 9, "bold"), padx=12, pady=6, parent_bg="#162033",
                 zoom_px=6, zoom_font_delta=1):
        self.normal_bg = normal_bg
        self.hover_bg = hover_bg
        self.normal_border = normal_border
        self.hover_border = hover_border
        self.parent_bg = parent_bg
        self.base_fg = fg
        self.progress = 0.0
        self.target = 0.0
        self.pulse_phase = 0
        self.is_hovered = False
        self.anim_job = None
        self.override_bg = None
        self.override_border = None

        font_family = font[0] if len(font) > 0 else "Segoe UI"
        font_size = font[1] if len(font) > 1 else 9
        font_weight = font[2] if len(font) > 2 else "bold"
        self.zoom_px = max(0, int(zoom_px))
        self.font_normal = (font_family, font_size, font_weight)
        self.font_zoom = (font_family, font_size + int(zoom_font_delta), "bold")

        # বাইরের ফিক্সড স্লট — এর সাইজ কখনো বদলাবে না, তাই পাশের/নিচের কিছু নড়বে না
        self.wrapper = tk.Frame(parent, bg=parent_bg, bd=0, highlightthickness=0)

        # ডুয়াল-লেয়ার গ্লোয়িং ফ্রেম (বাইরের সফট অরা + ভেতরের ব্রাইট নিওন বর্ডার)
        self.glow_outer = tk.Frame(self.wrapper, bg=blend_hex(parent_bg, normal_border, 0.40), padx=1, pady=1)
        self.glow_inner = tk.Frame(self.glow_outer, bg=normal_border, padx=1, pady=1)
        self.glow_inner.pack(fill="both", expand=True)

        self.btn = tk.Button(
            self.glow_inner,
            text=text,
            font=self.font_normal,
            bg=normal_bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground="#FFFFFF",
            disabledforeground="#9CA3AF",
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            command=command,
        )
        self.btn.pack(fill="both", expand=True)

        # স্বাভাবিক সাইজ মেপে জুম-ইন ও গ্লো-এর জন্য স্থায়ী জায়গা রিজার্ভ করা
        req_w = max(self.btn.winfo_reqwidth(), 44)
        req_h = max(self.btn.winfo_reqheight(), 24)
        self.slot_w = req_w + 10
        self.slot_h = req_h + 8
        self.avail_w = self.slot_w
        self.avail_h = self.slot_h

        # ভেতরের প্যাডিং ০ করে place দিয়ে নিখুঁত পিক্সেল-জুম কন্ট্রোল
        self.btn.configure(padx=0, pady=0)
        self.wrapper.configure(width=self.slot_w, height=self.slot_h)
        self.wrapper.pack_propagate(False)
        self.wrapper.grid_propagate(False)

        self._apply_geometry()
        self.wrapper.bind("<Configure>", self._on_wrapper_configure)

        for widget in (self.btn, self.glow_inner, self.glow_outer):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

        SmoothHoverButton._instances.append(self)

    def _on_wrapper_configure(self, event):
        if event.width > 10 and event.height > 10:
            self.avail_w = event.width
            self.avail_h = event.height
            self._apply_geometry()

    def _apply_geometry(self):
        if not self.glow_outer.winfo_exists():
            return
        # বিশ্রাম অবস্থায় zoom_px ছোট থাকে, হোভারে স্মুথলি +zoom_px জুম-ইন হয় (বাইরের স্লট স্থির রেখে)
        z = self.zoom_px
        cur_w = max(20, int(round(self.avail_w - z + z * self.progress)))
        cur_h = max(18, int(round(self.avail_h - z + z * self.progress)))
        self.glow_outer.place(relx=0.5, rely=0.5, anchor="center", width=cur_w, height=cur_h)

    def _on_enter(self, _event=None):
        if str(self.btn.cget("state")) == "disabled":
            return
        self.is_hovered = True
        self.target = 1.0
        self._step_animation()

    def _on_leave(self, _event=None):
        self.is_hovered = False
        self.target = 0.0
        self._step_animation()

    def set_theme_colors(self, normal_bg, hover_bg, normal_border, hover_border, text=None):
        self.normal_bg = normal_bg
        self.hover_bg = hover_bg
        self.normal_border = normal_border
        self.hover_border = hover_border
        self.override_bg = None
        self.override_border = None
        if text is not None:
            self.btn.configure(text=text)
        if not self.is_hovered:
            self.btn.configure(bg=normal_bg)
            self.glow_inner.configure(bg=normal_border)
            self.glow_outer.configure(bg=blend_hex(self.parent_bg, normal_border, 0.42))

    def set_override_visual(self, text, bg, border):
        self.override_bg = bg
        self.override_border = border
        self.btn.configure(text=text, bg=bg)
        self.glow_inner.configure(bg=border)
        self.glow_outer.configure(bg=blend_hex(self.parent_bg, border, 0.65))

    def clear_override_visual(self, text=None):
        self.override_bg = None
        self.override_border = None
        if text is not None:
            self.btn.configure(text=text)
        self.btn.configure(bg=self.normal_bg)
        self.glow_inner.configure(bg=self.normal_border)
        self.glow_outer.configure(bg=blend_hex(self.parent_bg, self.normal_border, 0.42))

    def apply_ambient_glow(self, wave_ratio):
        """হোভার ছাড়াও সব অ্যাক্টিভ বাটনে হালকা সফট গ্লোয়িং অ্যানিমেশন চালায়।"""
        if not self.btn.winfo_exists():
            return
        if self.is_hovered or self.progress > 0.02:
            return
        if str(self.btn.cget("state")) == "disabled":
            if self.override_border:
                outer_c = blend_hex(self.parent_bg, self.override_border, 0.35 + 0.45 * wave_ratio)
                inner_c = blend_hex(self.override_border, "#FFFFFF", 0.25 * wave_ratio)
                self.glow_outer.configure(bg=outer_c)
                self.glow_inner.configure(bg=inner_c)
            return
        outer_c = blend_hex(self.parent_bg, self.hover_border, 0.22 + 0.40 * wave_ratio)
        inner_c = blend_hex(self.normal_border, self.hover_border, 0.30 + 0.55 * wave_ratio)
        self.glow_outer.configure(bg=outer_c)
        self.glow_inner.configure(bg=inner_c)

    def _step_animation(self):
        if self.anim_job is not None:
            try:
                self.btn.after_cancel(self.anim_job)
            except Exception:
                pass
            self.anim_job = None

        if not self.btn.winfo_exists():
            return

        step = 0.22
        if self.progress < self.target:
            self.progress = min(1.0, self.progress + step)
        elif self.progress > self.target:
            self.progress = max(0.0, self.progress - step)

        # হোভার অবস্থায় স্মুথ কালার ওয়েভ + ডুয়াল-লেয়ার নিওন গ্লো + জুম-ইন
        if self.is_hovered and self.progress >= 0.99:
            self.pulse_phase = (self.pulse_phase + 1) % 24
            wave = self.pulse_phase / 12.0
            if wave > 1.0:
                wave = 2.0 - wave
            bg = blend_hex(self.hover_bg, self.hover_border, wave * 0.30)
            inner_border = blend_hex(self.hover_border, "#FFFFFF", 0.25 + wave * 0.55)
            outer_glow = blend_hex(self.normal_border, self.hover_border, 0.55 + wave * 0.45)
        else:
            bg = blend_hex(self.normal_bg, self.hover_bg, self.progress)
            inner_border = blend_hex(self.normal_border, self.hover_border, self.progress)
            outer_glow = blend_hex(
                blend_hex(self.parent_bg, self.normal_border, 0.35),
                self.hover_border,
                self.progress,
            )

        glow_pad = 2 if self.progress > 0.45 else 1
        cur_font = self.font_zoom if self.progress > 0.55 else self.font_normal
        cur_fg = "#FFFFFF" if self.progress > 0.35 else self.base_fg

        self.glow_outer.configure(bg=outer_glow, padx=glow_pad, pady=glow_pad)
        self.glow_inner.configure(bg=inner_border)
        self.btn.configure(bg=bg, fg=cur_fg, font=cur_font)
        self._apply_geometry()

        if abs(self.progress - self.target) > 0.01 or self.is_hovered:
            self.anim_job = self.btn.after(28, self._step_animation)

    def set_state(self, state):
        self.btn.configure(state=state)
        if state == "disabled":
            self.is_hovered = False
            self.target = 0.0
            self.progress = 0.0
            if self.anim_job is not None:
                try:
                    self.btn.after_cancel(self.anim_job)
                except Exception:
                    pass
                self.anim_job = None
            bg = self.override_bg or self.normal_bg
            bd = self.override_border or self.normal_border
            self.glow_outer.configure(bg=blend_hex(self.parent_bg, bd, 0.25), padx=1, pady=1)
            self.glow_inner.configure(bg=bd)
            self.btn.configure(bg=bg, fg=self.base_fg, font=self.font_normal)
            self._apply_geometry()


class MEmuAutomationApp:
    def __init__(self, root):
        self.root = root
        self.root.title("MEmu VM Auto v10 v102")
        self.root.geometry("710x705")
        self.root.minsize(710, 705)
        self.root.configure(bg="#0F172A")
        self.is_running = False
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.running_vm_count = 0
        self.starting_progress_text = ""
        self.selected_apks = []

        self.memu_dir = find_memu_dir()
        self.memuc_exe = os.path.join(self.memu_dir, "memuc.exe") if self.memu_dir else ""
        self.memu_console = os.path.join(self.memu_dir, "MEmuConsole.exe") if self.memu_dir else ""

        self.footer_hover = False
        self.footer_glow_phase = 0
        self.marquee_hover = False
        self.marquee_x = 0
        self.marquee_text_w = 0
        self.pulse_colors = ["#4ADE80", "#86EFAC", "#22C55E", "#122B24", "#122B24", "#166534"]
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.pulse_index = 0
        self.spinner_index = 0
        self.run_dots_index = 0

        self.account_rows = []
        self.row_status_labels = []
        self.last_login_targets = {}
        self.row_status_states = {i: ("idle", "—") for i in range(MAX_VM_COUNT)}
        self.row_status_spinner_idx = 0
        self.vm_pill_buttons = {}
        self.vm_pill_hover_progress = {n: 0.0 for n in range(1, MAX_VM_COUNT + 1)}
        self.vm_pill_hover_target = {n: 0.0 for n in range(1, MAX_VM_COUNT + 1)}
        self.vm_pill_anim_phase = 0
        # প্রতিটি সংখ্যার জন্য আলাদা আকর্ষণীয় কালার থিম (active1, active2, glow_border, idle_fg, hover_bg)
        self.vm_pill_palettes = {
            1: ("#059669", "#10B981", "#6EE7B7", "#6EE7B7", "#064E3B"),
            2: ("#0284C7", "#06B6D4", "#67E8F9", "#7DD3FC", "#0C4A6E"),
            3: ("#2563EB", "#4F46E5", "#93C5FD", "#93C5FD", "#1E3A8A"),
            4: ("#7C3AED", "#A855F7", "#D8B4FE", "#C4B5FD", "#4C1D95"),
            5: ("#DB2777", "#EC4899", "#F9A8D4", "#F9A8D4", "#831843"),
            6: ("#D97706", "#F59E0B", "#FDE68A", "#FCD34D", "#78350F"),
        }
        self.boost_pill_keys = ["All"] + [str(n) for n in range(1, MAX_VM_COUNT + 1)]
        self.boost_pill_buttons = {}
        self.boost_selected_keys = {"All"}
        self.boost_pill_hover_progress = {k: 0.0 for k in self.boost_pill_keys}
        self.boost_pill_hover_target = {k: 0.0 for k in self.boost_pill_keys}
        self.boost_pill_palettes = {
            "All": ("#0369A1", "#0EA5E9", "#7DD3FC", "#7DD3FC", "#0C4A6E"),
            "1": ("#059669", "#10B981", "#6EE7B7", "#6EE7B7", "#064E3B"),
            "2": ("#0284C7", "#06B6D4", "#67E8F9", "#7DD3FC", "#0C4A6E"),
            "3": ("#2563EB", "#4F46E5", "#93C5FD", "#93C5FD", "#1E3A8A"),
            "4": ("#7C3AED", "#A855F7", "#D8B4FE", "#C4B5FD", "#4C1D95"),
            "5": ("#DB2777", "#EC4899", "#F9A8D4", "#F9A8D4", "#831843"),
            "6": ("#D97706", "#F59E0B", "#FDE68A", "#FCD34D", "#78350F"),
        }
        self.retry_pill_keys = ["All"] + [str(n) for n in range(1, MAX_VM_COUNT + 1)]
        self.retry_pill_buttons = {}
        self.retry_selected_keys = {"All"}
        self.retry_pill_hover_progress = {k: 0.0 for k in self.retry_pill_keys}
        self.retry_pill_hover_target = {k: 0.0 for k in self.retry_pill_keys}
        self.restart_pill_keys = ["All"] + [str(n) for n in range(1, MAX_VM_COUNT + 1)]
        self.restart_pill_buttons = {}
        self.restart_pill_hover_progress = {k: 0.0 for k in self.restart_pill_keys}
        self.restart_pill_hover_target = {k: 0.0 for k in self.restart_pill_keys}
        self.android_pill_keys = ["9", "12"]
        self.android_pill_buttons = {}
        self.android_pill_hover_progress = {k: 0.0 for k in self.android_pill_keys}
        self.android_pill_hover_target = {k: 0.0 for k in self.android_pill_keys}
        self.android_pill_palettes = {
            "9": ("#059669", "#10B981", "#6EE7B7", "#6EE7B7", "#064E3B"),
            "12": ("#2563EB", "#38BDF8", "#93C5FD", "#7DD3FC", "#1E3A8A"),
        }
        self.custom_devices = {
            "1": {"brand": "Nokia", "model": "Nokia G200"},
            "2": {"brand": "Nokia", "model": "Nokia G10"},
            "Default": {"brand": "", "model": ""},
        }
        self.device_pill_keys = ["1", "2", "Default"]
        self.device_pill_buttons = {}
        self.device_pill_palettes = {
            "1": ("#0D9488", "#14B8A6", "#5EEAD4", "#5EEAD4", "#134E4A"),
            "2": ("#7C3AED", "#8B5CF6", "#C4B5FD", "#C4B5FD", "#4C1D95"),
            "Default": ("#D97706", "#F59E0B", "#FDE68A", "#FCD34D", "#78350F"),
        }
        self.timing_profiles = {
            "Fast": {
                "email_load_wait": 4.0,
                "edittext_timeout": 6.0,
                "pw_load_wait_single": 1.6,
                "pw_load_wait_multi": 1.0,
                "agree_wait": 1.0,
                "accept_wait": 1.0,
            },
            "Normal": {
                "email_load_wait": 5.0,
                "edittext_timeout": 7.0,
                "pw_load_wait_single": 1.8,
                "pw_load_wait_multi": 1.0,
                "agree_wait": 1.0,
                "accept_wait": 1.0,
            },
            "Slow": {
                "email_load_wait": 7.5,
                "edittext_timeout": 10.0,
                "pw_load_wait_single": 2.6,
                "pw_load_wait_multi": 1.6,
                "agree_wait": 1.5,
                "accept_wait": 1.5,
            },
        }
        self.timing_pill_keys = ["Fast", "Normal", "Slow"]
        self.timing_pill_buttons = {}
        self.timing_pill_hover_progress = {k: 0.0 for k in self.timing_pill_keys}
        self.timing_pill_hover_target = {k: 0.0 for k in self.timing_pill_keys}
        self.timing_pill_palettes = {
            "Fast": ("#059669", "#10B981", "#6EE7B7", "#6EE7B7", "#064E3B"),
            "Normal": ("#0284C7", "#38BDF8", "#93C5FD", "#7DD3FC", "#0C4A6E"),
            "Slow": ("#D97706", "#F59E0B", "#FDE68A", "#FCD34D", "#78350F"),
        }

        self.build_ui()
        self.refresh_account_rows()
        self.bind_vm_shortcuts()
        self.start_animations()
        self.start_live_status_monitor()

        if self.memu_dir:
            self.log(f"MEmu লোকেশন শনাক্ত হয়েছে: {self.memu_dir}")
        else:
            self.log("MEmu অটোমেটিক পাওয়া যায়নি। 'Check MEmu Location' বা Start চাপুন।")

    def build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background="#0F172A")
        style.configure("Panel.TFrame", background="#162033")
        style.configure("TLabel", background="#0F172A", foreground="#E2E8F0", font=("Segoe UI", 10))
        style.configure("Panel.TLabel", background="#162033", foreground="#F1F5F9", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#0F172A", foreground="#FFFFFF", font=("Segoe UI", 14, "bold"))
        style.configure("Hint.TLabel", background="#0F172A", foreground="#94A3B8", font=("Segoe UI", 9))
        style.configure("Panel.TRadiobutton", background="#162033", foreground="#E2E8F0", font=("Segoe UI", 9))
        style.map("Panel.TRadiobutton", background=[("active", "#162033")], foreground=[("active", "#FFFFFF")])
        style.configure("Panel.TCheckbutton", background="#162033", foreground="#93C5FD", font=("Segoe UI", 9, "bold"))
        style.map("Panel.TCheckbutton", background=[("active", "#162033")], foreground=[("active", "#FFFFFF")])
        style.configure("TCombobox", fieldbackground="#F8FAFC", background="#F8FAFC", foreground="#0F172A", padding=5)

        # ফুটার
        footer = tk.Frame(self.root, bg="#0B1120", height=30)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.canvas = tk.Canvas(footer, bg="#0B1120", height=24, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=3)

        self.credit_badge = self.canvas.create_rectangle(0, 0, 10, 10, outline="#38BDF8", width=1.5, fill="#111C31")
        self.credit_text = self.canvas.create_text(
            0, 0,
            text="✦  Developed by Service_Point  ✦",
            font=("Segoe UI", 9, "bold"),
            fill="#93C5FD",
            anchor="center",
        )
        for item in (self.credit_badge, self.credit_text):
            self.canvas.tag_bind(item, "<Button-1>", lambda _e: self.open_link())
            self.canvas.tag_bind(item, "<Enter>", lambda _e: setattr(self, "footer_hover", True))
            self.canvas.tag_bind(item, "<Leave>", lambda _e: setattr(self, "footer_hover", False))
        self.canvas.configure(cursor="hand2")
        self.canvas.bind("<Configure>", self.center_credit)
        self.root.after(50, self.center_credit)

        # হেডার + টুল অ্যাক্টিভ ব্যাজ
        header = ttk.Frame(self.root, padding=(10, 5, 10, 2))
        header.pack(fill="x", side="top")

        header_left = ttk.Frame(header)
        header_left.pack(side="left", fill="x", expand=True)
        ttk.Label(header_left, text="MEmu VM Automation", style="Title.TLabel").pack(anchor="w")
        self.marquee_canvas = tk.Canvas(
            header_left,
            bg="#0F172A",
            height=20,
            highlightthickness=0,
            bd=0,
        )
        self.marquee_canvas.pack(fill="x", expand=True, pady=(2, 0), padx=(0, 12))
        self.marquee_message = (
            "✦ Service_Point-এ আপনাকে স্বাগতম!  •  MEmu VM Automation দিয়ে দ্রুত VM তৈরি, Boost APK ইনস্টল ও অটো Play Store Gmail লগইন করুন  "
            "•  যেকোনো সময় সাপোর্টের জন্য যোগাযোগ করুন: @ahasan24  ✦"
        )
        self.marquee_item = self.marquee_canvas.create_text(
            420,
            10,
            text=self.marquee_message,
            font=("Segoe UI", 9, "bold"),
            fill="#7DD3FC",
            anchor="w",
        )
        self.marquee_canvas.bind("<Button-1>", lambda _e: self.open_link())
        self.marquee_canvas.configure(cursor="hand2")
        self.root.after(80, self._init_marquee_bounds)

        self.status_pill = tk.Frame(header, bg="#122B24", highlightbackground="#22C55E", highlightthickness=1, padx=8, pady=3)
        self.status_pill.pack(side="right", anchor="center", padx=(0, 24), pady=(2, 0))
        self.status_dot = tk.Label(self.status_pill, text="●", bg="#122B24", fg="#22C55E", font=("Segoe UI", 10, "bold"))
        self.status_dot.pack(side="left", padx=(0, 6))
        self.status_pill_text = tk.Label(self.status_pill, text="Tool Active", bg="#122B24", fg="#86EFAC", font=("Segoe UI", 9, "bold"))
        self.status_pill_text.pack(side="left")

        # কন্ট্রোল প্যানেল
        controls = ttk.Frame(self.root, style="Panel.TFrame", padding=7)
        controls.pack(fill="x", side="top", padx=10, pady=(2, 4))

        # বাম অংশ: অ্যাডভান্সড VM সিলেক্টর (সর্বোচ্চ ৬টি) + Batched start config
        left_config = ttk.Frame(controls, style="Panel.TFrame")
        left_config.grid(row=0, column=0, rowspan=4, sticky="nw")

        vm_header_row = ttk.Frame(left_config, style="Panel.TFrame")
        vm_header_row.pack(fill="x", anchor="w", pady=(0, 4))
        ttk.Label(vm_header_row, text="মোট কয়টি VM চালু রাখতে চান?", style="Panel.TLabel", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 4)
        )

        self.auto_match_gmail_var = tk.BooleanVar(value=True)
        self.auto_match_gmail_check = ttk.Checkbutton(
            vm_header_row,
            text="⚡ Gmail অটো-ম্যাচ",
            variable=self.auto_match_gmail_var,
            style="Panel.TCheckbutton",
        )
        self.auto_match_gmail_check.pack(side="right")

        # ১-ক্লিক পিল বাটন (১ থেকে ৬) + দ্রুত (- / +) স্টেপার
        self.vm_count_var = tk.IntVar(value=6)
        selector_bar = tk.Frame(left_config, bg="#0B1120", highlightbackground="#26334A", highlightthickness=1, padx=3, pady=3)
        selector_bar.pack(anchor="w", pady=(0, 4))

        dec_slot = tk.Frame(selector_bar, bg="#0B1120", width=24, height=30)
        dec_slot.pack(side="left", padx=(0, 2))
        dec_slot.pack_propagate(False)
        self.vm_dec_wrap = tk.Frame(dec_slot, bg="#334155", padx=1, pady=1)
        self.vm_dec_wrap.place(relx=0.5, rely=0.5, anchor="center", width=21, height=24)
        self.vm_dec_btn = tk.Button(
            self.vm_dec_wrap, text="−", font=("Segoe UI", 10, "bold"),
            bg="#1E293B", fg="#F87171", activebackground="#DC2626", activeforeground="#FFFFFF",
            disabledforeground="#475569", relief="flat", bd=0, cursor="hand2",
            command=lambda: self.step_vm_count(-1),
        )
        self.vm_dec_btn.pack(fill="both", expand=True)
        self.vm_dec_btn.bind("<Enter>", lambda _e: (self.vm_dec_wrap.configure(bg="#FCA5A5", padx=1, pady=1), self.vm_dec_wrap.place(relx=0.5, rely=0.5, anchor="center", width=24, height=28), self.vm_dec_btn.configure(bg="#DC2626", fg="#FFFFFF", font=("Segoe UI", 10, "bold"))) if str(self.vm_dec_btn.cget("state")) != "disabled" else None)
        self.vm_dec_btn.bind("<Leave>", lambda _e: (self.vm_dec_wrap.configure(bg="#334155", padx=1, pady=1), self.vm_dec_wrap.place(relx=0.5, rely=0.5, anchor="center", width=21, height=24), self.vm_dec_btn.configure(bg="#1E293B", fg="#F87171", font=("Segoe UI", 10, "bold"))))

        for num in range(1, MAX_VM_COUNT + 1):
            _a1, _a2, _gb, idle_fg, hover_bg = self.vm_pill_palettes[num]
            pill_slot = tk.Frame(selector_bar, bg="#0B1120", width=32, height=30)
            pill_slot.pack(side="left", padx=1)
            pill_slot.pack_propagate(False)
            pill_wrap = tk.Frame(pill_slot, bg="#26334A", padx=1, pady=1)
            pill_wrap.place(relx=0.5, rely=0.5, anchor="center", width=27, height=24)
            pill_btn = tk.Button(
                pill_wrap,
                text=str(num),
                font=("Segoe UI", 9, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda n=num: self.set_vm_count(n),
            )
            pill_btn.pack(fill="both", expand=True)
            pill_btn.bind("<Enter>", lambda _e, n=num: self._on_vm_pill_hover(n, True))
            pill_btn.bind("<Leave>", lambda _e, n=num: self._on_vm_pill_hover(n, False))
            self.vm_pill_buttons[num] = (pill_wrap, pill_btn)

        inc_slot = tk.Frame(selector_bar, bg="#0B1120", width=24, height=30)
        inc_slot.pack(side="left", padx=(2, 0))
        inc_slot.pack_propagate(False)
        self.vm_inc_wrap = tk.Frame(inc_slot, bg="#334155", padx=1, pady=1)
        self.vm_inc_wrap.place(relx=0.5, rely=0.5, anchor="center", width=21, height=24)
        self.vm_inc_btn = tk.Button(
            self.vm_inc_wrap, text="+", font=("Segoe UI", 10, "bold"),
            bg="#1E293B", fg="#34D399", activebackground="#10B981", activeforeground="#FFFFFF",
            disabledforeground="#475569", relief="flat", bd=0, cursor="hand2",
            command=lambda: self.step_vm_count(1),
        )
        self.vm_inc_btn.pack(fill="both", expand=True)
        self.vm_inc_btn.bind("<Enter>", lambda _e: (self.vm_inc_wrap.configure(bg="#6EE7B7", padx=1, pady=1), self.vm_inc_wrap.place(relx=0.5, rely=0.5, anchor="center", width=24, height=28), self.vm_inc_btn.configure(bg="#10B981", fg="#FFFFFF", font=("Segoe UI", 10, "bold"))) if str(self.vm_inc_btn.cget("state")) != "disabled" else None)
        self.vm_inc_btn.bind("<Leave>", lambda _e: (self.vm_inc_wrap.configure(bg="#334155", padx=1, pady=1), self.vm_inc_wrap.place(relx=0.5, rely=0.5, anchor="center", width=21, height=24), self.vm_inc_btn.configure(bg="#1E293B", fg="#34D399", font=("Segoe UI", 10, "bold"))))

        # লাইভ স্ট্যাটাস ও রিসোর্স প্রিভিউ (RAM + CPU)
        self.count_hint = ttk.Label(
            left_config,
            text="৬টি VM নির্বাচিত (সর্বোচ্চ ৬টি)  •  Ctrl+1~6",
            style="Panel.TLabel",
            foreground="#A5B4FC",
            font=("Segoe UI", 8, "bold"),
        )
        self.count_hint.pack(anchor="w", pady=(1, 1))

        self.resource_hint = tk.Label(
            left_config,
            text="⚡ আনুমানিক লোড: 12 GB RAM  •  12 vCPU",
            bg="#162033",
            fg="#FBBF24",
            font=("Segoe UI", 8, "bold"),
        )
        self.resource_hint.pack(anchor="w", pady=(0, 4))

        # Android ভার্সন পিল-সিলেক্টর (আনুমানিক লোড লেখার ঠিক নিচেই — Android 9 / Android 12)
        android_row = tk.Frame(left_config, bg="#162033")
        android_row.pack(anchor="w", pady=(0, 4))
        tk.Label(
            android_row,
            text="🤖 Android:",
            bg="#162033",
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 5))

        self.android_version_var = tk.StringVar(value="9")
        android_bar = tk.Frame(
            android_row,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=3,
            pady=2,
        )
        android_bar.pack(side="left")

        for key in self.android_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.android_pill_palettes[key]
            a_slot = tk.Frame(android_bar, bg="#0B1120", width=76, height=24)
            a_slot.pack(side="left", padx=1)
            a_slot.pack_propagate(False)
            a_wrap = tk.Frame(a_slot, bg="#26334A", padx=1, pady=1)
            a_wrap.place(relx=0.5, rely=0.5, anchor="center", width=70, height=20)
            a_btn = tk.Button(
                a_wrap,
                text=f"Android {key}",
                font=("Segoe UI", 8, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_android_version(k),
            )
            a_btn.pack(fill="both", expand=True)
            a_btn.bind("<Enter>", lambda _e, k=key: self._on_android_pill_hover(k, True))
            a_btn.bind("<Leave>", lambda _e, k=key: self._on_android_pill_hover(k, False))
            self.android_pill_buttons[key] = (a_wrap, a_btn)

        # Timing Profile ছোট পিল-সিলেক্টর (Fast / Normal / Slow — চাপাচাপি করার মতো কমপ্যাক্ট)
        timing_row = tk.Frame(left_config, bg="#162033")
        timing_row.pack(anchor="w", pady=(0, 3))
        tk.Label(
            timing_row,
            text="⏱ Speed:",
            bg="#162033",
            fg="#A78BFA",
            font=("Segoe UI", 7, "bold"),
        ).pack(side="left", padx=(0, 4))

        self.timing_profile_var = tk.StringVar(value="Normal")
        timing_bar = tk.Frame(
            timing_row,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=2,
            pady=1,
        )
        timing_bar.pack(side="left")

        for key in self.timing_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.timing_pill_palettes[key]
            slot_w = 44 if key == "Normal" else 36
            base_w = 40 if key == "Normal" else 32
            t_slot = tk.Frame(timing_bar, bg="#0B1120", width=slot_w, height=19)
            t_slot.pack(side="left", padx=1)
            t_slot.pack_propagate(False)
            t_wrap = tk.Frame(t_slot, bg="#26334A", padx=1, pady=1)
            t_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w, height=16)
            t_btn = tk.Button(
                t_wrap,
                text=key,
                font=("Segoe UI", 7, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_timing_profile(k),
            )
            t_btn.pack(fill="both", expand=True)
            t_btn.bind("<Enter>", lambda _e, k=key: self._on_timing_pill_hover(k, True))
            t_btn.bind("<Leave>", lambda _e, k=key: self._on_timing_pill_hover(k, False))
            self.timing_pill_buttons[key] = (t_wrap, t_btn)

        ttk.Label(left_config, text="Batched start config:", style="Panel.TLabel", font=("Segoe UI", 9, "bold"), foreground="#94A3B8").pack(
            anchor="w", pady=(0, 2)
        )
        batch_frame = ttk.Frame(left_config, style="Panel.TFrame")
        batch_frame.pack(anchor="w")

        self.start_mode_var = tk.StringVar(value="fixed")
        self.interval_var = tk.StringVar(value="1")

        ttk.Radiobutton(batch_frame, text="Fixed interval", variable=self.start_mode_var, value="fixed",
                        style="Panel.TRadiobutton", command=self.on_start_mode_change).pack(side="left")

        self.interval_entry = tk.Entry(
            batch_frame, textvariable=self.interval_var, width=4, justify="center",
            font=("Segoe UI", 9, "bold"), bg="#0B1120", fg="#FFFFFF", insertbackground="#FFFFFF",
            relief="solid", bd=1, disabledbackground="#1E293B", disabledforeground="#64748B",
        )
        self.interval_entry.pack(side="left", padx=(4, 4))
        ttk.Label(batch_frame, text="Sec", style="Panel.TLabel", font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        ttk.Radiobutton(batch_frame, text="Sequential", variable=self.start_mode_var, value="sequential",
                        style="Panel.TRadiobutton", command=self.on_start_mode_change).pack(side="left")

        # মাঝের অংশ (Column 1): উপরে Window layout + ঠিক নিচেই (Check MEmu Location-এর বামপাশে) Restart VMs ও [All 1-6]
        middle_col = ttk.Frame(controls, style="Panel.TFrame")
        middle_col.grid(row=0, column=1, rowspan=4, sticky="nw", padx=(4, 4))

        layout_frame = tk.Frame(
            middle_col,
            bg="#111C31",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=6,
            pady=4,
            width=164,
            height=92,
        )
        layout_frame.pack(anchor="w")
        layout_frame.pack_propagate(False)

        tk.Label(layout_frame, text="Window layout", bg="#111C31", fg="#F1F5F9", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 2))

        self.layout_mode_var = tk.StringVar(value="grid")
        self.windows_per_row_var = tk.IntVar(value=6)

        layout_radio_row = tk.Frame(layout_frame, bg="#111C31")
        layout_radio_row.pack(anchor="w", pady=(0, 2))

        self.grid_radio = tk.Radiobutton(
            layout_radio_row, text="Grid", variable=self.layout_mode_var, value="grid",
            bg="#111C31", fg="#E2E8F0", selectcolor="#0F172A", activebackground="#111C31",
            activeforeground="#FFFFFF", font=("Segoe UI", 8, "bold"), cursor="hand2",
            command=self.on_layout_mode_change,
        )
        self.grid_radio.pack(side="left", padx=(0, 8))

        self.diag_radio = tk.Radiobutton(
            layout_radio_row, text="Diagonal", variable=self.layout_mode_var, value="diagonal",
            bg="#111C31", fg="#E2E8F0", selectcolor="#0F172A", activebackground="#111C31",
            activeforeground="#FFFFFF", font=("Segoe UI", 8, "bold"), cursor="hand2",
            command=self.on_layout_mode_change,
        )
        self.diag_radio.pack(side="left")

        per_row_frame = tk.Frame(layout_frame, bg="#111C31")
        per_row_frame.pack(anchor="w")
        tk.Label(per_row_frame, text="Per row:", bg="#111C31", fg="#CBD5E1", font=("Segoe UI", 8)).pack(side="left", padx=(0, 6))

        self.per_row_spin = tk.Spinbox(
            per_row_frame,
            from_=1,
            to=MAX_VM_COUNT,
            textvariable=self.windows_per_row_var,
            width=3,
            justify="center",
            font=("Segoe UI", 8, "bold"),
            bg="#0B1120",
            fg="#FFFFFF",
            buttonbackground="#1E293B",
            insertbackground="#FFFFFF",
            relief="solid",
            bd=1,
            disabledbackground="#1E293B",
            disabledforeground="#64748B",
        )
        self.per_row_spin.pack(side="left")
        self.per_row_spin.configure(command=self.update_layout_preview)
        self.per_row_spin.bind("<KeyRelease>", lambda _e: self.update_layout_preview())

        self.layout_preview_label = tk.Label(
            layout_frame,
            text="প্রিভিউ: ১ সারি × ৬ উইন্ডো",
            bg="#111C31",
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
        )
        self.layout_preview_label.pack(anchor="w", pady=(2, 0))

        # Check MEmu Location-এর বামপাশে Restart VMs + [All 1 2 3 4 5 6] বক্স
        restart_card = tk.Frame(
            middle_col,
            bg="#111C31",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=3,
            pady=3,
            width=164,
        )
        restart_card.pack(anchor="w", fill="x", pady=(4, 0))

        self.restart_vms_btn_obj = SmoothHoverButton(
            restart_card,
            text="🔄 Restart VMs",
            command=self.restart_vms_thread,
            normal_bg="#065F46",
            hover_bg="#10B981",
            normal_border="#34D399",
            hover_border="#A7F3D0",
            fg="#ECFDF5",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=2,
            parent_bg="#111C31",
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.restart_vms_btn_obj.wrapper.pack(fill="x")

        self.restart_target_var = tk.StringVar(value="All")
        restart_bar = tk.Frame(
            restart_card,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=2,
            pady=2,
        )
        restart_bar.pack(fill="x", pady=(3, 0))

        for key in self.restart_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.boost_pill_palettes[key]
            slot_w = 24 if key == "All" else 18
            base_w = 21 if key == "All" else 15
            rs_slot = tk.Frame(restart_bar, bg="#0B1120", width=slot_w, height=22)
            rs_slot.pack(side="left", padx=1)
            rs_slot.pack_propagate(False)
            rs_wrap = tk.Frame(rs_slot, bg="#26334A", padx=1, pady=1)
            rs_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w, height=18)
            rs_btn = tk.Button(
                rs_wrap,
                text=key,
                font=("Segoe UI", 7, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_restart_target(k),
            )
            rs_btn.pack(fill="both", expand=True)
            rs_btn.bind("<Enter>", lambda _e, k=key: self._on_restart_pill_hover(k, True))
            rs_btn.bind("<Leave>", lambda _e, k=key: self._on_restart_pill_hover(k, False))
            self.restart_pill_buttons[key] = (rs_wrap, rs_btn)

        # হলুদ মার্ক করা জায়গা (Sequential-এর ঠিক ডানপাশে, Restart VMs কার্ডের নিচে) — ফিক্সড সাইজ
        dev_box = tk.Frame(
            middle_col,
            bg="#111C31",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=3,
            pady=1,
            width=164,
            height=22,
        )
        dev_box.pack(anchor="w", fill="x", pady=(3, 0))
        dev_box.pack_propagate(False)

        tk.Label(
            dev_box,
            text="📱",
            bg="#111C31",
            fg="#38BDF8",
            font=("Segoe UI", 7, "bold"),
        ).pack(side="left", padx=(0, 2))

        self.device_profile_var = tk.StringVar(value="1")
        device_bar = tk.Frame(
            dev_box,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=1,
            pady=1,
        )
        device_bar.pack(side="left")

        for key in self.device_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.device_pill_palettes[key]
            is_def = (key == "Default")
            slot_w = 42 if is_def else 22
            base_w = 39 if is_def else 19
            btn_txt = "Default" if is_def else key
            d_slot = tk.Frame(device_bar, bg="#0B1120", width=slot_w, height=16)
            d_slot.pack(side="left", padx=1)
            d_slot.pack_propagate(False)
            d_wrap = tk.Frame(d_slot, bg="#26334A", padx=1, pady=1)
            d_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w, height=13)
            d_btn = tk.Button(
                d_wrap,
                text=btn_txt,
                font=("Segoe UI", 6, "bold") if is_def else ("Segoe UI", 7, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_device_profile(k),
            )
            d_btn.pack(fill="both", expand=True)
            self.device_pill_buttons[key] = (d_wrap, d_btn)

        self.edit_device_btn = tk.Button(
            dev_box,
            text="✏Edit",
            font=("Segoe UI", 6, "bold"),
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            activeforeground="#FFFFFF",
            disabledforeground="#64748B",
            relief="flat",
            bd=0,
            padx=3,
            pady=0,
            cursor="hand2",
            command=self.open_device_editor,
        )
        self.edit_device_btn.pack(side="right")

        # ডানপাশে প্রধান ৪টি বাটন (আগের মতো বামদিকে ঘেঁষে/সরানো অবস্থানে ও স্থায়ী ফিট)
        action_frame = ttk.Frame(controls, style="Panel.TFrame")
        action_frame.grid(row=0, column=2, rowspan=4, sticky="nw", padx=(0, 0))

        self.start_btn_obj = SmoothHoverButton(
            action_frame,
            text="▶ Start Automation",
            command=self.start_thread,
            normal_bg="#1E40AF",
            hover_bg="#2563EB",
            normal_border="#3B82F6",
            hover_border="#93C5FD",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=4,
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.start_btn_obj.wrapper.pack(fill="x")

        self.pause_btn_obj = SmoothHoverButton(
            action_frame,
            text="⏸ Pause Automation",
            command=self.toggle_pause_automation,
            normal_bg="#92400E",
            hover_bg="#D97706",
            normal_border="#F59E0B",
            hover_border="#FDE68A",
            fg="#FEF3C7",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=4,
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.pause_btn_obj.wrapper.pack(fill="x", pady=(4, 0))
        self.pause_btn_obj.set_state("disabled")

        self.stop_btn_obj = SmoothHoverButton(
            action_frame,
            text="⏹ Stop Automation",
            command=self.stop_automation,
            normal_bg="#7F1D1D",
            hover_bg="#DC2626",
            normal_border="#EF4444",
            hover_border="#FCA5A5",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=4,
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.stop_btn_obj.wrapper.pack(fill="x", pady=(4, 0))
        self.stop_btn_obj.set_state("disabled")

        self.check_loc_btn_obj = SmoothHoverButton(
            action_frame,
            text="📁 Check MEmu Location",
            command=self.check_memu_location,
            normal_bg="#1E293B",
            hover_bg="#334155",
            normal_border="#38BDF8",
            hover_border="#BAE6FD",
            fg="#7DD3FC",
            font=("Segoe UI", 8, "bold"),
            padx=4,
            pady=4,
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.check_loc_btn_obj.wrapper.pack(fill="x", pady=(4, 0))

        controls.columnconfigure(1, weight=0)
        controls.columnconfigure(2, weight=0, minsize=138)

        # APK সিলেকশন সেকশন (গ্রিড লেআউট — Shutdown ও Delete বাটন ডানপাশে সম্পূর্ণ লক থাকবে)
        tk.Frame(controls, bg="#26334A", height=1).grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 5))
        apk_frame = ttk.Frame(controls, style="Panel.TFrame")
        apk_frame.grid(row=5, column=0, columnspan=3, sticky="ew")
        apk_frame.columnconfigure(3, weight=1)

        self.select_apk_btn_obj = SmoothHoverButton(
            apk_frame,
            text="📦 Select APKs",
            command=self.select_apks,
            normal_bg="#0F766E",
            hover_bg="#14B8A6",
            normal_border="#2DD4BF",
            hover_border="#99F6E4",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=3,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.select_apk_btn_obj.wrapper.grid(row=0, column=0, sticky="w")

        self.clear_apk_btn_obj = SmoothHoverButton(
            apk_frame,
            text="Clear",
            command=self.clear_apks,
            normal_bg="#334155",
            hover_bg="#475569",
            normal_border="#475569",
            hover_border="#94A3B8",
            fg="#E2E8F0",
            font=("Segoe UI", 8),
            padx=5,
            pady=3,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.clear_apk_btn_obj.wrapper.grid(row=0, column=1, sticky="w", padx=(4, 4))

        self.quick_install_apk_btn_obj = SmoothHoverButton(
            apk_frame,
            text="🚀 Boost APK (Run)",
            command=self.quick_install_apk_running_thread,
            normal_bg="#0369A1",
            hover_bg="#0284C7",
            normal_border="#38BDF8",
            hover_border="#BAE6FD",
            fg="#E0F2FE",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=3,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.quick_install_apk_btn_obj.wrapper.grid(row=0, column=2, sticky="w", padx=(0, 5))

        # Boost APK টার্গেট পিল-বাটন বার (সিরিয়ালি পাশে: All, 1, 2, 3, 4, 5, 6)
        boost_target_row = tk.Frame(apk_frame, bg="#162033")
        boost_target_row.grid(row=1, column=0, columnspan=6, sticky="w", pady=(5, 0))

        tk.Label(
            boost_target_row,
            text="🎯 Boost Target VM:",
            bg="#162033",
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))

        self.boost_target_var = tk.StringVar(value="All")
        boost_bar = tk.Frame(
            boost_target_row,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=4,
            pady=2,
        )
        boost_bar.pack(side="left")

        for key in self.boost_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.boost_pill_palettes[key]
            slot_w = 42 if key == "All" else 30
            base_w = 36 if key == "All" else 24
            b_slot = tk.Frame(boost_bar, bg="#0B1120", width=slot_w, height=26)
            b_slot.pack(side="left", padx=1)
            b_slot.pack_propagate(False)
            b_wrap = tk.Frame(b_slot, bg="#26334A", padx=1, pady=1)
            b_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w, height=21)
            b_btn = tk.Button(
                b_wrap,
                text=key,
                font=("Segoe UI", 8, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_boost_target(k),
            )
            b_btn.pack(fill="both", expand=True)
            b_btn.bind("<Enter>", lambda _e, k=key: self._on_boost_pill_hover(k, True))
            b_btn.bind("<Leave>", lambda _e, k=key: self._on_boost_pill_hover(k, False))
            self.boost_pill_buttons[key] = (b_wrap, b_btn)

        # সিলেক্ট করা Boost Target VM গুলো এক ক্লিকে রিমুভ/রিসেট করার বাটন
        self.clear_boost_sel_btn_obj = SmoothHoverButton(
            boost_target_row,
            text="✖",
            command=self.clear_boost_selection,
            normal_bg="#7F1D1D",
            hover_bg="#DC2626",
            normal_border="#EF4444",
            hover_border="#FCA5A5",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=5,
            pady=1,
            parent_bg="#162033",
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.clear_boost_sel_btn_obj.wrapper.pack(side="left", padx=(4, 0))

        # ছোট ফন্ট ও width=1 দিয়ে লক করা হয়েছে যাতে লম্বা APK নাম কখনোই পাশের বাটনগুলোকে সরাতে না পারে
        self.apk_status_label = tk.Label(
            apk_frame,
            text="কোনো APK নেই",
            bg="#162033",
            fg="#94A3B8",
            font=("Segoe UI", 8),
            anchor="w",
            width=1,
        )
        self.apk_status_label.grid(row=0, column=3, sticky="ew", padx=(0, 8))

        # সব ইমুলেটর শাটডাউন ও ডিলিট বাটন (ডানপাশে স্থায়ীভাবে লক করা)
        self.shutdown_all_btn_obj = SmoothHoverButton(
            apk_frame,
            text="⏻ Shutdown All",
            command=self.shutdown_all_vms_thread,
            normal_bg="#78350F",
            hover_bg="#D97706",
            normal_border="#F59E0B",
            hover_border="#FDE68A",
            fg="#FEF3C7",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=3,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.shutdown_all_btn_obj.wrapper.grid(row=0, column=4, sticky="e", padx=(0, 4))

        self.delete_all_btn_obj = SmoothHoverButton(
            apk_frame,
            text="🗑 Delete All VMs",
            command=self.delete_all_vms_thread,
            normal_bg="#7F1D1D",
            hover_bg="#DC2626",
            normal_border="#EF4444",
            hover_border="#FCA5A5",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=3,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.delete_all_btn_obj.wrapper.grid(row=0, column=5, sticky="e")

        # Gmail লগইন সেকশন
        tk.Frame(controls, bg="#26334A", height=1).grid(row=6, column=0, columnspan=3, sticky="ew", pady=(6, 5))

        gmail_header = ttk.Frame(controls, style="Panel.TFrame")
        gmail_header.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(0, 5))

        self.enable_gmail_var = tk.BooleanVar(value=True)
        self.enable_gmail_check = ttk.Checkbutton(
            gmail_header,
            text="📧 Play Store",
            variable=self.enable_gmail_var,
            style="Panel.TCheckbutton",
            command=self.on_play_store_login_toggle,
        )
        self.enable_gmail_check.pack(side="left")

        self.enable_play_games_var = tk.BooleanVar(value=False)
        self.enable_play_games_check = ttk.Checkbutton(
            gmail_header,
            text="🎮 Play Games",
            variable=self.enable_play_games_var,
            style="Panel.TCheckbutton",
            command=self.on_play_games_login_toggle,
        )
        self.enable_play_games_check.pack(side="left", padx=(6, 0))

        self.auto_never_auth_var = tk.BooleanVar(value=False)
        self.auto_never_auth_check = ttk.Checkbutton(
            gmail_header,
            text="🔓 Never Auth",
            variable=self.auto_never_auth_var,
            style="Panel.TCheckbutton",
        )
        self.auto_never_auth_check.pack(side="left", padx=(6, 0))

        self.retry_login_btn_obj = SmoothHoverButton(
            gmail_header,
            text="🔄 Retry Login",
            command=self.retry_login_thread,
            normal_bg="#4C1D95",
            hover_bg="#7C3AED",
            normal_border="#8B5CF6",
            hover_border="#DDD6FE",
            fg="#EDE9FE",
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
            zoom_px=3,
            zoom_font_delta=0,
        )
        self.retry_login_btn_obj.wrapper.pack(side="right")

        self.gmail_count_label = ttk.Label(gmail_header, text="০টি Gmail রেডি", style="Panel.TLabel", foreground="#94A3B8", font=("Segoe UI", 9))
        self.gmail_count_label.pack(side="right", padx=(0, 10))

        # নিচের সারি (row=8): বামপাশে নিরাপদ দূরত্বে Gmail Clear বাটন এবং ডানপাশে লক করা Retry Login VM পিল-বাটন বার
        retry_target_outer = tk.Frame(controls, bg="#162033", height=28)
        retry_target_outer.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(0, 3))
        retry_target_outer.pack_propagate(False)
        retry_target_outer.grid_propagate(False)

        self.clear_gmail_btn_obj = SmoothHoverButton(
            retry_target_outer,
            text="✨ 🗑 Clear",
            command=self.clear_gmail_box,
            normal_bg="#9D174D",
            hover_bg="#E11D48",
            normal_border="#F43F5E",
            hover_border="#FDE047",
            fg="#FFF1F2",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=2,
        )
        self.clear_gmail_btn_obj.wrapper.place(relx=0.34, rely=0.5, anchor="center")

        retry_target_row = tk.Frame(retry_target_outer, bg="#162033")
        retry_target_row.place(relx=1.0, rely=0.5, anchor="e")

        tk.Label(
            retry_target_row,
            text="🎯 Retry Login VM:",
            bg="#162033",
            fg="#C4B5FD",
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 6))

        self.retry_target_var = tk.StringVar(value="All")
        retry_bar = tk.Frame(
            retry_target_row,
            bg="#0B1120",
            highlightbackground="#26334A",
            highlightthickness=1,
            padx=4,
            pady=2,
        )
        retry_bar.pack(side="left")

        for key in self.retry_pill_keys:
            _a1, _a2, _gb, idle_fg, hover_bg = self.boost_pill_palettes[key]
            slot_w = 36 if key == "All" else 26
            base_w = 31 if key == "All" else 21
            r_slot = tk.Frame(retry_bar, bg="#0B1120", width=slot_w, height=26)
            r_slot.pack(side="left", padx=1)
            r_slot.pack_propagate(False)
            r_wrap = tk.Frame(r_slot, bg="#26334A", padx=1, pady=1)
            r_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w, height=21)
            r_btn = tk.Button(
                r_wrap,
                text=key,
                font=("Segoe UI", 8, "bold"),
                bg="#131D31",
                fg=idle_fg,
                activebackground=hover_bg,
                activeforeground="#FFFFFF",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda k=key: self.set_retry_target(k),
            )
            r_btn.pack(fill="both", expand=True)
            r_btn.bind("<Enter>", lambda _e, k=key: self._on_retry_pill_hover(k, True))
            r_btn.bind("<Leave>", lambda _e, k=key: self._on_retry_pill_hover(k, False))
            self.retry_pill_buttons[key] = (r_wrap, r_btn)

        # সিলেক্ট করা Retry VM গুলো এক ক্লিকে রিমুভ/রিসেট করার বাটন
        self.clear_retry_sel_btn_obj = SmoothHoverButton(
            retry_target_row,
            text="✖",
            command=self.clear_retry_selection,
            normal_bg="#7F1D1D",
            hover_bg="#DC2626",
            normal_border="#EF4444",
            hover_border="#FCA5A5",
            fg="#FEE2E2",
            font=("Segoe UI", 8, "bold"),
            padx=5,
            pady=1,
            parent_bg="#162033",
            zoom_px=2,
            zoom_font_delta=0,
        )
        self.clear_retry_sel_btn_obj.wrapper.pack(side="left", padx=(4, 0))

        # Bulk Paste Box
        bulk_row = ttk.Frame(controls, style="Panel.TFrame")
        bulk_row.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(0, 6))

        ttk.Label(bulk_row, text="বাল্ক পেস্ট (email password):", style="Panel.TLabel", font=("Segoe UI", 8, "bold"), foreground="#94A3B8").pack(anchor="w", pady=(0, 2))
        self.bulk_paste_box = tk.Text(
            bulk_row, height=1, font=("Consolas", 8),
            bg="#0B1120", fg="#CBD5E1", insertbackground="#FFFFFF",
            selectbackground="#334155", relief="solid", bd=1, padx=5, pady=2, wrap="none",
        )
        self.bulk_paste_box.pack(fill="x")
        self.bulk_paste_box.bind("<<Paste>>", lambda _e: self.root.after(40, self.apply_bulk_paste))
        self.bulk_paste_box.bind("<KeyRelease>", lambda _e: self.apply_bulk_paste())

        # কমপ্যাক্ট টেবিল: # | Email | Password | Status (ডানপাশে লাইভ লোডিং ও Done ✓)
        table_outer = tk.Frame(controls, bg="#0B1120", highlightbackground="#26334A", highlightthickness=1)
        table_outer.grid(row=10, column=0, columnspan=3, sticky="ew")

        table_head = tk.Frame(table_outer, bg="#111C31")
        table_head.pack(fill="x")
        tk.Label(table_head, text="#", width=3, bg="#111C31", fg="#94A3B8", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(4, 2), pady=2)
        tk.Label(table_head, text="Email", bg="#111C31", fg="#93C5FD", font=("Segoe UI", 8, "bold"), anchor="w").pack(side="left", fill="x", expand=True, padx=(4, 4))
        tk.Label(table_head, text="Status", width=11, bg="#111C31", fg="#34D399", font=("Segoe UI", 8, "bold"), anchor="center").pack(side="right", padx=(4, 18))
        tk.Label(table_head, text="Password", width=13, bg="#111C31", fg="#FCD34D", font=("Segoe UI", 8, "bold"), anchor="w").pack(side="right", padx=(4, 4))

        rows_scroll_wrap = tk.Frame(table_outer, bg="#0B1120", height=58)
        rows_scroll_wrap.pack(fill="x")
        rows_scroll_wrap.pack_propagate(False)

        self.rows_canvas = tk.Canvas(rows_scroll_wrap, bg="#0B1120", highlightthickness=0, bd=0)
        rows_scrollbar = ttk.Scrollbar(rows_scroll_wrap, orient="vertical", command=self.rows_canvas.yview)
        self.rows_inner = tk.Frame(self.rows_canvas, bg="#0B1120")

        self.rows_inner.bind("<Configure>", lambda _e: self.rows_canvas.configure(scrollregion=self.rows_canvas.bbox("all")))
        self.rows_canvas_win = self.rows_canvas.create_window((0, 0), window=self.rows_inner, anchor="nw")
        self.rows_canvas.bind("<Configure>", lambda e: self.rows_canvas.itemconfig(self.rows_canvas_win, width=e.width))
        self.rows_canvas.configure(yscrollcommand=rows_scrollbar.set)

        self.rows_canvas.pack(side="left", fill="both", expand=True)
        rows_scrollbar.pack(side="right", fill="y")

        for idx in range(1, MAX_VM_COUNT + 1):
            row_f = tk.Frame(self.rows_inner, bg="#0B1120")
            num_lbl = tk.Label(row_f, text=f"{idx}", width=3, bg="#0B1120", fg="#64748B", font=("Consolas", 8, "bold"))
            num_lbl.pack(side="left", padx=(4, 2), pady=1)

            e_var = tk.StringVar()
            p_var = tk.StringVar()

            e_entry = tk.Entry(
                row_f, textvariable=e_var, font=("Consolas", 8),
                bg="#111B2E", fg="#E2E8F0", insertbackground="#FFFFFF",
                relief="flat", bd=2, disabledbackground="#0F172A", disabledforeground="#475569",
            )
            e_entry.pack(side="left", fill="x", expand=True, padx=(2, 3), pady=0)
            e_entry.bind("<KeyRelease>", self.update_gmail_count)

            # ডানপাশে Status কলাম (Loading অ্যানিমেশন ও Done ✓ দেখাবে)
            status_lbl = tk.Label(
                row_f,
                text="—",
                width=11,
                bg="#0F1A2E",
                fg="#64748B",
                font=("Segoe UI", 8, "bold"),
                anchor="center",
                pady=1,
            )
            status_lbl.pack(side="right", padx=(4, 6), pady=1)

            p_entry = tk.Entry(
                row_f, textvariable=p_var, width=13, font=("Consolas", 8),
                bg="#111B2E", fg="#FDE68A", insertbackground="#FFFFFF",
                relief="flat", bd=2, disabledbackground="#0F172A", disabledforeground="#475569",
            )
            p_entry.pack(side="right", padx=(2, 4), pady=1)
            p_entry.bind("<KeyRelease>", self.update_gmail_count)

            self.account_rows.append((row_f, e_var, p_var, e_entry, p_entry))
            self.row_status_labels.append(status_lbl)

        # লগ হেডার ও লাইভ ইমুলেটর কাউন্টার
        log_header = ttk.Frame(self.root, padding=(10, 0, 10, 2))
        log_header.pack(fill="x", side="top")
        ttk.Label(log_header, text="অটোমেশন লগ", style="TLabel", font=("Segoe UI", 10, "bold")).pack(side="left")

        self.live_vm_label = tk.Label(log_header, text="🟢 চালু ইমুলেটর: ০টি", bg="#0F172A", fg="#38BDF8", font=("Segoe UI", 9, "bold"))
        self.live_vm_label.pack(side="right")

        # লগ বক্স (বড় ও স্পষ্ট দেখার জন্য উচ্চতা বাড়ানো হয়েছে)
        log_frame = tk.Frame(self.root, bg="#0F172A", height=132)
        log_frame.pack(fill="both", expand=True, side="top", padx=10, pady=(0, 4))
        log_frame.pack_propagate(False)
        log_frame.grid_propagate(False)

        log_border = tk.Frame(log_frame, bg="#26334A", padx=1, pady=1)
        log_border.pack(fill="both", expand=True)

        self.log_box = scrolledtext.ScrolledText(
            log_border,
            state="disabled",
            font=("Consolas", 9),
            bg="#0B1120",
            fg="#CBD5E1",
            insertbackground="#FFFFFF",
            selectbackground="#334155",
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=6,
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True)

    def check_stop(self):
        """Stop বাটন চাপা হলে সাথে সাথে থামায়, আর Pause থাকলে Resume না হওয়া পর্যন্ত অপেক্ষা করে।"""
        if self.stop_event.is_set():
            raise AutomationStoppedError("অটোমেশন ব্যবহারকারী দ্বারা বন্ধ করা হয়েছে।")
        while self.pause_event.is_set():
            if self.stop_event.is_set():
                raise AutomationStoppedError("অটোমেশন ব্যবহারকারী দ্বারা বন্ধ করা হয়েছে।")
            time.sleep(0.15)

    def wait_if_paused_worker(self):
        """ব্যাকগ্রাউন্ড ওয়ার্কার থ্রেডের জন্য Pause সাপোর্ট।"""
        while self.pause_event.is_set():
            if self.stop_event.is_set():
                return False
            time.sleep(0.15)
        return not self.stop_event.is_set()

    def interruptible_sleep(self, seconds):
        """অপেক্ষা করার সময় Stop চাপলে সাথে সাথে থেমে যাবে এবং Pause থাকলে হোল্ড করে রাখবে।"""
        remaining = max(0.0, float(seconds))
        while remaining > 0.0:
            self.check_stop()
            step = min(0.15, remaining)
            time.sleep(step)
            remaining -= step
        self.check_stop()

    def toggle_pause_automation(self):
        if not self.is_running:
            return
        if not self.pause_event.is_set():
            self.pause_event.set()
            self.pause_btn_obj.set_theme_colors(
                "#065F46", "#10B981", "#34D399", "#A7F3D0", text="▶ Resume Automation"
            )
            self.starting_progress_text = "⏸ পজ করা আছে (Resume চাপুন)"
            self.update_live_vm_label()
            self.log("⏸ অটোমেশন পজ করা হয়েছে। কাজ শেষ করে 'Resume Automation' চাপলে আবার শুরু হবে।")
        else:
            self.pause_event.clear()
            self.pause_btn_obj.set_theme_colors(
                "#92400E", "#D97706", "#F59E0B", "#FDE68A", text="⏸ Pause Automation"
            )
            self.starting_progress_text = "▶ আবার চালু হয়েছে..."
            self.update_live_vm_label()
            self.log("▶ অটোমেশন আবার শুরু (Resume) করা হয়েছে।")

    def reset_pause_button_ui(self):
        self.pause_btn_obj.set_theme_colors(
            "#92400E", "#D97706", "#F59E0B", "#FDE68A", text="⏸ Pause Automation"
        )

    def stop_automation(self):
        if not self.is_running:
            return
        self.pause_event.clear()
        self.stop_event.set()
        self.pause_btn_obj.set_state("disabled")
        self.stop_btn_obj.set_state("disabled")
        self.starting_progress_text = "⏹ বন্ধ করা হচ্ছে..."
        self.update_live_vm_label()
        self.log("⏹ Stop Automation চাপা হয়েছে — চলমান কাজ বন্ধ করা হচ্ছে...")

    def on_layout_mode_change(self):
        if self.is_running:
            return
        self.per_row_spin.configure(state="normal" if self.layout_mode_var.get() == "grid" else "disabled")
        self.update_layout_preview()

    def get_windows_per_row(self):
        try:
            val = int(str(self.per_row_spin.get()).strip())
            return max(1, min(MAX_VM_COUNT, val))
        except Exception:
            return MAX_VM_COUNT

    def arrange_vm_windows(self, vm_indices):
        """Window layout (Grid / Diagonal এবং Number of windows per row) অনুযায়ী VM উইন্ডো সাজায়।"""
        layout_mode = self.layout_mode_var.get()
        per_row = self.get_windows_per_row()

        # প্রথমে MEmu-এর স্ট্যান্ডার্ড sortwin দিয়ে উইন্ডোগুলো দৃশ্যমান করে নিই
        self.run_memuc(["sortwin"], ignore_error=True)
        self.interruptible_sleep(0.5)

        vm_window_map = self.get_vm_window_map()
        valid_hwnds = []
        for idx in sorted(vm_indices):
            info = vm_window_map.get(idx)
            hwnd = info[1] if info else 0
            if hwnd > 0:
                valid_hwnds.append((idx, hwnd))

        if not valid_hwnds:
            self.log("উইন্ডো হ্যান্ডেল পাওয়া যায়নি, ডিফল্ট sortwin বহাল রাখা হয়েছে।")
            return

        work_left, work_top, work_right, work_bottom = get_work_area()
        work_w = max(300, work_right - work_left)

        first_rect = get_window_full_rect(valid_hwnds[0][1])
        win_w = (first_rect[2] - first_rect[0]) if first_rect else 338
        win_h = (first_rect[3] - first_rect[1]) if first_rect else 538

        if layout_mode == "diagonal":
            step_x = 45
            step_y = 38
            for i, (_idx, hwnd) in enumerate(valid_hwnds):
                self.check_stop()
                x = work_left + i * step_x
                y = work_top + i * step_y
                move_window_position(hwnd, x, y)
            self.log(f"Diagonal layout অনুযায়ী {len(valid_hwnds)}টি VM উইন্ডো সাজানো সম্পন্ন।")
        else:
            if per_row > 1 and (per_row * win_w) > work_w:
                step_x = max(60, (work_w - win_w) // (per_row - 1))
            else:
                step_x = win_w + 2

            for i, (_idx, hwnd) in enumerate(valid_hwnds):
                self.check_stop()
                col = i % per_row
                row = i // per_row
                x = work_left + col * step_x
                y = work_top + row * (win_h + 2)
                move_window_position(hwnd, x, y)
            self.log(f"Grid layout (প্রতি সারিতে {per_row}টি) অনুযায়ী {len(valid_hwnds)}টি VM উইন্ডো সাজানো সম্পন্ন।")

    def bind_vm_shortcuts(self):
        """Ctrl+1 থেকে Ctrl+6 চেপে দ্রুত VM সংখ্যা সিলেক্ট করার শর্টকাট।"""
        for num in range(1, MAX_VM_COUNT + 1):
            self.root.bind(f"<Control-Key-{num}>", lambda _e, n=num: self.set_vm_count(n))

    def _on_vm_pill_hover(self, num, entering):
        if self.is_running:
            return
        self.vm_pill_hover_target[num] = 1.0 if entering else 0.0

    def _on_boost_pill_hover(self, key, entering):
        if self.is_running:
            return
        self.boost_pill_hover_target[key] = 1.0 if entering else 0.0

    def set_boost_target(self, key):
        if self.is_running:
            return
        k = str(key).strip()
        if k.lower() == "all":
            self.boost_selected_keys = {"All"}
        else:
            self.boost_selected_keys.discard("All")
            if k in self.boost_selected_keys:
                self.boost_selected_keys.remove(k)
            else:
                self.boost_selected_keys.add(k)
            if not self.boost_selected_keys:
                self.boost_selected_keys = {"All"}
        if "All" in self.boost_selected_keys:
            self.boost_target_var.set("All")
        else:
            ordered = sorted(self.boost_selected_keys, key=lambda x: int(x) if x.isdigit() else 99)
            self.boost_target_var.set(",".join(ordered))

    def clear_boost_selection(self):
        if self.is_running:
            return
        self.boost_selected_keys = {"All"}
        self.boost_target_var.set("All")
        self.log("🎯 Boost Target VM সিলেকশন রিমুভ করে 'All'-এ রিসেট করা হয়েছে।")

    def _on_retry_pill_hover(self, key, entering):
        if self.is_running:
            return
        self.retry_pill_hover_target[key] = 1.0 if entering else 0.0

    def set_retry_target(self, key):
        if self.is_running:
            return
        k = str(key).strip()
        if k.lower() == "all":
            self.retry_selected_keys = {"All"}
        else:
            self.retry_selected_keys.discard("All")
            if k in self.retry_selected_keys:
                self.retry_selected_keys.remove(k)
            else:
                self.retry_selected_keys.add(k)
            if not self.retry_selected_keys:
                self.retry_selected_keys = {"All"}
        if "All" in self.retry_selected_keys:
            self.retry_target_var.set("All")
        else:
            ordered = sorted(self.retry_selected_keys, key=lambda x: int(x) if x.isdigit() else 99)
            self.retry_target_var.set(",".join(ordered))

    def clear_retry_selection(self):
        if self.is_running:
            return
        self.retry_selected_keys = {"All"}
        self.retry_target_var.set("All")
        self.log("🎯 Retry Login VM সিলেকশন রিমুভ করে 'All'-এ রিসেট করা হয়েছে।")

    def _on_restart_pill_hover(self, key, entering):
        if self.is_running:
            return
        self.restart_pill_hover_target[key] = 1.0 if entering else 0.0

    def set_restart_target(self, key):
        if self.is_running:
            return
        self.restart_target_var.set(str(key))

    def _on_android_pill_hover(self, key, entering):
        if self.is_running:
            return
        self.android_pill_hover_target[key] = 1.0 if entering else 0.0

    def _on_timing_pill_hover(self, key, entering):
        if self.is_running:
            return
        self.timing_pill_hover_target[key] = 1.0 if entering else 0.0

    def set_timing_profile(self, key):
        if self.is_running:
            return
        k = str(key).strip()
        if k not in self.timing_profiles:
            k = "Normal"
        self.timing_profile_var.set(k)
        self.log(f"⏱ টাইমিং প্রোফাইল সেট হয়েছে: {k}")

    def get_active_timing(self):
        key = (self.timing_profile_var.get() or "Normal").strip()
        return self.timing_profiles.get(key, self.timing_profiles["Normal"])

    def set_android_version(self, key):
        if self.is_running:
            return
        self.android_version_var.set(str(key))
        self.log(f"Android ভার্সন নির্বাচিত হয়েছে: Android {key}")

    def update_device_info_label(self):
        key = (self.device_profile_var.get() or "1").strip()
        prof = self.custom_devices.get(key, self.custom_devices["1"])
        if hasattr(self, "device_info_label") and self.device_info_label.winfo_exists():
            self.device_info_label.configure(text=f"Brand: {prof['brand']}  •  Model: {prof['model']}")

    def set_device_profile(self, key):
        if self.is_running:
            return
        k = str(key).strip()
        if k not in self.custom_devices:
            k = "1"
        self.device_profile_var.set(k)
        self.update_device_info_label()
        if k == "Default":
            self.log("ডিভাইস Default (অটো) নির্বাচিত হয়েছে — কোনো Brand/Model সেটিং পরিবর্তন করা হবে না।")
        else:
            prof = self.custom_devices[k]
            self.log(f"কাস্টম ডিভাইস #{k} নির্বাচিত হয়েছে: Brand={prof['brand']}, Model={prof['model']}")

    def open_device_editor(self):
        if self.is_running:
            return
        key = (self.device_profile_var.get() or "1").strip()
        if key == "Default":
            key = "1"
            self.device_profile_var.set("1")
        prof = self.custom_devices.get(key, self.custom_devices["1"])

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Custom Device #{key} — Brand & Model")
        dlg.configure(bg="#0F172A")
        dlg.resizable(False, False)
        dlg.transient(self.root)

        outer = tk.Frame(dlg, bg="#38BDF8", padx=1, pady=1)
        outer.pack(fill="both", expand=True, padx=10, pady=10)
        body = tk.Frame(outer, bg="#162033", padx=16, pady=14)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text=f"Custom Device #{key} সেটিংস",
            bg="#162033",
            fg="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        tk.Label(body, text="Brand:", bg="#162033", fg="#93C5FD", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        brand_entry = tk.Entry(
            body, font=("Consolas", 9), bg="#0B1120", fg="#FFFFFF",
            insertbackground="#FFFFFF", relief="solid", bd=1, width=28,
        )
        brand_entry.pack(fill="x", pady=(2, 8))
        brand_entry.insert(0, prof["brand"])

        tk.Label(body, text="Model:", bg="#162033", fg="#FCD34D", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        model_entry = tk.Entry(
            body, font=("Consolas", 9), bg="#0B1120", fg="#FFFFFF",
            insertbackground="#FFFFFF", relief="solid", bd=1, width=28,
        )
        model_entry.pack(fill="x", pady=(2, 12))
        model_entry.insert(0, prof["model"])

        btn_row = tk.Frame(body, bg="#162033")
        btn_row.pack(fill="x")

        def save_dev():
            b_val = brand_entry.get().strip()
            m_val = model_entry.get().strip()
            if not b_val or not m_val:
                messagebox.showwarning("তথ্য অসম্পূর্ণ", "Brand এবং Model উভয়ই লিখুন।")
                return
            self.custom_devices[key] = {"brand": b_val, "model": m_val}
            self.update_device_info_label()
            self.log(f"Custom Device #{key} আপডেট হয়েছে: Brand={b_val}, Model={m_val}")
            dlg.destroy()

        tk.Button(
            btn_row, text="বাতিল", font=("Segoe UI", 9, "bold"),
            bg="#334155", fg="#E2E8F0", relief="flat", bd=0, padx=12, pady=4,
            cursor="hand2", command=dlg.destroy,
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            btn_row, text="সংরক্ষণ", font=("Segoe UI", 9, "bold"),
            bg="#0284C7", fg="#FFFFFF", relief="flat", bd=0, padx=14, pady=4,
            cursor="hand2", command=save_dev,
        ).pack(side="right")

        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - dlg.winfo_reqheight()) // 2)
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        brand_entry.focus_set()
        self.root.wait_window(dlg)

    def set_vm_count(self, count):
        if self.is_running:
            return
        clamped = max(1, min(MAX_VM_COUNT, int(count)))
        self.vm_count_var.set(clamped)
        self.refresh_account_rows()

    def step_vm_count(self, delta):
        if self.is_running:
            return
        current = int(self.vm_count_var.get())
        self.set_vm_count(current + delta)

    def update_vm_selector_visuals(self):
        target = max(1, min(MAX_VM_COUNT, int(self.vm_count_var.get())))
        for num, (wrap, btn) in self.vm_pill_buttons.items():
            a1, _a2, glow_border, idle_fg, _hover_bg = self.vm_pill_palettes[num]
            if num == target:
                wrap.configure(bg=glow_border)
                btn.configure(bg=a1, fg="#FFFFFF", font=("Segoe UI", 10, "bold"))
            else:
                wrap.configure(bg="#26334A")
                btn.configure(bg="#131D31", fg=idle_fg, font=("Segoe UI", 9, "bold"))

        if not self.is_running:
            self.vm_dec_btn.configure(state="normal" if target > 1 else "disabled")
            self.vm_inc_btn.configure(state="normal" if target < MAX_VM_COUNT else "disabled")

        ram_gb = target * 2
        cpu_cores = target * 2
        if target <= 2:
            load_tag, load_color = "হালকা", "#34D399"
        elif target <= 4:
            load_tag, load_color = "মাঝারি", "#38BDF8"
        else:
            load_tag, load_color = "বেশি", "#FBBF24"
        self.resource_hint.configure(
            text=f"⚡ আনুমানিক লোড ({load_tag}): {ram_gb} GB RAM  •  {cpu_cores} vCPU",
            fg=load_color,
        )
        self.update_layout_preview()

    def update_layout_preview(self):
        if not hasattr(self, "layout_preview_label"):
            return
        target = max(1, min(MAX_VM_COUNT, int(self.vm_count_var.get())))
        mode = self.layout_mode_var.get()
        if mode == "diagonal":
            self.layout_preview_label.configure(text=f"প্রিভিউ: ডায়াগোনাল ({target} উইন্ডো)")
        else:
            per_row = self.get_windows_per_row()
            rows = (target + per_row - 1) // per_row
            cols = min(target, per_row)
            self.layout_preview_label.configure(text=f"প্রিভিউ: {rows} সারি × {cols} উইন্ডো")

    def refresh_account_rows(self):
        target = max(1, min(MAX_VM_COUNT, int(self.vm_count_var.get())))
        self.count_hint.config(text=f"{target}টি VM নির্বাচিত (সর্বোচ্চ {MAX_VM_COUNT}টি)  •  Ctrl+1~{MAX_VM_COUNT}")
        for i, (row_f, _ev, _pv, _ee, _pe) in enumerate(self.account_rows):
            if i < target:
                row_f.pack(fill="x")
            else:
                row_f.pack_forget()
        self.update_vm_selector_visuals()
        self.update_gmail_count()

    def apply_bulk_paste(self):
        raw_lines = [ln.strip() for ln in self.bulk_paste_box.get("1.0", "end").splitlines() if ln.strip()]
        if not raw_lines:
            return
        parsed = []
        for ln in raw_lines:
            parts = re.split(r"[\s:|,;]+", ln, maxsplit=1)
            if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                parsed.append((parts[0].strip(), parts[1].strip()))
        if not parsed:
            return

        limit = min(len(parsed), len(self.account_rows))
        for i in range(limit):
            _rf, e_var, p_var, _ee, _pe = self.account_rows[i]
            e_var.set(parsed[i][0])
            p_var.set(parsed[i][1])

        if self.auto_match_gmail_var.get() and limit >= 1 and not self.is_running:
            self.vm_count_var.set(limit)
            self.refresh_account_rows()
        else:
            self.update_gmail_count()

    def set_row_status(self, row_idx, state, text="—"):
        """নির্দিষ্ট রো-এর Status কলাম আপডেট করে (idle / loading / done / error / stopped)।"""
        if not (0 <= row_idx < len(self.row_status_labels)):
            return
        self.row_status_states[row_idx] = (state, text)

        def apply_ui():
            if not self.root.winfo_exists():
                return
            lbl = self.row_status_labels[row_idx]
            if state == "idle":
                lbl.configure(text=text or "—", bg="#0F1A2E", fg="#64748B")
            elif state == "loading":
                frame = self.spinner_frames[self.row_status_spinner_idx % len(self.spinner_frames)]
                lbl.configure(text=f"{frame} {text}", bg="#172554", fg="#38BDF8")
            elif state == "done":
                lbl.configure(text=text or "Done ✓", bg="#064E3B", fg="#34D399")
            elif state == "stopped":
                lbl.configure(text=text or "Stopped", bg="#451A03", fg="#FBBF24")
            elif state == "error":
                lbl.configure(text=text or "Failed ✖", bg="#450A0A", fg="#F87171")

        self.root.after(0, apply_ui)

    def reset_all_row_statuses(self):
        for i in range(len(self.row_status_labels)):
            self.set_row_status(i, "idle", "—")

    def get_active_login_mode(self):
        ps = bool(self.enable_gmail_var.get())
        pg = bool(getattr(self, "enable_play_games_var", None) and self.enable_play_games_var.get())
        if pg and not ps:
            return "play_games"
        if ps:
            return "play_store"
        return None

    def sync_never_auth_availability(self):
        if not hasattr(self, "auto_never_auth_check") or not hasattr(self, "auto_never_auth_var"):
            return
        if not self.is_running:
            self.auto_never_auth_check.configure(state="normal")

    def on_play_store_login_toggle(self):
        if self.enable_gmail_var.get() and hasattr(self, "enable_play_games_var"):
            self.enable_play_games_var.set(False)
        self.on_gmail_toggle()
        mode = self.get_active_login_mode()
        if mode == "play_store":
            self.log("📧 Play Store লগইন মোড চালু")
        elif mode is None:
            self.log("⏹ জিমেইল লগইন বন্ধ")

    def on_play_games_login_toggle(self):
        if hasattr(self, "enable_play_games_var") and self.enable_play_games_var.get():
            self.enable_gmail_var.set(False)
        self.on_gmail_toggle()
        mode = self.get_active_login_mode()
        if mode == "play_games":
            self.log("🎮 Play Games লগইন মোড চালু")
        elif mode is None:
            self.log("⏹ জিমেইল লগইন বন্ধ")

    def parse_gmail_accounts(self):
        target = min(MAX_VM_COUNT, int(self.vm_count_var.get()))
        accounts = []
        for i in range(min(target, len(self.account_rows))):
            _rf, e_var, p_var, _ee, _pe = self.account_rows[i]
            em = e_var.get().strip()
            pw = p_var.get().strip()
            if em and pw:
                accounts.append((i, em, pw))
        return accounts

    def update_gmail_count(self, _event=None):
        mode = self.get_active_login_mode()
        if mode is None:
            self.gmail_count_label.configure(text="লগইন বন্ধ", foreground="#F87171")
            return
        count = len(self.parse_gmail_accounts())
        mode_tag = "Play Games" if mode == "play_games" else "Play Store"
        color = "#60A5FA" if count > 0 else "#94A3B8"
        self.gmail_count_label.configure(text=f"{count}টি ({mode_tag}) রেডি", foreground=color)

    def clear_gmail_box(self):
        self.bulk_paste_box.configure(state="normal")
        self.bulk_paste_box.delete("1.0", "end")
        for _rf, e_var, p_var, _ee, _pe in self.account_rows:
            e_var.set("")
            p_var.set("")
        self.reset_all_row_statuses()
        self.on_gmail_toggle()
        self.log("সব Email ও Password ঘর ক্লিয়ার করা হয়েছে।")

    def on_gmail_toggle(self):
        enabled = self.get_active_login_mode() is not None
        state = "normal" if enabled else "disabled"
        self.bulk_paste_box.configure(state=state, bg="#0B1120" if enabled else "#0F172A")
        for _rf, _ev, _pv, e_entry, p_entry in self.account_rows:
            e_entry.configure(state=state)
            p_entry.configure(state=state)
        self.sync_never_auth_availability()
        self.update_gmail_count()

    def center_credit(self, _event=None):
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        self.canvas.coords(self.credit_text, width / 2, height / 2)
        bounds = self.canvas.bbox(self.credit_text)
        if bounds:
            left, top, right, bottom = bounds
            self.canvas.coords(self.credit_badge, left - 16, top - 6, right + 16, bottom + 6)

    def on_vm_count_change(self, _event=None):
        self.refresh_account_rows()

    def on_start_mode_change(self):
        self.interval_entry.configure(state="normal" if self.start_mode_var.get() == "fixed" else "disabled")

    def select_apks(self):
        files = filedialog.askopenfilenames(
            title="ইনস্টল করার জন্য এক বা একাধিক APK ফাইল সিলেক্ট করুন",
            filetypes=[("Android Package", "*.apk"), ("All Files", "*.*")],
        )
        if not files:
            return
        self.selected_apks = list(files)
        short_names = []
        for f in self.selected_apks[:2]:
            base = os.path.splitext(os.path.basename(f))[0]
            short_names.append(base if len(base) <= 12 else base[:11] + "..")
        names = ", ".join(short_names)
        if len(self.selected_apks) > 2:
            names += f" +{len(self.selected_apks) - 2}"
        self.apk_status_label.configure(text=f"{len(self.selected_apks)}টি: {names}", fg="#34D399")
        self.log(f"{len(self.selected_apks)}টি APK সিলেক্ট করা হয়েছে: {', '.join(os.path.basename(f) for f in self.selected_apks)}")

    def clear_apks(self):
        self.selected_apks = []
        self.apk_status_label.configure(text="কোনো APK নেই", fg="#94A3B8")
        self.log("সিলেক্ট করা APK লিস্ট ক্লিয়ার করা হয়েছে।")

    def quick_install_apk_running_thread(self):
        """শুধুমাত্র বর্তমানে চালু থাকা (Running) সব VM-এ একসাথে সিলেক্ট করা APK ইনস্টল করে।"""
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return

        all_running_vms = self.get_running_vm_indices()
        if not all_running_vms:
            messagebox.showwarning(
                "কোনো VM চালু নেই",
                "বর্তমানে কোনো ইমুলেটর (VM) চালু নেই!\n\nএই বাটনটি শুধুমাত্র চালু থাকা VM-গুলোতে APK ইনস্টল করার জন্য কাজ করবে।",
            )
            return

        vm_window_map = self.get_vm_window_map()
        ordered_running = self.sort_vms_by_screen_position(all_running_vms, vm_window_map)
        selected_boost_keys = self.boost_selected_keys if self.boost_selected_keys else {"All"}

        if "All" in selected_boost_keys:
            running_vms = ordered_running
            dialog_title = f"চালু থাকা সব {len(running_vms)}টি VM-এ ইনস্টল করার জন্য APK সিলেক্ট করুন"
        else:
            selected_slots = sorted(
                int(k.lstrip("#")) for k in selected_boost_keys if k.lstrip("#").isdigit()
            )
            running_vms = []
            for slot_num in selected_slots:
                if slot_num < 1 or slot_num > len(ordered_running):
                    messagebox.showwarning(
                        "VM পাওয়া যায়নি",
                        f"বর্তমানে চালু আছে {len(ordered_running)}টি VM, তাই #{slot_num} নম্বর VM পাওয়া যায়নি।\nAll অথবা #1 থেকে #{len(ordered_running)}-এর মধ্যে সিলেক্ট করুন।",
                    )
                    return
                vm_id = ordered_running[slot_num - 1]
                if vm_id not in running_vms:
                    running_vms.append(vm_id)
            if not running_vms:
                messagebox.showwarning("VM পাওয়া যায়নি", "কোনো ম্যাচিং চালু VM পাওয়া যায়নি।")
                return
            slots_str = ", ".join(f"#{s}" for s in selected_slots)
            dialog_title = f"নির্বাচিত {slots_str} ({len(running_vms)}টি VM)-এ ইনস্টল করার জন্য APK সিলেক্ট করুন"

        files = filedialog.askopenfilenames(
            title=dialog_title,
            filetypes=[("Android Package", "*.apk"), ("All Files", "*.*")],
        )
        if not files:
            return

        apks_to_install = list(files)
        self.stop_event.clear()
        self.pause_event.clear()
        self.reset_pause_button_ui()
        self.is_running = True
        self.set_controls_state("disabled")

        def worker():
            apk_errors = []
            total_ops = len(running_vms) * len(apks_to_install)
            done_ops = 0
            progress_lock = threading.Lock()

            adb_exe = self.get_adb_exe()

            def install_for_vm(vm_idx):
                nonlocal done_ops
                for apk_path in apks_to_install:
                    if not self.wait_if_paused_worker():
                        return
                    apk_name = os.path.basename(apk_path)
                    self.log(f"VM {vm_idx}: 🚀 Boost ইনস্টল হচ্ছে -> {apk_name}")
                    ok, err_msg = self.install_apk_boost(vm_idx, apk_path, retries=3)
                    if self.stop_event.is_set():
                        return
                    with progress_lock:
                        done_ops += 1
                        current_done = done_ops
                        if not ok:
                            apk_errors.append((vm_idx, apk_name, err_msg))
                    self.starting_progress_text = f"🚀 Boost APK ইনস্টল: {current_done}/{total_ops}"
                    self.root.after(0, self.update_live_vm_label)
                    if ok:
                        self.log(f"VM {vm_idx}: ✔ {apk_name} ইনস্টল সম্পন্ন।")
                    else:
                        self.log(f"VM {vm_idx}: ✖ {apk_name} ইনস্টল ব্যর্থ: {err_msg}")

            try:
                self.starting_progress_text = f"🚀 Boost APK ইনস্টল: 0/{total_ops}"
                self.root.after(0, self.update_live_vm_label)
                self.log(
                    f"🚀 Boost Parallel Installer: চালু থাকা {len(running_vms)}টি VM ({running_vms})-এ "
                    f"একসাথে {len(apks_to_install)}টি APK ইনস্টল শুরু হচ্ছে..."
                )

                # আগে সব রানিং VM-এর ডাইরেক্ট ADB পোর্ট একসাথে কানেক্ট করে নেওয়া (কোনো লক ছাড়া)
                if adb_exe:
                    with ThreadPoolExecutor(max_workers=max(1, len(running_vms))) as conn_exec:
                        conn_futs = [
                            conn_exec.submit(self.ensure_adb_connected, adb_exe, self.get_vm_adb_serial(idx))
                            for idx in running_vms
                        ]
                        for f in as_completed(conn_futs):
                            f.result()

                # সব রানিং VM-এ একই মুহূর্তে একসাথে (True Parallel) ইনস্টল শুরু
                start_barrier = threading.Barrier(len(running_vms))

                def synced_install_for_vm(vm_idx):
                    try:
                        start_barrier.wait(timeout=3)
                    except Exception:
                        pass
                    install_for_vm(vm_idx)

                with ThreadPoolExecutor(max_workers=max(1, len(running_vms))) as executor:
                    futures = [executor.submit(synced_install_for_vm, idx) for idx in running_vms]
                    for future in as_completed(futures):
                        future.result()

                self.check_stop()
                if apk_errors:
                    self.log(f"⚠ Quick APK ইনস্টল শেষ, তবে {len(apk_errors)}টিতে ত্রুটি হয়েছে।")
                else:
                    self.log(f"✔ চালু থাকা {len(running_vms)}টি VM-এ {len(apks_to_install)}টি APK সফলভাবে ইনস্টল সম্পন্ন।")
            except AutomationStoppedError as stop_exc:
                self.log(f"⏹ {stop_exc}")
                self.root.after(0, lambda msg=str(stop_exc): messagebox.showinfo("বন্ধ হয়েছে", msg))
            except Exception as exc:
                self.log(f"[Quick APK ত্রুটি] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("APK ইনস্টল ত্রুটি", str(e)))
            finally:
                self.is_running = False
                self.stop_event.clear()
                self.pause_event.clear()
                self.starting_progress_text = ""
                self.root.after(0, self.update_live_vm_label)
                self.root.after(0, lambda: self.set_controls_state("normal"))

        threading.Thread(target=worker, daemon=True).start()

    def open_link(self):
        webbrowser.open(TARGET_LINK)

    def check_memu_location(self):
        detected = self.memu_dir if (self.memu_dir and os.path.isfile(self.memuc_exe)) else find_memu_dir()
        if detected:
            self.memu_dir = detected
            self.memuc_exe = os.path.join(detected, "memuc.exe")
            self.memu_console = os.path.join(detected, "MEmuConsole.exe")
            self.log(f"[লোকেশন চেক] MEmu পাওয়া গেছে: {self.memu_dir}")
            messagebox.showinfo(
                "MEmu লোকেশন পাওয়া গেছে",
                f"আপনার MEmu Player লোকেশন:\n\n{self.memu_dir}\n\n✔ memuc.exe: আছে\n✔ MEmuConsole.exe: আছে",
            )
        else:
            self.log("[লোকেশন চেক] MEmu অটোমেটিক খুঁজে পাওয়া যায়নি।")
            if messagebox.askyesno("MEmu পাওয়া যায়নি", "পিসিতে MEmu Player অটোমেটিক খুঁজে পাওয়া যায়নি।\n\nআপনি কি ম্যানুয়ালি MEmu ফোল্ডার সিলেক্ট করতে চান?"):
                self.ensure_memu_paths()

    def start_animations(self):
        self.animate_footer()
        self.animate_marquee()
        self.animate_tool_status()
        self.animate_running_btn()
        self.animate_vm_pills()
        self.animate_row_statuses()

    def _init_marquee_bounds(self):
        if not self.root.winfo_exists() or not hasattr(self, "marquee_canvas"):
            return
        bounds = self.marquee_canvas.bbox(self.marquee_item)
        cw = max(self.marquee_canvas.winfo_width(), 420)
        if bounds:
            self.marquee_text_w = max(100, bounds[2] - bounds[0])
        self.marquee_x = cw
        self.marquee_canvas.coords(self.marquee_item, self.marquee_x, 10)

    def animate_marquee(self):
        """হেডারে সরাসরি ও ল্যাগ-মুক্তভাবে স্ক্রলিং টেক্সট চালায়।"""
        if not self.root.winfo_exists():
            return
        if hasattr(self, "marquee_canvas") and self.marquee_canvas.winfo_exists():
            if self.marquee_text_w <= 0:
                bounds = self.marquee_canvas.bbox(self.marquee_item)
                if bounds:
                    self.marquee_text_w = max(100, bounds[2] - bounds[0])
            self.marquee_canvas.move(self.marquee_item, -1, 0)
            self.marquee_x -= 1
            if self.marquee_x + self.marquee_text_w < -20:
                cw = max(self.marquee_canvas.winfo_width(), 420)
                self.marquee_x = cw + 10
                self.marquee_canvas.coords(self.marquee_item, self.marquee_x, 10)
        self.root.after(20, self.animate_marquee)

    def animate_row_statuses(self):
        """লগইন চলাকালীন Status কলামে স্মুথ লোডিং স্পিনার অ্যানিমেশন চালায়।"""
        if not self.root.winfo_exists():
            return
        frame = self.spinner_frames[self.row_status_spinner_idx % len(self.spinner_frames)]
        for i, lbl in enumerate(self.row_status_labels):
            state, text = self.row_status_states.get(i, ("idle", "—"))
            if state == "loading":
                lbl.configure(text=f"{frame} {text}", bg="#172554", fg="#38BDF8")
        self.row_status_spinner_idx += 1
        self.root.after(110, self.animate_row_statuses)

    def animate_vm_pills(self):
        """সিলেক্ট করা সংখ্যায় স্মুথ কালার-পাল্স গ্লো এবং বাকিগুলোতে স্মুথ হোভার অ্যানিমেশন।"""
        if not self.root.winfo_exists():
            return
        selected = max(1, min(MAX_VM_COUNT, int(self.vm_count_var.get())))
        phase_ratio = (self.vm_pill_anim_phase % 24) / 12.0
        if phase_ratio > 1.0:
            phase_ratio = 2.0 - phase_ratio

        for num, (wrap, btn) in self.vm_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.vm_pill_palettes[num]
            if num == selected:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                wrap.configure(bg=active_border, padx=2, pady=2)
                wrap.place(relx=0.5, rely=0.5, anchor="center", width=31, height=29)
                btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 10, "bold"))
            else:
                cur = self.vm_pill_hover_progress[num]
                tgt = 0.0 if self.is_running else self.vm_pill_hover_target[num]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.vm_pill_hover_progress[num] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                p_font = ("Segoe UI", 10, "bold") if cur > 0.5 else ("Segoe UI", 9, "bold")
                p_pad = 2 if cur > 0.5 else 1
                pw = int(round(27 + 4 * cur))
                ph = int(round(24 + 4 * cur))
                wrap.configure(bg=bd_c, padx=p_pad, pady=p_pad)
                wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                btn.configure(bg=bg_c, fg=fg_c, font=p_font)

        # Boost Target VM পিল বাটনগুলোতেও একই গ্লো ও জিরো-শিফট জুম অ্যানিমেশন (মাল্টি-সিলেক্ট সাপোর্ট)
        selected_boost_set = self.boost_selected_keys if self.boost_selected_keys else {"All"}
        for key, (b_wrap, b_btn) in self.boost_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.boost_pill_palettes[key]
            base_w = 36 if key == "All" else 24
            if key in selected_boost_set:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                b_wrap.configure(bg=active_border, padx=2, pady=2)
                b_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w + 5, height=25)
                b_btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 9, "bold"))
            else:
                cur = self.boost_pill_hover_progress[key]
                tgt = 0.0 if self.is_running else self.boost_pill_hover_target[key]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.boost_pill_hover_progress[key] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                p_font = ("Segoe UI", 9, "bold") if cur > 0.5 else ("Segoe UI", 8, "bold")
                p_pad = 2 if cur > 0.5 else 1
                pw = int(round(base_w + 5 * cur))
                ph = int(round(21 + 4 * cur))
                b_wrap.configure(bg=bd_c, padx=p_pad, pady=p_pad)
                b_wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                b_btn.configure(bg=bg_c, fg=fg_c, font=p_font)

        # Retry Login Target VM পিল বাটনগুলোতেও একই গ্লো ও জিরো-শিফট জুম অ্যানিমেশন (মাল্টি-সিলেক্ট সাপোর্ট)
        selected_retry_set = self.retry_selected_keys if self.retry_selected_keys else {"All"}
        for key, (r_wrap, r_btn) in self.retry_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.boost_pill_palettes[key]
            base_w = 31 if key == "All" else 21
            if key in selected_retry_set:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                r_wrap.configure(bg=active_border, padx=2, pady=2)
                r_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w + 5, height=25)
                r_btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 9, "bold"))
            else:
                cur = self.retry_pill_hover_progress[key]
                tgt = 0.0 if self.is_running else self.retry_pill_hover_target[key]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.retry_pill_hover_progress[key] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                p_font = ("Segoe UI", 9, "bold") if cur > 0.5 else ("Segoe UI", 8, "bold")
                p_pad = 2 if cur > 0.5 else 1
                pw = int(round(base_w + 5 * cur))
                ph = int(round(21 + 4 * cur))
                r_wrap.configure(bg=bd_c, padx=p_pad, pady=p_pad)
                r_wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                r_btn.configure(bg=bg_c, fg=fg_c, font=p_font)

        # Restart VMs Target পিল বাটনগুলোতেও একই গ্লো ও জিরো-শিফট জুম অ্যানিমেশন
        selected_restart = (self.restart_target_var.get() or "All").strip()
        for key, (rs_wrap, rs_btn) in self.restart_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.boost_pill_palettes[key]
            base_w = 21 if key == "All" else 15
            if key == selected_restart:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                rs_wrap.configure(bg=active_border, padx=1, pady=1)
                rs_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w + 4, height=21)
                rs_btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 8, "bold"))
            else:
                cur = self.restart_pill_hover_progress[key]
                tgt = 0.0 if self.is_running else self.restart_pill_hover_target[key]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.restart_pill_hover_progress[key] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                p_font = ("Segoe UI", 8, "bold") if cur > 0.5 else ("Segoe UI", 7, "bold")
                pw = int(round(base_w + 4 * cur))
                ph = int(round(18 + 3 * cur))
                rs_wrap.configure(bg=bd_c, padx=1, pady=1)
                rs_wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                rs_btn.configure(bg=bg_c, fg=fg_c, font=p_font)

        # Android 9 / 12 পিল বাটনগুলোতেও একই গ্লো ও জিরো-শিফট জুম অ্যানিমেশন
        selected_android = (self.android_version_var.get() or "9").strip()
        for key, (a_wrap, a_btn) in self.android_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.android_pill_palettes[key]
            if key == selected_android:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                a_wrap.configure(bg=active_border, padx=2, pady=2)
                a_wrap.place(relx=0.5, rely=0.5, anchor="center", width=75, height=23)
                a_btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 8, "bold"))
            else:
                cur = self.android_pill_hover_progress[key]
                tgt = 0.0 if self.is_running else self.android_pill_hover_target[key]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.android_pill_hover_progress[key] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                p_pad = 2 if cur > 0.5 else 1
                pw = int(round(70 + 5 * cur))
                ph = int(round(20 + 3 * cur))
                a_wrap.configure(bg=bd_c, padx=p_pad, pady=p_pad)
                a_wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                a_btn.configure(bg=bg_c, fg=fg_c, font=("Segoe UI", 8, "bold"))

        # Speed পিল বাটনগুলোতেও ছোট ও স্মুথ গ্লো/জুম অ্যানিমেশন (Fast / Normal / Slow)
        selected_timing = (self.timing_profile_var.get() or "Normal").strip()
        for key, (t_wrap, t_btn) in self.timing_pill_buttons.items():
            a1, a2, glow_border, idle_fg, hover_bg = self.timing_pill_palettes[key]
            base_w = 40 if key == "Normal" else 32
            if key == selected_timing:
                active_bg = blend_hex(a1, a2, phase_ratio)
                active_border = blend_hex(a2, glow_border, phase_ratio)
                t_wrap.configure(bg=active_border, padx=1, pady=1)
                t_wrap.place(relx=0.5, rely=0.5, anchor="center", width=base_w + 2, height=17)
                t_btn.configure(bg=active_bg, fg="#FFFFFF", font=("Segoe UI", 7, "bold"))
            else:
                cur = self.timing_pill_hover_progress[key]
                tgt = 0.0 if self.is_running else self.timing_pill_hover_target[key]
                if cur < tgt:
                    cur = min(1.0, cur + 0.25)
                elif cur > tgt:
                    cur = max(0.0, cur - 0.25)
                self.timing_pill_hover_progress[key] = cur

                bg_c = blend_hex("#131D31", hover_bg, cur)
                bd_c = blend_hex("#26334A", glow_border, cur)
                fg_c = blend_hex(idle_fg, "#FFFFFF", cur)
                pw = int(round(base_w + 2 * cur))
                ph = int(round(16 + 2 * cur))
                t_wrap.configure(bg=bd_c, padx=1, pady=1)
                t_wrap.place(relx=0.5, rely=0.5, anchor="center", width=pw, height=ph)
                t_btn.configure(bg=bg_c, fg=fg_c, font=("Segoe UI", 7, "bold"))

        selected_dev = (self.device_profile_var.get() or "1").strip()
        for key, (d_wrap, d_btn) in self.device_pill_buttons.items():
            da1, da2, d_glow, d_idle, _dh = self.device_pill_palettes[key]
            is_def = (key == "Default")
            act_w = 41 if is_def else 21
            idle_w = 39 if is_def else 19
            fnt = ("Segoe UI", 6, "bold") if is_def else ("Segoe UI", 7, "bold")
            if key == selected_dev:
                d_wrap.configure(bg=blend_hex(da2, d_glow, phase_ratio), padx=1, pady=1)
                d_wrap.place(relx=0.5, rely=0.5, anchor="center", width=act_w, height=15)
                d_btn.configure(bg=blend_hex(da1, da2, phase_ratio), fg="#FFFFFF", font=fnt)
            else:
                d_wrap.configure(bg="#26334A", padx=1, pady=1)
                d_wrap.place(relx=0.5, rely=0.5, anchor="center", width=idle_w, height=13)
                d_btn.configure(bg="#131D31", fg=d_idle, font=fnt)

        # সব বাটনে হালকা সফট অ্যাম্বিয়েন্ট গ্লোয়িং অ্যানিমেশন চালানো
        for btn_obj in SmoothHoverButton._instances:
            if btn_obj is getattr(self, "clear_gmail_btn_obj", None):
                continue
            btn_obj.apply_ambient_glow(phase_ratio)

        # Gmail Clear বাটনের জন্য আলাদা মাল্টি-কালার নিওন ওয়েভ ও ব্রিদিং গ্লো অ্যানিমেশন
        if hasattr(self, "clear_gmail_btn_obj") and self.clear_gmail_btn_obj.btn.winfo_exists():
            c_obj = self.clear_gmail_btn_obj
            if str(c_obj.btn.cget("state")) != "disabled" and not c_obj.is_hovered and c_obj.progress <= 0.02:
                cycle = (self.vm_pill_anim_phase % 36) / 12.0
                if cycle < 1.0:
                    bg_anim = blend_hex("#881337", "#BE123C", cycle)
                    bd_anim = blend_hex("#F43F5E", "#FB923C", cycle)
                    aura_anim = blend_hex("#4C0519", "#F43F5E", 0.45 + 0.45 * cycle)
                elif cycle < 2.0:
                    t = cycle - 1.0
                    bg_anim = blend_hex("#BE123C", "#9333EA", t)
                    bd_anim = blend_hex("#FB923C", "#F472B6", t)
                    aura_anim = blend_hex("#4C0519", "#E879F9", 0.45 + 0.45 * t)
                else:
                    t = cycle - 2.0
                    bg_anim = blend_hex("#9333EA", "#881337", t)
                    bd_anim = blend_hex("#F472B6", "#F43F5E", t)
                    aura_anim = blend_hex("#4C0519", "#FB7185", 0.45 + 0.45 * (1.0 - t))
                c_obj.btn.configure(bg=bg_anim, fg="#FFF1F2")
                c_obj.glow_inner.configure(bg=bd_anim)
                c_obj.glow_outer.configure(bg=aura_anim)

        self.vm_pill_anim_phase += 1
        self.root.after(110, self.animate_vm_pills)

    def animate_footer(self):
        """নিচের Developed by Service_Point লেখায় সারাক্ষণ স্মুথ গ্লোয়িং অ্যানিমেশন চালায়।"""
        if not self.root.winfo_exists():
            return
        ratio = (self.footer_glow_phase % 30) / 15.0
        if ratio > 1.0:
            ratio = 2.0 - ratio

        if self.footer_hover:
            fill_c = blend_hex("#1D4ED8", "#7C3AED", ratio)
            border_c = blend_hex("#93C5FD", "#F5D0FE", ratio)
            text_c = blend_hex("#FFFFFF", "#FEF08A", ratio)
            self.canvas.itemconfig(self.credit_badge, fill=fill_c, outline=border_c, width=2.2)
            self.canvas.itemconfig(self.credit_text, fill=text_c)
        else:
            fill_c = blend_hex("#0F1D36", "#1E294B", ratio)
            border_c = blend_hex("#0284C7", "#38BDF8", ratio)
            text_c = blend_hex("#60A5FA", "#E0F2FE", ratio)
            self.canvas.itemconfig(self.credit_badge, fill=fill_c, outline=border_c, width=1.8)
            self.canvas.itemconfig(self.credit_text, fill=text_c)

        self.footer_glow_phase += 1
        self.root.after(55, self.animate_footer)

    def animate_running_btn(self):
        if not self.root.winfo_exists():
            return
        if self.is_running:
            if self.pause_event.is_set():
                self.start_btn_obj.set_override_visual("⏸ Paused", "#78350F", "#F59E0B")
            else:
                dots = "." * ((self.run_dots_index % 3) + 1)
                self.start_btn_obj.set_override_visual(f"⚡ Running{dots:<3}", "#0369A1", "#38BDF8")
                self.run_dots_index += 1
        else:
            if self.start_btn_obj.btn.cget("text") != "▶ Start Automation":
                self.start_btn_obj.clear_override_visual("▶ Start Automation")
        self.root.after(350, self.animate_running_btn)

    def animate_tool_status(self):
        if not self.root.winfo_exists():
            return
        if self.is_running:
            if self.pause_event.is_set():
                self.status_pill.configure(bg="#451A03", highlightbackground="#F59E0B")
                self.status_dot.configure(text="⏸", bg="#451A03", fg="#FBBF24")
                self.status_pill_text.configure(text="Paused", bg="#451A03", fg="#FDE68A")
                self.root.after(250, self.animate_tool_status)
            else:
                frame = self.spinner_frames[self.spinner_index % len(self.spinner_frames)]
                self.status_pill.configure(bg="#1E293B", highlightbackground="#38BDF8")
                self.status_dot.configure(text=frame, bg="#1E293B", fg="#38BDF8")
                self.status_pill_text.configure(text="Running...", bg="#1E293B", fg="#7DD3FC")
                self.spinner_index += 1
                self.root.after(120, self.animate_tool_status)
        else:
            pulse_color = self.pulse_colors[self.pulse_index % len(self.pulse_colors)]
            border_color = "#22C55E" if pulse_color == "#122B24" else pulse_color
            self.status_pill.configure(bg="#122B24", highlightbackground=border_color)
            self.status_dot.configure(text="●", bg="#122B24", fg=pulse_color)
            self.status_pill_text.configure(text="Tool Active", bg="#122B24", fg="#86EFAC")
            self.pulse_index += 1
            self.root.after(240, self.animate_tool_status)

    def update_live_vm_label(self):
        if not self.root.winfo_exists():
            return
        if self.starting_progress_text:
            text = f"🚀 {self.starting_progress_text}  |  🟢 মোট চালু: {self.running_vm_count}টি"
            color = "#FBBF24"
        else:
            text = f"🟢 চালু ইমুলেটর: {self.running_vm_count}টি"
            color = "#34D399" if self.running_vm_count > 0 else "#38BDF8"
        self.live_vm_label.configure(text=text, fg=color)

    def start_live_status_monitor(self):
        def monitor_loop():
            while True:
                if self.memu_dir and os.path.isfile(self.memuc_exe):
                    try:
                        output = self.run_memuc(["listvms"], ignore_error=True)
                        running = sum(
                            1 for line in output.splitlines()
                            if len(line.split(",")) >= 4 and line.split(",")[3].strip() == "1"
                        )
                        self.running_vm_count = running
                        self.root.after(0, self.update_live_vm_label)
                    except Exception:
                        pass
                time.sleep(3)

        threading.Thread(target=monitor_loop, daemon=True).start()

    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        full_msg = f"[{timestamp}] {message}"

        def append_to_ui():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", full_msg + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.root.after(0, append_to_ui)
        try:
            os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as log_file:
                log_file.write(full_msg + "\n")
        except OSError as exc:
            print(f"লগ ফাইলে লিখতে সমস্যা: {exc}")

    def ensure_memu_paths(self):
        if self.memu_dir and os.path.isfile(self.memuc_exe) and os.path.isfile(self.memu_console):
            return True

        detected = find_memu_dir()
        if detected:
            self.memu_dir = detected
            self.memuc_exe = os.path.join(detected, "memuc.exe")
            self.memu_console = os.path.join(detected, "MEmuConsole.exe")
            self.log(f"MEmu লোকেশন পাওয়া গেছে: {self.memu_dir}")
            return True

        selected = filedialog.askdirectory(title="MEmu ইনস্টলেশন ফোল্ডার সিলেক্ট করুন (যেখানে memuc.exe আছে)")
        if not selected:
            return False

        if os.path.isfile(os.path.join(selected, "memuc.exe")) and os.path.isfile(os.path.join(selected, "MEmuConsole.exe")):
            self.memu_dir = selected
            self.memuc_exe = os.path.join(selected, "memuc.exe")
            self.memu_console = os.path.join(selected, "MEmuConsole.exe")
            self.log(f"ম্যানুয়াল MEmu লোকেশন সেট হয়েছে: {self.memu_dir}")
            return True

        messagebox.showerror("ভুল ফোল্ডার", "নির্বাচিত ফোল্ডারে memuc.exe এবং MEmuConsole.exe পাওয়া যায়নি।")
        return False

    def run_memuc(self, args, ignore_error=False, timeout=180):
        command = [self.memuc_exe] + list(args)
        try:
            result = subprocess.run(
                command,
                cwd=self.memu_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            if ignore_error:
                return ""
            raise
        output = (result.stdout or "").strip()
        if result.returncode != 0 and not ignore_error:
            detail = (result.stderr or output or f"Exit code {result.returncode}").strip()
            raise RuntimeError(f"কমান্ড ব্যর্থ: {' '.join(command)}\n{detail}")
        return output

    def get_vm_window_map(self):
        vm_map = {}
        output = self.run_memuc(["listvms"], ignore_error=True)
        for line in output.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3 and parts[0].isdigit():
                idx = int(parts[0])
                title = parts[1]
                hwnd = int(parts[2]) if parts[2].isdigit() else 0
                if hwnd <= 0:
                    hwnd = find_hwnd_by_title(title)
                vm_map[idx] = (title, hwnd)
        return vm_map

    def sort_vms_by_screen_position(self, vm_indices, vm_window_map):
        def sort_key(vm_idx):
            info = vm_window_map.get(vm_idx)
            hwnd = info[1] if info else 0
            left, top = get_window_rect(hwnd)
            row_band = top // 80
            return (row_band, left, vm_idx)

        return sorted(vm_indices, key=sort_key)

    def adb_shell(self, vm_index, shell_cmd, timeout=30):
        return self.run_memuc(["adb", "-i", str(vm_index), "shell", shell_cmd], ignore_error=True, timeout=timeout)

    def wait_for_single_vm_pm_ready(self, vm_idx, timeout_sec=45):
        """Package Manager (pm) রেডি হওয়া মাত্রই (বুট পুরোপুরি শেষ হওয়ার আগেই) দ্রুত শনাক্ত করে।"""
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if self.stop_event.is_set():
                return False
            try:
                out = self.adb_shell(vm_idx, "pm path android", timeout=8)
                if "package:" in out:
                    return True
            except Exception:
                pass
            time.sleep(0.2)
        return False

    def get_ui_nodes(self, vm_index):
        if self.stop_event.is_set():
            return []
        self.adb_shell(vm_index, "rm -f /sdcard/ui.xml && uiautomator dump /sdcard/ui.xml")
        xml_data = self.adb_shell(vm_index, "cat /sdcard/ui.xml")
        start_idx = xml_data.find("<?xml")
        if start_idx == -1:
            start_idx = xml_data.find("<hierarchy")
        if start_idx == -1:
            return []
        try:
            root = ET.fromstring(xml_data[start_idx:])
            return list(root.iter("node"))
        except ET.ParseError:
            return []

    def parse_bounds_center(self, bounds_str):
        match = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str or "")
        if not match:
            return None
        x1, y1, x2, y2 = map(int, match.groups())
        return (x1 + x2) // 2, (y1 + y2) // 2

    def tap_by_keywords(self, vm_index, keywords, timeout_sec=8):
        end_time = time.time() + timeout_sec
        lower_keys = [k.lower() for k in keywords]
        while time.time() < end_time:
            if not self.wait_if_paused_worker():
                return False
            nodes = self.get_ui_nodes(vm_index)
            for node in nodes:
                text = (node.attrib.get("text") or "").strip().lower()
                desc = (node.attrib.get("content-desc") or "").strip().lower()
                if any(k == text or k == desc for k in lower_keys):
                    center = self.parse_bounds_center(node.attrib.get("bounds"))
                    if center:
                        self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                        return True
            for node in nodes:
                if node.attrib.get("clickable") != "true":
                    continue
                text = (node.attrib.get("text") or "").strip().lower()
                desc = (node.attrib.get("content-desc") or "").strip().lower()
                if any(k in text or k in desc for k in lower_keys):
                    center = self.parse_bounds_center(node.attrib.get("bounds"))
                    if center:
                        self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                        return True
            time.sleep(0.25)
        return False

    def tap_edittext(self, vm_index, timeout_sec=8):
        end_time = time.time() + timeout_sec
        while time.time() < end_time:
            if self.stop_event.is_set():
                return False
            nodes = self.get_ui_nodes(vm_index)
            for node in nodes:
                if "EditText" in (node.attrib.get("class") or ""):
                    center = self.parse_bounds_center(node.attrib.get("bounds"))
                    if center:
                        self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                        return True
            time.sleep(0.4)
        return False

    def sync_vm_focus_for_clipboard(self, hwnd, wait_after=0.24):
        """
        MEmu উইন্ডোতে উইন্ডোজ ক্লিপবোর্ড শতভাগ সিঙ্ক নিশ্চিত করে।
        একই VM আগে থেকেই Foreground-এ থাকলে একবার ফোকাস বাউন্স করে আবার ফোকাস দেয়,
        যাতে Email পেস্টের পর একই VM-এ নতুন Password কপি করলেও সেটি নিশ্চিতভাবে সিঙ্ক হয়।
        """
        if not hwnd or hwnd <= 0:
            self.interruptible_sleep(0.25)
            return
        try:
            fg_hwnd = ctypes.windll.user32.GetForegroundWindow()
            if fg_hwnd == hwnd:
                try:
                    app_hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
                except Exception:
                    app_hwnd = 0
                if app_hwnd and app_hwnd != hwnd:
                    focus_window(app_hwnd)
                    self.interruptible_sleep(0.06)
        except Exception:
            pass
        focus_window(hwnd)
        self.interruptible_sleep(wait_after)

    def fast_paste_to_vm(self, vm_index, exact_text, vm_window_map, tap_coords=None):
        """ক্লিপবোর্ড সেট ও উইন্ডো ফোকাস-সিঙ্ক করার পর নির্দিষ্ট টেক্সট দ্রুত পেস্ট করে।"""
        self.check_stop()
        set_windows_clipboard(exact_text)
        self.interruptible_sleep(0.06)

        info = vm_window_map.get(vm_index)
        hwnd = info[1] if info else 0
        if hwnd <= 0:
            refreshed = self.get_vm_window_map()
            info = refreshed.get(vm_index)
            hwnd = info[1] if info else 0
        self.sync_vm_focus_for_clipboard(hwnd, wait_after=0.14)
        if tap_coords is not None:
            tx, ty = tap_coords
            self.adb_shell(vm_index, f"input tap {tx} {ty}")
            self.interruptible_sleep(0.08)
            self.adb_shell(vm_index, f"input tap {tx} {ty}")
            self.interruptible_sleep(0.08)
        self.adb_shell(vm_index, "input keyevent 123 && input keyevent 279")

    def _scan_and_tap_fast(self, vm_index, keywords, max_wait_sec=4.0, fallback_coords=None, poll_interval=0.10, allow_scroll=False):
        """
        দ্রুত UI স্ক্যানার: প্রতি poll_interval (ডিফল্ট 0.10s) পরপর স্ক্রিন স্ক্যান করে
        keywords-এর যেকোনো একটি টেক্সট বা content-desc ম্যাচ করলেই সাথে সাথে ট্যাপ করে।
        """
        deadline = time.time() + max(0.2, float(max_wait_sec))
        lower_keys = [k.lower() for k in keywords]
        scrolled_once = False

        while time.time() < deadline:
            if not self.wait_if_paused_worker():
                return False
            nodes = self.get_ui_nodes(vm_index)
            if nodes:
                for node in nodes:
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    if any(k == text or k == desc for k in lower_keys):
                        center = self.parse_bounds_center(node.attrib.get("bounds"))
                        if center:
                            self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                            return True
                for node in nodes:
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    if any(k in text or k in desc for k in lower_keys):
                        center = self.parse_bounds_center(node.attrib.get("bounds"))
                        if center:
                            self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                            return True

                if allow_scroll and not scrolled_once and (deadline - time.time()) < (max_wait_sec * 0.55):
                    scrolled_once = True
                    self.adb_shell(vm_index, "input swipe 150 380 150 160 220")

            sleep_left = min(poll_interval, max(0.0, deadline - time.time()))
            if sleep_left > 0:
                time.sleep(sleep_left)

        if fallback_coords is not None and not self.stop_event.is_set():
            fx, fy = fallback_coords
            self.adb_shell(vm_index, f"input tap {fx} {fy}")
            return True
        return False

    def _has_any_keyword_on_screen(self, vm_index, keywords):
        lower_keys = [k.lower() for k in keywords]
        nodes = self.get_ui_nodes(vm_index)
        for node in nodes:
            text = (node.attrib.get("text") or "").strip().lower()
            desc = (node.attrib.get("content-desc") or "").strip().lower()
            if any(k in text or k in desc for k in lower_keys):
                return True
        return False

    def _scan_settings_and_tap_010(self, vm_index, max_wait_sec=3.0, fallback_coords=(120, 392)):
        """
        ০.১০ সেকেন্ড স্ক্যানার: 'Settings' / 'সেটিংস' স্ক্রিনে খুঁজে বের করে নির্দিষ্ট স্থানেই ক্লিক করে।
        'Play Points', 'Help & feedback', 'Feedback' ইত্যাদি এড়িয়ে চলে এবং খুঁজে পেলে তবেই ক্লিক করে।
        """
        deadline = time.time() + max(0.2, float(max_wait_sec))
        target_words = {"settings", "সেটিংস"}
        blocked_substrings = (
            "play points", "points", "play pass", "rewards", "reward",
            "help & feedback", "help and feedback", "feedback", "offer", "offers"
        )
        scrolled_once = False
        found_any = False

        while time.time() < deadline:
            if not self.wait_if_paused_worker():
                return False
            nodes = self.get_ui_nodes(vm_index)
            if nodes:
                for node in nodes:
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    if any(bad in text or bad in desc for bad in blocked_substrings):
                        continue
                    if text in target_words or desc in target_words:
                        found_any = True
                        center = self.parse_bounds_center(node.attrib.get("bounds"))
                        if center:
                            tx, ty = center
                            self.log(f"VM {vm_index}: [0.10s Scanner] Settings পাওয়া গেছে ({tx}, {ty}) — ওইখানেই ক্লিক হচ্ছে")
                            self.adb_shell(vm_index, f"input tap {tx} {ty}")
                            return True

                for node in nodes:
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    if any(bad in text or bad in desc for bad in blocked_substrings):
                        continue
                    if "settings" in text or "সেটিংস" in text or "settings" in desc or "সেটিংস" in desc:
                        found_any = True
                        center = self.parse_bounds_center(node.attrib.get("bounds"))
                        if center:
                            tx, ty = center
                            self.log(f"VM {vm_index}: [0.10s Scanner] Settings পাওয়া গেছে ({tx}, {ty}) — ওইখানেই ক্লিক হচ্ছে")
                            self.adb_shell(vm_index, f"input tap {tx} {ty}")
                            return True

                if not scrolled_once and (deadline - time.time()) < (max_wait_sec * 0.50):
                    scrolled_once = True
                    self.adb_shell(vm_index, "input swipe 150 380 150 180 220")

            sleep_left = min(0.10, max(0.0, deadline - time.time()))
            if sleep_left > 0:
                time.sleep(sleep_left)

        if found_any and fallback_coords is not None and not self.stop_event.is_set():
            fx, fy = fallback_coords
            self.log(f"VM {vm_index}: [0.10s Scanner] Settings শনাক্ত হয়েছে, নির্ধারিত পজিশন ({fx}, {fy})-এ ক্লিক হচ্ছে")
            self.adb_shell(vm_index, f"input tap {fx} {fy}")
            return True

        self.log(f"VM {vm_index}: [0.10s Scanner] Settings খুঁজে পাওয়া যায়নি (Help & feedback-এ ক্লিক করা হয়নি)")
        return False

    def _tap_exact_keyword_010(self, vm_index, keywords, max_wait_sec=2.5, exclude_keywords=None, fallback_coords=None, allow_scroll=False):
        deadline = time.time() + max(0.2, float(max_wait_sec))
        lower_keys = [k.lower() for k in keywords]
        excl_keys = [e.lower() for e in (exclude_keywords or [])]
        scrolled_once = False

        while time.time() < deadline:
            if not self.wait_if_paused_worker():
                return False
            nodes = self.get_ui_nodes(vm_index)
            if nodes:
                for node in nodes:
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    combined = f"{text} {desc}".strip()
                    if excl_keys and any(ex in combined for ex in excl_keys):
                        continue
                    if any(k == text or k == desc or k in combined for k in lower_keys):
                        center = self.parse_bounds_center(node.attrib.get("bounds"))
                        if center:
                            self.adb_shell(vm_index, f"input tap {center[0]} {center[1]}")
                            return True

                if allow_scroll and not scrolled_once and (deadline - time.time()) < (max_wait_sec * 0.55):
                    scrolled_once = True
                    self.adb_shell(vm_index, "input swipe 150 380 150 160 220")

            sleep_left = min(0.10, max(0.0, deadline - time.time()))
            if sleep_left > 0:
                time.sleep(sleep_left)

        if fallback_coords is not None and not self.stop_event.is_set():
            self.adb_shell(vm_index, f"input tap {fallback_coords[0]} {fallback_coords[1]}")
            return True
        return False

    def _configure_play_store_never_auth(self, vm_index, password, vm_window_map):
        if self.stop_event.is_set():
            return
        try:
            self.log(f"VM {vm_index}: Never Auth (0.10s) শুরু")
            self.adb_shell(vm_index, "monkey -p com.android.vending -c android.intent.category.LAUNCHER 1")
            self.interruptible_sleep(0.55)

            # ১. Profile স্ক্যান ও ক্লিক (0.10s)
            self._tap_exact_keyword_010(
                vm_index,
                ["google account", "account", "profile", "প্রোফাইল", "অ্যাকাউন্ট"],
                max_wait_sec=2.5,
                fallback_coords=(258, 62),
                allow_scroll=False,
            )
            self.interruptible_sleep(0.10)

            # ২. Settings স্ক্যান করে খুঁজে পেলে ওইখানেই ক্লিক (Help & feedback-এর ওপরে, 0.10s)
            self._scan_settings_and_tap_010(
                vm_index,
                max_wait_sec=3.0,
                fallback_coords=(120, 392),
            )
            self.interruptible_sleep(0.10)

            # ৩. Authentication স্ক্যান ও ক্লিক (0.10s)
            self._tap_exact_keyword_010(
                vm_index,
                ["authentication", "অথেন্টিকেশন"],
                max_wait_sec=2.5,
                fallback_coords=(120, 268),
                allow_scroll=True,
            )
            self.interruptible_sleep(0.10)

            # ৪. Require authentication for purchases স্ক্যান ও ক্লিক (0.10s)
            self._tap_exact_keyword_010(
                vm_index,
                ["require authentication for purchases", "for all purchases"],
                max_wait_sec=2.5,
                fallback_coords=(120, 315),
                allow_scroll=True,
            )
            self.interruptible_sleep(0.10)

            # ৫. Never স্ক্যান ও ক্লিক (0.10s)
            self._tap_exact_keyword_010(
                vm_index,
                ["never", "কখনোই না", "কখনও না"],
                max_wait_sec=2.5,
                fallback_coords=(115, 292),
                allow_scroll=False,
            )
            self.interruptible_sleep(0.10)

            # ৬. Password পেস্ট ও OK স্ক্যান/ট্যাপ (0.10s)
            if password and not self.stop_event.is_set():
                if not self.tap_edittext(vm_index, timeout_sec=0.8):
                    self.adb_shell(vm_index, "input tap 120 198")
                self.fast_paste_to_vm(vm_index, password, vm_window_map, tap_coords=(120, 198))
                self.interruptible_sleep(0.12)
                self._tap_exact_keyword_010(
                    vm_index,
                    ["ok", "ঠিক আছে"],
                    max_wait_sec=2.5,
                    fallback_coords=(256, 368),
                    allow_scroll=False,
                )
            else:
                self._tap_exact_keyword_010(
                    vm_index,
                    ["ok", "ঠিক আছে"],
                    max_wait_sec=2.0,
                    fallback_coords=(256, 368),
                    allow_scroll=False,
                )

            self.log(f"VM {vm_index}: ✔ Never Auth সম্পন্ন")
        except Exception as exc:
            self.log(f"VM {vm_index}: Never Auth ত্রুটি: {exc}")

    def _prepare_login_pairs(self, vm_indices, gmails_to_login, preserve_pairing=False):
        vm_window_map = self.get_vm_window_map()
        if preserve_pairing:
            raw_pairs = list(zip(vm_indices, gmails_to_login))
            def pair_sort_key(item):
                vm_idx = item[0]
                info = vm_window_map.get(vm_idx)
                hwnd = info[1] if info else 0
                left, top = get_window_rect(hwnd)
                return (top // 80, left, vm_idx)
            pairs = sorted(raw_pairs, key=pair_sort_key)
            ordered_vms = [p[0] for p in pairs]
        else:
            ordered_vms = self.sort_vms_by_screen_position(vm_indices, vm_window_map)
            pairs = list(zip(ordered_vms, gmails_to_login))
        return vm_window_map, ordered_vms, pairs

    def _run_credential_and_consent_steps(self, pairs, vm_window_map, use_never_auth=False, app_label="Play Store"):
        gmail_errors = []
        total = len(pairs)
        timing = self.get_active_timing()
        email_wait = timing["email_load_wait"]
        edit_timeout = timing["edittext_timeout"]

        self.log(f"[{app_label}] ইমেইল পেজ লোড হওয়ার জন্য {email_wait:g} সেকেন্ড অপেক্ষা করা হচ্ছে ({self.timing_profile_var.get()})...")
        self.interruptible_sleep(email_wait)

        self.starting_progress_text = f"{app_label} ধাপ ২/৫: দ্রুত Email পেস্ট ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        def prep_email_box(vm_idx):
            if self.stop_event.is_set():
                return
            if not self.tap_edittext(vm_idx, timeout_sec=edit_timeout):
                if not self.stop_event.is_set():
                    self.adb_shell(vm_idx, "input tap 150 205")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(prep_email_box, vm_idx) for vm_idx, _ in pairs]
            for future in as_completed(futures):
                future.result()

        for serial, (vm_idx, (row_idx, email, _password)) in enumerate(pairs, start=1):
            self.check_stop()
            self.set_row_status(row_idx, "loading", "Email...")
            self.log(f"[{app_label} #{serial}] VM {vm_idx}: দ্রুত Email পেস্ট -> {email}")
            self.fast_paste_to_vm(vm_idx, email, vm_window_map, tap_coords=(150, 205))
            self.interruptible_sleep(0.15)
            self.adb_shell(vm_idx, "input keyevent 66")

        def ensure_email_next(vm_idx):
            if self.stop_event.is_set():
                return
            self.tap_by_keywords(vm_idx, ["next", "পরবর্তী"], timeout_sec=1.5)

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(ensure_email_next, vm_idx) for vm_idx, _ in pairs]
            for future in as_completed(futures):
                future.result()

        pw_wait = timing["pw_load_wait_single"] if total == 1 else timing["pw_load_wait_multi"]
        self.log(f"[{app_label}] সব VM-এ পাসওয়ার্ড পেজ লোড হওয়ার জন্য {pw_wait:g} সেকেন্ড অপেক্ষা করা হচ্ছে...")
        self.interruptible_sleep(pw_wait)

        self.starting_progress_text = f"{app_label} ধাপ ৩/৫: দ্রুত Password পেস্ট ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        def prep_pw_box(vm_idx, row_idx):
            if self.stop_event.is_set():
                return
            self.set_row_status(row_idx, "loading", "Password...")
            if not self.tap_edittext(vm_idx, timeout_sec=2):
                if not self.stop_event.is_set():
                    self.adb_shell(vm_idx, "input tap 150 175")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(prep_pw_box, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
            for future in as_completed(futures):
                future.result()

        unique_passwords = {pw for _vm, (_r, _em, pw) in pairs}
        if total > 1 and len(unique_passwords) == 1:
            common_pw = next(iter(unique_passwords))
            self.log(f"[{app_label}] একই Password শনাক্ত হয়েছে — সব {total}টি VM-এ ক্লিপবোর্ড সিঙ্ক করে পেস্ট হচ্ছে...")
            set_windows_clipboard(common_pw)
            self.interruptible_sleep(0.10)

            for vm_idx, _ in pairs:
                self.check_stop()
                info = vm_window_map.get(vm_idx)
                hwnd = info[1] if info else 0
                self.sync_vm_focus_for_clipboard(hwnd, wait_after=0.14)

            def fast_paste_pw_direct(vm_idx, row_idx):
                if self.stop_event.is_set():
                    return
                self.adb_shell(vm_idx, "input keyevent 123 && input keyevent 279")
                time.sleep(0.18)
                self.adb_shell(vm_idx, "input keyevent 66")
                if not self.stop_event.is_set():
                    self.log(f"[{app_label}] VM {vm_idx}: ✔ Row #{row_idx + 1} Password পেস্ট ও Next সম্পন্ন।")

            with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
                futures = [executor.submit(fast_paste_pw_direct, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
                for future in as_completed(futures):
                    future.result()
        else:
            for serial, (vm_idx, (row_idx, email, password)) in enumerate(pairs, start=1):
                self.check_stop()
                self.log(f"[{app_label} #{serial}] VM {vm_idx}: Row #{row_idx + 1} এর Password কপি ও পেস্ট হচ্ছে ({email})...")
                self.fast_paste_to_vm(vm_idx, password, vm_window_map)
                self.interruptible_sleep(0.18)
                self.adb_shell(vm_idx, "input keyevent 66")

        def ensure_pw_next(vm_idx):
            if self.stop_event.is_set():
                return
            self.tap_by_keywords(vm_idx, ["next", "পরবর্তী"], timeout_sec=1.5)

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(ensure_pw_next, vm_idx) for vm_idx, _ in pairs]
            for future in as_completed(futures):
                future.result()

        agree_wait = timing["agree_wait"]
        self.log(f"[{app_label}] সব VM-এ 'I agree' পেজ লোড হওয়ার জন্য {agree_wait:g} সেকেন্ড অপেক্ষা করা হচ্ছে...")
        self.interruptible_sleep(agree_wait)

        self.starting_progress_text = f"{app_label} ধাপ ৪/৫: একসাথে I agree ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        def click_i_agree(vm_idx, row_idx):
            if self.stop_event.is_set():
                return
            self.set_row_status(row_idx, "loading", "Agree...")
            if not self.tap_by_keywords(vm_idx, ["i agree", "আমি সম্মত"], timeout_sec=2):
                if not self.stop_event.is_set():
                    self.adb_shell(vm_idx, "input tap 250 465")
            self.log(f"[{app_label}] VM {vm_idx}: 'I agree' সম্পন্ন।")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(click_i_agree, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
            for future in as_completed(futures):
                future.result()

        accept_wait = timing["accept_wait"]
        self.log(f"[{app_label}] সব VM-এ 'Google services (ACCEPT)' লোড হওয়ার জন্য {accept_wait:g} সেকেন্ড অপেক্ষা করা হচ্ছে...")
        self.interruptible_sleep(accept_wait)

        self.starting_progress_text = f"{app_label} ধাপ ৫/৫: একসাথে ACCEPT ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        row_passwords = {r_idx: pw for _vm, (r_idx, _em, pw) in pairs}

        def click_accept(vm_idx, row_idx):
            if self.stop_event.is_set():
                return
            self.set_row_status(row_idx, "loading", "Accept...")
            if self.tap_by_keywords(vm_idx, ["more", "আরও"], timeout_sec=1.5):
                time.sleep(0.5)
            if not self.stop_event.is_set():
                accepted = self.tap_by_keywords(vm_idx, ["accept", "স্বীকার করুন"], timeout_sec=2)
                if not accepted and not self.stop_event.is_set():
                    self.adb_shell(vm_idx, "input tap 250 465")
                    time.sleep(0.6)
                    nodes = self.get_ui_nodes(vm_idx)
                    still_login_screen = any(
                        "EditText" in (n.attrib.get("class") or "")
                        or (n.attrib.get("text") or "").strip().lower() in {"sign in", "সাইন ইন", "next", "পরবর্তী"}
                        for n in nodes
                    )
                    if still_login_screen:
                        gmail_errors.append((vm_idx, "Login missed"))
                        self.set_row_status(row_idx, "error", "Missed ✖")
                        self.log(f"[{app_label}] VM {vm_idx}: ✖ লগইন মিস হয়েছে — 'Retry Login' চাপুন।")
                        return
                if use_never_auth and not self.stop_event.is_set():
                    self._configure_play_store_never_auth(vm_idx, row_passwords.get(row_idx, ""), vm_window_map)
                self.set_row_status(row_idx, "done", "Done ✓")
                self.log(f"[{app_label}] VM {vm_idx}: ✔ লগইন সম্পন্ন!")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(click_accept, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
            for future in as_completed(futures):
                future.result()

        return gmail_errors

    def run_play_store_gmail_logins(self, vm_indices, gmails_to_login, preserve_pairing=False, is_retry=False):
        self.check_stop()
        vm_window_map, ordered_vms, pairs = self._prepare_login_pairs(vm_indices, gmails_to_login, preserve_pairing)
        total = len(pairs)
        use_never_auth = bool(getattr(self, "auto_never_auth_var", None) and self.auto_never_auth_var.get())

        self.log(f"[Play Store Login] স্ক্রিন সিরিয়াল অনুযায়ী VM লগইন ক্রম: {ordered_vms[:total]}")
        for vm_idx, (row_idx, em, pw) in pairs:
            self.last_login_targets[row_idx] = (vm_idx, em, pw)
            self.set_row_status(row_idx, "loading", "Loading...")

        self.starting_progress_text = f"Play Store ধাপ ১/৫: অ্যাপ ওপেন ({total} VM)"
        self.root.after(0, self.update_live_vm_label)
        self.log(f"[Play Store Login] ধাপ ১: সব {total}টি VM-এ Play Store ওপেন করা হচ্ছে...")

        def open_play_store_only(vm_idx):
            if self.stop_event.is_set():
                return
            self.adb_shell(vm_idx, "monkey -p com.android.vending -c android.intent.category.LAUNCHER 1")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(open_play_store_only, vm_idx) for vm_idx, _ in pairs]
            for future in as_completed(futures):
                future.result()

        self.starting_progress_text = f"Play Store ধাপ ১/৫: Sign in ক্লিক ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        def click_play_store_sign_in(vm_idx, row_idx):
            if self.stop_event.is_set():
                return
            self.set_row_status(row_idx, "loading", "Sign in...")
            clicked = self.tap_by_keywords(vm_idx, ["sign in", "সাইন ইন"], timeout_sec=2.5)
            if not clicked and not self.stop_event.is_set():
                self.adb_shell(vm_idx, "input tap 150 350")
                self.log(f"[Play Store Login] VM {vm_idx}: 'Sign in' ফলব্যাক ট্যাপ করা হয়েছে।")
            else:
                self.log(f"[Play Store Login] VM {vm_idx}: 'Sign in' ক্লিক সম্পন্ন।")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(click_play_store_sign_in, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
            for future in as_completed(futures):
                future.result()

        errs = self._run_credential_and_consent_steps(
            pairs, vm_window_map, use_never_auth=use_never_auth, app_label="Play Store"
        )
        self.check_stop()
        return errs

    def run_play_games_gmail_logins(self, vm_indices, gmails_to_login, preserve_pairing=False, is_retry=False):
        self.check_stop()
        vm_window_map, ordered_vms, pairs = self._prepare_login_pairs(vm_indices, gmails_to_login, preserve_pairing)
        total = len(pairs)
        use_never_auth = bool(getattr(self, "auto_never_auth_var", None) and self.auto_never_auth_var.get())

        self.log(f"[Play Games Login] স্ক্রিন সিরিয়াল অনুযায়ী VM লগইন ক্রম: {ordered_vms[:total]}")
        for vm_idx, (row_idx, em, pw) in pairs:
            self.last_login_targets[row_idx] = (vm_idx, em, pw)
            self.set_row_status(row_idx, "loading", "Loading...")

        self.starting_progress_text = f"Play Games ধাপ ১/৫: অ্যাপ ওপেন ({total} VM)"
        self.root.after(0, self.update_live_vm_label)
        self.log(f"[Play Games Login] ধাপ ১: সব {total}টি VM-এ Play Games ওপেন করা হচ্ছে...")

        def open_play_games_only(vm_idx):
            if self.stop_event.is_set():
                return
            out = self.adb_shell(vm_idx, "monkey -p com.google.android.play.games -c android.intent.category.LAUNCHER 1")
            if "no activities found" in (out or "").lower() or "aborted" in (out or "").lower():
                self.log(f"[Play Games Login] VM {vm_idx}: Play Games পাওয়া যায়নি।")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(open_play_games_only, vm_idx) for vm_idx, _ in pairs]
            for future in as_completed(futures):
                future.result()

        self.starting_progress_text = f"Play Games ধাপ ১/৫: Sign in ক্লিক ({total} VM)"
        self.root.after(0, self.update_live_vm_label)

        def click_play_games_sign_in(vm_idx, row_idx):
            if self.stop_event.is_set():
                return
            self.set_row_status(row_idx, "loading", "Sign in...")
            clicked = self.tap_by_keywords(vm_idx, ["sign in", "সাইন ইন", "continue", "চালিয়ে যান"], timeout_sec=2.5)
            if not clicked and not self.stop_event.is_set():
                self.adb_shell(vm_idx, "input tap 150 468")
                self.log(f"[Play Games Login] VM {vm_idx}: Play Games নিচের 'Sign In' বাটন (150, 468) ট্যাপ করা হয়েছে।")
            else:
                self.log(f"[Play Games Login] VM {vm_idx}: 'Sign in' ক্লিক সম্পন্ন।")

        with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
            futures = [executor.submit(click_play_games_sign_in, vm_idx, r_idx) for vm_idx, (r_idx, _em, _pw) in pairs]
            for future in as_completed(futures):
                future.result()

        errs = self._run_credential_and_consent_steps(
            pairs, vm_window_map, use_never_auth=use_never_auth, app_label="Play Games"
        )
        self.check_stop()
        return errs

    def run_synchronized_gmail_logins(self, vm_indices, gmails_to_login, preserve_pairing=False, is_retry=False):
        mode = self.get_active_login_mode()
        if mode == "play_games":
            return self.run_play_games_gmail_logins(
                vm_indices, gmails_to_login, preserve_pairing=preserve_pairing, is_retry=is_retry
            )
        return self.run_play_store_gmail_logins(
            vm_indices, gmails_to_login, preserve_pairing=preserve_pairing, is_retry=is_retry
        )

    def get_vm_indices(self):
        output = self.run_memuc(["listvms"])
        return {
            int(parts[0].strip())
            for line in output.splitlines()
            if (parts := line.split(",")) and parts[0].strip().isdigit()
        }

    def get_running_vm_indices(self):
        output = self.run_memuc(["listvms"], ignore_error=True)
        return sorted(
            int(parts[0].strip())
            for line in output.splitlines()
            if len((parts := line.split(","))) >= 4 and parts[0].strip().isdigit() and parts[3].strip() == "1"
        )

    def get_vm_status_map(self):
        """সব VM-এর ইনডেক্স ও রানিং স্ট্যাটাস (True/False) বের করে।"""
        output = self.run_memuc(["listvms"], ignore_error=True)
        status_map = {}
        for line in output.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4 and parts[0].isdigit():
                status_map[int(parts[0])] = (parts[3] == "1")
        return status_map

    def restart_vms_thread(self):
        """অফ থাকা VM গুলো চালু (Restart) করে অথবা নির্দিষ্ট ১টি (1-6) বা সব (All) VM রিস্টার্ট করে।"""
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return

        status_map = self.get_vm_status_map()
        all_vms = sorted(status_map.keys())
        if not all_vms:
            messagebox.showwarning("কোনো VM নেই", "পিসিতে রিস্টার্ট করার মতো কোনো MEmu VM পাওয়া যায়নি।")
            return

        choice = (self.restart_target_var.get() or "All").strip()
        target_vms = []
        mode_action = "start_off"  # 'start_off' or 'reboot'

        if choice.lower() == "all":
            off_vms = [idx for idx in all_vms if not status_map[idx]]
            if off_vms:
                target_vms = off_vms
                mode_action = "start_off"
            else:
                if not messagebox.askyesno(
                    "সব VM চালু আছে",
                    f"সব {len(all_vms)}টি VM আগে থেকেই চালু আছে।\nআপনি কি সবগুলো Reboot (রিস্টার্ট) করতে চান?",
                ):
                    return
                target_vms = all_vms
                mode_action = "reboot"
        else:
            try:
                slot_num = int(choice.lstrip("#"))
            except ValueError:
                slot_num = 1
            if slot_num < 1 or slot_num > len(all_vms):
                messagebox.showwarning(
                    "VM পাওয়া যায়নি",
                    f"মোট VM আছে {len(all_vms)}টি, তাই #{slot_num} নম্বর VM পাওয়া যায়নি।",
                )
                return
            chosen_vm = all_vms[slot_num - 1]
            target_vms = [chosen_vm]
            mode_action = "reboot" if status_map[chosen_vm] else "start_off"

        self.stop_event.clear()
        self.pause_event.clear()
        self.reset_pause_button_ui()
        self.is_running = True
        self.set_controls_state("disabled")

        def worker():
            try:
                total = len(target_vms)
                if mode_action == "start_off":
                    self.log(f"🔄 অফ থাকা {total}টি VM চালু (Restart) করা হচ্ছে: {target_vms}")
                    with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
                        futs = {}
                        for i, idx in enumerate(target_vms):
                            self.check_stop()
                            if i > 0:
                                self.interruptible_sleep(1.0)
                            self.starting_progress_text = f"🔄 রিস্টার্ট হচ্ছে: {i + 1}/{total}টি"
                            self.root.after(0, self.update_live_vm_label)
                            self.log(f"VM {idx} চালু করা হচ্ছে...")
                            futs[executor.submit(self.run_memuc, ["start", "-i", str(idx)], True)] = idx
                        for fut in as_completed(futs):
                            idx = futs[fut]
                            fut.result()
                            self.log(f"VM {idx}: ✔ চালু হয়েছে।")
                    self.interruptible_sleep(4.0)
                    running_now = self.get_running_vm_indices()
                    if running_now:
                        self.arrange_vm_windows(running_now)
                    self.log(f"✔ {total}টি VM রিস্টার্ট (চালু) সম্পন্ন হয়েছে।")
                else:
                    self.log(f"🔄 {total}টি চালু VM Reboot (রিস্টার্ট) করা হচ্ছে: {target_vms}")
                    with ThreadPoolExecutor(max_workers=max(1, total)) as executor:
                        futs = {}
                        for i, idx in enumerate(target_vms):
                            self.check_stop()
                            self.starting_progress_text = f"🔄 Reboot হচ্ছে: {i + 1}/{total}টি"
                            self.root.after(0, self.update_live_vm_label)
                            futs[executor.submit(self.run_memuc, ["reboot", "-i", str(idx)], True)] = idx
                        for fut in as_completed(futs):
                            idx = futs[fut]
                            fut.result()
                            self.log(f"VM {idx}: ✔ Reboot কমান্ড সম্পন্ন।")
                    self.log(f"✔ {total}টি VM Reboot (রিস্টার্ট) সম্পন্ন হয়েছে।")
            except AutomationStoppedError as stop_exc:
                self.log(f"⏹ {stop_exc}")
            except Exception as exc:
                self.log(f"[রিস্টার্ট ত্রুটি] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("রিস্টার্ট ত্রুটি", str(e)))
            finally:
                self.is_running = False
                self.stop_event.clear()
                self.pause_event.clear()
                self.starting_progress_text = ""
                self.root.after(0, self.update_live_vm_label)
                self.root.after(0, lambda: self.set_controls_state("normal"))

        threading.Thread(target=worker, daemon=True).start()

    def shutdown_all_vms_thread(self):
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return
        if not messagebox.askyesno("সব ইমুলেটর শাটডাউন", "আপনি কি চালু থাকা সব ইমুলেটর (VM) শাটডাউন করতে চান?"):
            return

        self.is_running = True
        self.set_controls_state("disabled")
        self.pause_btn_obj.set_state("disabled")
        self.stop_btn_obj.set_state("disabled")

        def worker():
            try:
                self.starting_progress_text = "⏻ সব VM শাটডাউন হচ্ছে..."
                self.root.after(0, self.update_live_vm_label)
                self.log("সব চালু ইমুলেটর শাটডাউন (stopall) করা হচ্ছে...")
                self.run_memuc(["stopall"], ignore_error=True, timeout=60)
                time.sleep(1.5)
                self.running_vm_count = len(self.get_running_vm_indices())
                self.log("✔ সব ইমুলেটর শাটডাউন সম্পন্ন হয়েছে।")
            except Exception as exc:
                self.log(f"[শাটডাউন ত্রুটি] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("ত্রুটি", f"শাটডাউন করতে সমস্যা হয়েছে:\n{e}"))
            finally:
                self.is_running = False
                self.starting_progress_text = ""
                self.root.after(0, self.update_live_vm_label)
                self.root.after(0, lambda: self.set_controls_state("normal"))

        threading.Thread(target=worker, daemon=True).start()

    def delete_all_vms_thread(self):
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return
        if not messagebox.askyesno(
            "সতর্কতা: সব ইমুলেটর ডিলিট",
            "আপনি কি নিশ্চিতভাবে পিসির সব MEmu ইমুলেটর (VM) চিরতরে ডিলিট করতে চান?\n\nডিলিট করলে এগুলো আর ফিরিয়ে আনা যাবে না!",
        ):
            return

        self.is_running = True
        self.set_controls_state("disabled")
        self.pause_btn_obj.set_state("disabled")
        self.stop_btn_obj.set_state("disabled")

        def worker():
            try:
                self.starting_progress_text = "🗑 সব VM বন্ধ করে ডিলিট হচ্ছে..."
                self.root.after(0, self.update_live_vm_label)
                self.log("ডিলিট করার আগে সব ইমুলেটর বন্ধ (stopall) করা হচ্ছে...")
                self.run_memuc(["stopall"], ignore_error=True, timeout=60)
                time.sleep(2.0)

                all_vms = sorted(self.get_vm_indices())
                if not all_vms:
                    self.log("ডিলিট করার মতো কোনো ইমুলেটর পাওয়া যায়নি।")
                    return

                deleted = 0
                for idx in all_vms:
                    self.starting_progress_text = f"🗑 ডিলিট হচ্ছে: {deleted + 1}/{len(all_vms)}"
                    self.root.after(0, self.update_live_vm_label)
                    self.log(f"VM {idx} ডিলিট করা হচ্ছে...")
                    self.run_memuc(["remove", "-i", str(idx)], ignore_error=True, timeout=60)
                    deleted += 1

                self.last_login_targets.clear()
                self.reset_all_row_statuses()
                self.running_vm_count = len(self.get_running_vm_indices())
                self.log(f"✔ মোট {deleted}টি ইমুলেটর ডিলিট সম্পন্ন হয়েছে।")
            except Exception as exc:
                self.log(f"[ডিলিট ত্রুটি] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("ত্রুটি", f"ডিলিট করতে সমস্যা হয়েছে:\n{e}"))
            finally:
                self.is_running = False
                self.starting_progress_text = ""
                self.root.after(0, self.update_live_vm_label)
                self.root.after(0, lambda: self.set_controls_state("normal"))

        threading.Thread(target=worker, daemon=True).start()

    def retry_login_thread(self):
        """লগইন মিস হওয়া বা বাকি থাকা VM-গুলোতে শুধুমাত্র Play Store Gmail লগইন রিট্রাই করে।"""
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return

        all_accounts = self.parse_gmail_accounts()
        if not all_accounts:
            messagebox.showwarning("Gmail নেই", "রিট্রাই করার জন্য অন্তত একটি Email ও Password দিন।")
            return

        running_vms = self.get_running_vm_indices()
        if not running_vms:
            messagebox.showwarning("VM চালু নেই", "কোনো চালু ইমুলেটর পাওয়া যায়নি। আগে VM চালু করুন।")
            return

        vm_window_map = self.get_vm_window_map()
        ordered_running = self.sort_vms_by_screen_position(running_vms, vm_window_map)
        selected_keys = self.retry_selected_keys if self.retry_selected_keys else {"All"}
        target_vms = []
        target_accounts = []

        if "All" in selected_keys:
            # যেসব রো এখনো Done হয়নি সেগুলো আগে বাছাই করা
            pending_accounts = [
                acc for acc in all_accounts
                if self.row_status_states.get(acc[0], ("idle", "—"))[0] != "done"
            ]
            if not pending_accounts:
                if not messagebox.askyesno("সবগুলো Done আছে", "সবগুলো অ্যাকাউন্ট Done দেখাচ্ছে। তবুও কি সবগুলোতে আবার লগইন রিট্রাই করতে চান?"):
                    return
                pending_accounts = all_accounts

            for acc in pending_accounts:
                row_idx = acc[0]
                mapped = self.last_login_targets.get(row_idx)
                if mapped and mapped[0] in running_vms:
                    target_vms.append(mapped[0])
                    target_accounts.append(acc)
                elif row_idx < len(ordered_running):
                    target_vms.append(ordered_running[row_idx])
                    target_accounts.append(acc)
        else:
            # এক বা একাধিক নির্দিষ্ট নম্বর (#1~#6) সিলেক্ট করলে প্রতিটি নম্বরের VM-এ ওই নম্বরের Email ও Password-ই লগইন করবে
            selected_slots = sorted(
                int(k.lstrip("#")) for k in selected_keys if k.lstrip("#").isdigit()
            )
            for slot_num in selected_slots:
                row_idx = slot_num - 1

                # নির্দিষ্ট রো-এর Email ও Password সরাসরি টেবিল থেকে নেওয়া
                if not (0 <= row_idx < len(self.account_rows)):
                    messagebox.showwarning("ভুল নম্বর", f"#{slot_num} নম্বর রো পাওয়া যায়নি।")
                    return
                _rf, e_var, p_var, _ee, _pe = self.account_rows[row_idx]
                em = e_var.get().strip()
                pw = p_var.get().strip()
                if not em or not pw:
                    messagebox.showwarning("Email/Password নেই", f"#{slot_num} নম্বর ঘরে Email বা Password দেওয়া নেই!")
                    return

                mapped = self.last_login_targets.get(row_idx)
                if mapped and mapped[0] in running_vms:
                    chosen_vm = mapped[0]
                elif row_idx < len(ordered_running):
                    chosen_vm = ordered_running[row_idx]
                else:
                    messagebox.showwarning(
                        "VM পাওয়া যায়নি",
                        f"বর্তমানে চালু আছে {len(ordered_running)}টি VM, তাই #{slot_num} নম্বর VM পাওয়া যায়নি।",
                    )
                    return

                if chosen_vm not in target_vms:
                    target_vms.append(chosen_vm)
                    target_accounts.append((row_idx, em, pw))

        if not target_vms:
            messagebox.showwarning("ম্যাচিং VM নেই", "রিট্রাই করার মতো চালু VM পাওয়া যায়নি।")
            return

        self.stop_event.clear()
        self.pause_event.clear()
        self.reset_pause_button_ui()
        self.is_running = True
        self.set_controls_state("disabled")

        def worker():
            try:
                self.log(f"🔄 {len(target_vms)}টি VM-এ Gmail লগইন রিট্রাই শুরু হচ্ছে: {target_vms}")
                errs = self.run_synchronized_gmail_logins(target_vms, target_accounts, preserve_pairing=True, is_retry=True)
                if errs:
                    self.root.after(0, lambda c=len(errs): messagebox.showwarning("রিট্রাই আংশিক", f"রিট্রাই শেষ, তবে {c}টি VM-এ এখনো সমস্যা আছে।"))
                else:
                    self.root.after(0, lambda c=len(target_vms): messagebox.showinfo("রিট্রাই সফল", f"{c}টি VM-এ Gmail লগইন রিট্রাই সম্পন্ন হয়েছে!"))
            except AutomationStoppedError as stop_exc:
                for r_i, (st, _txt) in list(self.row_status_states.items()):
                    if st == "loading":
                        self.set_row_status(r_i, "stopped", "Stopped")
                self.log(f"⏹ {stop_exc}")
                self.root.after(0, lambda msg=str(stop_exc): messagebox.showinfo("বন্ধ হয়েছে", msg))
            except Exception as exc:
                self.log(f"[রিট্রাই ত্রুটি] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("রিট্রাই ত্রুটি", str(e)))
            finally:
                self.is_running = False
                self.stop_event.clear()
                self.pause_event.clear()
                self.starting_progress_text = ""
                self.root.after(0, self.update_live_vm_label)
                self.root.after(0, lambda: self.set_controls_state("normal"))

        threading.Thread(target=worker, daemon=True).start()

    def get_adb_exe(self):
        """MEmu ফোল্ডারের সরাসরি adb.exe খুঁজে বের করে (memuc লক বাইপাস করার জন্য)।"""
        if self.memu_dir:
            cand = os.path.join(self.memu_dir, "adb.exe")
            if os.path.isfile(cand):
                return cand
        return shutil.which("adb.exe") or ""

    def get_vm_adb_serial(self, vm_index):
        """নির্দিষ্ট VM-এর আসল ADB পোর্ট (.memu ফাইল বা স্ট্যান্ডার্ড ফর্মুলা থেকে) বের করে।"""
        port = 21503 + int(vm_index) * 10
        if self.memu_dir:
            vm_folder = "MEmu" if int(vm_index) == 0 else f"MEmu_{int(vm_index)}"
            memu_cfg = os.path.join(self.memu_dir, "MemuHyperv VMs", vm_folder, f"{vm_folder}.memu")
            if os.path.isfile(memu_cfg):
                try:
                    with open(memu_cfg, "r", encoding="utf-8", errors="ignore") as f:
                        cfg_text = f.read()
                    m = re.search(r'name="ADB"[^>]*hostport="(\d+)"', cfg_text)
                    if not m:
                        m = re.search(r'hostport="(\d+)"[^>]*guestport="5555"', cfg_text)
                    if m:
                        port = int(m.group(1))
                except Exception:
                    pass
        return f"127.0.0.1:{port}"

    def ensure_adb_connected(self, adb_exe, serial):
        """ডাইরেক্ট ADB সকেট কানেক্ট নিশ্চিত করে।"""
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(
                [adb_exe, "connect", serial],
                cwd=self.memu_dir or None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=no_win,
            )
        except Exception:
            pass

    def install_apk_boost(self, vm_index, apk_path, retries=3):
        """
        বুস্ট প্যারালাল ইনস্টলার:
        memuc.exe-এর সিরিয়াল লক এড়িয়ে সরাসরি adb.exe -s 127.0.0.1:<port> install -r দিয়ে
        সব VM-এ একসাথে (সত্যিকারের Parallel) APK ইনস্টল করে।
        ডাইরেক্ট ADB ব্যর্থ হলে স্বয়ংক্রিয়ভাবে memuc installapp-এ ফলব্যাক করে।
        """
        adb_exe = self.get_adb_exe()
        if not adb_exe:
            return self.install_apk_verified(vm_index, apk_path, retries=retries)

        apk_name = os.path.basename(apk_path)
        serial = self.get_vm_adb_serial(vm_index)
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        last_err = ""

        for attempt in range(1, retries + 1):
            if self.stop_event.is_set():
                return False, "Stopped by user"
            try:
                res = subprocess.run(
                    [adb_exe, "-s", serial, "install", "-r", apk_path],
                    cwd=self.memu_dir or None,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    creationflags=no_win,
                )
                out = (res.stdout or "").strip()
                err = (res.stderr or "").strip()
                combined = f"{out}\n{err}".lower()

                if res.returncode == 0 and "success" in combined:
                    return True, ""

                # ডিভাইস কানেক্ট না থাকলে কানেক্ট করে আবার চেষ্টা
                if any(k in combined for k in ("not found", "offline", "closed", "cannot connect")):
                    self.ensure_adb_connected(adb_exe, serial)

                last_err = (err or out or f"Exit code {res.returncode}").strip()
            except Exception as exc:
                last_err = str(exc)

            if attempt < retries and not self.stop_event.is_set():
                self.log(f"VM {vm_index}: 🚀 Boost রিট্রাই {apk_name} ({attempt}/{retries - 1})...")
                time.sleep(0.5)

        # ডাইরেক্ট ADB কাজ না করলে নিরাপদ ফলব্যাক হিসেবে memuc installapp চালানো
        if not self.stop_event.is_set():
            self.log(f"VM {vm_index}: ডাইরেক্ট ADB ব্যর্থ ({last_err}), memuc ফলব্যাক চেষ্টা হচ্ছে...")
            return self.install_apk_verified(vm_index, apk_path, retries=2)
        return False, last_err or "Unknown error"

    def install_apk_verified(self, vm_index, apk_path, retries=3):
        apk_name = os.path.basename(apk_path)
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        last_err = ""

        for attempt in range(1, retries + 1):
            if self.stop_event.is_set():
                return False, "Stopped by user"
            try:
                res = subprocess.run(
                    [self.memuc_exe, "installapp", "-i", str(vm_index), apk_path],
                    cwd=self.memu_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=240,
                    creationflags=no_win,
                )
                out = (res.stdout or "").strip()
                err = (res.stderr or "").strip()
                combined = f"{out}\n{err}".lower()

                failed = (
                    res.returncode != 0
                    or "error" in combined
                    or "fail" in combined
                    or "not running" in combined
                    or "cannot" in combined
                )
                if not failed:
                    return True, ""
                last_err = (err or out or f"Exit code {res.returncode}").strip()
            except Exception as exc:
                last_err = str(exc)

            if attempt < retries and not self.stop_event.is_set():
                self.log(f"VM {vm_index}: {apk_name} রিট্রাই ({attempt}/{retries - 1})...")
                time.sleep(0.8)

        return False, last_err or "Unknown error"

    def set_controls_state(self, state):
        for obj in (
            self.start_btn_obj,
            self.restart_vms_btn_obj,
            self.select_apk_btn_obj,
            self.clear_apk_btn_obj,
            self.quick_install_apk_btn_obj,
            self.clear_boost_sel_btn_obj,
            self.clear_gmail_btn_obj,
            self.retry_login_btn_obj,
            self.clear_retry_sel_btn_obj,
            self.shutdown_all_btn_obj,
            self.delete_all_btn_obj,
        ):
            obj.set_state(state)
        self.pause_btn_obj.set_state("normal" if state == "disabled" else "disabled")
        self.stop_btn_obj.set_state("normal" if state == "disabled" else "disabled")
        if state == "normal":
            self.reset_pause_button_ui()
        self.enable_gmail_check.configure(state=state)
        if hasattr(self, "enable_play_games_check"):
            self.enable_play_games_check.configure(state=state)
        if hasattr(self, "auto_never_auth_check"):
            self.auto_never_auth_check.configure(state=state)
        for _k, (_bw, b_btn) in self.boost_pill_buttons.items():
            b_btn.configure(state=state)
        for _k, (_rw, r_btn) in self.retry_pill_buttons.items():
            r_btn.configure(state=state)
        for _k, (_rsw, rs_btn) in self.restart_pill_buttons.items():
            rs_btn.configure(state=state)
        self.auto_match_gmail_check.configure(state=state)
        for _num, (_wrap, pill_btn) in self.vm_pill_buttons.items():
            pill_btn.configure(state=state)
        if state == "disabled":
            self.vm_dec_btn.configure(state="disabled")
            self.vm_inc_btn.configure(state="disabled")
        else:
            self.update_vm_selector_visuals()
        for _k, (_aw, a_btn) in self.android_pill_buttons.items():
            a_btn.configure(state=state)
        for _k, (_tw, t_btn) in self.timing_pill_buttons.items():
            t_btn.configure(state=state)
        for _k, (_dw, d_btn) in self.device_pill_buttons.items():
            d_btn.configure(state=state)
        if hasattr(self, "edit_device_btn"):
            self.edit_device_btn.configure(state=state)
        self.grid_radio.configure(state=state)
        self.diag_radio.configure(state=state)
        if state == "disabled":
            self.per_row_spin.configure(state="disabled")
            self.bulk_paste_box.configure(state="disabled")
            for _rf, _ev, _pv, e_entry, p_entry in self.account_rows:
                e_entry.configure(state="disabled")
                p_entry.configure(state="disabled")
        else:
            self.per_row_spin.configure(state="normal" if self.layout_mode_var.get() == "grid" else "disabled")
            self.on_gmail_toggle()

    def start_thread(self):
        if self.is_running:
            return
        if not self.ensure_memu_paths():
            return
        play_store_enabled = bool(self.enable_gmail_var.get())
        play_games_enabled = bool(getattr(self, "enable_play_games_var", None) and self.enable_play_games_var.get())
        gmail_enabled = bool(play_store_enabled or play_games_enabled)
        gmails_to_login = self.parse_gmail_accounts() if gmail_enabled else []
        self.reset_all_row_statuses()
        self.stop_event.clear()
        self.pause_event.clear()
        self.reset_pause_button_ui()
        self.is_running = True
        self.set_controls_state("disabled")
        threading.Thread(target=self.run_automation, args=(gmails_to_login, gmail_enabled), daemon=True).start()

    def run_automation(self, gmails_to_login, gmail_enabled):
        total_target = max(1, min(MAX_VM_COUNT, int(self.vm_count_var.get())))
        start_mode = self.start_mode_var.get()
        apks_to_install = list(self.selected_apks)
        try:
            interval_sec = max(0.0, float(self.interval_var.get().strip()))
        except ValueError:
            interval_sec = 1.0

        created_count = 0
        cloned_count = 0
        try:
            self.check_stop()
            self.log("ধাপ ১: MEmu ফাইল ও ডিরেক্টরি যাচাই করা হচ্ছে...")
            if not os.path.isfile(self.memuc_exe):
                raise FileNotFoundError(f"memuc.exe পাওয়া যায়নি: {self.memuc_exe}")
            if not os.path.isfile(self.memu_console):
                raise FileNotFoundError(f"MEmuConsole.exe পাওয়া যায়নি: {self.memu_console}")

            if is_process_running("MEmuConsole.exe"):
                self.log("MEmu Console আগে থেকেই চালু (হাইড/মিনিমাইজ) আছে — তাই আর সামনে আনা হলো না।")
            else:
                self.log("MEmu Console প্রথমবার চালু করা হচ্ছে...")
                subprocess.Popen([self.memu_console], cwd=self.memu_dir)
                self.interruptible_sleep(3)

            old_vms = self.get_vm_indices()
            self.log(f"বিদ্যমান VM সংখ্যা: {len(old_vms)}")

            self.check_stop()
            android_ver = (self.android_version_var.get() or "9").strip()
            if android_ver == "12":
                self.log("Android 12 বেস VM তৈরি হচ্ছে...")
                try:
                    self.run_memuc(["create", "12"])
                except Exception:
                    self.log("memuc create 12 ব্যর্থ হয়েছে, create 126 চেষ্টা করা হচ্ছে...")
                    self.run_memuc(["create", "126"])
            else:
                self.log("Android 9.0 বেস VM তৈরি হচ্ছে...")
                self.run_memuc(["create", "96"])
            created_count = 1

            after_create_vms = self.get_vm_indices()
            base_candidates = after_create_vms - old_vms
            if len(base_candidates) != 1:
                raise RuntimeError("নতুন বেস VM সঠিকভাবে শনাক্ত করা যায়নি!")
            base_vm_index = next(iter(base_candidates))
            self.log(f"Base VM তৈরি সম্পন্ন। ইনডেক্স: {base_vm_index}")

            clones_needed = max(0, total_target - 1)
            if clones_needed > 0:
                self.log(f"{clones_needed}টি Clone তৈরি করা হচ্ছে...")
                for i in range(clones_needed):
                    self.check_stop()
                    self.run_memuc(["clone", "-i", str(base_vm_index)])
                    cloned_count += 1
                    self.log(f"Clone {i + 1}/{clones_needed} সম্পন্ন।")
            else:
                self.log("১টি VM নির্বাচিত, তাই আলাদা Clone তৈরির প্রয়োজন নেই।")

            current_vms = self.get_vm_indices()
            new_vms = sorted(current_vms - old_vms)
            if len(new_vms) < total_target:
                self.log(f"সতর্কতা: {total_target}টি চাওয়া হয়েছিল, নতুন VM পাওয়া গেছে {len(new_vms)}টি।")

            self.log("সব নতুন VM-এর কনফিগারেশন আপডেট করা হচ্ছে...")
            for idx in new_vms:
                self.check_stop()
                self.apply_memuc_settings(idx)
                self.log(f"VM {idx}-এর সেটিং আপডেট সম্পন্ন।")

            errors = []
            apk_errors = []
            started_so_far = 0
            total_to_start = len(new_vms)

            total_ops = len(new_vms) * len(apks_to_install)
            done_ops = 0
            progress_lock = threading.Lock()
            apk_futures = []
            apk_executor = ThreadPoolExecutor(max_workers=max(1, len(new_vms))) if (apks_to_install and new_vms) else None

            def vm_install_worker(vm_idx):
                nonlocal done_ops
                if self.stop_event.is_set():
                    return
                ready = self.wait_for_single_vm_pm_ready(vm_idx, timeout_sec=45)
                if self.stop_event.is_set():
                    return
                if ready:
                    self._apply_android_device_props_on_boot(vm_idx)
                    self.log(f"VM {vm_idx}: রেডি হয়েছে, উইন্ডো সাজানোর আগেই APK ইনস্টল শুরু...")
                else:
                    self.log(f"VM {vm_idx}: বুট চেক টাইমআউট, তবুও APK ইনস্টল শুরু...")

                for apk_path in apks_to_install:
                    if self.stop_event.is_set():
                        return
                    apk_name = os.path.basename(apk_path)
                    self.log(f"VM {vm_idx}: ইনস্টল হচ্ছে -> {apk_name}")
                    ok, err_msg = self.install_apk_verified(vm_idx, apk_path, retries=3)
                    if self.stop_event.is_set():
                        return
                    with progress_lock:
                        done_ops += 1
                        current_done = done_ops
                        if not ok:
                            apk_errors.append((vm_idx, apk_name, err_msg))
                    self.starting_progress_text = f"APK ইনস্টল: {current_done}/{total_ops}"
                    self.root.after(0, self.update_live_vm_label)
                    if ok:
                        self.log(f"VM {vm_idx}: ✔ {apk_name} ইনস্টল সম্পন্ন।")
                    else:
                        self.log(f"VM {vm_idx}: ✖ {apk_name} ইনস্টল ব্যর্থ: {err_msg}")

            try:
                if start_mode == "sequential":
                    self.log("Sequential মোডে একটির পর একটি VM চালু করা হচ্ছে...")
                    for idx in new_vms:
                        self.check_stop()
                        started_so_far += 1
                        self.starting_progress_text = f"চালু হচ্ছে: {started_so_far}/{total_to_start}টি"
                        self.root.after(0, self.update_live_vm_label)
                        try:
                            self._apply_selected_device_before_start(idx)
                            self.log(f"VM {idx} চালু হচ্ছে...")
                            self.run_memuc(["start", "-i", str(idx)])
                            self.log(f"VM {idx}: সফলভাবে চালু হয়েছে।")
                            if apk_executor is not None and not self.stop_event.is_set():
                                apk_futures.append(apk_executor.submit(vm_install_worker, idx))
                        except Exception as exc:
                            errors.append((idx, str(exc)))
                            self.log(f"VM {idx} চালু করার কমান্ডে ত্রুটি: {exc}")
                else:
                    self.log(f"Fixed interval ({interval_sec:g} সেকেন্ড) মোডে VM চালু করা হচ্ছে...")
                    with ThreadPoolExecutor(max_workers=max(1, total_to_start)) as executor:
                        future_to_idx = {}
                        for i, idx in enumerate(new_vms):
                            self.check_stop()
                            if i > 0 and interval_sec > 0:
                                self.interruptible_sleep(interval_sec)
                            started_so_far += 1
                            self.starting_progress_text = f"চালু হচ্ছে: {started_so_far}/{total_to_start}টি"
                            self.root.after(0, self.update_live_vm_label)
                            self._apply_selected_device_before_start(idx)
                            self.log(f"VM {idx}: স্টার্ট কমান্ড পাঠানো হচ্ছে...")
                            future = executor.submit(self.run_memuc, ["start", "-i", str(idx)])
                            future_to_idx[future] = idx
                            # স্টার্ট কমান্ড পাঠানোর সাথে সাথেই ব্যাকগ্রাউন্ডে দ্রুত APK ইনস্টল ওয়ার্কার চালু
                            if apk_executor is not None and not self.stop_event.is_set():
                                apk_futures.append(apk_executor.submit(vm_install_worker, idx))

                        for future in as_completed(future_to_idx):
                            idx = future_to_idx[future]
                            try:
                                future.result()
                                self.log(f"VM {idx}: স্টার্ট কমান্ড সম্পন্ন।")
                            except Exception as exc:
                                errors.append((idx, str(exc)))
                                self.log(f"VM {idx} চালু করার কমান্ডে ত্রুটি: {exc}")

                self.check_stop()
                if apk_futures:
                    self.log("ব্যাকগ্রাউন্ডে APK ইনস্টল চলছে... এর মধ্যেই ৮ সেকেন্ড পর উইন্ডো সাজানো হবে।")
                else:
                    self.log("উইন্ডো সাজানোর আগে ৮ সেকেন্ড অপেক্ষা করা হচ্ছে...")
                self.interruptible_sleep(8)
                self.arrange_vm_windows(new_vms)
                for idx in new_vms:
                    if self.stop_event.is_set():
                        break
                    self._apply_android_device_props_on_boot(idx)

                if apk_futures:
                    for future in as_completed(apk_futures):
                        future.result()
            finally:
                if apk_executor is not None:
                    apk_executor.shutdown(wait=True)

            self.check_stop()
            gmail_errors = []
            if gmail_enabled and gmails_to_login and new_vms:
                if len(gmails_to_login) < len(new_vms):
                    self.log(f"সতর্কতা: VM আছে {len(new_vms)}টি, কিন্তু Gmail দেওয়া হয়েছে {len(gmails_to_login)}টি।")
                gmail_errors = self.run_synchronized_gmail_logins(new_vms, gmails_to_login)
            elif not gmail_enabled:
                self.log("Gmail লগইন টিক মার্ক বন্ধ আছে, তাই Play Store স্কিপ করা হয়েছে।")

            if errors or apk_errors or gmail_errors:
                summary = (
                    f"কাজ শেষ, তবে কিছু সমস্যা হয়েছে।\n"
                    f"নতুন Base VM: {created_count} | Cloned VM: {cloned_count}\n"
                    f"স্টার্ট ত্রুটি: {len(errors)} | APK ত্রুটি: {len(apk_errors)} | Gmail ত্রুটি: {len(gmail_errors)}\n"
                    "বিস্তারিত লগ উইন্ডোতে দেখুন।"
                )
                self.root.after(0, lambda msg=summary: messagebox.showwarning("আংশিক সম্পন্ন", msg))
            else:
                apk_note = f"\nইনস্টলকৃত APK: {len(apks_to_install)}টি (দ্রুত ব্যাকগ্রাউন্ড ইনস্টল)" if apks_to_install else ""
                gmail_note = f"\nGmail লগইন: {min(len(new_vms), len(gmails_to_login))}টি VM-এ (ফাস্ট প্যারালাল)" if (gmail_enabled and gmails_to_login) else ""
                summary = (
                    f"কাজ সম্পন্ন!\nনতুন Base VM: {created_count}\n"
                    f"Cloned VM: {cloned_count}\nমোট নতুন VM: {len(new_vms)}{apk_note}{gmail_note}"
                )
                self.root.after(0, lambda msg=summary: messagebox.showinfo("সফল", msg))
            self.log("অটোমেশন ধাপ সম্পন্ন। সব VM চালু আছে।")

        except AutomationStoppedError as stop_exc:
            for r_i, (st, _txt) in list(self.row_status_states.items()):
                if st == "loading":
                    self.set_row_status(r_i, "stopped", "Stopped")
            self.log(f"⏹ {stop_exc}")
            self.root.after(0, lambda msg=str(stop_exc): messagebox.showinfo("বন্ধ হয়েছে", msg))
        except Exception as exc:
            error_msg = f"[ত্রুটি] {exc}"
            self.log(error_msg)
            self.root.after(0, lambda msg=error_msg: messagebox.showerror("অটোমেশন ত্রুটি", msg))
        finally:
            self.is_running = False
            self.stop_event.clear()
            self.pause_event.clear()
            self.starting_progress_text = ""
            self.root.after(0, self.update_live_vm_label)
            self.root.after(0, lambda: self.set_controls_state("normal"))

    def _apply_android_device_props_on_boot(self, vm_index):
        """VM চালু হয়ে pm রেডি হওয়ার পর Android-এর ভেতরেও Brand/Model প্রপার্টি সিঙ্ক করে।"""
        dev_key = (self.device_profile_var.get() or "1").strip()
        if dev_key == "Default":
            return
        prof = self.custom_devices.get(dev_key, self.custom_devices["1"])
        brand_val = prof["brand"]
        model_val = prof["model"]
        try:
            self.adb_shell(vm_index, f"setprop ro.product.brand '{brand_val}'", timeout=8)
            self.adb_shell(vm_index, f"setprop ro.product.model '{model_val}'", timeout=8)
            self.adb_shell(vm_index, f"setprop ro.product.manufacturer '{brand_val}'", timeout=8)
            self.adb_shell(vm_index, f"setprop persist.sys.device_brand '{brand_val}'", timeout=8)
            self.adb_shell(vm_index, f"setprop persist.sys.device_model '{model_val}'", timeout=8)
            self.log(f"VM {vm_index}: Android প্রপার্টি সিঙ্ক হয়েছে -> {brand_val} / {model_val}")
        except Exception:
            pass

    def _apply_selected_device_before_start(self, vm_index):
        """VM চালু করার ঠিক আগমুহূর্তে সিলেক্ট করা Device প্রোফাইল (Brand/Model) পুনরায় প্রয়োগ করে।"""
        dev_key = (self.device_profile_var.get() or "1").strip()
        if dev_key == "Default":
            return
        prof = self.custom_devices.get(dev_key, self.custom_devices["1"])
        brand_val = prof["brand"]
        model_val = prof["model"]
        idx = str(vm_index)
        for cmd in (
            ["setconfigex", "-i", idx, "hm.brand", brand_val],
            ["setconfigex", "-i", idx, "hm.model", model_val],
            ["setconfigex", "-i", idx, "brand", brand_val],
            ["setconfigex", "-i", idx, "model", model_val],
            ["setconfig", "-i", idx, "brand", brand_val],
            ["setconfig", "-i", idx, "model", model_val],
        ):
            self.run_memuc(cmd, ignore_error=True)
        self._set_vm_brand_model_in_cfg(vm_index, brand_val, model_val)

    def _set_vm_brand_model_in_cfg(self, vm_index, brand_val, model_val):
        """MEmu VM-এর .memu ও .memu-prev কনফিগ ফাইলে সঠিক MEmu প্রপার্টি কী (hm.brand/brand, hm.model/model) লিখে নিশ্চিত করে।"""
        if not self.memu_dir:
            return False
        vm_folder = "MEmu" if int(vm_index) == 0 else f"MEmu_{int(vm_index)}"
        vm_dir = os.path.join(self.memu_dir, "MemuHyperv VMs", vm_folder)
        cfg_files = [
            os.path.join(vm_dir, f"{vm_folder}.memu"),
            os.path.join(vm_dir, f"{vm_folder}.memu-prev"),
        ]
        any_written = False

        def upsert_prop(text, prop_name, prop_val):
            escaped_val = (
                str(prop_val)
                .replace("&", "&amp;")
                .replace('"', "&quot;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            pattern = re.compile(
                rf'(<Property\b[^>]*\bname="{re.escape(prop_name)}"[^>]*\bvalue=")([^"]*)(")',
                re.IGNORECASE,
            )
            if pattern.search(text):
                return pattern.sub(rf'\g<1>{escaped_val}\g<3>', text, count=1)
            prop_line = f'        <Property name="{prop_name}" value="{escaped_val}"/>'
            if "</Properties>" in text:
                return text.replace("</Properties>", f"{prop_line}\n      </Properties>", 1)
            return text

        for memu_cfg in cfg_files:
            if not os.path.isfile(memu_cfg):
                continue
            try:
                with open(memu_cfg, "r", encoding="utf-8", errors="ignore") as f:
                    cfg_text = f.read()
                updated = cfg_text
                # MEmu 9.x / 8.x ভার্সন ভেদে hm.brand / brand ও hm.model / model এবং custom_brand / custom_model সব কী আপডেট করা
                for b_key in ("hm.brand", "brand", "custom_brand"):
                    updated = upsert_prop(updated, b_key, brand_val)
                for m_key in ("hm.model", "model", "custom_model"):
                    updated = upsert_prop(updated, m_key, model_val)
                if updated != cfg_text:
                    with open(memu_cfg, "w", encoding="utf-8") as f:
                        f.write(updated)
                    any_written = True
            except Exception:
                continue
        return any_written

    def _set_vm_audio_mic_in_cfg(self, vm_index):
        """MEmu VM-এর .memu ও .memu-prev কনফিগ ফাইলে অডিও মিউট ও মাইক্রোফোন ডিজঅ্যাবল প্রপার্টি নিশ্চিত করে।"""
        if not self.memu_dir:
            return
        vm_folder = "MEmu" if int(vm_index) == 0 else f"MEmu_{int(vm_index)}"
        vm_dir = os.path.join(self.memu_dir, "MemuHyperv VMs", vm_folder)
        cfg_files = [
            os.path.join(vm_dir, f"{vm_folder}.memu"),
            os.path.join(vm_dir, f"{vm_folder}.memu-prev"),
        ]
        audio_props = {
            "enable_audio": "0",
            "audiocodec": "0",
            "disable_mic": "1",
            "enable_mic": "0",
            "mic_enable": "0",
            "audio_enable": "0",
        }

        def upsert_prop(text, prop_name, prop_val):
            pattern = re.compile(
                rf'(<Property\b[^>]*\bname="{re.escape(prop_name)}"[^>]*\bvalue=")([^"]*)(")',
                re.IGNORECASE,
            )
            if pattern.search(text):
                return pattern.sub(rf'\g<1>{prop_val}\g<3>', text, count=1)
            prop_line = f'        <Property name="{prop_name}" value="{prop_val}"/>'
            if "</Properties>" in text:
                return text.replace("</Properties>", f"{prop_line}\n      </Properties>", 1)
            return text

        for memu_cfg in cfg_files:
            if not os.path.isfile(memu_cfg):
                continue
            try:
                with open(memu_cfg, "r", encoding="utf-8", errors="ignore") as f:
                    cfg_text = f.read()
                updated = cfg_text
                for p_k, p_v in audio_props.items():
                    updated = upsert_prop(updated, p_k, p_v)
                if updated != cfg_text:
                    with open(memu_cfg, "w", encoding="utf-8") as f:
                        f.write(updated)
            except Exception:
                continue

    def apply_memuc_settings(self, vm_index):
        idx = str(vm_index)
        dev_key = (self.device_profile_var.get() or "1").strip()
        is_default_auto = (dev_key == "Default")
        settings = [
            ["setconfigex", "-i", idx, "cpus", "2"],
            ["setconfigex", "-i", idx, "memory", "2048"],
            ["setconfigex", "-i", idx, "is_customed_resolution", "1"],
            ["setconfigex", "-i", idx, "resolution_width", "300"],
            ["setconfigex", "-i", idx, "resolution_height", "500"],
            ["setconfigex", "-i", idx, "vbox_dpi", "100"],
        ]
        if not is_default_auto:
            prof = self.custom_devices.get(dev_key, self.custom_devices["1"])
            brand_val = prof["brand"]
            model_val = prof["model"]
            settings.extend([
                ["setconfigex", "-i", idx, "hm.brand", brand_val],
                ["setconfigex", "-i", idx, "hm.model", model_val],
                ["setconfigex", "-i", idx, "brand", brand_val],
                ["setconfigex", "-i", idx, "model", model_val],
                ["setconfig", "-i", idx, "brand", brand_val],
                ["setconfig", "-i", idx, "model", model_val],
            ])
        settings.extend([
            ["setconfigex", "-i", idx, "enable_audio", "0"],
            ["setconfigex", "-i", idx, "audiocodec", "0"],
            ["setconfigex", "-i", idx, "disable_mic", "1"],
            ["setconfigex", "-i", idx, "enable_mic", "0"],
        ])
        ignored_keys = {"enable_audio", "audiocodec", "disable_mic", "enable_mic", "hm.brand", "hm.model", "brand", "model"}
        for command in settings:
            self.run_memuc(command, ignore_error=(command[3] in ignored_keys))
        self._set_vm_audio_mic_in_cfg(vm_index)
        if is_default_auto:
            self.log(f"VM {idx}: Device Default (অটো) — Brand/Model সেটিং পরিবর্তন করা হয়নি (Audio/Mic অফ)।")
        else:
            self._set_vm_brand_model_in_cfg(vm_index, brand_val, model_val)
            self.log(f"VM {idx}: Device #{dev_key} সেট করা হয়েছে -> Brand: {brand_val}, Model: {model_val}")


if __name__ == "__main__":
    root = tk.Tk()
    app = MEmuAutomationApp(root)
    root.mainloop()
