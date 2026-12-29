"""Paths and small helpers shared by the engine."""
import os, sys, json, time, subprocess
ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERIES = os.environ.get("ARENA_SERIES") or os.path.dirname(ENGINE)
RUN = os.path.join(ENGINE, ".run"); os.makedirs(RUN, exist_ok=True)
SKILL = os.path.join(os.path.expanduser("~"), ".claude", "skills", "anim-maker")
BLENDER = os.environ.get("BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
NOWIN = 0x08000000                                  # run helpers without a black console window
DEFAULTS = {"port": 8750, "jobs": 3, "mocap_dir": "D:/RGBMoCap", "mocap_model": "gemx", "flow_account": "", "auto_update": True, "model": "", "last_film": ""}

def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError): return d
def download_dirs():
    """the Downloads folder and the one Brave saves to"""
    out = [os.path.join(os.path.expanduser("~"), "Downloads")]; b = jload(os.path.join(os.environ.get("LOCALAPPDATA", ""), r"BraveSoftware\Brave-Browser\User Data\Default\Preferences"), {}) or {}; d = (b.get("download") or {}).get("default_directory")
    return out+[d] if d and os.path.isdir(d) else out
def jsave(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True); t = p+".tmp"
    with open(t, "w", encoding="utf-8") as f: f.write(json.dumps(d, indent=1, ensure_ascii=False))
    for i in range(8):                              # Windows refuses for a moment while somebody reads the file
        try: os.replace(t, p); return
        except PermissionError: time.sleep(.05)
    os.replace(t, p)
def settings(): return {**DEFAULTS, **(jload(os.path.join(ENGINE, "settings.json"), {}) or {})}
def set_setting(k, v): s = settings(); s[k] = v; jsave(os.path.join(ENGINE, "settings.json"), s)
def mtime(p):
    try: return os.path.getmtime(p)
    except OSError: return 0
def inside(root, p):
    root, p = os.path.realpath(root).lower(), os.path.realpath(p).lower(); return p == root or p.startswith(root+os.sep)
def clean_env():
    """the user's own Claude login is used, never a key or session that happens to be set around us"""
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
