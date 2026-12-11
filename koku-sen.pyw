"""
=== koku-sen ===
Start: double-click this file (no window opens; a dark-red icon shows up by the clock).

Use your move keys (1-4, see ARM_KEYS) like normal. It takes it from there.

KEYS (only while Roblox is the active window):
  F10          ON / OFF
  Ctrl+F10     reload (after editing the settings below)
  /            pause (chat) - Enter, Esc or a click resumes
  Ctrl+Shift+F10  exit (works anywhere) - or right-click the dark-red icon by the clock
  (F10 keys are kept from the game while this runs - Roblox's own F10 = graphics up)

  py koku-sen.pyw --selftest   checks capture / hook / detector on this PC (no windows)
"""

# ############################ SETTINGS ############################
ARM_KEYS       = "1234"   # pressing one of these (in Roblox) starts a watch
CLICK_DELAY_MS = 0        # wait this long after the zoom-out is SEEN, then click
                          #   (clicks too EARLY? make it bigger. Can't go below 0)
ZOOM_IN_MIN    = 1.75     # a QTE starts with a FAST zoom-in: at least this much (1.75 = 75 %) ...
ZOOM_IN_MS     = 250      # ... within this many ms. Moves' own gentle camera pushes are
                          #   slower and smaller, so they don't count. Real QTE zoom-ins
                          #   seen: x1.8-x10 within 200 ms. A QTE whose zoom-in is slower
                          #   than this would be missed: raise ZOOM_IN_MS for it.
ZOOM_OUT_PCT   = 2.0      # how far (%) it must have zoomed back out before the click.
                          #   Clicks when it wasn't really zooming out? make it bigger.
                          #   Clicks too LATE on a slow zoom-out? make it smaller (min ~1)
CONFIRM_FRAMES = 2        # frames in a row that must agree it's zooming out
ZOOM_HOLD_MAX_MS = 350    # a QTE zooms back out within this long after it stops zooming in
                          #   fast. A zoom that just stays (a move's own close-up, a move
                          #   that didn't Black Flash) is dropped and it keeps watching
WATCH_MS       = 2200     # stop watching if no zoom-in started this long after the press (real ones: < 1.9 s)
ZOOMED_MAX_MS  = 1500     # ...or if it stays zoomed in longer than this (real ones: < 1.3 s)
STILL_MAX      = 0.30     # no click if the scene still matches its pre-zoom self this well (effects)
YOU_CLICK_MS   = 400      # if YOU click later than this after the press, stop watching that move
CHAIN_MS       = 2000     # after a click, keep watching this long for ANOTHER QTE (real ones: < 1.2 s)
                          #   (back-to-back QTEs in one move, e.g. Toji). 0 = one per press
CHAIN_ZOOM_MIN = 2.1      # ...but such a follow-up QTE must zoom in at least this much
                          #   (moves' own camera after a QTE reaches ~x1.9; Toji's are x2.2+)
FIRST_ZOOM_MIN = 2.3      # and the first QTE after a key press at least this much (real ones read x2.3+;
                          #   smaller ones were camera pushes, falls, impacts and dashes)
HALVES_MIN = 1.2          # the top or bottom half of the picture must zoom in at least this much too
                          #   (dashes/blur fool the whole-picture reading but grow neither half). 0 = off
SMALL_ZOOM = 3.0          # a zoom smaller than this must grow BOTH halves (falling/running grows only
                          #   the floor half). A half too plain to measure (sky, blank wall) is skipped.
CLICK_HOLD_MS  = 15       # how long the click is held down
SHOW_TIPS      = True     # small note top-left after each QTE (False = silent)
# ######################################################################

import ctypes
import ctypes.wintypes as wt
import math
import os
import queue
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ERR_LOG = os.path.join(HERE, "koku-sen_errors.log")
RUN_LOG = os.path.join(HERE, "koku-sen.log")
PID_FILE = os.path.join(os.environ.get("TEMP") or HERE, "koku-sen.pid")   # hidden, not next to the script


# numpy / dxcam live in the user packages folder
_us = os.path.join(os.environ.get("APPDATA") or os.path.expanduser(r"~\AppData\Roaming"),
                   "Python", f"Python{sys.version_info[0]}{sys.version_info[1]}", "site-packages")
if os.path.isdir(_us) and _us not in sys.path:
    sys.path.append(_us)

import numpy as np


def log_error(msg):
    return                                   # this version keeps no log files
    try:
        with open(ERR_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg.rstrip() + "\n")
    except OSError:
        pass


# ============================================================== Win32 bits
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")

for fn, res, args in [
    (user32.GetDC, ctypes.c_void_p, [ctypes.c_void_p]),
    (user32.ReleaseDC, ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p]),
    (user32.GetForegroundWindow, ctypes.c_void_p, []),
    (user32.GetWindowThreadProcessId, wt.DWORD, [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]),
    (user32.GetClientRect, wt.BOOL, [ctypes.c_void_p, ctypes.POINTER(wt.RECT)]),
    (user32.ClientToScreen, wt.BOOL, [ctypes.c_void_p, ctypes.POINTER(wt.POINT)]),
    (user32.GetWindowTextW, ctypes.c_int, [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]),
    (user32.GetAsyncKeyState, ctypes.c_short, [ctypes.c_int]),
    (user32.CallNextHookEx, ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]),
    (user32.SetWindowsHookExW, ctypes.c_void_p, [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD]),
    (user32.UnhookWindowsHookEx, wt.BOOL, [ctypes.c_void_p]),
    (user32.GetMessageW, wt.BOOL, [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT]),
    (user32.GetParent, ctypes.c_void_p, [ctypes.c_void_p]),
    (user32.GetWindowLongW, ctypes.c_long, [ctypes.c_void_p, ctypes.c_int]),
    (user32.SetWindowLongW, ctypes.c_long, [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]),
    (user32.ShowWindow, wt.BOOL, [ctypes.c_void_p, ctypes.c_int]),
    (user32.PostMessageW, wt.BOOL, [ctypes.c_void_p, wt.UINT, wt.WPARAM, wt.LPARAM]),
    (user32.SendInput, wt.UINT, [wt.UINT, ctypes.c_void_p, ctypes.c_int]),
    (kernel32.GetModuleHandleW, ctypes.c_void_p, [ctypes.c_wchar_p]),
    (kernel32.GetCurrentProcess, ctypes.c_void_p, []),
    (kernel32.SetPriorityClass, wt.BOOL, [ctypes.c_void_p, wt.DWORD]),
    (kernel32.OpenProcess, ctypes.c_void_p, [wt.DWORD, wt.BOOL, wt.DWORD]),
    (kernel32.CloseHandle, wt.BOOL, [ctypes.c_void_p]),
    (kernel32.TerminateProcess, wt.BOOL, [ctypes.c_void_p, wt.UINT]),
    (kernel32.QueryFullProcessImageNameW, wt.BOOL, [ctypes.c_void_p, wt.DWORD, ctypes.c_wchar_p, ctypes.POINTER(wt.DWORD)]),
    (gdi32.CreateCompatibleDC, ctypes.c_void_p, [ctypes.c_void_p]),
    (gdi32.CreateDIBSection, ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, wt.DWORD]),
    (gdi32.SelectObject, ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]),
    (gdi32.DeleteObject, wt.BOOL, [ctypes.c_void_p]),
    (gdi32.BitBlt, wt.BOOL, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_void_p, ctypes.c_int, ctypes.c_int, wt.DWORD]),
]:
    fn.restype, fn.argtypes = res, args

_freq = ctypes.c_int64()
kernel32.QueryPerformanceFrequency(ctypes.byref(_freq))
QPC_FREQ = _freq.value


def now_ms():
    """High-resolution clock (QueryPerformanceCounter, ms) - same in every process."""
    c = ctypes.c_int64()
    kernel32.QueryPerformanceCounter(ctypes.byref(c))
    return c.value * 1000.0 / QPC_FREQ


def wait_until(t):
    """Precise wait until clock time t (ms): sleep (Python's sleep uses a
    high-resolution timer), then spin the last ~1.5 ms."""
    while True:
        r = t - now_ms()
        if r <= 0:
            return
        if r > 2.5:
            time.sleep((r - 1.5) / 1000.0)


def dpi_aware():
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2: real pixels
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


# ---- mouse ----
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTU(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTU)]


def mouse_left(up):
    inp = INPUT(type=0)
    inp.u.mi = MOUSEINPUT(0, 0, 0, 0x0004 if up else 0x0002, 0, 0)     # LEFTUP / LEFTDOWN
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def click():
    mouse_left(False)
    wait_until(now_ms() + CLICK_HOLD_MS)
    mouse_left(True)


# ---- Roblox window ----
_proc_cache = {}


def roblox_hwnd():
    """The Roblox window if it's the active window, else None. Never raises."""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        ok = _proc_cache.get(hwnd)
        if ok is None:
            ok = False
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            h = kernel32.OpenProcess(0x1000, False, pid.value)
            if h:
                buf = ctypes.create_unicode_buffer(520)
                n = wt.DWORD(520)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    ok = buf.value.lower().endswith("robloxplayerbeta.exe")
                kernel32.CloseHandle(h)
            if not ok:
                t = ctypes.create_unicode_buffer(64)
                user32.GetWindowTextW(hwnd, t, 64)
                ok = t.value == "Roblox"
            if len(_proc_cache) > 200:
                _proc_cache.clear()
            _proc_cache[hwnd] = ok
        return hwnd if ok else None
    except Exception:
        return None


def roblox_client():
    """Roblox's game area (x, y, w, h) in screen pixels, or None if it isn't active."""
    hwnd = roblox_hwnd()
    if not hwnd:
        return None
    r, p = wt.RECT(), wt.POINT(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(r)) or not user32.ClientToScreen(hwnd, ctypes.byref(p)):
        return None
    if r.right <= 0 or r.bottom <= 0:
        return None
    return p.x, p.y, r.right, r.bottom


# ---- reading screen pixels (GDI, only if fast capture is missing) ----
class GdiGrab:
    def __init__(self):
        self.screen = user32.GetDC(None)
        self.dc = gdi32.CreateCompatibleDC(self.screen)
        self.hbm = None
        self.bits = None
        self.w = self.h = 0

    def grab(self, x, y, w, h):
        """BGRA picture (h, w, 4) of a screen box, or None."""
        if w <= 0 or h <= 0 or w > 8000 or h > 8000:
            return None
        if w > self.w or h > self.h:
            if self.hbm:
                gdi32.DeleteObject(self.hbm)
            self.w, self.h = max(w, self.w), max(h, self.h)
            bi = (ctypes.c_int32 * 10)(40, self.w, -self.h, 0, 0, 0, 0, 0, 0, 0)
            ctypes.memmove(ctypes.addressof(bi) + 12, (ctypes.c_uint16 * 2)(1, 32), 4)
            bits = ctypes.c_void_p()
            self.hbm = gdi32.CreateDIBSection(self.dc, bi, 0, ctypes.byref(bits), None, 0)
            if not self.hbm:
                self.w = self.h = 0
                return None
            gdi32.SelectObject(self.dc, self.hbm)
            self.bits = bits.value
        if not gdi32.BitBlt(self.dc, 0, 0, w, h, self.screen, x, y, 0x00CC0020):
            return None
        buf = (ctypes.c_uint8 * (self.w * self.h * 4)).from_address(self.bits)
        return np.frombuffer(buf, dtype=np.uint8).reshape(self.h, self.w, 4)[:h, :w].copy()


# ============================================================== zoom reading
# A camera zoom (FOV change) scales the whole picture about the screen centre.
# The size of each frame's spectrum (Fourier transform) ignores shifts (camera
# shake, panning), and in a log-polar map of it a zoom of s is a plain shift of
# -ln(s) along log-radius - so comparing two frames' maps tells how much the
# camera zoomed between them. Z = ln(total zoom), + = zoomed in.
N = 256            # analysed square is N x N after shrinking
ANG = 96           # angles over the half plane
RAD = 128          # log-radius samples
R_MIN, R_MAX = 5.0, 120.0
UP = 16            # correlation peak read to 1/16 sample
DRHO = math.log(R_MAX / R_MIN) / (RAD - 1)
CUT_STRENGTH = 0.5          # frame-to-frame match weaker than this = big jump / camera cut


def _lp_table():
    th = np.linspace(-np.pi / 2, np.pi / 2, ANG, endpoint=False)
    r = R_MIN * np.exp(DRHO * np.arange(RAD))
    kx = r[None, :] * np.cos(th)[:, None]            # >= 0  (rfft columns)
    ky = r[None, :] * np.sin(th)[:, None]
    x0 = np.floor(kx).astype(np.int64)
    y0 = np.floor(ky).astype(np.int64)
    fx, fy = kx - x0, ky - y0
    cols = N // 2 + 1
    idx, wts = [], []
    for dy, dx, w in ((0, 0, (1 - fy) * (1 - fx)), (0, 1, (1 - fy) * fx),
                      (1, 0, fy * (1 - fx)), (1, 1, fy * fx)):
        yy = (y0 + dy) % N
        xx = np.clip(x0 + dx, 0, cols - 1)
        idx.append((yy * cols + xx).ravel())
        wts.append(w.ravel())
    return np.stack(idx), np.stack(wts)


_IDX, _W = _lp_table()
_HANN = np.outer(np.hanning(N), np.hanning(N))
_RWIN = np.hanning(RAD)


def signature(patch):
    """N x N grey -> FFT (along log-radius) of the log-polar map of its spectrum size."""
    p = patch.astype(np.float64)
    p -= p.mean()
    mag = np.abs(np.fft.rfft2(p * _HANN)).ravel()
    lp = (mag[_IDX] * _W).sum(0).reshape(ANG, RAD)
    lp = np.log1p(lp)
    lp -= lp.mean(1, keepdims=True)
    lp *= _RWIN
    return np.fft.rfft(lp, axis=1)


def zoom_between(sig_old, sig_new):
    """(ln(zoom) from old frame to new, + = zoomed in; match strength ~0..1)."""
    cross = (sig_new * np.conj(sig_old)).sum(0)
    cross /= np.abs(cross) + 1e-12
    n = RAD * UP
    corr = np.fft.irfft(cross, n=n) * UP
    k = int(np.argmax(corr))
    a, b, c = corr[k - 1], corr[k], corr[(k + 1) % n]
    den = a - 2 * b + c
    sub = 0.5 * (a - c) / den if den < 0 else 0.0
    shift = (k + sub) / UP
    if shift > RAD / 2:
        shift -= RAD
    return -shift * DRHO, float(b)


def shrink(g, f):
    """Average f x f blocks (f = 1, 2, 4) - fast strided sums."""
    if f == 1:
        return g
    r = g[0::f].astype(np.uint16)
    for i in range(1, f):
        r += g[i::f]
    o = r[:, 0::f].copy()
    for i in range(1, f):
        o += r[:, i::f]
    return o


def centre_patch(g, k):
    """Middle 1/k (each way) of the captured square g, as N x N."""
    cap = g.shape[0]
    side = int(round(cap / k))
    o = (cap - side) // 2
    sq = g[o:o + side, o:o + side]
    if side >= N and side % N == 0:
        return shrink(sq, side // N)
    f = side // N
    if f >= 2:                                   # average down first, then resample the rest
        side = side // f * f
        sq = shrink(sq[:side, :side], f)
        side = sq.shape[0]
    x = np.clip((np.arange(N) + 0.5) * side / N - 0.5, 0, side - 1.001)
    i0 = x.astype(np.int64)
    fx = (x - i0).astype(np.float32)
    a = sq.astype(np.float32)
    rows = a[i0] * (1 - fx)[:, None] + a[i0 + 1] * fx[:, None]
    return rows[:, i0] * (1 - fx) + rows[:, i0 + 1] * fx


CROPS = (2, 3, 4, 6, 8)     # big jumps tried when two frames don't match (zoomed x2 .. x8 at once)
LOST_MS = 150               # after this long with no match, start tracking afresh from the new picture
WEAK_STRENGTH = 0.38        # frame-to-frame matches from here up to CUT_STRENGTH are used, marked weak
JUMP_STRENGTH = 0.65        # a big zoom step is only believed when it matches this well ...
JUMP_MIN = math.log(1.4)    # ... and is really big (smaller steps are found the normal way)


def believable(z):
    """A total zoom a game camera can really have (x1/2.5 .. x40)."""
    return -math.log(2.5) < z < math.log(40)


class Frame:
    """One analysed picture, with its middle crops worked out only when needed."""

    def __init__(self, t, z, g):
        self.t, self.z, self.g = t, z, g
        self.sig = signature(centre_patch(g, 1))
        self.crops = {}

    def crop(self, k):
        if k not in self.crops:
            self.crops[k] = signature(centre_patch(self.g, k))
        return self.crops[k]


def big_jump(old, new, ks=CROPS, both=True):
    """Best (strength, ln zoom old->new) when the zoom changed a lot between them."""
    best = (0.0, None)
    for k in ks:
        mi, si = zoom_between(old.crop(k), new.sig)            # zoomed IN about k times
        if si > best[0]:
            best = (si, math.log(k) + mi)
        if both:
            mo, so = zoom_between(old.sig, new.crop(k))        # zoomed OUT about k times
            if so > best[0]:
                best = (so, mo - math.log(k))
    return best


class ZoomTracker:
    """Feed it every new frame; keeps Z = ln(total zoom since the first frame).
    A frame that matches nothing (flash, effects, a camera cut) is skipped: Z is held
    and the next frames are compared with it, with the last good one, and with the
    picture from the start of the watch, so the zoom isn't lost."""

    def __init__(self, ref_ms=30.0):
        self.ref_ms = ref_ms
        self.hist = []          # good frames, oldest first
        self.base = None        # first good frame of the watch (camera not zoomed yet)
        self.last = None        # the newest frame, matched or not
        self.cuts = 0

    def add(self, t, g):
        """g: captured square (grey uint8). Returns (Z, rate /s, strength, how);
        how = "" normal, "relink" (matched the frame before, which matched nothing),
        "weak" (only a weaker match to the frame before),
        "jump" (big zoom step), "cut" (no match - Z held)."""
        g = g.copy()
        if not self.hist:
            fr = Frame(t, 0.0, g)
            self.hist.append(fr)
            self.base = self.last = fr
            return 0.0, 0.0, 1.0, ""
        ref, last = self.hist[-1], self.last
        fr = Frame(t, ref.z, g)
        m, st = zoom_between(ref.sig, fr.sig)
        how, z = "", None
        if st >= CUT_STRENGTH:
            z = ref.z + m
        else:
            best = st
            ml, sl = (m, st) if last is ref else zoom_between(last.sig, fr.sig)
            best = max(best, sl)
            if last is not ref and sl >= CUT_STRENGTH:      # last frame matched nothing: carry on from it
                z, st, how = last.z + ml, sl, "relink"
            elif sl >= WEAK_STRENGTH:                       # a weaker match to the frame just before (heavy
                z, st, how = last.z + ml, sl, "weak"        # effects / blur): still better than losing the zoom
            if z is None:                                   # a big zoom step since the last good frame?
                sj, mj = big_jump(ref, fr)
                best = max(best, sj)
                if mj is not None and sj >= JUMP_STRENGTH and abs(mj) >= JUMP_MIN \
                        and believable(ref.z + mj - self.base.z):
                    z, st, how = ref.z + mj, sj, "jump"
            if z is None and self.base is not ref:          # or back to / zoomed from the start picture?
                sb, mb = big_jump(self.base, fr, ks=(1,) + CROPS, both=False)
                best = max(best, sb)
                if mb is not None and sb >= JUMP_STRENGTH and believable(mb):
                    z, st, how = self.base.z + mb, sb, "jump"
            if z is None:
                z, st, how = ref.z, best, "cut"
        fr.z = z
        self.last = fr
        if how == "cut":
            self.cuts += 1
            if t - ref.t > LOST_MS:                         # lost for a while: start afresh here
                self.hist = [fr]
            return z, 0.0, st, how
        if how == "":                                       # steadier reading against a frame ~ref_ms back
            j = len(self.hist) - 1
            while j > 0 and self.hist[j].t > t - self.ref_ms:
                j -= 1
            old = self.hist[j]
            if old is not ref and abs(z - old.z) < 0.35:
                mj, stj = zoom_between(old.sig, fr.sig)
                if stj >= CUT_STRENGTH and abs(old.z + mj - z) < 0.08:
                    z = old.z + mj
        fr.z = z
        prev = self.hist[0]
        for h in self.hist:                                 # rate over the last ~ref_ms
            if h.t >= t - self.ref_ms:
                prev = h
                break
        rate = (z - prev.z) / (t - prev.t) * 1000.0 if t > prev.t else 0.0
        self.hist.append(fr)
        while len(self.hist) > 2 and self.hist[1].t < t - 3 * self.ref_ms:
            self.hist.pop(0)
        return z, rate, st, how


class SmallLogPolar:
    """A cheaper, lower-resolution copy of signature()/zoom_between() for side measurements."""

    def __init__(self, n=128, ang=64, rad=96, r_min=3.0, r_max=60.0, up=16):
        self.n, self.rad, self.up = n, rad, up
        self.drho = math.log(r_max / r_min) / (rad - 1)
        th = np.linspace(-np.pi / 2, np.pi / 2, ang, endpoint=False)
        r = r_min * np.exp(self.drho * np.arange(rad))
        kx, ky = r[None, :] * np.cos(th)[:, None], r[None, :] * np.sin(th)[:, None]
        x0, y0 = np.floor(kx).astype(np.int64), np.floor(ky).astype(np.int64)
        fx, fy = kx - x0, ky - y0
        cols = n // 2 + 1
        idx, wts = [], []
        for dy, dx, w in ((0, 0, (1 - fy) * (1 - fx)), (0, 1, (1 - fy) * fx),
                          (1, 0, fy * (1 - fx)), (1, 1, fy * fx)):
            idx.append((((y0 + dy) % n) * cols + np.clip(x0 + dx, 0, cols - 1)).ravel())
            wts.append(w.ravel())
        self.idx, self.w = np.stack(idx), np.stack(wts)
        self.ang = ang
        self.hann = np.outer(np.hanning(n), np.hanning(n))
        self.rwin = np.hanning(rad)

    def sig(self, patch):
        p = patch.astype(np.float32)
        p -= p.mean()
        mag = np.abs(np.fft.rfft2(p * self.hann)).ravel()
        lp = np.log1p((mag[self.idx] * self.w).sum(0).reshape(self.ang, self.rad))
        lp -= lp.mean(1, keepdims=True)
        return np.fft.rfft(lp * self.rwin, axis=1)

    def between(self, a, b):
        cross = (b * np.conj(a)).sum(0)
        cross /= np.abs(cross) + 1e-12
        n = self.rad * self.up
        corr = np.fft.irfft(cross, n=n) * self.up
        k = int(np.argmax(corr))
        x, y, zz = corr[k - 1], corr[k], corr[(k + 1) % n]
        den = x - 2 * y + zz
        shift = (k + (0.5 * (x - zz) / den if den < 0 else 0.0)) / self.up
        if shift > self.rad / 2:
            shift -= self.rad
        return -shift * self.drho, float(y)


_SMALL = SmallLogPolar()


class HalfZoom:
    """Zoom of the top and bottom half of the picture, measured on their own.
    A real FOV zoom grows both halves alike; running/dashing forward grows the near floor
    (bottom half) much more than the far scenery (top half)."""

    def __init__(self):
        self.ref = [None, None]     # (signature, zoom) each half is compared against
        self.z = [0.0, 0.0]
        self.miss = [0, 0]          # frames each half could not be matched (too plain to measure)
        self.age = 0

    def add(self, g):
        cap = g.shape[0]
        h, q = cap // 2, cap // 4
        f = h // _SMALL.n
        sigs = [_SMALL.sig(shrink(g[:h, q:q + h], f)), _SMALL.sig(shrink(g[h:, q:q + h], f))]
        self.age += 1
        for i in (0, 1):
            if self.ref[i] is None:
                self.ref[i] = (sigs[i], self.z[i])
                continue
            m, st = _SMALL.between(self.ref[i][0], sigs[i])
            if st >= WEAK_STRENGTH:
                self.z[i] = self.ref[i][1] + m
            else:
                self.miss[i] += 1
            # small steps are read badly, so keep the old picture until the change is big enough
            if st < WEAK_STRENGTH or abs(m) > 0.15 or self.age >= 6:
                self.ref[i] = (sigs[i], self.z[i])
        if self.age >= 6:
            self.age = 0
        return self.z[0], self.z[1], self.miss[0], self.miss[1]


OUT_RATE = 0.2      # ln/s: it must be zooming out at least ~20 %/s right now
BIG_DROP = -math.log(0.85)   # one frame that zooms out 15 %+ is enough on its own
RISING_RATE = 1.0            # ln/s: still zooming in fast (~+10 % per 100 ms or more)


class QteJudge:
    """Decides, frame by frame, when the zoom-in has happened and the zoom-out started.
    Only a zoom it actually measured counts - a frame that matched nothing never does."""

    def __init__(self, zoom_in_min=None, zoom_out_pct=None, confirm=None, chained=False):
        self.in_min = math.log(zoom_in_min or ZOOM_IN_MIN)
        self.recent = []            # (t, z) of the last ZOOM_IN_MS, to see how fast it zoomed in
        self.peak_min = math.log(CHAIN_ZOOM_MIN if chained else FIRST_ZOOM_MIN)
        self.rising_t = None        # last time it was still zooming in fast
        self.out_drop = -math.log(1 - (zoom_out_pct or ZOOM_OUT_PCT) / 100.0)
        self.confirm = confirm or CONFIRM_FRAMES
        self.zmin, self.min_t = 0.0, None
        self.zoomed_at = None       # frame time the zoom-in counted
        self.peak = self.peak_t = None
        self.hits = 0
        self.fire = None
        self.last_z = None
        self.hrecent = []           # (t, top, bottom, top misses, bottom misses) of the last ZOOM_IN_MS
        self.hframes = 0            # frames with half readings since the zoom-in started
        self.h0 = self.hmax = None  # halves at the zoom-in start / highest since
        self.fakes = []             # (top, bottom) of zooms dropped because neither half grew

    def feed(self, t, z, rate, how, halves=None):
        """True on the frame the click should go out."""
        if self.fire is not None or how == "cut":
            return False
        last_z, self.last_z = self.last_z, z
        if halves is not None:
            self.hrecent.append((t,) + tuple(halves))
            while self.hrecent[0][0] < t - ZOOM_IN_MS:
                self.hrecent.pop(0)
            if self.hmax is not None:
                self.hmax = (max(self.hmax[0], halves[0]), max(self.hmax[1], halves[1]))
                self.hframes += 1
            self.hnow = halves
        if self.zoomed_at is None:
            self.recent.append((t, z))
            while self.recent[0][0] < t - ZOOM_IN_MS:
                self.recent.pop(0)
            lo_t, lo = min(self.recent, key=lambda p: p[1])
            if self.min_t is None or z < self.zmin:
                self.zmin, self.min_t = z, t
            if z - lo >= self.in_min:
                self.zmin, self.min_t = lo, lo_t          # the zoom-in started here
                self.zoomed_at = self.rising_t = t
                self.peak, self.peak_t = z, t
                if self.hrecent:
                    e = next((e for e in self.hrecent if e[0] >= lo_t), self.hrecent[-1])
                    self.h0 = e[1:]
                    self.hmax = (max(x[1] for x in self.hrecent if x[0] >= e[0]),
                                 max(x[2] for x in self.hrecent if x[0] >= e[0]))
                    self.hframes = sum(1 for x in self.hrecent if x[0] >= e[0])
            return False
        if z > self.peak:
            self.peak, self.peak_t = z, t
        if rate >= RISING_RATE:
            self.rising_t = t
        elif t - self.rising_t > ZOOM_HOLD_MAX_MS and self.peak - z < self.out_drop:
            # stayed at the top all that time (not even a slow zoom-out begun): not a QTE
            self.zoomed_at, self.hits, self.zmin, self.min_t = None, 0, z, t
            self.recent = [(t, z)]
            return False
        if self.peak - z >= self.out_drop and rate <= -OUT_RATE:
            self.hits += 1
        else:
            self.hits = 0
        big = how in ("", "jump") and last_z is not None and last_z - z >= BIG_DROP \
            and self.peak - z >= BIG_DROP
        if (self.hits >= self.confirm or big) and self.peak - self.zmin < self.peak_min:
            self.zoomed_at, self.recent, self.hits = None, [], 0      # too small to be a QTE
            self.zmin, self.min_t = z, t
            return False
        if (self.hits >= self.confirm or big) and HALVES_MIN > 0 and self.h0 is not None:
            top, bot = self.hmax[0] - self.h0[0], self.hmax[1] - self.h0[1]
            n = max(1, self.hframes)
            readable = [g for g, k in ((top, 2), (bot, 3)) if (self.hnow[k] - self.h0[k]) <= n / 2]
            need = math.log(HALVES_MIN)
            if self.peak - self.zmin < math.log(SMALL_ZOOM):
                fake = bool(readable) and min(readable) < need      # small zoom: both halves
            else:
                fake = max(top, bot) < need                         # big zoom: either half
            if fake:
                self.fakes.append((math.exp(top), math.exp(bot)))    # picture didn't really zoom
                self.zoomed_at, self.recent, self.hits = None, [], 0
                self.zmin, self.min_t, self.h0, self.hmax = z, t, None, None
                return False
        if self.hits >= self.confirm or big:
            self.fire = t
            return True
        return False


# ============================================================== watcher (own process)
def capture_box(client, sw, sh):
    """Square around the game's centre, the same share of the view on any screen
    (1024 px at 1440p, 768 at 1080p, 512 at 720p), clipped to the screen."""
    x, y, w, h = client
    k = max(2, min(6, round(4 * min(w, h) / 1440)))
    cap = k * N
    cx, cy = x + w // 2, y + h // 2
    x0 = min(max(0, cx - cap // 2), sw - cap)
    y0 = min(max(0, cy - cap // 2), sh - cap)
    return (x0, y0, x0 + cap, y0 + cap), cap


def watcher_process(conn):
    """Watches the screen only while a move is being watched; clicks from here
    (no hand-over delay) and reports each watch back to the macro."""
    dpi_aware()
    try:
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x8000)    # above normal
    except Exception:
        pass
    cam, kind = None, "gdi"
    try:
        import dxcam
        cam = dxcam.create(output_color="BGRA", processor_backend="numpy")
        kind = "fast"
    except Exception:
        log_error("[watcher] fast capture unavailable, using the slower kind:\n" + traceback.format_exc())
    gdi = GdiGrab()
    sw, sh = (cam.width, cam.height) if cam else (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    try:
        conn.send(("ready", kind))
    except Exception:
        return
    job = None
    while True:
        try:
            if job is None or conn.poll():
                msg = conn.recv()
                if msg[0] == "quit":
                    break
                if msg[0] == "cancel":
                    if job and not chain_idle(job):
                        finish(conn, job, "STOPPED (" + msg[1] + ")")
                        job = None
                    continue
                if msg[0] == "auto":
                    if job:
                        job["auto"] = msg[1]
                    continue
                if msg[0] == "watch":
                    _, key, press, client, auto = msg
                    if job and job["judge"].zoomed_at is not None:
                        job["presses"].append((key, press))      # QTE already going: keep it
                        continue
                    if job and not job["chain"]:
                        finish(conn, job, "replaced by a new press")
                    box, cap = capture_box(client, sw, sh)
                    job = {"key": key, "press": press, "box": box, "cap": cap, "auto": auto,
                           "tracker": ZoomTracker(), "judge": QteJudge(), "trace": [], "prev": None,
                           "halves": HalfZoom(),
                           "frames": 0, "work": 0.0, "worst": 0.0, "grab": 0.0, "clicks": [],
                           "lbtn": key_down(0x01), "presses": [], "sent": None, "kind": kind,
                           "fire_shown": None, "maxz": 0.0, "chain": 0, "chain_until": 0.0,
                           "start": press, "edges": []}
                    continue
            t_now = now_ms()
            jd = job["judge"]
            if jd.zoomed_at is None and job["chain"] and t_now > job["chain_until"]:
                job = None                                       # no further QTE after the click(s)
                continue
            if jd.zoomed_at is None and not job["chain"] and t_now > job["press"] + WATCH_MS:
                finish(conn, job, "no zoom")
                job = None
                continue
            if jd.zoomed_at is not None and t_now > jd.zoomed_at + ZOOMED_MAX_MS:
                finish(conn, job, "zoomed in but never zoomed out")
                job = None
                continue
            if not roblox_hwnd():
                if not chain_idle(job):
                    finish(conn, job, "STOPPED (Roblox not active)")
                job = None
                continue
            x0, y0, x1, y1 = job["box"]
            g0 = now_ms()
            if cam is not None:
                img = cam.grab(region=(x0, y0, x1, y1), copy=False)
                if img is None:
                    time.sleep(0.0005)
                    continue
                shown = cam._duplicator.latest_frame_ticks * 1000.0 / QPC_FREQ
            else:
                img = gdi.grab(x0, y0, x1 - x0, y1 - y0)
                shown = (g0 + now_ms()) / 2
                if img is None:
                    time.sleep(0.005)
                    continue
            if shown == job["prev"]:
                continue                                         # same frame as last time
            job["prev"] = shown
            w0 = now_ms()
            job["grab"] += w0 - g0
            lb = key_down(0x01)                                  # your own clicks (for the log)
            if lb and not job["lbtn"]:
                job["clicks"].append(w0)
                if w0 > job["start"] + YOU_CLICK_MS and jd.fire is None:
                    # you're clicking (M1 combo): the move is over, so stop watching it -
                    # this is where almost all the false clicks came from
                    job["lbtn"] = lb
                    if not chain_idle(job):
                        finish(conn, job, "you clicked - stopped watching")
                    job = None
                    continue
            job["lbtn"] = lb
            g = np.ascontiguousarray(img[:, :, 1])               # green channel is enough
            z, rate, st, how = job["tracker"].add(shown, g)
            job["edges"].append((shown, edges(g)))
            while job["edges"][0][0] < shown - 2000:
                job["edges"].pop(0)
            zt, zb, mt, mb = job["halves"].add(g)
            job["maxz"] = max(job["maxz"], z)
            fire = jd.feed(shown, z, rate, how, (zt, zb, mt, mb))
            spent = now_ms() - w0
            job["frames"] += 1
            job["work"] += spent
            job["worst"] = max(job["worst"], spent)
            job["trace"].append((shown, z, how[:1], st, zt, zb))
            if fire and scene_still(job["edges"], jd):
                if not chain_idle(job):
                    finish(conn, job, "ignored (the scene didn't zoom - effects grew over it)")
                job = None
                continue
            if fire:
                job["fire_shown"] = shown
                if job["auto"]:
                    stop = wait_for_click(conn, job, shown + CLICK_DELAY_MS)
                    if stop == "quit":
                        break
                    if stop:
                        finish(conn, job, "STOPPED (" + stop + ")")
                    elif roblox_hwnd():
                        job["sent"] = now_ms()
                        click()
                        finish(conn, job, "CLICKED")
                        if CHAIN_MS > 0:                         # watch on for the next QTE in a chain
                            next_in_chain(job)
                            continue
                    else:
                        finish(conn, job, "not clicked (Roblox not active)")
                else:                                            # auto OFF: log your own clicks a bit longer
                    end = now_ms() + 1000
                    while now_ms() < end:
                        lb = key_down(0x01)
                        if lb and not job["lbtn"]:
                            job["clicks"].append(now_ms())
                        job["lbtn"] = lb
                        time.sleep(0.001)
                    finish(conn, job, "auto-click OFF (you click)")
                job = None
        except (EOFError, BrokenPipeError, ConnectionError):
            break                                                # the macro closed
        except Exception:
            log_error("[watcher] " + traceback.format_exc())
            if job:
                try:
                    finish(conn, job, "glitch")
                except Exception:
                    break
                job = None
            try:
                if cam is not None:
                    cam.release()
                import dxcam
                cam = dxcam.create(output_color="BGRA", processor_backend="numpy")
            except Exception:
                cam = None
    try:
        if cam is not None:
            cam.release()
    except Exception:
        pass


def wait_for_click(conn, job, t):
    """Precise wait until t, still listening to the macro. Returns None (go
    ahead), a stop reason, or "quit"."""
    while True:
        while conn.poll():
            msg = conn.recv()
            if msg[0] == "quit":
                return "quit"
            if msg[0] == "cancel":
                return msg[1]
            if msg[0] == "auto" and not msg[1]:
                return "auto-click turned OFF"
            if msg[0] == "watch":
                job["presses"].append((msg[1], msg[2]))
        r = t - now_ms()
        if r <= 0:
            return None
        if r > 2.5:
            time.sleep(min(r - 1.5, 5) / 1000.0)


def edges(g):
    """Small edge picture of a frame (128 x 128, unit length) for the scene check."""
    f = g.shape[0] // 128
    a = g[:128 * f, :128 * f].reshape(128, f, 128, f).sum(axis=(1, 3), dtype=np.uint32).astype(np.float32)
    gy, gx = np.gradient(a)
    e = np.hypot(gx, gy)
    e -= e.mean()
    return e / (np.sqrt((e * e).sum()) + 1e-9)


def scene_still(hist, jd):
    """True if the picture at the zoom's peak still matches the one from before the zoom at
    NORMAL size - so the scene never zoomed, something just grew over it (shockwave rings
    and speed lines around your character). A real zoom scores ~0.0-0.2 here, rings 0.45+."""
    if len(hist) < 2 or jd.min_t is None or jd.peak_t is None:
        return False
    top = min(hist, key=lambda p: abs(p[0] - jd.peak_t))
    pres = [e for t, e in hist if jd.min_t - 200 <= t <= jd.min_t]     # just before it began (the
    return any(float((e * top[1]).sum()) >= STILL_MAX for e in pres)    # hit flash can blur one)


def chain_idle(job):
    """Already clicked, now only waiting in case another QTE follows (nothing to log)."""
    return job["chain"] > 0 and job["judge"].zoomed_at is None


def next_in_chain(job):
    """After a click: same move, same camera tracking, fresh QTE judge."""
    job["chain"] += 1
    job["chain_until"] = now_ms() + CHAIN_MS
    job["start"] = now_ms() + 200                    # (not counting the macro's own click)
    job["judge"] = QteJudge(chained=True)
    job.update(trace=[], clicks=[], presses=[], sent=None, fire_shown=None,
               frames=0, work=0.0, worst=0.0, grab=0.0)


def finish(conn, job, result):
    """Report one watched move to the macro (which writes the log line)."""
    p = job["press"]
    jd = job["judge"]
    rel = lambda t: None if t is None else round(t - p, 1)
    trace = job["trace"]
    # trim the long still part before the zoom so the log stays readable
    start = 0
    if jd.min_t is not None and jd.zoomed_at is not None:
        while start < len(trace) and trace[start][0] < jd.min_t - 60:
            start += 1
    tr = " ".join(f"{t - p:.0f}:{math.exp(z):.2f}" + (f"{h}{st * 100:.0f}" if h else "")
                  for t, z, h, st, *_ in trace[start:])
    halves = None
    if jd.zoomed_at is not None and trace:
        def at(tq):
            return next((e for e in trace if e[0] >= tq), trace[-1])
        e0, e1 = at(jd.min_t), at(jd.peak_t)
        halves = (math.exp(e1[4] - e0[4]), math.exp(e1[5] - e0[5]))
    info = {
        "key": job["key"] + (f" (QTE #{job['chain'] + 1} in a row)" if job["chain"] else ""),
        "result": result, "kind": job["kind"],
        "zoom_start": rel(jd.min_t) if jd.zoomed_at is not None else None,
        "zoomed_at": rel(jd.zoomed_at),
        "peak": math.exp(jd.peak) / math.exp(jd.zmin) if jd.peak is not None else math.exp(job["maxz"]),
        "halves": halves, "fakes": jd.fakes,
        "peak_t": rel(jd.peak_t), "fire": rel(job["fire_shown"]), "sent": rel(job["sent"]),
        "delay": CLICK_DELAY_MS, "clicks": [rel(c) for c in job["clicks"]],
        "presses": [(k, rel(t)) for k, t in job["presses"]],
        "frames": job["frames"], "avg": job["work"] / max(1, job["frames"]), "worst": job["worst"],
        "grab": job["grab"] / max(1, job["frames"]), "cuts": job["tracker"].cuts,
        "trace": tr,
    }
    conn.send(("done", info))


class Watcher:
    """The macro's side of the watcher process."""

    def __init__(self, on_done):
        import multiprocessing as mp
        self.on_done = on_done
        self.kind = None
        self.alive = False
        self.conn, child = mp.Pipe()
        self.proc = mp.Process(target=watcher_process, args=(child,), daemon=True)
        self.proc.start()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            try:
                msg = self.conn.recv()
            except Exception:
                self.alive = False
                log_error("watcher stopped - no QTE clicks until reload (Ctrl+F10)")
                return
            if msg[0] == "ready":
                self.kind, self.alive = msg[1], True
            elif msg[0] == "done":
                try:
                    self.on_done(msg[1])
                except Exception:
                    log_error("result: " + traceback.format_exc())

    def send(self, *msg):
        try:
            self.conn.send(msg)
        except Exception:
            self.alive = False

    def stop(self):
        self.send("quit")


# ============================================================== the macro
VK = {"F10": 0x79, "ENTER": 0x0D, "ESC": 0x1B, "SLASH": 0xBF,
      "CTRL": 0x11, "SHIFT": 0x10, "ALT": 0x12}


def arm_vks():
    out = set()
    for ch in ARM_KEYS.upper():
        if ch.isalnum():
            out.add(ord(ch))
    return out


def log_run(text):
    return                                   # this version keeps no log files
    try:
        if os.path.exists(RUN_LOG) and os.path.getsize(RUN_LOG) > 5_000_000:
            os.replace(RUN_LOG, RUN_LOG + ".old")
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
    except OSError:
        pass


def describe(info):
    """One run -> log text (first line = summary, then details)."""
    f = lambda v: "-" if v is None else f"+{v:.0f}"
    head = f"{time.strftime('%H:%M:%S')}  key {info['key']}  {info['result']}"
    lines = [head]
    if info["zoomed_at"] is not None:
        lines.append(f"      zoom-in from {f(info['zoom_start'])} ms, counted {f(info['zoomed_at'])}, "
                     f"peak x{info['peak']:.2f} at {f(info['peak_t'])}"
                     + (f"  (top half x{info['halves'][0]:.2f}, bottom half x{info['halves'][1]:.2f})"
                        if info.get("halves") else ""))
        if info["fire"] is not None:
            s = f"      zoom-out seen {f(info['fire'])} ms (frame shown)"
            if info["sent"] is not None:
                s += f", click sent {f(info['sent'])} = {info['sent'] - info['fire']:.1f} ms after (delay {info['delay']})"
            lines.append(s)
    else:
        lines.append(f"      biggest zoom seen x{info['peak']:.2f} (needs x{ZOOM_IN_MIN:.2f} within {ZOOM_IN_MS} ms)")
    if info.get("fakes"):
        lines.append("      ignored (picture didn't really zoom): " + ", ".join(
            f"top half x{t:.2f} / bottom half x{b:.2f}" for t, b in info["fakes"]))
    if info["clicks"]:
        lines.append("      your clicks: " + ", ".join(f(c) for c in info["clicks"]))
    if info["presses"]:
        lines.append("      keys during the QTE: " + ", ".join(f"{k} {f(t)}" for k, t in info["presses"]))
    lines.append(f"      frames {info['frames']}, work {info['avg']:.1f} ms avg / {info['worst']:.1f} worst, "
                 f"grab {info['grab']:.1f} ms, cuts {info['cuts']}, capture {info['kind']}")
    if info["trace"]:
        lines.append("      trace (ms after press:zoom; j=big jump, r=re-linked, w=weak match, c=no match/held, + match %): " + info["trace"])
    return "\n".join(lines)


class Macro:
    def __init__(self, ui):
        self.ui = ui
        self.auto = True
        self.paused = False
        self.down = set()
        self.arm = arm_vks()
        self.watcher = Watcher(self.on_done)

    # ---------------- keyboard (runs in the hook thread: must be quick) ----------------
    def on_key(self, vk, down, injected):
        """Return True to keep the key from the game."""
        if injected:
            return False
        if not down:
            self.down.discard(vk)
            return False
        repeat = vk in self.down
        self.down.add(vk)
        ctrl, shift = key_down(VK["CTRL"]), key_down(VK["SHIFT"])
        if vk == VK["F10"] and ctrl and shift:
            self.ui.quit()
            return True
        if not roblox_hwnd():
            return False
        if self.paused:
            if vk in (VK["ENTER"], VK["ESC"]):
                self.resume()
            return False
        if vk == VK["SLASH"]:
            self.paused = True
            self.watcher.send("cancel", "chat pause")
            self.ui.tip("QTE macro paused (chat)", 0)
            return False
        if vk in self.arm:                               # a move: always reaches the game
            if not repeat:
                client = roblox_client()
                if client:
                    self.watcher.send("watch", chr(vk), now_ms(), client, self.auto)
            return False
        if vk == VK["F10"]:
            if repeat:
                return True
            if ctrl:
                self.ui.reload()
            else:
                self.auto = not self.auto
                self.watcher.send("auto", self.auto)
                self.ui.tip("QTE auto-click " + ("ON" if self.auto else "OFF (watching + logging only)"), 1500)
            return True
        return False

    def resume(self):
        if self.paused:
            self.paused = False
            self.ui.tip("QTE macro resumed", 800)

    def on_done(self, info):
        log_run(describe(info))
        if not SHOW_TIPS or info["zoomed_at"] is None:
            return
        if info["result"] == "CLICKED":
            self.ui.tip(f"QTE click  (zoom x{info['peak']:.1f}, out seen +{info['fire']:.0f} ms)", 1200)
        else:
            self.ui.tip(f"QTE: {info['result']}", 1500)


# ============================================================== keyboard hook thread
class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)


def run_hook(macro):
    def proc(code, wparam, lparam):
        try:
            if code == 0:
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                down = wparam in (0x100, 0x104)          # WM_KEYDOWN / WM_SYSKEYDOWN
                if macro.on_key(k.vkCode, down, bool(k.flags & 0x10)):
                    return 1                             # keep this key from the game
        except Exception:
            log_error("key hook: " + traceback.format_exc())
        return user32.CallNextHookEx(None, code, wparam, lparam)

    cb = HOOKPROC(proc)
    run_hook.cb = cb                                     # keep it alive
    hook = user32.SetWindowsHookExW(13, ctypes.cast(cb, ctypes.c_void_p), kernel32.GetModuleHandleW(None), 0)
    if not hook:
        log_error(f"keyboard hook failed (error {ctypes.get_last_error()})")
        return
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        pass


# ============================================================== tray icon (by the clock)
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", ctypes.c_void_p), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", ctypes.c_void_p), ("szTip", ctypes.c_wchar * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", ctypes.c_wchar * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", ctypes.c_void_p)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", ctypes.c_void_p), ("hbmColor", ctypes.c_void_p)]


shell32 = ctypes.WinDLL("shell32")
for fn, res, args in [
    (shell32.Shell_NotifyIconW, wt.BOOL, [wt.DWORD, ctypes.c_void_p]),
    (user32.RegisterClassW, wt.WORD, [ctypes.c_void_p]),
    (user32.CreateWindowExW, ctypes.c_void_p, [wt.DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p, wt.DWORD, ctypes.c_int,
                                               ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]),
    (user32.DefWindowProcW, ctypes.c_ssize_t, [ctypes.c_void_p, wt.UINT, wt.WPARAM, wt.LPARAM]),
    (user32.RegisterWindowMessageW, wt.UINT, [ctypes.c_wchar_p]),
    (user32.CreatePopupMenu, ctypes.c_void_p, []),
    (user32.AppendMenuW, wt.BOOL, [ctypes.c_void_p, wt.UINT, ctypes.c_size_t, ctypes.c_wchar_p]),
    (user32.TrackPopupMenu, wt.BOOL, [ctypes.c_void_p, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_void_p, ctypes.c_void_p]),
    (user32.DestroyMenu, wt.BOOL, [ctypes.c_void_p]),
    (user32.GetCursorPos, wt.BOOL, [ctypes.POINTER(wt.POINT)]),
    (user32.SetForegroundWindow, wt.BOOL, [ctypes.c_void_p]),
    (user32.GetSystemMetrics, ctypes.c_int, [ctypes.c_int]),
    (user32.CreateIconIndirect, ctypes.c_void_p, [ctypes.POINTER(ICONINFO)]),
    (user32.LoadIconW, ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]),
    (user32.TranslateMessage, wt.BOOL, [ctypes.c_void_p]),
    (user32.DispatchMessageW, ctypes.c_ssize_t, [ctypes.c_void_p]),
    (gdi32.CreateBitmap, ctypes.c_void_p, [ctypes.c_int, ctypes.c_int, wt.UINT, wt.UINT, ctypes.c_void_p]),
]:
    fn.restype, fn.argtypes = res, args


def make_tray_icon():
    """A dark-red ring with a black middle, drawn here - no icon file needed."""
    n = user32.GetSystemMetrics(49) or 16
    yy, xx = np.mgrid[0:n, 0:n] + 0.5
    d = np.hypot(xx - n / 2, yy - n / 2)
    disc = np.clip(n / 2 - 0.5 - d + 0.5, 0, 1)
    hole = np.clip(n * 0.24 - d + 0.5, 0, 1)
    px = np.zeros((n, n, 4), np.float64)
    red = np.array([0x20, 0x18, 0xC8], np.float64)              # BGR
    px[..., :3] = red * (1 - hole[..., None]) + 16 * hole[..., None]
    px[..., 3] = 255 * disc
    px = px.round().astype(np.uint8)
    screen = user32.GetDC(None)
    bi = (ctypes.c_int32 * 10)(40, n, -n, 0, 0, 0, 0, 0, 0, 0)
    ctypes.memmove(ctypes.addressof(bi) + 12, (ctypes.c_uint16 * 2)(1, 32), 4)
    bits = ctypes.c_void_p()
    color = gdi32.CreateDIBSection(screen, bi, 0, ctypes.byref(bits), None, 0)
    user32.ReleaseDC(None, screen)
    mask = gdi32.CreateBitmap(n, n, 1, 1, None)
    icon = None
    if color and mask and bits.value:
        ctypes.memmove(bits.value, px.tobytes(), n * n * 4)
        icon = user32.CreateIconIndirect(ctypes.byref(ICONINFO(True, 0, 0, mask, color)))
    for b in (color, mask):
        if b:
            gdi32.DeleteObject(b)
    return icon or user32.LoadIconW(None, ctypes.c_void_p(32512))


class Tray:
    """Icon by the clock: right-click (or click) it -> Reload / Exit. Runs its own thread."""
    WM_TRAY = 0x8001
    CMD_RELOAD, CMD_EXIT = 1, 2

    def __init__(self, ui):
        self.ui, self.hwnd, self.nid = ui, None, None
        self.proc = WNDPROC(self._proc)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            hinst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW(lpfnWndProc=self.proc, hInstance=hinst, lpszClassName="KokuSenTray")
            user32.RegisterClassW(ctypes.byref(wc))
            self.hwnd = user32.CreateWindowExW(0, "KokuSenTray", "koku-sen", 0, 0, 0, 0, 0,
                                               None, None, hinst, None)   # never shown
            if not self.hwnd:
                return log_error(f"tray icon: no window (error {ctypes.get_last_error()})")
            self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd, nid.uID, nid.uFlags = self.hwnd, 1, 0x1 | 0x2 | 0x4
            nid.uCallbackMessage, nid.hIcon = self.WM_TRAY, make_tray_icon()
            nid.szTip = "koku-sen - right-click to close"
            self.nid = nid
            self._add()
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            log_error("tray icon: " + traceback.format_exc())

    def _add(self):
        if self.nid is not None and not shell32.Shell_NotifyIconW(0, ctypes.byref(self.nid)):
            log_error("tray icon: Windows refused to add it")

    def remove(self):
        try:
            if self.nid is not None:
                shell32.Shell_NotifyIconW(2, ctypes.byref(self.nid))
        except Exception:
            pass

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == self.WM_TRAY:
                if (lp & 0xFFFF) in (0x0202, 0x0205):
                    self._menu()
                return 0
            if msg == getattr(self, "taskbar_created", -1):
                self._add()
                return 0
        except Exception:
            log_error("tray icon: " + traceback.format_exc())
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _menu(self):
        m = user32.CreatePopupMenu()
        user32.AppendMenuW(m, 0x1, 0, "koku-sen")
        user32.AppendMenuW(m, 0x800, 0, None)
        user32.AppendMenuW(m, 0x0, self.CMD_RELOAD, "Reload  (Ctrl+F10)")
        user32.AppendMenuW(m, 0x0, self.CMD_EXIT, "Exit  (Ctrl+Shift+F10)")
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(m, 0x0100 | 0x0080 | 0x0002, p.x, p.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, 0, 0, 0)
        user32.DestroyMenu(m)
        if cmd == self.CMD_EXIT:
            self.ui.quit()
        elif cmd == self.CMD_RELOAD:
            self.ui.reload()


# ============================================================== UI (tips only)
class UI:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.withdraw()
        self.q = queue.Queue()
        self.macro = None
        self.tip_win, self.tip_lbl = self._overlay("#202020", 0.92, ("Segoe UI", 9))
        self.tip_until = 0
        self.root.after(15, self._pump)
        self.root.after(30, self._click_tick)
        self.tray = Tray(self)

    def _overlay(self, bg, alpha, font):
        tk = self.tk
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.0)
        w.configure(bg=bg)
        lbl = tk.Label(w, bg=bg, fg="#FFFFFF", font=font, justify="left", padx=5, pady=1)
        lbl.pack()
        w.geometry("+-3000+-3000")
        w.update_idletasks()
        hwnd = user32.GetParent(w.winfo_id()) or w.winfo_id()
        ex = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000)   # layered, click-through, toolwindow, no-activate
        user32.ShowWindow(hwnd, 4)
        w.alpha = alpha
        return w, lbl

    def tip(self, text, ms):
        self.q.put(("tip", text, ms))

    def quit(self):
        self.q.put(("quit",))

    def reload(self):
        self.q.put(("reload",))

    def _pump(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "tip":
                    self.tip_lbl.configure(text=item[1])
                    self.tip_win.geometry("+20+70")          # under the Miku macro's tips
                    self.tip_win.attributes("-alpha", self.tip_win.alpha)
                    self.tip_until = now_ms() + (item[2] if item[2] else 10 ** 9)
                elif item[0] == "quit":
                    return self._quit()
                elif item[0] == "reload":
                    return self._reload()
        except queue.Empty:
            pass
        except Exception:
            log_error("UI: " + traceback.format_exc())
        if self.tip_until and now_ms() > self.tip_until:
            self.tip_win.attributes("-alpha", 0.0)
            self.tip_until = 0
        self.root.after(15, self._pump)

    def _click_tick(self):
        try:
            if self.macro and self.macro.paused and roblox_hwnd() and (key_down(0x01) or key_down(0x02)):
                self.macro.resume()
        except Exception:
            pass
        self.root.after(30, self._click_tick)

    def _quit(self):
        self.tray.remove()
        try:
            self.macro.watcher.stop()
        except Exception:
            pass
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
        self.root.destroy()
        os._exit(0)

    def _reload(self):
        self.tray.remove()
        try:
            self.macro.watcher.stop()
            os.remove(PID_FILE)
        except Exception:
            pass
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=HERE)
        self.root.destroy()
        os._exit(0)


# ============================================================== start
def close_old_copies():
    """Only one copy of this macro at a time."""
    try:
        with open(PID_FILE) as f:
            old = int(f.read().strip() or 0)
        if old and old != os.getpid():
            h = kernel32.OpenProcess(0x0001 | 0x1000, False, old)
            if h:
                buf = ctypes.create_unicode_buffer(520)
                n = wt.DWORD(520)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and "python" in buf.value.lower():
                    kernel32.TerminateProcess(h, 0)
                kernel32.CloseHandle(h)
    except (OSError, ValueError):
        pass
    try:
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass


def main():
    dpi_aware()
    sys.setswitchinterval(0.0005)
    close_old_copies()
    ui = UI()
    macro = Macro(ui)
    ui.macro = macro
    threading.Thread(target=run_hook, args=(macro,), daemon=True).start()
    ui.tip(f"koku-sen loaded - auto-click ON (moves: {ARM_KEYS})\n"
           "F10 = on/off  |  Ctrl+F10 = reload  |  Ctrl+Shift+F10 = exit", 3500)

    def check_watcher():
        if not macro.watcher.alive:
            log_error("watcher didn't start within 10 s")
            ui.tip("!! QTE watcher didn't start - no clicks. Try Ctrl+F10", 10000)
        elif macro.watcher.kind != "fast":
            ui.tip("QTE note: fast screen capture isn't available - using the slower kind", 6000)
    ui.root.after(10000, check_watcher)
    ui.root.mainloop()


# ============================================================== self test (no windows)
def synthetic_run(zmax, t_in, hold, t_out, fps=165, shake=0.0, seed=1, cap=4 * N):
    """Zooms a made-up textured picture in and out, like the game camera, and runs
    the real tracker + judge on it. Returns (click time - zoom-out start, peak read)."""
    rng = np.random.default_rng(seed)
    big = 2048
    tex = rng.normal(0, 1, (big // 8, big // 8))
    tex = np.kron(tex, np.ones((8, 8)))                       # blocky texture ...
    yy, xx = np.mgrid[0:big, 0:big]
    tex += 0.8 * np.sign(np.sin(xx / 37.0) * np.sin(yy / 37.0))   # ... plus a checker floor
    tex = (tex - tex.min()) / (tex.max() - tex.min()) * 200 + 20
    u = np.arange(cap) - cap / 2 + 0.5
    UX, UY = np.meshgrid(u, u)

    def frame(z, sx, sy):
        x = np.clip(big / 2 + UX / z + sx, 0, big - 2)
        y = np.clip(big / 2 + UY / z + sy, 0, big - 2)
        x0, y0 = x.astype(int), y.astype(int)
        fx, fy = x - x0, y - y0
        v = (tex[y0, x0] * (1 - fx) + tex[y0, x0 + 1] * fx) * (1 - fy) + \
            (tex[y0 + 1, x0] * (1 - fx) + tex[y0 + 1, x0 + 1] * fx) * fy
        return np.clip(v + rng.normal(0, 2, v.shape), 0, 255).astype(np.uint8)

    lz = math.log(zmax)
    ease = lambda x: 0.5 - 0.5 * math.cos(math.pi * min(1.0, max(0.0, x)))
    t_in0, out0 = 100.0, 100.0 + t_in + hold

    def zf(t):
        if t < t_in0:
            return 1.0
        if t < t_in0 + t_in:
            return math.exp(lz * ease((t - t_in0) / t_in))
        if t < out0:
            return zmax
        return math.exp(lz * (1 - ease((t - out0) / t_out)))

    tr, jd = ZoomTracker(), QteJudge()
    peak, hist = 0.0, []
    for i in range(int((out0 + t_out + 200) * fps / 1000)):
        t = i * 1000.0 / fps
        g = frame(zf(t), rng.normal(0, shake), rng.normal(0, shake))
        z, rate, st, how = tr.add(t, g)
        peak = max(peak, z)
        hist.append((t, edges(g)))
        if jd.feed(t, z, rate, how):
            return (None if scene_still(hist, jd) else t - out0), math.exp(peak)
    return None, math.exp(peak)


def selftest():
    """py koku-sen.pyw --selftest : checks the parts work on this PC, then exits. Opens no windows."""
    dpi_aware()
    print("Python", sys.version.split()[0], sys.executable)
    print("numpy", np.__version__)
    ok = True
    for name, prm in [("x5 zoom, 150 ms in, 300 hold, 400 out", (5.5, 150, 300, 400)),
                      ("x3, 300 in, slow 1500 out", (3.0, 300, 150, 1500)),
                      ("x5 instant snap-in, 300 hold, 400 out", (5.5, 1, 300, 400)),
                      ("x2.5 smallish, 200 in, 300 out", (2.5, 200, 0, 300))]:
        late, peak = synthetic_run(*prm, shake=2.0)
        print(f"detector, {name}: " + ("NO CLICK" if late is None else f"click {late:+.0f} ms after zoom-out began")
              + f" (zoom read x{peak:.2f})")
        ok &= late is not None
    late, peak = synthetic_run(1.0, 100, 500, 100, shake=4.0)
    print(f"detector, no zoom + camera shake: {'no click (good)' if late is None else 'CLICKED (bad)'}")
    ok &= late is None
    late, peak = synthetic_run(1.6, 800, 300, 600, shake=2.0)
    print(f"detector, gentle x1.6 camera push (not a QTE): {'no click (good)' if late is None else 'CLICKED (bad)'}")
    ok &= late is None
    try:                                   # only starts the capture; never grabs the screen
        import dxcam
        cam = dxcam.create(output_color="BGRA", processor_backend="numpy")
        print(f"fast capture: ok ({cam.width}x{cam.height})")
        cam.release()
    except Exception as e:
        print("fast capture: NOT available -", e)
        ok = False
    g = (np.random.default_rng(0).random((4 * N, 4 * N)) * 255).astype(np.uint8)
    tr = ZoomTracker()
    t1 = time.perf_counter()
    for i in range(100):
        tr.add(i * 5.0, g)
    print(f"work per frame: {(time.perf_counter() - t1) / 100 * 1000:.1f} ms")
    h = user32.SetWindowsHookExW(13, ctypes.cast(HOOKPROC(lambda c, wp, lp: user32.CallNextHookEx(None, c, wp, lp)), ctypes.c_void_p),
                                 kernel32.GetModuleHandleW(None), 0)
    print("keyboard hook:", "ok" if h else f"FAILED ({ctypes.get_last_error()})")
    if h:
        user32.UnhookWindowsHookEx(h)
    print("SELFTEST", "PASSED" if ok else "FAILED")


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if "--selftest" in sys.argv:
        selftest()
        sys.exit(0)
    try:
        main()
    except Exception:
        log_error("macro stopped:\n" + traceback.format_exc())
        raise
