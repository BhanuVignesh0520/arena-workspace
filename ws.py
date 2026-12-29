"""Claude's remote control for the workspace. Each command waits until the work is finished.
python ws.py status | mocap <video or bvh> <move id> [from=1.2] [to=4.5] [flip=1] | look <shot> | final <shot> [<shot> ...] | characters <take> [...] | location <take> [...] [views=a,b] | build"""
import sys, os, json, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
def go(**a):
    r = urllib.request.Request(os.environ["ARENA_URL"]+"/api/tool", json.dumps(a).encode(), {"X-Key": os.environ["ARENA_KEY"], "Content-Type": "application/json"}); return json.loads(urllib.request.urlopen(r, timeout=7200).read())
A = sys.argv[1:]
if not A or "ARENA_URL" not in os.environ: sys.exit(__doc__)
c, ids = A[0], [x for x in A[1:] if x.split("=", 1)[0] not in ("from", "to", "flip", "views")]; opt = dict(x.split("=", 1) for x in A[1:] if "=" in x and x.split("=", 1)[0] in ("from", "to", "flip", "views")); views = opt["views"].split(",") if "views" in opt else None
if c == "status": r = go(op="status")
elif c == "look": rs = [go(op="shot.look", shot=x) for x in ids]; r = next((x for x in rs if not x["ok"]), rs[-1])
elif c == "mocap" and len(ids) == 2: r = go(op="mocap.run", file=ids[0], name=ids[1], flip=opt.get("flip") in ("1", "yes", "true"), **{k: opt[k] for k in ("from", "to") if k in opt})
elif c == "final": r = go(op="shot.final", shots=ids)
elif c == "characters": r = go(op="asset.draw", kind="characters", ids=ids)
elif c == "location": r = go(op="asset.draw", kind="locations", ids=ids, views=views)
elif c == "build": r = go(op="produce", premiere=False)
else: sys.exit(__doc__)
print(json.dumps(r.get("data"), ensure_ascii=False, indent=1) if r["ok"] else "FAILED: "+str(r.get("error"))+"\n"+"\n".join(r.get("log") or [])); sys.exit(not r["ok"])
