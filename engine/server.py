"""The Arena workspace: a small program on this PC only (127.0.0.1). It serves the window, keeps the chat with Claude, and runs the work.
python engine/server.py [--no-window]"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, traceback, json, secrets, time, glob, shutil, subprocess, re, contextlib, socket
from aiohttp import web, WSMsgType
from common import *
import films, jobs, premiere, script_pdf
from claude import Chat, find_claude
from dock import Dock

class App:
    def __init__(s, port):
        s.port, s.key = port, secrets.token_urlsafe(24); s.url = f"http://127.0.0.1:{port}"; s.ws = set(); s.film = None; s.chat = None; s.J = jobs.Jobs(s.emit); s.dock = Dock(); s.stage_q = asyncio.Queue(); s.stage = {"state": "closed"}; s.sig = None; s.loop = None; s.selected = None; s.auto = {}; s.seen = 0; s.prem = {"open": False, "bridge": False}; s.mode = {"mode": "whole", "span": .5}
    def emit(s, m):
        t = json.dumps(m, ensure_ascii=False)
        for w in list(s.ws): asyncio.ensure_future(s.put(w, t))
    async def put(s, w, t):
        with contextlib.suppress(Exception): await w.send_str(t)
    # ------------------------------------------------ what the window shows
    async def state(s):
        d = {"t": "state", "films": films.films(), "film": None, "settings": settings(), "stage": s.stage_view(), "jobs": s.J.view(), "mocap": jobs.mocap_status(), "claude": bool(find_claude()), "premiere": s.prem}
        if s.film: d["film"] = await asyncio.to_thread(s.film.view); d["chat"] = s.chat.log[-250:]; d["asks"] = s.chat.pending(); d["busy"] = {"on": s.chat.busy, "what": s.chat.what}
        return d
    async def refresh(s):
        if s.film: s.emit({"t": "film", "film": await asyncio.to_thread(s.film.view), "mocap": jobs.mocap_status()})
    def stage_view(s): return {**s.stage, "window": s.dock.state, "mode": s.mode}
    def tell(s, **c): s.stage_q.put_nowait(c)
    async def open(s, name):
        if s.film and s.film.name == name: return
        if s.J.now: raise ValueError("Something is still running for the open film. Wait for it or stop it first.")
        f = films.Film(name); await s.shut(); s.film = f; s.chat = Chat(f, s.emit, s.port, s.key); s.sig = f.signature(); s.auto = {}; s.selected = None; set_setting("last_film", name)
    async def shut(s):
        if s.chat: await s.chat.close()
        await asyncio.to_thread(s.dock.close); s.stage = {"state": "closed"}; s.stage_q = asyncio.Queue()
    # ------------------------------------------------ notices changes made by Claude, by Blender or by hand
    async def watch(s):
        while True:
            await asyncio.sleep(.6)
            try:
                if s.stage.get("state") not in ("closed", None) and s.dock.state == "closed": s.stage = {"state": "closed"}; s.emit({"t": "stage", "stage": s.stage_view()})
                if not s.film: continue
                sig = await asyncio.to_thread(s.film.signature)
                if sig != s.sig: s.sig = sig; await s.changed()
                for n, (t, fp) in list(s.auto.items()):
                    if time.time()-t > 2.2: del s.auto[n]; s.J.add and jobs.look(s.J, s.film, n)
            except Exception as e: print("watch:", type(e).__name__, e, flush=True)
    async def changed(s):
        v = await asyncio.to_thread(s.film.view); s.emit({"t": "film", "film": v, "mocap": jobs.mocap_status()}); sh = {x["name"]: x for x in v["shots"]}; x = sh.get(s.stage.get("shot"))
        if x and s.stage.get("state") == "open":                                         # keep the open Blender shot in step
            code = s.film.filehash("animation/clips.py")+s.film.filehash("animation/cast_specs.py")+s.film.filehash("location/build_set.py")+s.film.filehash("characters/concepts/cast_concepts.py"); lay = json.dumps(x["layers"])
            if s.stage.get("code") not in (None, code): s.tell(do="load", shot=x["name"], frame=s.stage.get("frame", 0))
            elif s.stage.get("lay") not in (None, lay): s.tell(do="layers")
            s.stage["code"], s.stage["lay"] = code, lay
        if settings()["auto_update"]:
            for n, x in sh.items():
                if x["stale"] and x["fp"] and n in (s.selected, s.stage.get("shot")): s.auto[n] = (time.time(), x["fp"])
    # ------------------------------------------------ buttons
    async def do(s, op, a):
        f = s.film
        if op == "film.new": n = await asyncio.to_thread(films.new, a["name"]); await s.open(n); return await s.full_state()
        if op == "film.open": await s.open(a["name"]); return await s.full_state()
        if op == "settings":
            if a["k"] not in ("flow_account", "auto_update", "jobs", "model", "mocap_dir", "mocap_model"): raise ValueError("Unknown setting.")
            set_setting(a["k"], a["v"])
            if a["k"] == "model" and s.chat and not s.chat.busy: await s.chat.close()
            s.emit({"t": "settings", "settings": settings()}); return
        if op == "job.stop": s.J.cancel(a["id"]); return
        if op == "flow.open":
            b = next((p for p in (os.path.join(os.environ.get(k, ""), r"BraveSoftware\Brave-Browser\Application\brave.exe") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")) if os.path.exists(p)), None)
            if not b: raise ValueError("Brave was not found on this PC.")
            subprocess.Popen([b, "https://flow.google.com/"]); return
        if op == "mocap.run":
            v = os.path.realpath(os.path.join(f.dir, str(a["file"]))); homes = download_dirs(); n = str(a.get("name") or "")
            if not v.lower().endswith((".mp4", ".mov", ".webm", ".mkv", ".bvh")) or not os.path.isfile(v) or not (inside(f.dir, v) or any(inside(h, v) for h in homes)): raise ValueError("Give a video or BVH that is in this film's folder or the browser's download folder.")
            cut = tuple(float(a[k]) if a.get(k) not in (None, "") else None for k in ("from", "to"))
            if (cut[0] or 0) < 0 or (cut[1] is not None and cut[1]-(cut[0] or 0) < .5): raise ValueError("from and to are seconds in the video, at least half a second apart.")
            if not inside(f.dir, v): d = f.p("workspace/mocap", f"{n or 'flow'}_{int(time.time())}{os.path.splitext(v)[1]}"); await asyncio.to_thread(shutil.copyfile, v, d); v = d
            await s.do("stage.close", {})                          # Blender and the tracker do not fit into memory together
            return {"job": jobs.mocap(s.J, f, v, n or os.path.splitext(os.path.basename(v))[0], n if any(m["id"] == n for m in f.moves()) else None, cut, bool(a.get("flip")))[0]["id"]}
        if op == "move.place":
            if not f.place_move(a["id"]): raise ValueError("The shot for this movement is not animated yet. Ask Claude to make it first.")
            return await s.refresh()
        if op == "mocap.install":
            if not jobs.mocap_status()["code"]: raise ValueError(f"The mocap program is not in {settings()['mocap_dir']}.")
            jobs.install_mocap(); return
        if op == "premiere.status": s.prem = await premiere.status(); s.emit({"t": "premiere", "premiere": s.prem}); return
        if not f: raise ValueError("Open a film first.")
        if op == "stage.set": f.state["stage"] = a["stage"]; f.save(); return
        # script
        if op == "script.save": await asyncio.to_thread(f.save_script, a["text"]); s.sig = f.signature(); return await s.refresh()
        if op == "script.lock":
            if a["on"] and not f.script().strip(): raise ValueError("The script is still empty.")
            f.snapshot("you"); f.state["script_locked"] = bool(a["on"]); f.save(); return await s.refresh()
        if op == "script.version": return await asyncio.to_thread(f.version, a["file"])
        if op == "script.restore": await asyncio.to_thread(lambda: f.save_script(f.version(a["file"])["text"])); return await s.refresh()
        # chat
        if op == "chat.send": return await s.chat.send(a["section"], a["text"][:60000], s.context(a))
        if op == "chat.stop":
            await s.chat.stop()
            for j in s.J.list[::-1]:
                if j.get("by") == "claude" and j["state"] in ("waiting", "running"): s.J.cancel(j["id"])
            return
        if op == "chat.answer": return await s.chat.answer(a["id"], a["what"], a.get("answers"))
        if op == "chat.fresh": return await s.chat.fresh()
        # assets
        if op == "asset.pick": f.set_asset(a["kind"], a["id"], picked=a["take"]); return await s.refresh()
        if op == "asset.lock":
            x = next((x for x in f.raw_assets().get(a["kind"]) or [] if x.get("id") == a["id"]), {})
            if a["on"] and not x.get("picked"): raise ValueError("Pick a version first, then lock it.")
            f.set_asset(a["kind"], a["id"], locked=bool(a["on"])); return await s.refresh()
        if op == "asset.returning": f.add_returning(a["id"]); return await s.refresh()
        if op == "asset.drop": f.drop_returning(a["kind"], a["id"]); return await s.refresh()
        if op == "asset.draw": return {"job": (jobs.concepts if a["kind"] == "characters" else jobs.sets)(s.J, f, a["ids"], *([a.get("views")] if a["kind"] != "characters" else []))["id"]}
        # animation
        if op == "shot.look": return {"job": jobs.look(s.J, f, s.shot(a["shot"]))["id"]}
        if op == "shot.final": return {"job": jobs.final(s.J, f, [s.shot(x) for x in a["shots"]])["id"]}
        if op == "stage.open": return await s.open_stage(a["shot"])
        if op == "stage.close": await asyncio.to_thread(s.dock.close); s.stage = {"state": "closed"}; s.emit({"t": "stage", "stage": s.stage_view()}); return
        if op == "stage.float": s.dock.floating = bool(a["on"]); return
        if op == "stage.do":
            c = {k: a[k] for k in a if k in ("do", "n", "on", "cam", "shade", "full", "sidebar", "mode", "span", "who", "part")}
            if c.get("do") not in ("frame", "play", "view", "mode", "undo", "select"): raise ValueError("Unknown stage command.")
            if c["do"] == "mode": s.mode = {"mode": c["mode"], "span": c.get("span", .5)}
            s.tell(**c); return
        if op == "layers.set":
            n = s.shot(a["shot"]); jsave(f.p("animation/layers", n+".json"), {"mocap": a["mocap"], "nudges": a["nudges"]}); s.sig = None; return
        if op == "take.delete":
            n = os.path.basename(a["name"]); used = [x["name"] for x in f.shots() if any(m.get("take") == n for m in x["layers"]["mocap"])]
            if used: raise ValueError(f"This take is used in {', '.join(used)}. Remove it there first.")
            b = f.p("workspace/bin"); os.makedirs(b, exist_ok=True); os.replace(f.p("animation/mocap", n+".json"), os.path.join(b, f"{n}.{int(time.time())}.json")); return await s.refresh()
        if op == "take.show": d = jload(f.p("animation/mocap", os.path.basename(a["name"])+".json"), {}); return {"stick": d.get("stick"), "joints": d.get("joints"), "fps": (d.get("fps") or 30)/2, "seconds": d.get("seconds")}
        # production and export
        if op == "produce": return {"job": jobs.produce(s.J, f, a.get("premiere", True))["id"]}
        if op == "music.set": f.set_music([[os.path.basename(m[0]), float(m[1]), float(m[2]), None if m[3] in (None, "") else float(m[3]), float(m[4])] for m in a["music"]]); return await s.refresh()
        if op == "export.spec":
            sp = {**f.spec(), **{k: a["spec"][k] for k in a["spec"] if k in f.SPEC}}; jsave(f.p("workspace/export.json"), sp); return await s.refresh()
        if op == "export.run": return {"job": jobs.export(s.J, f)["id"]}
        if op == "folder": p = f.p(a.get("path") or ""); p = p if os.path.isdir(p) else os.path.dirname(p); inside(f.dir, p) and os.startfile(p); return
        raise ValueError(f"Unknown action {op}")
    def shot(s, n):
        if n not in (s.film.film().get("SHOTS") or {}): raise ValueError(f"There is no shot called {n}.")
        return n
    async def full_state(s): d = await s.state(); s.emit(d); return None
    async def open_stage(s, shot):
        f = s.film; s.shot(shot); s.selected = shot
        if not f.animated(shot): raise ValueError(f.code().get("error") or f"{shot} has no animation yet. Ask Claude in the chat to animate it.")
        if s.dock.alive() and s.dock.film == f.name: s.stage.update(code=None, lay=None); s.tell(do="load", shot=shot)
        else: s.stage_q = asyncio.Queue(); s.stage = {"state": "opening", "shot": shot}; await asyncio.to_thread(s.dock.open, f, s.url, s.key, shot)
        s.emit({"t": "stage", "stage": s.stage_view()})
    def context(s, a):
        """what Claude needs to know about the screen"""
        f, sec = s.film, a["section"]; b = [f"section={sec}", f"script={'locked' if f.state['script_locked'] else 'open'}"]; x = a.get("context") or {}
        if sec != "script" and f.notes().get(sec): b.append("the script file has notes for this section: workspace/notes.json")
        if sec == "animation":
            if x.get("shot"): b.append(f"selected shot={x['shot']}")
            if x.get("time") is not None: b.append(f"playhead={x['time']:.2f}s")
            if x.get("layer"): b.append(f"selected layer={x['layer']}")
            M = f.moves(); todo = [m["id"] for m in M if not m["take"] and not m["hand"]]
            if not M and f.state["script_locked"]: b.append("no moves planned yet: plan workspace/moves.json for Google Flow + mocap before animating big movements")
            elif todo: b.append("moves still to film in Flow: "+", ".join(todo))
            if f.takes(): b.append("mocap takes: "+", ".join(f"{t['name']} ({t['seconds']}s)" for t in f.takes()[:12]))
        if sec == "assets": b.append("assets: "+"; ".join(f"{a['id']}: picked {a['picked'] or 'none'}{', locked' if a['locked'] else ''}" for k in ("characters", "locations") for a in f.assets()[k]))
        if sec in ("production", "export"): F = f.film(); b.append(f"edit number={F.get('VERSION')}, in Premiere={f.state.get('premiere_version')}")
        return "; ".join(b)
    # ------------------------------------------------ the Blender stage reports here
    async def stage_next(s, r):
        q = s.stage_q; s.seen = time.time(); out = []
        try: out.append(await asyncio.wait_for(q.get(), 20))
        except asyncio.TimeoutError: return web.json_response([])
        while not q.empty(): out.append(q.get_nowait())
        return web.json_response(out)
    async def stage_say(s, r):
        m = await r.json(); k = m.pop("kind")
        if k == "ready": s.stage["state"] = "open"; s.tell(do="mode", **s.mode)
        elif k == "loaded": s.stage.update(state="open", error=None, frame=0, undo=0, **m); s.stage["code"] = s.stage["lay"] = None; s.sig = None
        elif k == "at": s.stage.update(m)
        elif k == "edited": s.stage.update(undo=m.get("undo", 0), active=m.get("active")); s.stage["lay"] = json.dumps(s.film.layers(m["shot"]))
        elif k == "error": s.stage.update(error=m.get("text"), trace=m.get("trace")); print("stage:", m.get("trace"), flush=True)
        s.emit({"t": "stage", "stage": s.stage_view()}); return web.json_response(True)

# ---------------------------------------------------- web
def guard(app):
    @web.middleware
    async def mw(r, handler):
        """only this PC, only our own window: the engine can run programs, so strangers' web pages must not reach it"""
        if r.host not in (f"127.0.0.1:{app.port}", f"localhost:{app.port}"): return web.Response(status=403)
        o = r.headers.get("Origin")
        if o and o not in (app.url, f"http://localhost:{app.port}"): return web.Response(status=403)
        if r.path == "/hello": return web.Response(text="arena")
        k = r.headers.get("X-Key") or r.cookies.get("arena") or ""; q = r.query.get("key", "")
        if r.path == "/" and secrets.compare_digest(q, app.key): x = web.HTTPFound("/"); x.set_cookie("arena", app.key, httponly=True, samesite="Strict"); return x
        if not secrets.compare_digest(k, app.key): return web.Response(status=401, text="Please start the workspace from its icon, so it can open its own window.", content_type="text/plain")
        return await handler(r)
    return mw
def build(app):
    R = web.Application(middlewares=[guard(app)], client_max_size=2**32)
    async def index(r): return web.FileResponse(os.path.join(ENGINE, "web", "index.html"), headers={"Cache-Control": "no-store"})
    async def asset(r):
        p = os.path.join(ENGINE, "web", r.match_info["p"]); return web.FileResponse(p, headers={"Cache-Control": "no-store"}) if inside(os.path.join(ENGINE, "web"), p) and os.path.isfile(p) else web.Response(status=404)
    async def file(r):
        p = r.query.get("p", ""); root = os.path.join(ENGINE, "library") if p.startswith("@library/") else app.film.dir if app.film else None; full = os.path.join(root, p.replace("@library/", "", 1)) if root else ""
        ok = root and inside(root, full) and os.path.isfile(full) and full.lower().endswith((".png", ".jpg", ".mp4", ".webm", ".wav", ".mp3", ".m4a", ".ogg", ".flac")); return web.FileResponse(full, headers={"Cache-Control": "no-cache"}) if ok else web.Response(status=404)
    async def do(r):
        a = await r.json(); op = a.pop("op", "")
        try: return web.json_response({"ok": True, "data": await app.do(op, a)})
        except (ValueError, KeyError, premiere.Trouble, OSError) as e: return web.json_response({"ok": False, "error": f"Missing {e}" if isinstance(e, KeyError) else str(e)})
        except Exception as e: traceback.print_exc(); return web.json_response({"ok": False, "error": f"Something went wrong inside the workspace ({type(e).__name__}: {e})"})
    async def upload(r):
        """files dropped into the window: voice, effect, music, or a video / BVH for mocap"""
        f = app.film; kind = r.query.get("kind"); name = os.path.basename(r.query.get("name", "file")); name = films.BAD.sub("_", name)
        ok = {"voice": ("audio/elevenlabs", films.SOUND), "effect": ("audio/elevenlabs/sfx", films.SOUND), "music": ("audio/music", films.SOUND), "mocap": ("workspace/mocap", (".mp4", ".mov", ".webm", ".mkv", ".avi", ".bvh")), "script": ("", (".pdf", ".txt", ".md", ".fountain"))}.get(kind)
        if not f or not ok or not name.lower().endswith(ok[1]): return web.json_response({"ok": False, "error": "This kind of file does not fit here."})
        if kind == "script" and name.lower().endswith(".pdf"):
            if f.state["script_locked"]: return web.json_response({"ok": False, "error": "The script is locked. Unlock it first."})
            if app.chat.busy: return web.json_response({"ok": False, "error": "Claude is still working. Attach the PDF when it has finished."})
            d = f.p("workspace/script_file"); tmp = f.p("workspace", "script_file.new.pdf"); data = await r.read()
            try:
                with open(tmp, "wb") as w: w.write(data)
                f.snapshot("you"); i = await asyncio.to_thread(script_pdf.read, tmp, d); os.replace(tmp, os.path.join(d, "script.pdf"))
            except (ValueError, OSError) as e: return web.json_response({"ok": False, "error": str(e)})
            finally:
                with contextlib.suppress(OSError): os.remove(tmp)
            how = "no readable text: read every page picture" if i["thin"] == i["pages"] else f"{i['thin']} of {i['pages']} pages have almost no text: read those page pictures" if i["thin"] else "text found on every page"
            ctx = app.context({"section": "script"})+f"; attached PDF: text in workspace/script_file/text.txt, pages as workspace/script_file/page_01.png to page_{i['pages']:02d}.png; {how}; follow 'A script as PDF' in your guide"
            await app.chat.send("script", f"I attached my script: {name} ({i['pages']} page{'s' if i['pages'] > 1 else ''}). Put the script in place and keep the other notes for their sections.", ctx); return web.json_response({"ok": True, "data": {"file": name, "pdf": True}})
        if kind == "script":
            try: await asyncio.to_thread(f.save_script, (await r.read()).decode("utf-8-sig", "replace").replace("\r\n", "\n")); await app.refresh(); return web.json_response({"ok": True})
            except ValueError as e: return web.json_response({"ok": False, "error": str(e)})
        d = f.p(ok[0]); os.makedirs(d, exist_ok=True); b, x = os.path.splitext(name); k, out = 2, os.path.join(d, name)
        while os.path.exists(out): out = os.path.join(d, f"{b}_{k}{x}"); k += 1
        with open(out, "wb") as w:
            async for c in r.content.iter_chunked(2**18): w.write(c)
        data = {"file": os.path.basename(out)}
        if kind == "mocap": await app.do("stage.close", {}); mv = r.query.get("move"); mv = mv if any(m["id"] == mv for m in f.moves()) else None; j, n = jobs.mocap(app.J, f, out, r.query.get("take") or b, mv); data.update(job=j["id"], take=n)
        return web.json_response({"ok": True, "data": data})
    async def tool(r):
        """for Claude: the same buttons, but it waits for the result"""
        a = await r.json(); op = a.pop("op", "")
        if op not in ("status", "shot.look", "shot.final", "asset.draw", "produce", "export.run", "mocap.run"): return web.json_response({"ok": False, "error": "Not available from the chat."})
        if op == "status": v = app.film.view(); return web.json_response({"ok": True, "data": {"shots": [{k: x[k] for k in ("name", "seconds", "animated", "final", "stale", "quality")} for x in v["shots"]], "problem": v["film"]["error"], "missing sounds": v["sounds"]["missing"], "takes": v["takes"], "moves": [{k: m[k] for k in ("id", "who", "shot", "take", "placed", "hand")} for m in v["moves"]], "download folders": download_dirs(), "mocap engine": "ready" if jobs.mocap_status()["ready"] else "not set up yet: the person presses Set up mocap in the Mocap panel", "stage": {k: app.stage.get(k) for k in ("shot", "frame", "error")}, "jobs": [{k: j[k] for k in ("title", "state", "text")} for j in app.J.view()[-4:]]}})
        try: d = await app.do(op, a)
        except (ValueError, KeyError) as e: return web.json_response({"ok": False, "error": str(e)})
        j = next(x for x in app.J.list if x["id"] == d["job"]); j["by"] = "claude"; await j["event"].wait(); return web.json_response({"ok": j["state"] == "done", "data": {"state": j["state"], "text": j["text"]}, "error": j["text"], "log": j["log"][-14:]})
    async def ws(r):
        w = web.WebSocketResponse(heartbeat=25, max_msg_size=2**22); await w.prepare(r); app.ws.add(w); await w.send_str(json.dumps(await app.state(), ensure_ascii=False))
        try:
            async for m in w:
                if m.type != WSMsgType.TEXT: continue
                d = json.loads(m.data)
                if d.get("t") == "dock": app.dock.place(d)
                elif d.get("t") == "select": app.selected = d.get("shot")
        finally:
            app.ws.discard(w)
            if not app.ws: app.dock.place(None)
        return w
    R.router.add_get("/", index); R.router.add_get("/hello", index); R.router.add_get("/web/{p:.+}", asset); R.router.add_get("/file", file); R.router.add_post("/api/do", do); R.router.add_post("/api/upload", upload); R.router.add_post("/api/tool", tool); R.router.add_get("/ws", ws); R.router.add_get("/api/stage/next", app.stage_next); R.router.add_post("/api/stage/say", app.stage_say); return R

def window(app):
    """the workspace's own window: Edge in app mode with its own profile, so no tabs, no address bar and nothing shared with the user's browser"""
    for e in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if os.path.exists(e): return subprocess.Popen([e, f"--app={app.url}/?key={app.key}", f"--user-data-dir={os.path.join(RUN, 'window')}", "--no-first-run", "--no-default-browser-check", "--disable-features=msEdgeSidebarV2,CalculateNativeWinOcclusion", "--window-size=1500,860"])
    os.startfile(f"{app.url}/?key={app.key}"); return None
def fill():
    """app windows ignore --start-maximized, so fill the screen once the window is there"""
    import dock, win32gui
    for _ in range(80):
        time.sleep(.25); h = dock.host()
        if h: time.sleep(.3); win32gui.ShowWindow(h, 3); return
async def main():
    port = settings()["port"]; run = os.path.join(RUN, "server.json"); show = "--no-window" not in sys.argv
    for port in range(port, port+12):
        with socket.socket() as t:
            if t.connect_ex(("127.0.0.1", port)): break
    app = App(port); app.loop = asyncio.get_running_loop(); last = settings()["last_film"]
    if last in films.films():
        try: await app.open(last)
        except Exception as e: print("could not open", last, e, flush=True)
    R = web.AppRunner(build(app), access_log=None); await R.setup(); await web.TCPSite(R, "127.0.0.1", port).start(); jsave(run, {"port": port, "key": app.key, "pid": os.getpid()}); asyncio.create_task(app.J.loop()); asyncio.create_task(app.watch()); print("ready", app.url, flush=True)
    if show: await asyncio.to_thread(window, app); asyncio.create_task(asyncio.to_thread(fill))
    idle = 0
    try:
        while True:                                              # closes itself a little after the window is closed, unless work is still running
            await asyncio.sleep(1); idle = 0 if app.ws or app.J.now or (app.chat and app.chat.busy) or not show else idle+1
            if idle > 25: break
    finally:
        app.J.kill(); await app.shut(); await R.cleanup()
        with contextlib.suppress(OSError): os.remove(run)
if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt): asyncio.run(main())
