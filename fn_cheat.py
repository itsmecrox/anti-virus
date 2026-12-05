#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=====================================================================
 FORTNITE PY-CHEAT  -  single file, external, screen-based
=====================================================================
 Aimbot + ESP + Triggerbot for Fortnite, written entirely in Python,
 with a full rebindable keybind system (keys AND mouse buttons).

 SETUP
   1. Fortnite -> Display -> Windowed Fullscreen (must be, not exclusive)
   2. Fortnite -> Game UI -> Enemy Highlight / Outline = ON, colour RED
   3. Double-click this file. Deps install themselves on first run.
      If that fails you get a dialog with the exact command to run.
   4. Stand in front of an enemy, press F6 to learn the outline colour.
   5. Hold V to aim, B for triggerbot, F1 for ESP.
   6. RIGHT SHIFT opens/closes this panel.

 Python 3.12 or 3.13 is recommended. 3.15 works only if wheels exist
 for opencv-python on your build.

 Run with --keep-console to keep the log window open.
=====================================================================
"""

import os
import sys
import json
import time
import math
import traceback
import ctypes
import ctypes.wintypes as wt
import threading
import queue
import subprocess
import importlib

APP_NAME = "Fortnite Py-Cheat"
CFG_VERSION = 2
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE_DIR, "fn_pycheat.json")
LOG_PATH = os.path.join(BASE_DIR, "fn_pycheat.log")

DEPS = [
    ("numpy", "numpy"),
    ("cv2", "opencv-python"),
    ("mss", "mss"),
    ("pynput", "pynput"),
]

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------------------
# logging + dialogs (work with or without a console)
# --------------------------------------------------------------------------
def _log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


def _dialog(title, text, error=False):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        if error:
            messagebox.showerror(title, text)
        else:
            messagebox.showinfo(title, text)
        root.destroy()
    except Exception:
        _log(f"{title}: {text}")


# --------------------------------------------------------------------------
# dependency bootstrap
# --------------------------------------------------------------------------
def _pip(*args):
    return subprocess.run(
        [sys.executable, "-m", "pip", *args],
        capture_output=True, text=True, timeout=900, creationflags=NO_WINDOW)


def _pip_ok():
    try:
        return _pip("--version").returncode == 0
    except Exception:
        return False


def _missing():
    out = []
    for mod, pkg in DEPS:
        try:
            importlib.invalidate_caches()
            importlib.import_module(mod)
        except Exception:
            out.append(pkg)
    return out


def _install(pkg):
    base = ["install", "--quiet", "--disable-pip-version-check", "--no-input"]
    attempts = [
        base + ["--only-binary=:all:", pkg],
        base + [pkg],
        base + ["--user", pkg],
    ]
    last = ""
    for args in attempts:
        try:
            res = _pip(*args)
        except Exception as exc:
            last = str(exc)
            continue
        if res.returncode == 0:
            return True, ""
        last = (res.stderr or res.stdout or "").strip()
    return False, last


def ensure_deps():
    if not _missing():
        return True

    if sys.version_info < (3, 9):
        _dialog("Python too old",
                f"You are on {sys.version.split()[0]}. Install Python 3.12 "
                f"or newer from python.org.", error=True)
        return False

    if not _pip_ok():
        _log("pip missing, running ensurepip")
        try:
            subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"],
                           capture_output=True, timeout=300, creationflags=NO_WINDOW)
        except Exception as exc:
            _log(f"ensurepip failed: {exc}")
        if not _pip_ok():
            _dialog("pip is broken",
                    "Python's pip is missing or unusable.\n\n"
                    "Reinstall Python from python.org and tick "
                    "\"Add python.exe to PATH\", then run the script again.\n\n"
                    f"Log: {LOG_PATH}", error=True)
            return False

    failed = []
    for pkg in _missing():
        _log(f"installing {pkg}")
        ok, err = _install(pkg)
        if not ok:
            failed.append(pkg)
            _log(f"{pkg} failed: {err[-600:]}")
        else:
            _log(f"{pkg} ok")

    still = _missing()
    if not still:
        return True

    cmd = "py -m pip install --only-binary=:all: " + " ".join(still)
    _dialog(
        "Could not install dependencies",
        "These packages are still missing: " + ", ".join(still) + "\n\n"
        "Open PowerShell in this folder and run:\n\n" + cmd + "\n\n"
        "If opencv-python still fails, your Python is too new for the "
        "available wheels. Install Python 3.12 from python.org and run:\n\n"
        "py -3.12 fn_cheat.py\n\n"
        f"Python in use: {sys.version.split()[0]}\nLog: {LOG_PATH}",
        error=True)
    return False


def relaunch_hidden():
    if "--keep-console" in sys.argv or "--no-relaunch" in sys.argv:
        return
    if sys.executable.lower().endswith("pythonw.exe"):
        return
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        return
    try:
        subprocess.Popen([pythonw, os.path.abspath(__file__), "--no-relaunch"],
                         close_fds=True)
        sys.exit(0)
    except Exception:
        pass


# --------------------------------------------------------------------------
# win32 plumbing
# --------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GAME_EXE = "fortniteclient-win64-shipping.exe"
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


INPUT_MOUSE = 0
MOVE, LEFTDOWN, LEFTUP = 0x0001, 0x0002, 0x0004


def _send(flags, dx=0, dy=0):
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(dx, dy, 0, flags, 0, None)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def mouse_move(dx, dy):
    if dx or dy:
        _send(MOVE, int(dx), int(dy))


def mouse_down():
    _send(LEFTDOWN)


def mouse_up():
    _send(LEFTUP)


def foreground_exe():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def game_client_rect(require_focus=True):
    """Client rect of the Fortnite window in screen coords, or None.

    require_focus=False keeps working while this panel has focus, which
    is what the ESP and the colour sampler use so tuning stays live.
    """
    hwnd = user32.FindWindowW("UnrealWindow", None)
    if not hwnd:
        return None
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    if require_focus and user32.GetForegroundWindow() != hwnd:
        return None
    rect = wt.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w < 320 or h < 240:
        return None
    return (pt.x, pt.y, w, h)


def set_dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------
DEFAULT_BINDS = {
    "aim_hold": "v",
    "aim_toggle": "f2",
    "trigger_toggle": "b",
    "esp_toggle": "f1",
    "panel_toggle": "shift_r",
    "calibrate": "f6",
    "panic": "f9",
    "exit": "f10",
}

ACTION_LABELS = {
    "aim_hold": "Aimbot (hold)",
    "aim_toggle": "Aimbot (toggle)",
    "trigger_toggle": "Triggerbot",
    "esp_toggle": "ESP",
    "panel_toggle": "Show/hide panel",
    "calibrate": "Learn colour",
    "panic": "Panic",
    "exit": "Exit",
}


class Config:
    def __init__(self):
        self.cfg_version = CFG_VERSION
        self.aim_enabled = True
        self.trigger_enabled = False
        self.esp_enabled = True
        self.binds = dict(DEFAULT_BINDS)

        self.fov = 190
        self.smoothing = 5.0
        self.sens_x = 0.62
        self.sens_y = 0.62
        self.max_step = 55
        self.head_pct = 0.22
        self.deadzone = 2

        self.min_area = 260
        self.max_area = 90000
        self.min_aspect = 0.55
        self.max_aspect = 5.0
        self.esp_fps = 30
        self.esp_scale = 0.35

        self.trigger_delay_ms = 55
        self.trigger_cooldown_ms = 110

        self.bands = [
            ((0, 120, 90), (8, 255, 255)),
            ((170, 120, 90), (179, 255, 255)),
            ((138, 90, 90), (168, 255, 255)),
        ]
        self.ignore = [
            ((95, 120, 110), (130, 255, 255)),
        ]
        self.load()

    def load(self):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            return
        for key, val in data.items():
            if key == "binds" and isinstance(val, dict):
                merged = dict(DEFAULT_BINDS)
                merged.update({k: v for k, v in val.items() if k in DEFAULT_BINDS})
                self.binds = merged
            elif hasattr(self, key) and key not in ("bands", "ignore"):
                setattr(self, key, val)
        if data.get("cfg_version", 1) < 2 and self.binds.get("panel_toggle") == "f4":
            self.binds["panel_toggle"] = "shift_r"

    def save(self):
        self.cfg_version = CFG_VERSION
        data = {k: v for k, v in self.__dict__.items() if k not in ("bands", "ignore")}
        data["bands"] = self.bands
        data["ignore"] = self.ignore
        try:
            with open(CFG_PATH, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1)
        except Exception:
            pass


# --------------------------------------------------------------------------
# imports that need the deps
# --------------------------------------------------------------------------
import numpy as np          # noqa: E402
import cv2                  # noqa: E402
import mss                  # noqa: E402
from pynput import keyboard as pkb   # noqa: E402
from pynput import mouse as pmouse   # noqa: E402
import tkinter as tk                 # noqa: E402

CFG = Config()


# --------------------------------------------------------------------------
# keybind engine
# --------------------------------------------------------------------------
BTN_NAMES = {
    pmouse.Button.x1: "mouse4",
    pmouse.Button.x2: "mouse5",
    pmouse.Button.left: "mouse_left",
    pmouse.Button.right: "mouse_right",
    pmouse.Button.middle: "mouse_middle",
}

PRETTY = {
    "shift_r": "RSHIFT", "shift": "SHIFT", "ctrl_r": "RCTRL", "ctrl_l": "LCTRL",
    "alt_r": "RALT", "alt_l": "LALT", "space": "SPACE", "esc": "ESC",
    "enter": "ENTER", "tab": "TAB", "caps_lock": "CAPS",
    "backspace": "BKSP", "page_up": "PGUP", "page_down": "PGDN",
}


def norm_key(key):
    if isinstance(key, pkb.KeyCode):
        if key.char:
            return key.char.lower()
        if key.vk:
            return f"vk{key.vk}"
        return None
    return getattr(key, "name", None)


def pretty(bind):
    if not bind:
        return "—"
    if bind in PRETTY:
        return PRETTY[bind]
    if bind.startswith("mouse_"):
        return bind[6:].upper()
    return bind.upper()


class Binds:
    def __init__(self, app):
        self.app = app
        self.held = set()
        self.capturing = None
        self.capture_start = 0.0
        self.k_listener = None
        self.m_listener = None

    def start(self):
        try:
            self.k_listener = pkb.Listener(on_press=self._key_down,
                                           on_release=self._key_up)
            self.k_listener.daemon = True
            self.k_listener.start()
            self.m_listener = pmouse.Listener(on_click=self._click)
            self.m_listener.daemon = True
            self.m_listener.start()
        except Exception as exc:
            self.app.say(f"input listener failed: {exc}")

    def stop(self):
        for listener in (self.k_listener, self.m_listener):
            try:
                if listener:
                    listener.stop()
            except Exception:
                pass

    def is_held(self, bind):
        return bool(bind) and bind in self.held

    def _action_for(self, name):
        for action, bind in CFG.binds.items():
            if bind == name:
                return action
        return None

    def begin_capture(self, action):
        self.capturing = action
        self.capture_start = time.time()
        self.app.say(f"press a key or mouse button for '{ACTION_LABELS[action]}'")

    def _capture(self, name):
        if not self.capturing:
            return False
        if time.time() - self.capture_start < 0.22:
            return True
        action = self.capturing
        self.capturing = None
        if name == "esc":
            self.app.refresh_binds()
            self.app.say("bind cancelled")
            return True
        for other, bind in list(CFG.binds.items()):
            if bind == name and other != action:
                CFG.binds[other] = ""
        CFG.binds[action] = name
        self.app.refresh_binds()
        self.app.say(f"{ACTION_LABELS[action]} -> {pretty(name)}")
        CFG.save()
        return True

    def _key_down(self, key):
        name = norm_key(key)
        if not name:
            return
        self.held.add(name)
        if self._capture(name):
            return
        action = self._action_for(name)
        if action:
            self.app.root.after(0, self.app.run_action, action)

    def _key_up(self, key):
        name = norm_key(key)
        if name:
            self.held.discard(name)

    def _click(self, _x, _y, button, pressed):
        name = BTN_NAMES.get(button)
        if not name:
            return
        if pressed:
            self.held.add(name)
            if self._capture(name):
                return
            action = self._action_for(name)
            if action:
                self.app.root.after(0, self.app.run_action, action)
        else:
            self.held.discard(name)


# --------------------------------------------------------------------------
# detection
# --------------------------------------------------------------------------
class Detector:
    def __init__(self):
        self.kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        self.lock = threading.Lock()

    def _masks(self):
        with self.lock:
            bands = [(np.array(lo, np.uint8), np.array(hi, np.uint8))
                     for lo, hi in CFG.bands]
            ignore = [(np.array(lo, np.uint8), np.array(hi, np.uint8))
                      for lo, hi in CFG.ignore]
        return bands, ignore

    def detect(self, frame, ox, oy, scale):
        if frame.size == 0:
            return []
        bands, ignore = self._masks()
        if not bands:
            return []
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, bands[0][0], bands[0][1])
        for lo, hi in bands[1:]:
            mask |= cv2.inRange(hsv, lo, hi)
        for lo, hi in ignore:
            mask &= cv2.bitwise_not(cv2.inRange(hsv, lo, hi))
        mask = cv2.dilate(mask, self.kernel, iterations=1)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        boxes = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = w * h
            if area < CFG.min_area or area > CFG.max_area:
                continue
            aspect = h / max(w, 1)
            if aspect < CFG.min_aspect or aspect > CFG.max_aspect:
                continue
            boxes.append((ox + x / scale, oy + y / scale, w / scale, h / scale))
        return boxes

    def sample(self, frame):
        if frame.size == 0:
            return None
        h, w = frame.shape[:2]
        patch = frame[max(0, h // 2 - 3):h // 2 + 3, max(0, w // 2 - 3):w // 2 + 3]
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).reshape(-1, 3)
        hsv = hsv[(hsv[:, 1] > 40) & (hsv[:, 2] > 40)]
        if len(hsv) == 0:
            return None
        hue, sat, val = (int(np.median(hsv[:, i])) for i in range(3))
        lo = (max(0, hue - 9), max(60, sat - 70), max(60, val - 70))
        hi = (min(179, hue + 9), 255, 255)
        return (lo, hi)


DETECTOR = Detector()


# --------------------------------------------------------------------------
# worker: aim + trigger
# --------------------------------------------------------------------------
class AimWorker(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.acc_x = 0.0
        self.acc_y = 0.0
        self.last_click = 0.0

    def aim_active(self):
        return CFG.aim_enabled or self.app.binds.is_held(CFG.binds.get("aim_hold", ""))

    def run(self):
        grabber = mss.mss()
        while not self.app.stop.is_set():
            if not (self.aim_active() or CFG.trigger_enabled):
                self.acc_x = self.acc_y = 0.0
                time.sleep(0.02)
                continue
            if foreground_exe() != GAME_EXE:
                time.sleep(0.05)
                continue
            rect = game_client_rect()
            if not rect:
                time.sleep(0.05)
                continue

            cx_screen = rect[0] + rect[2] // 2
            cy_screen = rect[1] + rect[3] // 2
            half = CFG.fov // 2
            region = {"left": cx_screen - half, "top": cy_screen - half,
                      "width": CFG.fov, "height": CFG.fov}
            scale = 0.5
            try:
                raw = grabber.grab(region)
                frame = np.asarray(raw)[:, :, :3]
            except Exception:
                time.sleep(0.01)
                continue
            frame = cv2.resize(frame, None, fx=scale, fy=scale,
                               interpolation=cv2.INTER_NEAREST)

            boxes = DETECTOR.detect(frame, region["left"], region["top"], scale)
            if not boxes:
                self.acc_x = self.acc_y = 0.0
                continue

            best, best_d = None, 1e9
            for (bx, by, bw, bh) in boxes:
                tcx = bx + bw / 2
                tcy = by + bh * CFG.head_pct
                d = math.hypot(tcx - cx_screen, tcy - cy_screen)
                if d < best_d and d <= half:
                    best, best_d = (tcx, tcy), d
            if not best:
                continue

            target_x, target_y = best

            if CFG.trigger_enabled:
                now = time.time() * 1000
                if (abs(target_x - cx_screen) < 12
                        and abs(target_y - cy_screen) < 26
                        and now - self.last_click > CFG.trigger_cooldown_ms):
                    mouse_down()
                    time.sleep(CFG.trigger_delay_ms / 1000)
                    mouse_up()
                    self.last_click = now

            if not self.aim_active():
                self.acc_x = self.acc_y = 0.0
                continue

            dx = target_x - cx_screen
            dy = target_y - cy_screen
            if abs(dx) <= CFG.deadzone and abs(dy) <= CFG.deadzone:
                continue

            step_x = dx / CFG.smoothing * CFG.sens_x
            step_y = dy / CFG.smoothing * CFG.sens_y
            step_x = max(-CFG.max_step, min(CFG.max_step, step_x))
            step_y = max(-CFG.max_step, min(CFG.max_step, step_y))

            self.acc_x += step_x
            self.acc_y += step_y
            mx, my = int(self.acc_x), int(self.acc_y)
            if mx or my:
                mouse_move(mx, my)
                self.acc_x -= mx
                self.acc_y -= my

            self.app.target_box = (target_x, target_y)
            time.sleep(0.001)


# --------------------------------------------------------------------------
# worker: ESP scan
# --------------------------------------------------------------------------
class EspWorker(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app

    def run(self):
        grabber = mss.mss()
        while not self.app.stop.is_set():
            if not CFG.esp_enabled:
                self.app.boxes = []
                time.sleep(0.05)
                continue
            rect = game_client_rect(require_focus=False)
            if not rect:
                self.app.boxes = []
                time.sleep(0.1)
                continue
            region = {"left": rect[0], "top": rect[1],
                      "width": rect[2], "height": rect[3]}
            scale = CFG.esp_scale
            try:
                raw = grabber.grab(region)
                frame = np.asarray(raw)[:, :, :3]
            except Exception:
                time.sleep(0.02)
                continue
            frame = cv2.resize(frame, None, fx=scale, fy=scale,
                               interpolation=cv2.INTER_NEAREST)
            self.app.boxes = DETECTOR.detect(frame, rect[0], rect[1], scale)
            self.app.last_esp = time.time()
            time.sleep(max(0.0, 1.0 / max(5, CFG.esp_fps) - 0.012))


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
BG = "#0d0f14"
BG2 = "#161a22"
FG = "#d6dbe4"
ACCENT = "#39d98a"
DIM = "#6a7382"
BLUE = "#4a90ff"


class Overlay:
    def __init__(self, root):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#010101")
        try:
            self.win.attributes("-transparentcolor", "#010101")
        except Exception:
            pass
        self.ox = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        self.oy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        sw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        sh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        self.win.geometry(f"{sw}x{sh}+{self.ox}+{self.oy}")
        self.canvas = tk.Canvas(self.win, bg="#010101", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.win.update_idletasks()
        hwnd = user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000)

    def draw(self, boxes, crosshair):
        self.canvas.delete("esp")
        if boxes:
            for (x, y, w, h) in boxes:
                self.canvas.create_rectangle(
                    x - self.ox, y - self.oy, x - self.ox + w, y - self.oy + h,
                    outline=ACCENT, width=2, tags="esp")
        if crosshair:
            cx, cy, r = crosshair
            self.canvas.create_oval(cx - self.ox - r, cy - self.oy - r,
                                    cx - self.ox + r, cy - self.oy + r,
                                    outline=BLUE, width=2, tags="esp")
        self.win.attributes("-topmost", True)


class App:
    def __init__(self):
        self.stop = threading.Event()
        self.boxes = []
        self.target_box = None
        self.last_esp = 0.0
        self.logq = queue.Queue()
        self.bind_labels = {}

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.overlay = Overlay(self.root)
        self.binds = Binds(self)
        self.build_ui()

        self.aim_worker = AimWorker(self)
        self.esp_worker = EspWorker(self)
        self.aim_worker.start()
        self.esp_worker.start()
        self.binds.start()

        self.root.after(16, self.tick_overlay)
        self.root.after(150, self.tick_status)
        self.refresh_binds()

    def build_ui(self):
        pad = {"padx": 10, "pady": 3}
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", pady=(10, 2))
        tk.Label(head, text=APP_NAME, bg=BG, fg=ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(side="left", padx=10)
        self.status_lbl = tk.Label(head, text="idle", bg=BG, fg=DIM,
                                   font=("Consolas", 9))
        self.status_lbl.pack(side="right", padx=10)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=4)

        toggles = tk.LabelFrame(body, text=" toggles ", bg=BG2, fg=FG,
                                bd=1, relief="solid")
        toggles.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self.aim_var = tk.BooleanVar(value=CFG.aim_enabled)
        self.trig_var = tk.BooleanVar(value=CFG.trigger_enabled)
        self.esp_var = tk.BooleanVar(value=CFG.esp_enabled)
        for txt, var, cmd in (("Aimbot", self.aim_var, self.toggle_aim),
                              ("Triggerbot", self.trig_var, self.toggle_trig),
                              ("ESP", self.esp_var, self.toggle_esp)):
            tk.Checkbutton(toggles, text=txt, variable=var, command=cmd,
                           bg=BG2, fg=FG, selectcolor=BG, activebackground=BG2,
                           activeforeground=ACCENT, anchor="w",
                           font=("Segoe UI", 9)).pack(fill="x", **pad)

        sliders = tk.LabelFrame(body, text=" aim ", bg=BG2, fg=FG,
                                bd=1, relief="solid")
        sliders.grid(row=0, column=1, sticky="nsew", padx=4, pady=4)
        self.make_slider(sliders, "FOV", "fov", 60, 500, 10)
        self.make_slider(sliders, "Smoothing", "smoothing", 1.0, 20.0, 0.5)
        self.make_slider(sliders, "Sens X", "sens_x", 0.15, 2.5, 0.01)
        self.make_slider(sliders, "Sens Y", "sens_y", 0.15, 2.5, 0.01)
        self.make_slider(sliders, "Head offset", "head_pct", 0.0, 0.6, 0.01)
        self.make_slider(sliders, "Trigger ms", "trigger_delay_ms", 10, 200, 5)

        colours = tk.LabelFrame(body, text=" detection ", bg=BG2, fg=FG,
                                bd=1, relief="solid")
        colours.grid(row=0, column=2, sticky="nsew", padx=4, pady=4)
        tk.Button(colours, text="Learn colour", command=self.calibrate,
                  bg=BG, fg=FG, relief="flat", activebackground=BG2,
                  activeforeground=ACCENT).pack(fill="x", **pad)
        tk.Button(colours, text="Clear learned", command=self.clear_colours,
                  bg=BG, fg=FG, relief="flat", activebackground=BG2,
                  activeforeground=ACCENT).pack(fill="x", **pad)
        tk.Button(colours, text="Reset defaults", command=self.reset_colours,
                  bg=BG, fg=FG, relief="flat", activebackground=BG2,
                  activeforeground=ACCENT).pack(fill="x", **pad)
        self.colour_lbl = tk.Label(colours, text="", bg=BG2, fg=DIM,
                                   justify="left", font=("Consolas", 8))
        self.colour_lbl.pack(fill="x", **pad)

        binds = tk.LabelFrame(body, text=" keybinds ", bg=BG2, fg=FG,
                              bd=1, relief="solid")
        binds.grid(row=0, column=3, sticky="nsew", padx=4, pady=4)
        for action, label in ACTION_LABELS.items():
            row = tk.Frame(binds, bg=BG2)
            row.pack(fill="x", padx=6, pady=1)
            tk.Label(row, text=label, bg=BG2, fg=FG, width=14, anchor="w",
                     font=("Segoe UI", 8)).pack(side="left")
            val = tk.Label(row, text="—", bg=BG, fg=ACCENT, width=9,
                           font=("Consolas", 8))
            val.pack(side="left", padx=3)
            self.bind_labels[action] = val
            tk.Button(row, text="Bind",
                      command=lambda a=action: self.binds.begin_capture(a),
                      bg=BG, fg=FG, relief="flat", font=("Segoe UI", 7),
                      activebackground=ACCENT, activeforeground=BG,
                      width=5).pack(side="left")
            tk.Button(row, text="×", command=lambda a=action: self.clear_bind(a),
                      bg=BG, fg=DIM, relief="flat", font=("Segoe UI", 7),
                      activebackground=BG2, width=2).pack(side="left", padx=2)
        tk.Button(binds, text="Reset binds", command=self.reset_binds,
                  bg=BG, fg=DIM, relief="flat", font=("Segoe UI", 7),
                  activebackground=BG2).pack(fill="x", padx=6, pady=(4, 2))

        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", pady=(2, 10), padx=12)
        tk.Button(foot, text="Panic", command=self.panic, bg="#2a1a1a",
                  fg="#ff7b72", relief="flat", activebackground=BG2).pack(
            side="left")
        tk.Button(foot, text="Save settings", command=CFG.save, bg=BG2, fg=FG,
                  relief="flat", activebackground=BG).pack(side="left", padx=6)
        self.hint_lbl = tk.Label(foot, text="", bg=BG, fg=DIM,
                                 font=("Consolas", 8))
        self.hint_lbl.pack(side="right")

        self.refresh_colour_label()

    def make_slider(self, parent, label, attr, lo, hi, step):
        row = tk.Frame(parent, bg=BG2)
        row.pack(fill="x", padx=8, pady=1)
        tk.Label(row, text=label, bg=BG2, fg=FG, width=11, anchor="w",
                 font=("Segoe UI", 8)).pack(side="left")
        val = tk.Label(row, text=str(getattr(CFG, attr)), bg=BG2, fg=ACCENT,
                       width=5, font=("Consolas", 8))
        val.pack(side="right")

        def on_move(value):
            v = round(round(float(value) / step) * step, 3)
            setattr(CFG, attr, v)
            val.config(text=str(v))

        scale = tk.Scale(row, from_=lo, to=hi, resolution=step, orient="h",
                         showvalue=False, bg=BG2, fg=FG, troughcolor=BG,
                         highlightthickness=0, sliderrelief="flat", bd=0,
                         command=on_move)
        scale.set(getattr(CFG, attr))
        scale.pack(side="left", fill="x", expand=True, padx=4)

    def refresh_colour_label(self):
        self.colour_lbl.config(
            text=f"bands: {len(CFG.bands)}   ignore: {len(CFG.ignore)}")

    def refresh_binds(self):
        for action, lbl in self.bind_labels.items():
            bind = CFG.binds.get(action, "")
            active = self.binds.capturing == action
            lbl.config(text="press…" if active else pretty(bind),
                       fg=BLUE if active else ACCENT)
        self.hint_lbl.config(
            text=f"hold {pretty(CFG.binds.get('aim_hold'))} = aim   "
                 f"{pretty(CFG.binds.get('trigger_toggle'))} = trigger   "
                 f"{pretty(CFG.binds.get('panel_toggle'))} = panel")

    def run_action(self, action):
        if action == "aim_toggle":
            self.aim_var.set(not self.aim_var.get())
            self.toggle_aim()
        elif action == "trigger_toggle":
            self.trig_var.set(not self.trig_var.get())
            self.toggle_trig()
        elif action == "esp_toggle":
            self.esp_var.set(not self.esp_var.get())
            self.toggle_esp()
        elif action == "panel_toggle":
            self.toggle_panel()
        elif action == "calibrate":
            self.calibrate()
        elif action == "panic":
            self.panic()
        elif action == "exit":
            self.quit()

    def toggle_aim(self):
        CFG.aim_enabled = self.aim_var.get()
        self.say(f"aim {'on' if CFG.aim_enabled else 'off'}")

    def toggle_trig(self):
        CFG.trigger_enabled = self.trig_var.get()
        self.say(f"trigger {'on' if CFG.trigger_enabled else 'off'}")

    def toggle_esp(self):
        CFG.esp_enabled = self.esp_var.get()
        self.say(f"esp {'on' if CFG.esp_enabled else 'off'}")

    def clear_bind(self, action):
        CFG.binds[action] = ""
        self.refresh_binds()
        CFG.save()

    def reset_binds(self):
        CFG.binds = dict(DEFAULT_BINDS)
        self.refresh_binds()
        CFG.save()
        self.say("binds reset")

    def calibrate(self):
        try:
            with mss.mss() as grab:
                rect = game_client_rect(require_focus=False)
                if rect:
                    cx = rect[0] + rect[2] // 2
                    cy = rect[1] + rect[3] // 2
                    region = {"left": cx - 4, "top": cy - 4, "width": 8, "height": 8}
                else:
                    region = {"left": 0, "top": 0, "width": 8, "height": 8}
                frame = np.asarray(grab.grab(region))[:, :, :3]
            band = DETECTOR.sample(frame)
            if not band:
                self.say("colour too dull - aim at the outline")
                return
            with DETECTOR.lock:
                CFG.bands.append(band)
            self.refresh_colour_label()
            self.say(f"learned {band[0]}..{band[1]}")
        except Exception as exc:
            self.say(f"calibrate failed: {exc}")

    def clear_colours(self):
        with DETECTOR.lock:
            CFG.bands = []
        self.refresh_colour_label()
        self.say("bands cleared")

    def reset_colours(self):
        with DETECTOR.lock:
            CFG.bands = [((0, 120, 90), (8, 255, 255)),
                         ((170, 120, 90), (179, 255, 255)),
                         ((138, 90, 90), (168, 255, 255))]
            CFG.ignore = [((95, 120, 110), (130, 255, 255))]
        self.refresh_colour_label()
        self.say("defaults restored")

    def panic(self):
        CFG.aim_enabled = False
        CFG.trigger_enabled = False
        CFG.esp_enabled = False
        self.aim_var.set(False)
        self.trig_var.set(False)
        self.esp_var.set(False)
        mouse_up()
        self.say("PANIC - everything off")

    def toggle_panel(self):
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.lift()
            self.root.focus_force()
            self.say("panel shown")
        else:
            self.root.withdraw()
            self.say("panel hidden - right shift to return")

    def say(self, text):
        self.logq.put(text)

    def tick_overlay(self):
        cross = None
        rect = game_client_rect(require_focus=True)
        if rect and (CFG.aim_enabled
                     or self.binds.is_held(CFG.binds.get("aim_hold", ""))):
            cross = (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2, CFG.fov // 2)
        self.overlay.draw(self.boxes if CFG.esp_enabled else [], cross)
        self.root.after(16, self.tick_overlay)

    def tick_status(self):
        while not self.logq.empty():
            self.status_lbl.config(text=self.logq.get())
        focused = foreground_exe() == GAME_EXE
        state = "in game" if focused else "waiting for fortnite"
        self.status_lbl.config(text=f"{state} | esp {len(self.boxes)}")
        self.root.after(250, self.tick_status)

    def quit(self):
        CFG.save()
        self.stop.set()
        self.binds.stop()
        self.root.destroy()

    def run(self):
        self.say("ready - windowed fullscreen + enemy outline required")
        self.root.mainloop()


if __name__ == "__main__":
    set_dpi_aware()
    if not ensure_deps():
        sys.exit(1)
    relaunch_hidden()
    try:
        App().run()
    except Exception:
        tb = traceback.format_exc()
        _log(tb)
        _dialog("Fortnite Py-Cheat crashed", f"{tb}\n\nLog: {LOG_PATH}", error=True)
        sys.exit(1)