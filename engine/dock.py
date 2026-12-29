"""Keeps the real Blender window exactly over its panel in the workspace window: no title bar, moves and hides with it."""
import os, sys, time, ctypes, threading, subprocess
from common import *
import win32gui, win32con, win32process
TITLE = "Arena Workspace"; u = ctypes.windll.user32
try: u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))          # work in real pixels on scaled screens
except Exception: pass

def top_windows(test):
    out = []
    def f(h, _):
        if win32gui.IsWindowVisible(h) and test(h): out.append(h)
    win32gui.EnumWindows(f, None); return out
def host():
    """the workspace window itself: the app window this program opened, not an ordinary browser tab"""
    L = top_windows(lambda h: win32gui.GetClassName(h) == "Chrome_WidgetWin_1" and win32gui.GetWindowText(h).startswith(TITLE) and " - " not in win32gui.GetWindowText(h)); return L[0] if L else None
def page(h):
    """the part of that window where the page is drawn"""
    out = []
    def f(c, _):
        if win32gui.GetClassName(c) == "Chrome_RenderWidgetHostHWND": out.append(c)
        return True
    try: win32gui.EnumChildWindows(h, f, None)
    except win32gui.error: pass
    return max(out, key=lambda c: win32gui.GetWindowRect(c)[2]-win32gui.GetWindowRect(c)[0], default=h)

class Dock:
    def __init__(s): s.proc = None; s.film = None; s.rect = None; s.want = False; s.hwnd = None; s.last = None; s.state = "closed"; s.floating = False; s.run = threading.Event(); threading.Thread(target=s.loop, daemon=True).start()
    def alive(s): return bool(s.proc and s.proc.poll() is None)
    def open(s, film, url, key, shot):
        """start Blender on this film's live stage"""
        s.close(); s.film = film.name; s.hwnd = s.last = None; log = open(os.path.join(RUN, "blender.log"), "w", encoding="utf-8", errors="replace")
        g = ["--window-geometry", "80", "80", "900", "900"]; s.proc = subprocess.Popen([BLENDER, "--factory-startup", *g, "-P", film.p("animation/stage.py"), "--", f"url={url}", f"key={key}", *([f"shot={shot}"] if shot else [])], cwd=film.dir, env=clean_env(), stdout=log, stderr=log, creationflags=NOWIN); s.state = "opening"
    def close(s):
        p, s.proc, s.hwnd, s.state = s.proc, None, None, "closed"
        if p and p.poll() is None:
            p.terminate()
            try: p.wait(4)
            except subprocess.TimeoutExpired: p.kill()
    def place(s, r): s.rect = r; s.want = bool(r and r.get("show"))
    def loop(s):
        while True:
            try: s.step()
            except Exception: pass
            time.sleep(.012 if s.want and s.hwnd else .1)
    def step(s):
        if not s.alive():
            if s.proc: s.state = "closed"; s.proc = None; s.hwnd = None
            return
        if not s.hwnd:
            pid = s.proc.pid; L = top_windows(lambda h: win32process.GetWindowThreadProcessId(h)[1] == pid and win32gui.GetClassName(h).startswith("GHOST"))
            if not L: return
            s.hwnd = L[0]; s.state = "open"
        H = host()
        if not H or s.floating:
            if s.last and s.last != "free": s.free()
            return
        if s.last is None or s.last == "free":                                   # take the frame off and tie it to the workspace window
            st = win32gui.GetWindowLong(s.hwnd, win32con.GWL_STYLE); st &= ~(win32con.WS_CAPTION | win32con.WS_THICKFRAME | win32con.WS_SYSMENU | win32con.WS_MINIMIZEBOX | win32con.WS_MAXIMIZEBOX); win32gui.SetWindowLong(s.hwnd, win32con.GWL_STYLE, st | win32con.WS_POPUP)
            ex = win32gui.GetWindowLong(s.hwnd, win32con.GWL_EXSTYLE); win32gui.SetWindowLong(s.hwnd, win32con.GWL_EXSTYLE, (ex & ~win32con.WS_EX_APPWINDOW) | win32con.WS_EX_TOOLWINDOW); f = u.SetWindowLongPtrW; f.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]; f(s.hwnd, -8, H); s.last = ()
        r = s.rect; show = s.want and r and not win32gui.IsIconic(H)
        if not show:
            if win32gui.IsWindowVisible(s.hwnd) and s.last != "hidden": win32gui.ShowWindow(s.hwnd, win32con.SW_HIDE)
            s.last = "hidden"; return
        x, y = win32gui.ClientToScreen(page(H), (0, 0)); k = r["dpr"]; now = (round(x+r["x"]*k), round(y+r["y"]*k), round(r["w"]*k), round(r["h"]*k))
        up = win32gui.GetWindow(H, win32con.GW_HWNDPREV)                      # the window right above ours must be Blender: an owner alone does not raise it
        if now != s.last or s.below(H): win32gui.SetWindowPos(s.hwnd, up if up and up != s.hwnd else 0, *now, win32con.SWP_NOACTIVATE | win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW); s.last = now
    def below(s, H):
        h = win32gui.GetWindow(H, win32con.GW_HWNDNEXT); n = 0
        while h and n < 400:
            if h == s.hwnd: return True
            h = win32gui.GetWindow(h, win32con.GW_HWNDNEXT); n += 1
        return False
    def free(s):
        """an ordinary window again"""
        f = u.SetWindowLongPtrW; f.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]; f(s.hwnd, -8, None)
        st = win32gui.GetWindowLong(s.hwnd, win32con.GWL_STYLE) & ~win32con.WS_POPUP; win32gui.SetWindowLong(s.hwnd, win32con.GWL_STYLE, st | win32con.WS_OVERLAPPEDWINDOW); ex = win32gui.GetWindowLong(s.hwnd, win32con.GWL_EXSTYLE); win32gui.SetWindowLong(s.hwnd, win32con.GWL_EXSTYLE, (ex | win32con.WS_EX_APPWINDOW) & ~win32con.WS_EX_TOOLWINDOW)
        win32gui.SetWindowPos(s.hwnd, 0, 120, 90, 1100, 860, win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW); s.last = "free"
