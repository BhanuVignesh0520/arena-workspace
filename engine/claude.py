"""The chat. One Claude Code conversation per film, kept open and shown in every section. It runs with the user's own Claude login."""
import os, re, json, asyncio, shutil, subprocess, time, uuid
from common import *

NICE = {"Read": "Read", "Edit": "Changed", "Write": "Wrote", "Glob": "Looked for files", "Grep": "Searched the files", "Skill": "Opened the anim-maker guide", "ToolSearch": "Looked up a tool", "Agent": "Started a helper"}
SAFE = re.compile(r'^python( -B)? "?(animation|audio|edit|characters|location)/[\w ./-]+\.py"?( .*)?$')     # the film's own tools
OPS = re.compile(r"[;|&<>`\n\r]|\$\(")                                                                        # anything that chains a second command
WEB = "mcp__claude-in-chrome__"                                                                                # the user's own browser (Brave)
FILES = ("Edit", "Write", "NotebookEdit", "Read", "Glob", "Grep")

def find_claude():
    n = os.path.join(os.environ.get("APPDATA", ""), "npm", "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
    return n if os.path.exists(n) else shutil.which("claude.exe") or shutil.which("claude")
def slash(p): return p.replace("\\", "/")

class Chat:
    def __init__(s, film, emit, port, key):
        s.film, s.emit, s.port, s.key = film, emit, port, key
        s.proc = None; s.busy = False; s.what = None; s.asks = {}; s.cur = None; s.section = "script"; s.lock = asyncio.Lock(); s.err = []; s.log = s.load()

    # ------------------------------------------------ what was said, kept in the film folder
    def file(s): return s.film.p("workspace/chat.jsonl")
    def load(s):
        try: return [json.loads(l) for l in open(s.file(), encoding="utf-8") if l.strip()][-500:]
        except (OSError, ValueError): return []
    def add(s, role, text, **k):
        m = {"id": uuid.uuid4().hex[:10], "section": s.section, "role": role, "text": text, "time": time.time(), **k}; s.log.append(m)
        with open(s.file(), "a", encoding="utf-8") as f: f.write(json.dumps(m, ensure_ascii=False)+"\n")
        s.emit({"t": "chat", "m": m}); return m
    def set_busy(s, on, what=None): s.busy, s.what = on, what; s.emit({"t": "busy", "on": on, "what": what})

    # ------------------------------------------------ the Claude program
    def guide(s):
        g = "\n\n".join(open(os.path.join(ENGINE, "brain", x), encoding="utf-8").read() for x in ("guide.md", "flow_mocap.md"))
        for k, v in (("{ENGINE}", ENGINE), ("{SKILL}", SKILL), ("{FILM}", s.film.dir), ("{BLENDER}", BLENDER), ("{FLOW}", settings()["flow_account"] or "ask the person which Google account to use")): g = g.replace(k, slash(v))
        return g
    async def start(s):
        if s.proc and s.proc.returncode is None: return
        exe = find_claude()
        if not exe: raise ValueError("Claude Code was not found on this PC. Install it, sign in, then try again.")
        mcp = (jload(os.path.join(os.path.expanduser("~"), ".claude.json"), {}) or {}).get("mcpServers", {}); cfg = {"mcpServers": {k: v for k, v in mcp.items() if k == "premiere-pro"}}
        a = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--permission-prompt-tool", "stdio", "--permission-mode", "default",
             "--chrome", "--strict-mcp-config", "--mcp-config", json.dumps(cfg), "--append-system-prompt", s.guide(), "--add-dir", SKILL, "--add-dir", ENGINE]
        if settings()["model"]: a += ["--model", settings()["model"]]
        if s.film.state.get("session"): a += ["--resume", s.film.state["session"]]
        s.err = []; P = asyncio.subprocess.PIPE
        s.proc = await asyncio.create_subprocess_exec(*a, cwd=s.film.dir, env={**clean_env(), "ARENA_URL": f"http://127.0.0.1:{s.port}", "ARENA_KEY": s.key}, stdin=P, stdout=P, stderr=P, limit=2**26, creationflags=NOWIN)
        asyncio.create_task(s.reader(s.proc)); asyncio.create_task(s.errors(s.proc))
        await s.write({"type": "control_request", "request_id": "init", "request": {"subtype": "initialize", "hooks": None}})
    async def write(s, o): s.proc.stdin.write((json.dumps(o)+"\n").encode()); await s.proc.stdin.drain()
    async def errors(s, p):
        async for l in p.stderr: s.err = (s.err+[l.decode(errors="replace").strip()])[-8:]
    async def send(s, section, text, context=""):
        async with s.lock:
            s.section = section; s.add("you", text); s.set_busy(True)
            try:
                await s.start(); await s.write({"type": "user", "message": {"role": "user", "content": f"<workspace>{context}</workspace>\n{text}"}, "parent_tool_use_id": None, "session_id": "default"})
            except (OSError, ValueError) as e: s.set_busy(False); s.add("note", f"Claude could not start: {e}")
    async def stop(s):
        if s.proc and s.proc.returncode is None and s.busy:
            for i in list(s.asks): await s.answer(i, "deny")
            p = s.proc; await s.write({"type": "control_request", "request_id": uuid.uuid4().hex, "request": {"subtype": "interrupt"}})
            for _ in range(40):
                if not s.busy: break
                await asyncio.sleep(.1)
            # an interrupt only ends the current answer: messages still in line would start the next one, so the program ends too. The session is kept and the next message resumes it.
            quiet = s.busy; s.proc = None; s.asks = {}; s.flush()
            if p.returncode is None: await asyncio.to_thread(subprocess.run, ["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NOWIN)
            s.set_busy(False)
            if quiet: s.add("note", "Stopped.")
    async def close(s):
        p, s.proc = s.proc, None
        if p and p.returncode is None:
            try: p.stdin.close(); await asyncio.wait_for(p.wait(), 4)
            except (asyncio.TimeoutError, OSError): p.kill()
    async def fresh(s):
        await s.close(); s.asks = {}; s.film.state["session"] = None; s.film.save(); s.set_busy(False); s.add("note", "New conversation started. Claude still sees all the film's files, but not the earlier chat.")

    # ------------------------------------------------ what Claude says and does
    def flush(s):
        if s.cur and s.cur.strip(): s.add("claude", s.cur.strip())
        s.cur = None
    async def reader(s, p):
        async for raw in p.stdout:
            try: m = json.loads(raw)
            except ValueError: continue
            try: await s.handle(m)
            except Exception as e: s.add("note", f"The chat hit a problem: {type(e).__name__} {e}")
        await p.wait()
        if s.proc is p:
            s.flush(); s.proc = None; s.asks = {}
            if s.busy:
                s.set_busy(False); why = " ".join(s.err)[-400:]
                if "No conversation found" in why: s.film.state["session"] = None; s.film.save(); why = "The earlier conversation is no longer on this PC. Send your message again to start a new one."
                s.add("note", "Claude stopped. "+(why or "Send your message again."))
    async def handle(s, m):
        k = m.get("type"); top = not m.get("parent_tool_use_id")
        if k in ("system", "result") and m.get("session_id") and m["session_id"] != "default" and s.film.state.get("session") != m["session_id"]: s.film.state["session"] = m["session_id"]; s.film.save()
        if k == "stream_event" and top:
            e = m["event"]; d = e.get("delta") or {}
            if e["type"] == "content_block_start" and e["content_block"]["type"] == "text": s.flush(); s.cur = ""
            elif d.get("type") == "text_delta": s.cur = (s.cur or "")+d["text"]; s.emit({"t": "typing", "section": s.section, "text": s.cur})
            elif d.get("type") == "thinking_delta" and s.what != "Thinking": s.set_busy(True, "Thinking")
            elif e["type"] == "content_block_stop": s.flush()
        elif k == "assistant" and top:
            for b in m["message"]["content"]:
                if b["type"] == "tool_use" and b["name"] != "AskUserQuestion": t = s.describe(b["name"], b["input"]); s.add("did", t); s.set_busy(True, t)
        elif k == "control_request" and m["request"].get("subtype") == "can_use_tool": await s.permission(m["request_id"], m["request"])
        elif k == "control_cancel_request": s.asks.pop(m.get("request_id"), None); s.emit({"t": "unask", "id": m.get("request_id")})
        elif k == "result":
            s.flush(); s.set_busy(False)
            if m.get("is_error") or m.get("subtype") != "success":
                t = str(m.get("result") or ", ".join(map(str, m.get("errors") or [])) or m.get("subtype")); s.add("note", "Stopped." if m.get("subtype") == "error_during_execution" else "Claude reported: "+t[:500])
            s.film.snapshot("claude"); s.emit({"t": "refresh"})
    def describe(s, n, i):
        if n.startswith("mcp__premiere-pro__"): return "Premiere: "+n[19:].replace("_", " ")
        if n in ("Read", "Edit", "Write"): p = str(i.get("file_path") or ""); return f"{NICE[n]} {slash(os.path.relpath(p, s.film.dir)) if os.path.isabs(p) and inside(s.film.dir, p) else os.path.basename(p)}"
        if n in ("Bash", "PowerShell"): return i.get("description") or "Ran "+str(i.get("command"))[:80]
        if n.startswith(WEB): t = n[len(WEB):]; return "Browser: "+str(i.get("action_summary") or {"navigate": "open "+str(i.get("url")), "computer": str(i.get("action")).replace("_", " "), "javascript_tool": "run a small script on the page", "browser_batch": "several steps: "+", ".join(str((x.get("input") or {}).get("action_summary") or (x.get("input") or {}).get("action") or x.get("name")) for x in i.get("actions") or [])}.get(t, t.replace("_mcp", "").replace("_", " ")))[:200]
        return NICE.get(n, n)

    # ------------------------------------------------ permissions: work inside this film goes ahead, anything else is asked in the chat
    def policy(s, n, i):
        f, st = s.film, s.film.state; path = i.get("file_path") or i.get("notebook_path") or i.get("path"); full = os.path.join(f.dir, path) if path else f.dir
        if n in ("Read", "Glob", "Grep"): return "allow" if any(inside(d, full) for d in (f.dir, SKILL, ENGINE)) and not inside(RUN, full) and os.path.basename(full) != ".env" else "ask"
        if n in ("Edit", "Write", "NotebookEdit"):
            if st["script_locked"] and inside(f.p("script"), full): return "The script is locked in the workspace. Ask the user to unlock it first. Do not work around this."
            if any(inside(f.p(x), full) for x in ("workspace/state.json", "workspace/chat.jsonl", "workspace/script_history")): return "That file belongs to the workspace program. Leave it alone."
            return "allow" if inside(f.dir, full) and os.path.basename(full) != ".env" else "ask"
        if n in ("Skill", "ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "TaskOutput"): return "allow"
        if n == "Bash":
            c = i.get("command", "").strip(); single = not OPS.search(c)
            if single and (c.startswith(f'python "{slash(ENGINE)}/ws.py"') or (SAFE.match(c) and ".." not in c) or (c.split(" ")[0] in ("ls", "pwd", "wc") and ".env" not in c)): return "allow"
            return "allow" if "Bash:"+c in st["allow"] else "ask"
        if n.startswith(WEB) and s.looking(n[len(WEB):], i): return "allow"
        if re.match(r"mcp__premiere-pro__(ping|get_|list_|check_|verify_|inspect_)", n): return "allow"
        return "allow" if n in st["allow"] else "ask"
    def looking(s, t, i):
        """browser steps that only look, or open Flow; every click, key press and script is asked"""
        if t in ("list_connected_browsers", "tabs_context_mcp", "tabs_create_mcp", "find", "read_page", "get_page_text"): return True
        if t == "navigate": return bool(re.match(r"(https://)?(flow\.google\.com|labs\.google)(/|$)", str(i.get("url"))))
        if t == "computer": return i.get("action") in ("screenshot", "wait", "scroll", "zoom", "scroll_to", "hover")
        return t == "browser_batch" and bool(i.get("actions")) and all(x.get("name") != "browser_batch" and s.looking(str(x.get("name")), x.get("input") or {}) for x in i["actions"])
    def card(s, rid, r):
        n, i = r["tool_name"], r["input"]
        if n == "AskUserQuestion": return {"id": rid, "section": s.section, "kind": "question", "questions": i.get("questions", [])}
        return {"id": rid, "section": s.section, "kind": "permission", "title": s.describe(n, i), "detail": str(i.get("command") or i.get("file_path") or json.dumps(i, ensure_ascii=False))[:1500], "always": n not in FILES}
    def pending(s): return [s.card(k, r) for k, r in s.asks.items()]
    async def respond(s, rid, body):
        if s.proc and s.proc.returncode is None: await s.write({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": body}})
    async def permission(s, rid, r):
        p = "ask" if r["tool_name"] == "AskUserQuestion" else s.policy(r["tool_name"], r["input"])
        if p == "allow": await s.respond(rid, {"behavior": "allow", "updatedInput": r["input"]})
        elif p == "ask": s.flush(); s.asks[rid] = r; s.emit({"t": "ask", **s.card(rid, r)}); s.set_busy(True, "Waiting for your answer")
        else: await s.respond(rid, {"behavior": "deny", "message": p})
    async def answer(s, rid, what, answers=None):
        r = s.asks.pop(rid, None); s.emit({"t": "unask", "id": rid})
        if not r: return
        if r["tool_name"] == "AskUserQuestion" and what != "deny":
            s.add("you", "\n".join(str(v) for v in (answers or {}).values())); return await s.respond(rid, {"behavior": "allow", "updatedInput": {**r["input"], "answers": answers or {}}})
        if what == "always": s.film.state["allow"].append("Bash:"+r["input"].get("command", "").strip() if r["tool_name"] == "Bash" else r["tool_name"]); s.film.save()
        if what == "deny": s.add("note", "You said no to: "+s.describe(r["tool_name"], r["input"])); return await s.respond(rid, {"behavior": "deny", "message": "The user said no. Ask what they would like instead."})
        await s.respond(rid, {"behavior": "allow", "updatedInput": r["input"]})
