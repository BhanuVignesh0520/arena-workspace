"""Premiere Pro through the MCP bridge (Window > Extensions > MCP Bridge). Called directly, so the buttons work without the chat."""
import os, json, glob, asyncio, contextlib, subprocess, ctypes, time
from common import *

class Trouble(Exception): pass
HELP = "Premiere is open but its bridge is not answering. In Premiere choose Window > Extensions > MCP Bridge, close any open message, then press the button again."

def find(): L = sorted(glob.glob(r"C:\Program Files\Adobe\Adobe Premiere Pro*\Adobe Premiere Pro.exe")); return L[-1] if L else None
def windows():
    """main windows of Premiere"""
    import win32gui, win32process, win32api, win32con; out = []
    def f(h, _):
        if win32gui.IsWindowVisible(h) and "Adobe Premiere Pro" in win32gui.GetWindowText(h): out.append(h)
    win32gui.EnumWindows(f, None); return out
def running(): return "Adobe Premiere Pro.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe"], capture_output=True, text=True, creationflags=NOWIN).stdout
def front():
    """imports can hang while Premiere is behind another window"""
    import win32gui, win32con
    for h in windows()[:1]:
        with contextlib.suppress(Exception):
            if win32gui.IsIconic(h): win32gui.ShowWindow(h, win32con.SW_RESTORE)
            ctypes.windll.user32.keybd_event(0x12, 0, 0, 0); ctypes.windll.user32.keybd_event(0x12, 0, 2, 0); win32gui.SetForegroundWindow(h)

@contextlib.asynccontextmanager
async def bridge():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    c = ((jload(os.path.join(os.path.expanduser("~"), ".claude.json"), {}) or {}).get("mcpServers") or {}).get("premiere-pro") or {"command": "premiere-pro-mcp", "args": []}
    async with stdio_client(StdioServerParameters(command=c["command"], args=c.get("args") or [], env={**clean_env(), **(c.get("env") or {})})) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            async def call(tool, soft=False, **a):
                x = await s.call_tool(tool, a); d = getattr(x, "structured_content", None) or {}; t = " ".join(getattr(c, "text", "") for c in x.content)
                if not d:
                    try: d = json.loads(t)
                    except ValueError: d = {"text": t}
                bad = getattr(x, "is_error", False) or d.get("ok") is False or t.startswith("Error")
                if bad and not soft: raise Trouble(f"Premiere ({tool.replace('_', ' ')}): {(d.get('error') if isinstance(d.get('error'), str) else t)[:350]}")
                return (not bad), d, t
            yield call

async def ready(call, film, say):
    """Premiere open, bridge answering, this film's project in front"""
    prj = film.p("edit", film.film()["NAME"]+".prproj"); exe = find()
    if not running():
        if not exe: raise Trouble("Premiere Pro was not found on this PC.")
        say("Opening Premiere"); os.startfile(prj) if os.path.exists(prj) else subprocess.Popen([exe])
    t0 = time.time(); ok = False
    while time.time()-t0 < 150:
        ok, _, _ = await call("ping", soft=True)
        if ok: break
        say(f"Waiting for Premiere ({int(time.time()-t0)} s)" if time.time()-t0 < 45 else "Still waiting. In Premiere, check Window > Extensions > MCP Bridge"); await asyncio.sleep(4)
    if not ok: raise Trouble(HELP)
    front(); await asyncio.sleep(1); ok, d, t = await call("get_project_info", soft=True); same = os.path.basename(prj).lower() in t.lower()
    if not same:
        if os.path.exists(prj): say("Opening this film's project"); await call("open_project", path=prj)
        else: say("Making a Premiere project for this film"); os.makedirs(os.path.dirname(prj), exist_ok=True); await call("create_project", path=prj)
        await asyncio.sleep(2)
    return prj

async def arrange(film, names, tracks, say):
    async with bridge() as call:
        await ready(call, film, say); _, _, have = await call("list_sequences")
        for i, n in enumerate(names):
            if f'"{n}"' in have or n+"\\" in have: raise Trouble(f"Premiere already has a timeline called {n}. Press the button again to make the next edit number.")
            say(f"Laying out {n}"); front(); await call("import_fcp_xml", path=film.p("edit", n+".xml"), mode="into_open_project"); await call("set_active_sequence", sequence_id=n)
            for k, t in enumerate(tracks): await call("rename_track", soft=True, track_type="audio", track_index=k, name=t)
        await call("set_active_sequence", sequence_id=names[0]); say("Checking that every file is found"); _, d, t = await call("check_offline_media"); n = offline(d)
        if n: raise Trouble(f"Premiere cannot find {n} of the files. Open the Project panel there to see which.")
        await call("save_project"); front()
def offline(d):
    """number of missing files, whatever shape the answer has"""
    d = d.get("data", d) if isinstance(d, dict) else d
    for k in ("offlineCount", "offline_count", "count", "total_offline"):
        if isinstance(d, dict) and isinstance(d.get(k), int): return d[k]
    for v in (d.values() if isinstance(d, dict) else []):
        if isinstance(v, list): return len(v)
    return 0

async def export(film, name, out, say):
    async with bridge() as call:
        await ready(call, film, say); await call("set_active_sequence", sequence_id=name); say(f"Premiere is exporting {name}"); await call("export_sequence", output_path=out, timeout_minutes=30)
    if not (os.path.exists(out) and os.path.getsize(out) > 10000): raise Trouble("Premiere said it finished, but no video was written.")

async def status():
    if not running(): return {"open": False, "bridge": False}
    try:
        async with bridge() as call: ok, _, _ = await call("ping", soft=True); return {"open": True, "bridge": ok}
    except Exception: return {"open": True, "bridge": False}
