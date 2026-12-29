"""Double-click to open the Arena workspace. If it is already running, only its window is opened again."""
import os, sys, json, subprocess, urllib.request
E = os.path.dirname(os.path.abspath(__file__)); RUN = os.path.join(E, ".run"); os.makedirs(RUN, exist_ok=True); sys.path.insert(0, os.path.join(E, "engine"))
def running():
    try:
        r = json.load(open(os.path.join(RUN, "server.json"))); ok = urllib.request.urlopen(f"http://127.0.0.1:{r['port']}/hello", timeout=2).read() == b"arena"; return r if ok else None
    except Exception: return None
try:
    import aiohttp, win32gui                                   # both must be there; a clear message beats a window that never comes
    r = running()
    if r:
        import server
        class A: url, key = f"http://127.0.0.1:{r['port']}", r["key"]
        server.window(A); server.fill()
    else:
        log = open(os.path.join(RUN, "server.log"), "w", encoding="utf-8"); py = os.path.join(os.path.dirname(sys.executable), "python.exe"); subprocess.Popen([py, "-B", os.path.join(E, "engine", "server.py")], cwd=E, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=0x08000000)
except ImportError as e:
    import ctypes; ctypes.windll.user32.MessageBoxW(0, f"The workspace needs a Python part that is missing: {e.name}\n\nInstall it with:\npython -m pip install aiohttp pywin32 mcp pymupdf", "Arena Workspace", 0x10)
