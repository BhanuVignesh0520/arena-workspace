"""One film folder: what is in it, what is locked, what is out of date."""
import os, re, ast, json, sys, glob, hashlib, subprocess, time, difflib
from common import *

BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SOUND = (".mp3", ".wav", ".m4a", ".ogg", ".flac")

def films():
    """film folders next to the Interface Engine that were made from the anim-maker starter"""
    ok = [d for d in os.listdir(SERIES) if os.path.isfile(os.path.join(SERIES, d, "film.py")) and os.path.isfile(os.path.join(SERIES, d, "animation", "layers.py"))]
    return sorted(ok, key=lambda d: -mtime(os.path.join(SERIES, d, "workspace", "state.json")))

def new(name):
    name = name.strip().rstrip(".")
    if not name or BAD.search(name) or name.lower() == os.path.basename(ENGINE).lower(): raise ValueError('Please use a plain folder name, without / \\ : * ? " < > |')
    p = os.path.join(SERIES, name)
    if os.path.exists(p): raise ValueError(f"There is already a folder called {name}.")
    r = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "new_project.py"), p], capture_output=True, text=True, creationflags=NOWIN)
    if r.returncode: raise ValueError(r.stdout+r.stderr)
    f = os.path.join(p, "film.py"); s = open(f, encoding="utf-8").read()
    s = re.sub(r'NAME, VERSION = "[^"]*", 1', lambda m: f"NAME, VERSION = {json.dumps(name, ensure_ascii=False)}, 1", s, count=1)
    open(f, "w", encoding="utf-8", newline="\n").write(s)
    os.makedirs(os.path.join(p, "script"), exist_ok=True); open(os.path.join(p, "script", "SCRIPT.md"), "w", encoding="utf-8").close()
    return name

class Film:
    _hash = {}
    SPEC = {"versions": None, "loudness": -14.8, "width": 1080, "height": 1920, "fps": 30, "max_mb": None, "source": "premiere", "notes": ""}

    def __init__(s, name):
        if name not in films(): raise ValueError(f"No film called {name}.")
        s.name, s.dir = name, os.path.join(SERIES, name); s._film = (None, None); s._code = {}
        s.state = {"stage": "script", "script_locked": False, "session": None, "allow": [], "premiere_version": 0, **(jload(s.p("workspace/state.json"), {}) or {})}
        for d in ("workspace", "audio/music", "audio/elevenlabs/sfx", "animation/layers", "animation/mocap", "script", "exports"): os.makedirs(s.p(d), exist_ok=True)
        s.save()
    def p(s, *a): return os.path.join(s.dir, *a)
    def save(s): jsave(s.p("workspace/state.json"), s.state)

    # ------------------------------------------------ script
    def script(s):
        try: return open(s.p("script/SCRIPT.md"), encoding="utf-8").read()
        except OSError: return ""
    def history(s): return sorted(glob.glob(glob.escape(s.p("workspace/script_history"))+"/*.md"))
    def snapshot(s, by="you"):
        """keep every different version; typing within two minutes counts as one version"""
        t, h = s.script(), s.history()
        if not t.strip() or (h and open(h[-1], encoding="utf-8").read() == t): return
        os.makedirs(s.p("workspace/script_history"), exist_ok=True)
        same = h and by == "you" and h[-1].endswith("_you.md") and time.time()-mtime(h[-1]) < 120
        f = h[-1] if same else s.p("workspace/script_history", time.strftime("%Y%m%d-%H%M%S")+f"_{by}.md")
        open(f, "w", encoding="utf-8", newline="\n").write(t)
    def save_script(s, t):
        if s.state["script_locked"]: raise ValueError("The script is locked. Unlock it first.")
        open(s.p("script/SCRIPT.md"), "w", encoding="utf-8", newline="\n").write(t); s.snapshot("you")
    def versions(s): return [{"file": os.path.basename(f), "by": f[:-3].split("_")[-1], "time": mtime(f), "words": len(open(f, encoding="utf-8").read().split())} for f in reversed(s.history())]
    def version(s, file):
        old = open(s.p("workspace/script_history", os.path.basename(file)), encoding="utf-8").read()
        return {"text": old, "diff": [l for l in difflib.ndiff(old.splitlines(), s.script().splitlines()) if l[0] != "?"]}

    # ------------------------------------------------ film.py, read by a separate Python so a typo in it can never stop the workspace
    def film(s):
        m = mtime(s.p("film.py"))
        if s._film[0] != m:
            code = "import sys,json;sys.path.insert(0,'.');import film as F;print('@@'+json.dumps({k:getattr(F,k,None) for k in('NAME','VERSION','SHOTS','ENDINGS','TRACKS','LINES','SFX','PLACE','BEDS','MUSIC','LOGO','SUBS')},default=str))"
            r = subprocess.run([sys.executable, "-B", "-c", code], cwd=s.dir, capture_output=True, text=True, encoding="utf-8", env=clean_env(), creationflags=NOWIN, timeout=30)
            s._film = (m, json.loads(r.stdout.split("@@", 1)[1]) if "@@" in r.stdout else {"error": "film.py: "+(r.stderr.strip().splitlines() or ["could not be read"])[-1]})
        return s._film[1]
    def edit_film(s, pat, rep):
        f = s.p("film.py"); t = open(f, encoding="utf-8").read(); t2, n = re.subn(pat, lambda m: rep, t, count=1, flags=re.M)
        if not n: raise ValueError("film.py does not look as expected. Ask Claude in the chat to put it right.")
        open(f, "w", encoding="utf-8", newline="\n").write(t2)
    def bump(s):
        """a new edit number: Premiere locks the files it has imported, so every edit gets its own folders"""
        F = s.film(); s.edit_film(r"^NAME, VERSION = (\"[^\"]*\"|'[^']*'), *\d+", f"NAME, VERSION = {json.dumps(F['NAME'], ensure_ascii=False)}, {F['VERSION']+1}")
    def set_music(s, L): s.edit_film(r"^MUSIC = \[.*\] *$", "MUSIC = ["+", ".join("("+", ".join(repr(x) for x in m)+")" for m in L)+"]")

    # ------------------------------------------------ shots: a fingerprint of everything that draws a shot, so only changed shots are rendered again
    def code(s):
        m = mtime(s.p("animation/clips.py"))
        if s._code.get("m") != m:
            src = open(s.p("animation/clips.py"), encoding="utf-8").read(); top, clips, loose = {}, {}, []
            names_in = lambda n: {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
            try: tree = ast.parse(src)
            except SyntaxError as e: s._code = {"m": m, "error": f"clips.py line {e.lineno}: {e.msg}", "top": {}, "clips": {}, "loose": ""}; return s._code
            for n in tree.body:
                t = ast.get_source_segment(src, n) or ""
                names = [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [x.id for a in getattr(n, "targets", []) for x in ast.walk(a) if isinstance(x, ast.Name)]
                if "CLIPS" in names:
                    v = n.value
                    pairs = [(k.arg, k.value) for k in v.keywords] if isinstance(v, ast.Call) else [(getattr(k, "value", None), x) for k, x in zip(v.keys, v.values)] if isinstance(v, ast.Dict) else []
                    clips.update({k: (ast.get_source_segment(src, x), names_in(x)) for k, x in pairs if k})
                elif names:
                    for x in names: top[x] = (t, names_in(n))
                elif not isinstance(n, ast.If): loose.append(t)
            s._code = {"m": m, "top": top, "clips": clips, "loose": "\n".join(loose)}
        return s._code
    def animated(s, shot): return shot in s.code()["clips"]
    def filehash(s, f):
        p = s.p(f); k = (p, mtime(p))
        if k not in Film._hash: Film._hash[k] = hashlib.sha1(open(p, "rb").read()).hexdigest() if k[1] else "-"
        return Film._hash[k]
    def layers(s, shot):
        L = jload(s.p("animation/layers", shot+".json"), {}) or {}; return {"mocap": L.get("mocap") or [], "nudges": L.get("nudges") or []}
    def fingerprint(s, shot):
        c = s.code()
        if shot not in c["clips"]: return None
        seen, todo, out = {}, set(c["clips"][shot][1]), [c["loose"], c["clips"][shot][0], str((s.film().get("SHOTS") or {}).get(shot))]
        p = (s.film().get("PACE") or {}).get(shot)
        if p: out.append(str(p))
        while todo:
            n = todo.pop()
            if n in seen or n not in c["top"]: continue
            seen[n] = c["top"][n][0]; todo |= c["top"][n][1]
        out += [seen[k] for k in sorted(seen)]; L = s.layers(shot)
        if L["mocap"] or L["nudges"]:
            out.append(json.dumps([[{k: v for k, v in x.items() if k not in ("id", "by", "note")} for x in L[g]] for g in ("mocap", "nudges")], sort_keys=True))
            out += [s.filehash(f"animation/mocap/{m.get('take')}.json") for m in L["mocap"]]
        out += [s.filehash(f) for f in ("animation/rig.py", "animation/layers.py", "animation/cast_specs.py", "animation/engine.py", "characters/concepts/cast_concepts.py", "characters/concepts/cast_arena.py", "characters/concepts/sculpt.py", "location/build_set.py", "location/arena_lib.py")]
        return hashlib.sha1("\0".join(out).encode()).hexdigest()[:12]
    def full_dir(s, shot):
        """newest full render of this shot, and the fingerprint it was made from"""
        for v in range(s.film().get("VERSION") or 1, 0, -1):
            d = s.p(f"animation/full{v}", shot)
            if os.path.isdir(d): return d, (jload(os.path.join(d, "stamp.json"), {}) or {}).get("fp")
        return None, None
    def shots(s):
        F = s.film(); out, t = [], 0; ends = {x for e in (F.get("ENDINGS") or {}).values() for x in e}
        for n, sec in (F.get("SHOTS") or {}).items():
            fp = s.fingerprint(n); pv = jload(s.p("workspace/previews", n+".json"), {}) or {}; d, ffp = s.full_dir(n)
            out.append({"name": n, "seconds": sec, "start": None if n in ends else round(t, 3), "ending": n in ends, "animated": fp is not None, "final": bool(fp and ffp == fp),
                        "preview": pv.get("file"), "img": pv.get("img"), "quality": pv.get("quality"), "stale": bool(pv) and pv.get("fp") != fp, "fp": fp, "layers": s.layers(n),
                        "lines": [{"id": k, "who": l[0], "file": l[1], "from": l[5], "to": round(l[5]+l[3]-l[2], 3)} for k, l in (F.get("LINES") or {}).items() if l[4] == n],
                        "subs": [x[1:] for x in F.get("SUBS") or [] if x[0] == n]})
            if n not in ends: t += sec
        return out

    # ------------------------------------------------ assets: workspace/assets.json is written by Claude, pictures are found on disk
    def raw_assets(s): A = jload(s.p("workspace/assets.json"), {}); return A if isinstance(A, dict) else {}
    def assets(s):
        A, lib = s.raw_assets(), jload(os.path.join(ENGINE, "library", "cast.json"), {})
        pics = lambda d, t, pre: {os.path.basename(f)[len(str(t))+1:-4]: pre+os.path.basename(f) for f in sorted(glob.glob(glob.escape(os.path.join(d, str(t)))+"_*.png"))}
        libdir = os.path.join(ENGINE, "library"); places = jload(os.path.join(libdir, "places.json"), {})
        out = {"characters": [], "locations": [], "exists": bool(A), "library": [{"id": k, "name": v[0], "line": v[1]} for k, v in lib.items()], "places": [{"id": k, "name": v[0], "line": v[1]} for k, v in places.items()]}
        for kind in ("characters", "locations"):
            for a in A.get(kind) or []:
                if not isinstance(a, dict) or not a.get("id"): continue
                tk = []
                for t in a.get("takes") or []:
                    if kind == "characters":
                        im = {v: f"characters/concepts/renders/{t}_{v}.png" for v in ("full", "side", "bust")}
                        if not os.path.exists(s.p(im["full"])): im = {v: f"@library/{t}_{v}.png" for v in im} if t in lib else {}
                    else: im = pics(libdir, t, "@library/") if t in places else pics(s.p("location/renders"), t, "location/renders/")
                    tk.append({"id": t, "img": im, "time": max([mtime(s.p(x)) for x in im.values() if x[0] != "@"] or [0])})
                out[kind].append({**{k: a.get(k) for k in ("id", "name", "line", "notes", "picked", "locked", "returning")}, "takes": tk})
        return out
    def set_asset(s, kind, id, **k):
        A = s.raw_assets(); a = next((a for a in A.get(kind) or [] if a.get("id") == id), None)
        if not a: raise ValueError("That asset is no longer in the list.")
        a.update(k); jsave(s.p("workspace/assets.json"), A)
    def drop_returning(s, kind, id):
        """take something from the series library off this film again; the library keeps it"""
        A = s.raw_assets(); a = next((a for a in A.get(kind) or [] if a.get("id") == id), None)
        if not a or not a.get("returning") or a.get("locked"): raise ValueError("Unlock it first.")
        A[kind].remove(a); jsave(s.p("workspace/assets.json"), A)
    def add_returning(s, cid):
        place = jload(os.path.join(ENGINE, "library", "places.json"), {}); lib = {**jload(os.path.join(ENGINE, "library", "cast.json"), {}), **place}; A = s.raw_assets(); A.setdefault("characters", []); A.setdefault("locations", []); L = A["locations" if cid in place else "characters"]
        if cid not in lib: raise ValueError("That one is not in the series library.")
        if not any(cid in (a.get("takes") or []) for a in L):
            L.append({"id": cid, "name": lib[cid][0], "line": lib[cid][1], "takes": [cid], "picked": cid, "locked": cid not in place, "returning": True}); jsave(s.p("workspace/assets.json"), A)

    # ------------------------------------------------ the rest
    def notes(s):
        """what the script file said about later sections, sorted by Claude"""
        d = jload(s.p("workspace/notes.json"), {}); d = d if isinstance(d, dict) else {}; return {k: str(d[k]).strip() for k in ("assets", "animation", "production", "export") if d.get(k) and str(d[k]).strip()}
    def moves(s):
        """workspace/moves.json, written by Claude: the movements to film (in Google Flow or with a camera) and where each one goes"""
        out, seen = [], set(); d = jload(s.p("workspace/moves.json"), []); d = d.get("moves") if isinstance(d, dict) else d
        for m in d if isinstance(d, list) else []:
            if not isinstance(m, dict) or not re.fullmatch(r"[a-z0-9_]{1,40}", str(m.get("id"))) or m["id"] in seen: continue
            seen.add(m["id"]); L = s.layers(str(m["shot"])) if re.fullmatch(r"[a-z0-9_]{1,60}", str(m.get("shot"))) else {"mocap": []}
            t = s.p("animation/mocap", m["id"]+".json"); out.append({**{k: m.get(k) for k in ("id", "name", "who", "shot", "at", "in", "out", "speed", "parts", "place", "turn", "prompt", "note", "hand")}, "take": os.path.exists(t), "placed": any(x.get("take") == m["id"] for x in L["mocap"])})
        return out
    def place_move(s, id):
        """puts a finished take on its character, where Claude planned it; returns the shot or None when that shot does not exist yet"""
        m = next((m for m in s.moves() if m["id"] == id), None); tk = next((t for t in s.takes() if t["name"] == id), None)
        if not m or not tk or m["placed"] or not m["who"] or not s.animated(m["shot"]): return None
        num = lambda k, d: float(m[k]) if isinstance(m[k], (int, float)) else d
        L = s.layers(m["shot"]); a = max(0, min(num("in", 0), tk["seconds"]-.1)); z = min(tk["seconds"], max(a+.1, num("out", tk["seconds"])))
        t0, sp, sec = max(0, num("at", 0)), max(.1, num("speed", 1)), float((s.film().get("SHOTS") or {}).get(m["shot"]) or 0)
        fade = 0 if t0 == 0 and sec and (z-a)/sp >= sec-.05 else .25                  # a take that fills the shot must not blend in from the standing pose
        L["mocap"].append({"id": "mv_"+id, "who": m["who"], "take": id, "at": t0, "in": a, "out": z, "speed": sp, "fade": fade, "parts": m["parts"] if m["parts"] in ("all", "upper", "arms", "head", "legs") else "all", "place": "stay" if m["place"] == "stay" else "here", "turn": num("turn", 0)})
        jsave(s.p("animation/layers", m["shot"]+".json"), L); return m["shot"]
    def takes(s):
        out = []
        for f in sorted(glob.glob(glob.escape(s.p("animation/mocap"))+"/*.json"), key=lambda f: -mtime(f)):
            d = jload(f, {}) or {}
            if d.get("frames"): out.append({"name": os.path.basename(f)[:-5], "seconds": d.get("seconds"), "source": d.get("source"), "time": mtime(f)})
        return out
    def sounds(s):
        F = s.film(); L, X, B, M = F.get("LINES") or {}, F.get("SFX") or {}, F.get("BEDS") or {}, F.get("MUSIC") or []
        need = {f"elevenlabs/{l[1]}" for l in L.values()} | {f"elevenlabs/sfx/{x[0]}" for x in X.values()} | {f"elevenlabs/sfx/{g[0]}" for b in B.values() for g in b[1]} | {f"music/{m[0]}" for m in M}
        ls = lambda d: sorted(x for x in os.listdir(s.p("audio", d)) if x.lower().endswith(SOUND)) if os.path.isdir(s.p("audio", d)) else []
        return {"voices": ls("elevenlabs"), "effects": ls("elevenlabs/sfx"), "music": ls("music"), "missing": sorted(x for x in need if not os.path.exists(s.p("audio", x))),
                "lanes": s.lanes(), "music_used": M}
    def lanes(s):
        """every sound on the film's own clock, for the picture of the edit"""
        F = s.film(); ends = {x for e in (F.get("ENDINGS") or {}).values() for x in e}; T, t, first = {}, 0, next(iter((F.get("ENDINGS") or {"": []}).values()), [])
        for n, sec in (F.get("SHOTS") or {}).items():
            if n not in ends: T[n] = t; t += sec
        total = t
        for n in first: T[n] = total; total += F["SHOTS"].get(n, 0)
        out = {tr: [] for tr in F.get("TRACKS") or []}; put = lambda tr, label, sh, at, ln: out.setdefault(tr, []).append({"label": label, "start": round(T[sh]+at, 3), "len": round(ln, 3)}) if sh in T else None
        for k, l in (F.get("LINES") or {}).items(): put(l[0], k, l[4], l[5], l[3]-l[2])
        for tr, k, sh, at in F.get("PLACE") or []: x = (F.get("SFX") or {}).get(k); put(tr, k, sh, at, x[2]-x[1] if x else .2)
        for k, b in (F.get("BEDS") or {}).items(): put(b[0], k, b[2], b[3], b[4])
        if F.get("MUSIC"): out["Music"] = [{"label": m[0], "start": m[2], "len": m[3] or max(0, t-m[2])} for m in F["MUSIC"]]
        return {"tracks": [{"name": k, "clips": v} for k, v in out.items()], "total": total, "film": t}
    def spec(s): return {**s.SPEC, **(jload(s.p("workspace/export.json"), {}) or {})}
    def sequences(s):
        F = s.film(); return sorted(os.path.basename(f)[:-4] for f in glob.glob(glob.escape(s.p("edit", f"{F.get('NAME')} v{F.get('VERSION')}"))+"*.xml"))
    def exports(s):
        return [{"file": "exports/"+os.path.basename(f), "time": mtime(f), "mb": round(os.path.getsize(f)/1e6, 1), "report": (jload(f[:-4]+".json", {}) or {}).get("report", "")} for f in sorted(glob.glob(glob.escape(s.p("exports"))+"/*.mp4"), key=lambda f: -mtime(f))]
    def preview_film(s):
        p = f"edit/preview_v{s.film().get('VERSION')}.mp4"; return {"file": p, "time": mtime(s.p(p))} if os.path.exists(s.p(p)) else None
    def view(s):
        F = s.film(); good = "error" not in F
        return {"name": s.name, "state": {k: s.state.get(k) for k in ("stage", "script_locked", "premiere_version")}, "script": s.script(), "versions": s.versions()[:40],
                "film": {"error": F.get("error") or s.code().get("error"), "name": F.get("NAME"), "version": F.get("VERSION"), "logo": F.get("LOGO"), "endings": F.get("ENDINGS"), "subs": len(F.get("SUBS") or [])},
                "shots": s.shots() if good else [], "assets": s.assets(), "takes": s.takes(), "moves": s.moves(), "sounds": s.sounds(), "spec": s.spec(), "sequences": s.sequences(), "exports": s.exports(), "preview": s.preview_film(), "notes": s.notes(),
                "demo": "walk_in" in (F.get("SHOTS") or {}) and "host_a.wav" in json.dumps(F.get("LINES") or {})}
    def signature(s):
        """cheap check the watcher makes twice a second"""
        out = []
        for d in ("script", "workspace", "workspace/previews", "animation/layers", "animation/mocap", "characters/concepts/renders", "location/renders", "audio/elevenlabs", "audio/elevenlabs/sfx", "audio/music", "edit", "exports"):
            try: out += [(d, e.name, 0 if e.name.endswith((".mp4", ".wav")) else e.stat().st_mtime) for e in os.scandir(s.p(d)) if e.is_file() and e.name not in ("chat.jsonl", "state.json") and not e.name.endswith((".tmp", ".part.mp4"))]
            except OSError: pass
        return hash((tuple(out), *[mtime(s.p(f)) for f in ("film.py", "animation/clips.py", "animation/cast_specs.py", "location/build_set.py", "characters/concepts/cast_concepts.py")]))
