"""Long work: renders, mocap, production, export. One at a time, because this PC has one small graphics card."""
import os, re, json, glob, ctypes, asyncio, sys, time, uuid, shutil, subprocess
from common import *
import premiere
PY = sys.executable

class Stop(Exception): pass

class Jobs:
    def __init__(s, emit): s.emit, s.list, s.q, s.now, s.proc = emit, [], asyncio.Queue(), None, None
    def view(s): return [{k: j[k] for k in ("id", "film", "kind", "title", "state", "done", "total", "text", "log", "shots", "ended")} for j in s.list[-12:]]
    def push(s): s.emit({"t": "jobs", "jobs": s.view()})
    def add(s, film, kind, title, work, shots=(), key=None):
        """work(job) is an async function. A waiting job with the same key is replaced, so ten quick edits give one render."""
        if key:
            for j in s.list:
                if j["key"] == key and j["state"] == "waiting": j["state"] = "replaced"
            s.list = [j for j in s.list if j["state"] != "replaced"]
        j = dict(id=uuid.uuid4().hex[:8], film=film.name, kind=kind, title=title, state="waiting", done=0, total=0, text="", log=[], shots=list(shots), ended=None, work=work, key=key, event=asyncio.Event()); s.list.append(j); s.q.put_nowait(j); s.push(); return j
    async def loop(s):
        while True:
            j = await s.q.get()
            if j["state"] != "waiting": j["event"].set(); continue
            j["state"] = "running"; s.now = j; s.push()
            try: await j["work"](j); j["state"] = "done"
            except Stop as e: j["state"] = "stopped" if str(e) == "stopped" else "failed"; j["text"] = "Stopped" if str(e) == "stopped" else str(e)
            except Exception as e: j["state"] = "failed"; j["text"] = f"{type(e).__name__}: {e}"
            j["ended"] = time.time(); s.now = None; j["event"].set(); s.push(); s.emit({"t": "refresh"})
    def cancel(s, id):
        for j in s.list:
            if j["id"] == id:
                if j["state"] == "waiting": j["state"] = "stopped"; j["event"].set()
                elif j["state"] == "running": j["cancel"] = True; s.kill()
        s.push()
    def kill(s):
        if s.proc and s.proc.returncode is None: subprocess.run(["taskkill", "/T", "/F", "/PID", str(s.proc.pid)], capture_output=True, creationflags=NOWIN)      # this job's own program and its children
    def say(s, j, text, done=None, total=None):
        j["text"] = text
        if done is not None: j["done"] = done
        if total is not None: j["total"] = total
        s.push()
    async def run(s, j, args, cwd, count=None, line=None, env=None, ok=(0,)):
        """run one program; count() gives the progress, line(text) sees every output line"""
        if j.get("cancel"): raise Stop("stopped")
        s.proc = p = await asyncio.create_subprocess_exec(*[str(a) for a in args], cwd=cwd, env={**clean_env(), **(env or {})}, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, limit=2**24, creationflags=NOWIN); out = []
        async def ticks():
            while p.returncode is None:
                n = count()
                if n != j["done"]: j["done"] = n; s.push()
                await asyncio.sleep(.6)
        tk = asyncio.create_task(ticks()) if count else None
        async for raw in p.stdout:
            l = raw.decode("utf-8", "replace").rstrip()
            if not l.strip() or any(x in l for x in ("degenerated", "Saved:", "Fra:", "Time:")): continue
            out.append(l); out = out[-400:]; j["log"] = (j["log"]+[l[:300]])[-60:]
            if line: line(l)
        await p.wait()
        if tk: tk.cancel(); j["done"] = count()
        if j.get("cancel"): raise Stop("stopped")
        if p.returncode not in ok: raise Stop(reason(out))
        return out

def reason(out):
    """the useful line of a long error"""
    for l in reversed(out):
        if re.search(r"(Error|Exception|assert|missing|FAILED|refus|not found)", l) and not l.startswith(("  File", "Traceback")): return l[:400]
    return (out or ["It stopped without saying why."])[-1][:400]
def frames_in(d): return len(glob.glob(glob.escape(d)+"/f_*.png"))
def wipe(d, root):
    """delete a folder of frames that this program made itself"""
    if os.path.isdir(d) and inside(root, d) and os.path.basename(os.path.dirname(d)).startswith(("full", "look")): shutil.rmtree(d, ignore_errors=True)

# ------------------------------------------------ pictures
async def blender(J, j, film, script, args, count=None):
    out = await J.run(j, [BLENDER, "-b", "--factory-startup", "-P", script, "--", *args], film.dir, count)
    if not any(l.startswith("OK ") for l in out): raise Stop(reason(out))
    return out
async def clip(J, j, film, shot, files, fps, fp, quality):
    """frames -> a small preview with the recorded voices under it"""
    d = film.p("workspace/previews"); os.makedirs(d, exist_ok=True); tag = f"{shot}.{int(time.time())}"; out, lst = os.path.join(d, tag+".mp4"), os.path.join(d, tag+".txt"); sec = film.film()["SHOTS"][shot]
    with open(lst, "w", encoding="utf-8") as f: f.write("".join(f"file '{os.path.abspath(p).replace(chr(92), '/').replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\nduration {1/fps:.6f}\n" for p in files))
    V = [(film.p("audio/elevenlabs", l[1]), l[2], l[3], l[5]) for l in (film.film().get("LINES") or {}).values() if l[4] == shot]; V = [v for v in V if os.path.exists(v[0])]; a = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst]
    for p, *_ in V: a += ["-i", p]
    fc = "".join(f"[{i+1}:a]atrim={x}:{y},asetpts=PTS-STARTPTS,adelay={int(at*1000)}:all=1[a{i}];" for i, (_, x, y, at) in enumerate(V))
    a += ["-filter_complex", f"[0:v]fps={30 if fps > 20 else fps},scale=540:960:flags=neighbor[v];"+fc+("".join(f"[a{i}]" for i in range(len(V)))+f"amix={len(V)}:normalize=0,apad[o]" if V else "anullsrc=r=48000:cl=stereo[o]"), "-map", "[v]", "-map", "[o]", "-t", f"{sec}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", out]
    await J.run(j, a, film.dir); os.remove(lst); shutil.copyfile(files[len(files)//2], os.path.join(d, tag+".png")); jsave(os.path.join(d, shot+".json"), {"time": time.time(), "fp": fp, "quality": quality, "file": f"workspace/previews/{tag}.mp4", "img": f"workspace/previews/{tag}.png"})
    for f in glob.glob(glob.escape(os.path.join(d, shot))+".*.*"):              # older clips of this shot; one still playing is removed next time
        if re.fullmatch(re.escape(shot)+r"\.\d+\.(mp4|png)", os.path.basename(f)) and not os.path.basename(f).startswith(tag+"."):
            try: os.remove(f)
            except OSError: pass
def look(J, film, shot):
    """quick look: every third frame"""
    async def work(j):
        if not film.animated(shot): raise Stop(film.code().get("error") or f"{shot} is in film.py but has no animation yet. Ask Claude in the chat to animate it.")
        fp = film.fingerprint(shot); sec = film.film()["SHOTS"][shot]; tag = f"look_{fp}"; d = film.p("animation", tag, shot); J.say(j, "Drawing every third frame", 0, len(range(0, round(sec*30), 3)))
        await blender(J, j, film, "animation/clips.py", [shot, "step=3", f"out={tag}", "skip=1"], lambda: frames_in(d)); fs = sorted(glob.glob(glob.escape(d)+"/f_*.png"))
        J.say(j, "Making the clip"); await clip(J, j, film, shot, fs, 10, fp, "quick"); wipe(d, film.dir)
        try: os.rmdir(os.path.dirname(d))
        except OSError: pass
    return J.add(film, "look", f"Quick look: {shot}", work, [shot], key=f"look:{film.name}:{shot}")
async def full(J, j, film, shots):
    """full frames for the shots that need it; finished frames survive a stop or a restart"""
    v = film.film()["VERSION"]; todo = []
    for n in shots:
        if not film.animated(n): raise Stop(film.code().get("error") or f"{n} has no animation yet. Ask Claude in the Animation chat to make it.")
        fp = film.fingerprint(n); d, was = film.full_dir(n); target = film.p(f"animation/full{v}", n)
        if was == fp: continue
        part = jload(os.path.join(target, "part.json"), {}) or {}
        if part.get("fp") != fp: wipe(target, film.dir)
        os.makedirs(target, exist_ok=True); jsave(os.path.join(target, "part.json"), {"fp": fp}); todo.append((n, fp, target, round(film.film()["SHOTS"][n]*30)))
    if not todo: J.say(j, "Every shot is already drawn"); return
    J.say(j, f"Drawing {len(todo)} shot{'s' if len(todo) > 1 else ''}", 0, sum(t[3] for t in todo))
    await J.run(j, [PY, "animation/render.py", *[t[0] for t in todo], f"jobs={settings()['jobs']}", f"out=full{v}"], film.dir, lambda: sum(frames_in(t[2]) for t in todo))
    for n, fp, d, k in todo:
        if film.fingerprint(n) != fp: raise Stop(f"{n} was changed while it was being drawn. Start it again.")
        jsave(os.path.join(d, "stamp.json"), {"fp": fp}); os.remove(os.path.join(d, "part.json"))
    for n, fp, d, k in todo: J.say(j, f"Making the clip of {n}"); await clip(J, j, film, n, [os.path.join(d, f"f_{i+1:04d}.png") for i in range(k)], 30, fp, "final")
def final(J, film, shots):
    async def work(j): await full(J, j, film, shots)
    return J.add(film, "final", "Final quality: "+(shots[0] if len(shots) == 1 else f"{len(shots)} shots"), work, shots)
def concepts(J, film, ids):
    async def work(j):
        d = film.p("characters/concepts/renders"); t0 = time.time(); J.say(j, "Drawing "+", ".join(ids), 0, 3*len(ids))
        await blender(J, j, film, "characters/concepts/render_concepts.py", ids, lambda: sum(mtime(f) > t0 for i in ids for f in glob.glob(glob.escape(os.path.join(d, i))+"_*.png")))
    return J.add(film, "asset", "Characters: "+", ".join(ids), work)
def sets(J, film, ids, views=None):
    async def work(j):
        d = film.p("location/renders"); t0 = time.time(); J.say(j, "Drawing location "+", ".join(ids), 0, 0)
        await blender(J, j, film, "location/build_set.py", ids+([f"views={','.join(views)}"] if views else []), lambda: sum(mtime(f) > t0 for i in ids for f in glob.glob(glob.escape(os.path.join(d, i))+"_*.png")))
    return J.add(film, "asset", "Location: "+", ".join(ids), work)

# ------------------------------------------------ production: shots in script order + sound -> Premiere
def produce(J, film, open_premiere=True):
    async def work(j):
        F = film.film(); S = film.sounds()
        if "error" in F: raise Stop(F["error"])
        if S["missing"]: raise Stop("These sound files are used in the film but are not there: "+", ".join(S["missing"][:6]))
        if film.state.get("premiere_version") == F["VERSION"]: film.bump(); F = film.film(); J.say(j, f"This is edit number {F['VERSION']}")
        await full(J, j, film, list(F["SHOTS"])); J.say(j, "Making the clips for the edit", 0, 0); await J.run(j, [PY, "animation/post.py"], film.dir)
        for f in glob.glob(glob.escape(film.p("edit", f"{F['NAME']} v{F['VERSION']}"))+"*.xml"): os.remove(f)                 # only this edit's own earlier list, which Premiere has not used yet
        J.say(j, "Cutting the sound and laying out the timeline"); out = await J.run(j, [PY, "edit/assemble.py"], film.dir); warn = [l for l in out if l.startswith("OVERLAP")]; seq = film.sequences()
        film.state["overlaps"] = warn; film.save()
        if open_premiere: await premiere.arrange(film, seq, F["TRACKS"]+(["Music"] if F.get("MUSIC") else []), lambda t: J.say(j, t)); film.state["premiere_version"] = F["VERSION"]; film.save()
        J.say(j, ("It is in Premiere: " if open_premiere else "Ready: ")+", ".join(seq)+(f". {len(warn)} sounds overlap, see the list." if warn else ""))
    return J.add(film, "produce", "Arrange in Premiere" if open_premiere else "Build the edit", work, key=f"produce:{film.name}")

# ------------------------------------------------ export
def export(J, film):
    async def work(j):
        sp = film.spec(); names = [n for n in (sp["versions"] or film.sequences()) if n]; made = []
        if not names: raise Stop("There is nothing to export yet. Run the Production step first.")
        for n in names:
            raw = film.p("exports/raw", f"{n} {time.strftime('%H%M%S')}.mp4"); os.makedirs(os.path.dirname(raw), exist_ok=True); out = film.p("exports", f"{n}.mp4"); k = 2
            while os.path.exists(out): out = film.p("exports", f"{n} ({k}).mp4"); k += 1
            if sp["source"] == "preview":
                pv = film.preview_film()
                if not pv: raise Stop("There is no preview to export. Run the Production step first.")
                if n != film.sequences()[0]: raise Stop("The fast way only holds the first version. Choose Premiere for the others.")
                shutil.copyfile(film.p(pv["file"]), raw)
            else: J.say(j, f"Premiere is exporting {n}"); await premiere.export(film, n, raw, lambda t: J.say(j, t))
            J.say(j, f"Setting the loudness of {n}"); tmp = out[:-4]+".part.mp4"; rep = await J.run(j, [PY, "edit/master.py", raw, tmp], film.dir); rep = [l for l in rep if l.strip()]; extra = await reshape(J, j, film, tmp, sp)
            os.replace(tmp, out); jsave(out[:-4]+".json", {"report": "\n".join(rep+extra), "spec": sp, "from": n}); made.append(os.path.basename(out)); os.remove(raw)
        J.say(j, "Finished: "+", ".join(made))
    return J.add(film, "export", "Export", work)
async def reshape(J, j, film, f, sp):
    """only when the wishes differ from the house format: size, frame rate, loudness or a size limit"""
    w, h, fps, mb, lu = int(sp["width"]), int(sp["height"]), int(sp["fps"]), sp["max_mb"], float(sp["loudness"])
    if (w, h, fps) == (1080, 1920, 30) and not mb and abs(lu+14.8) < .05: return []
    J.say(j, "Changing it to your wishes"); sec = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True, creationflags=NOWIN).stdout); t = f[:-4]+".x.mp4"
    flags = "neighbor" if w % 1080 == 0 and h % 1920 == 0 else "area" if w < 1080 else "bicubic"; vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags={flags},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={fps}"; rate = ["-crf", "17"]
    if mb: k = max(300, int(float(mb)*8000*.95/sec-200)); rate = ["-b:v", f"{k}k", "-maxrate", f"{k}k", "-bufsize", f"{k*2}k"]
    await J.run(j, ["ffmpeg", "-v", "error", "-y", "-i", f, "-vf", vf, "-af", f"volume={lu+14.8:.2f}dB,alimiter=limit=0.8:level=false", "-c:v", "libx264", "-preset", "slow", *rate, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", t], film.dir); os.replace(t, f)
    return [f"changed to {w}x{h}, {fps} frames a second, {lu} LUFS, {os.path.getsize(f)/1e6:.1f} MB"]

# ------------------------------------------------ mocap: a video or a BVH -> a take
def slug(n): return re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_")[:40] or "take"
def free_name(film, n):
    n = slug(n); k = 2; m = n
    while os.path.exists(film.p("animation/mocap", m+".json")): m = f"{n}_{k}"; k += 1
    return m
def mocap_status():
    d = settings()["mocap_dir"]; m = settings()["mocap_model"]; f = lambda *a: os.path.exists(os.path.join(d, *a)); models = jload(os.path.join(d, "installer", f"{m}-models.json"), {}) or {}; need = [x for x in models.get("models", []) if x.get("relative")]
    here = [x for x in need if f("models", x["relative"])]; st = {"dir": d, "model": m, "code": f("RGBMoCapCLI.cmd"), "base": f("runtime", "python.exe"), "engine": f(".setup", "gemx-runtime.json") if m == "gemx" else f("runtime", "python.exe"), "models": len(here), "models_total": len(need), "size_gb": round(sum(x.get("minimum_bytes", 0) for x in need)/1e9, 1)}
    st["ready"] = bool(st["code"] and st["base"] and st["engine"] and (st["models"] == st["models_total"] if need else True)); return st
def install_mocap():
    """opens the project's own installer in a visible window: the person reads and answers the licence questions there"""
    d = settings()["mocap_dir"]; keys = [x["key"] for x in (jload(os.path.join(d, "installer", "gemx-models.json"), {}) or {}).get("models", []) if x.get("key")]; f = os.path.join(RUN, "setup_mocap.cmd")
    L = ["@echo off", "title Mocap setup", f'cd /d "{os.path.abspath(d)}"', 'if not exist ".setup\\tmp" mkdir ".setup\\tmp"', 'set "TEMP=%CD%\\.setup\\tmp"', 'set "TMP=%CD%\\.setup\\tmp"', "echo.", "echo  This prepares RGB MoCap by toyxyz on this PC: about 25 GB in this folder. It can take an hour or more.", "echo  You can close this window and start again later; finished parts are kept.", "echo.", "pause",
         'if not exist "runtime\\python.exe" call install.cmd', 'if not exist "runtime\\python.exe" (echo The first part did not finish. Read the message above, then try again. & pause & exit /b 1)',
         'if not exist ".setup\\gemx-runtime.json" call Setup_GEMX.cmd', 'if not exist ".setup\\gemx-runtime.json" (echo The second part did not finish. & pause & exit /b 1)',
         "echo.", "echo  Last part: the AI model files, about 7 GB, from NVIDIA and OpenMMLab under their own terms.", "choice /c YN /n /m \" Download them now? [Y/N] \"", "if errorlevel 2 exit /b 0",
         *[f'call RGBMoCapCLI.cmd models download {k}' for k in keys], "echo.", "echo  Finished. Go back to the workspace.", "pause"]
    open(f, "w", encoding="ascii", errors="replace", newline="\r\n").write("\n".join(L)); subprocess.Popen(["cmd", "/c", "start", "Mocap setup", "cmd", "/k", f], creationflags=NOWIN)
async def headroom(J, j):
    class M(ctypes.Structure): _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)]+[(n, ctypes.c_ulonglong) for n in ("total", "free", "page_total", "page_free", "v", "vf", "x")]
    while True:
        m = M(); m.size = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        if m.page_free < 2*2**30: j["short"] = True; J.kill(); return
        await asyncio.sleep(1)
def mocap(J, film, src, name, move=None, cut=(None, None), flip=False):
    """move: the id of a planned movement. Its take keeps that name, so filming it again replaces it everywhere it is used.
    cut: the useful seconds of the video (less to track, minutes instead of a quarter of an hour); flip: mirror it, when the clip used the wrong arm or leg"""
    name = move or free_name(film, name)
    async def work(j):
        bvh = src
        if not src.lower().endswith(".bvh"):
            st = mocap_status(); d = st["dir"]; w = film.p("workspace/mocap", name); os.makedirs(w, exist_ok=True); v = os.path.join(w, "video.mp4"); bvh = os.path.join(w, name+".bvh")
            if not st["ready"]: raise Stop("The mocap engine is not set up yet. Press Set up mocap.")
            mark, key = os.path.join(w, "source.json"), [os.path.basename(src), os.path.getsize(src), int(os.path.getmtime(src)), *([cut[0], cut[1], flip] if flip or cut != (None, None) else [])]      # the same video again picks up where it stopped; another video starts clean
            if jload(mark, None) != key: shutil.rmtree(os.path.join(w, "capture"), ignore_errors=True)
            jsave(mark, key)
            J.say(j, "Preparing the video"); await J.run(j, ["ffmpeg", "-v", "error", "-y", *(["-ss", cut[0]] if cut[0] else []), *(["-to", cut[1]] if cut[1] else []), "-i", src, "-an", "-vf", ("hflip," if flip else "")+"fps=30,scale='min(1280,iw)':-2", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", v], film.dir)
            await J.run(j, ["ffmpeg", "-v", "error", "-y", "-i", v, "-vf", "fps=2,scale=-2:300,tile=8x2", "-frames:v", "1", os.path.join(w, "sheet.png")], film.dir)
            cli = [os.path.join(d, "runtime", "python.exe"), "-I", "-X", "utf8", "-u", "-B", os.path.join(d, "cli_boot.py")]; m = st["model"]; prj = os.path.join(w, "capture"); J.say(j, "Finding the person and their movement. This is slow on this graphics card.")
            # its own memory stop is far too early for a 16 GB laptop, so it is off for this one job; headroom() stops the job before Windows itself runs short
            pref = os.path.join(d, "config", "local.json"); was = jload(pref, {}) or {}; jsave(pref, {**was, "resource_safety": False}); low = asyncio.create_task(headroom(J, j))
            try: await J.run(j, [*cli, "reconstruct", v, "--model", m, "--project", prj, "--compute", "low_memory", "--correction", "--foot-lock", *(["--gemx-smoothing", "normal"] if m == "gemx" else ["--camera", "static"])], d, line=lambda l: J.say(j, l[-120:]))
            except Stop:
                if j.get("short"): raise Stop("The PC ran out of memory while tracking. Close Blender, the browser and other big programs, then try again.")
                raise
            finally: low.cancel(); now = jload(pref, {}) or {}; now.pop("resource_safety", None); jsave(pref, {**now, **({"resource_safety": was["resource_safety"]} if "resource_safety" in was else {})})
            J.say(j, "Saving the movement"); await J.run(j, [*cli, "export", prj, "--model", m, "--format", "bvh", "--output", bvh, "--overwrite"], d)
        J.say(j, "Fitting it to your characters"); out = film.p("animation/mocap", name+".json"); new = film.p("workspace/mocap", name+".new.json"); await J.run(j, [PY, "animation/bvh_take.py", bvh, new, name], film.dir)
        if os.path.exists(out): b = film.p("workspace/bin"); os.makedirs(b, exist_ok=True); os.replace(out, os.path.join(b, f"{name}.{int(time.time())}.json"))
        os.replace(new, out); at = film.place_move(name) if move else None; J.say(j, f"Take ready: {name}"+(f", placed in {at}" if at else ""))
    return J.add(film, "mocap", f"Mocap: {name}", work), name
