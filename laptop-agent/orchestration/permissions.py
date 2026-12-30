"""Local execution boundary. Remote input can narrow permissions, never grant a shell."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
from contextlib import contextmanager, ExitStack
import re
import stat
import time
from uuid import uuid4

from planner import clean
from .registry import GATEWAY

BLOCK = "Project isolation unavailable for this adapter. Select Kilo Gateway for reviewed file tools."
LEVELS = ("chat", "read", "create", "development", "advanced")
PRIVATE = re.compile(r"secret|credential|password|token|private|auth|config|key|cookie|session|sitecustomize|usercustomize|conftest|setup\.py|__init__",re.I)
FILENAME = re.compile(r"(?!con\.|nul\.|aux\.|prn\.|com[0-9]\.|lpt[0-9]\.)[a-z0-9_-]{1,80}\.(txt|md|py|js|ts|css|html|csv)",re.I|re.ASCII)


class Denied(PermissionError):
    pass


def brokered_provider(key):
    return key in ("gateway", "kilo", "opencode")


def allowed_provider(key):
    return brokered_provider(key)


SCOPED_WRITES = re.compile(
    r"\b(?:(?:do not|don't|never) (?:create or modify|create or edit|change|edit|modify|touch|write to) (?:any )?other files"
    r"|without (?:changing|editing|modifying|touching) (?:any )?other files"
    r"|no other (?:project )?files (?:were |are |will be )?(?:changed|modified|edited|created|touched))\b", re.I
)
NAMED_WRITE_LIMIT = re.compile(
    r"\b(?:only (?:create or modify|create or edit|create|edit|modify|touch)|(?:create|edit|modify|touch) only)\s+"
    r"((?:`?[\w-]+\.[\w]+`?)(?:\s*(?:,|and)\s*`?[\w-]+\.[\w]+`?)*)",
    re.I,
)


EXCEPT_WRITES = re.compile(
    r"\b(?:do not|don't|never) (?:create or modify|create or edit|create|edit|modify|touch|change)"
    r" (?:any )?files? other than ((?:`?[\w-]+\.[\w]+`?)(?:\s*(?:,|and)\s*`?[\w-]+\.[\w]+`?)*)",
    re.I,
)


# Only relax the generic "without modifying" rule for an explicit edit target.
# The named protected file must never become a write target.
TARGETED_EDIT = re.compile(
    r"(?im)^[ \t]*(?:please )?(?:fix|correct|edit|modify|update)"
    r"(?: (?:the )?(?:failing )?(?:assertion|test|bug) in)? "
    r"\x60?([\w-]+\.\w+)\x60? (without (?:modifying|changing|editing|touching) "
    r"\x60?([\w-]+\.\w+)\x60?)(?=[.!]?(?:\s|$))"
)


def write_limit(prompt):
    """Extract explicit root filenames for supported scoped-write instructions."""
    names = lambda text: {n.lower() for n in re.findall(r"\b[\w-]+\.[\w]+\b", text) if valid(n)}
    limits = [names(match[1]) for pattern in (NAMED_WRITE_LIMIT, EXCEPT_WRITES) for match in pattern.finditer(prompt)]
    for match in TARGETED_EDIT.finditer(prompt):
        target, protected = match[1].lower(), match[3].lower()
        limits.append({target} if valid(target) and target != protected else set())
    if SCOPED_WRITES.search(prompt):
        limits.append(names(prompt))
    return sorted(set.intersection(*limits)) if limits else None


def restrict_writes(item, name, args):
    allowed = item.get("write_limit")
    if allowed is not None and name in ("edit_file", "create_file") and args["name"].lower() not in allowed:
        raise Denied("File is outside the task's requested write scope")


def restrict(scope, previous, prompt):
    if scope not in LEVELS or previous not in LEVELS:
        raise Denied("Invalid file access setting")
    level=min(LEVELS.index(scope),LEVELS.index(previous))
    if write_limit(prompt):
        prompt = TARGETED_EDIT.sub(lambda m: m[0][:m.start(2)-m.start()], prompt)
        prompt = EXCEPT_WRITES.sub("", SCOPED_WRITES.sub("", prompt))
        prompt = re.sub(r"\b(?:avoid creating|without generating) additional files\b", "", prompt, flags=re.I)
    if re.search(r"\b(no file access|no tools|without (?:reading|accessing)|do not (?:read|access)|don't (?:read|access))\b",prompt,re.I):
        level=0
    elif re.search(r"\bread[ -]?only\b|\b(?:no|never|without|do not|don't|avoid)\b[^\n.]{0,80}\b(?:writ\w*|creat\w*|modif\w*|chang\w*|edit\w*|files?)\b",prompt,re.I):
        level=min(level,1)
    if re.search(r"\b(?:no|never|without|do not|don't|avoid)\b[^\n.]{0,80}\b(?:run\w*|execut\w*|commands?|tests?|terminal|shell)\b",prompt,re.I):
        level=min(level,2)
    return LEVELS[level]


PROJECT={"pytest":"pytest","npm_test":"npm test","run_python":"python","run_js":"node"}


def tools(scope):
    return {"chat":(), "read":GATEWAY[:2], "create":GATEWAY, "development":GATEWAY+tuple(PROJECT)+("edit_file","test_js"), "advanced":GATEWAY+tuple(PROJECT)+("edit_file","test_js","check_js")}.get(scope,())


def audit(manager,item,task,action,outcome,ticket=""):
    def digest(value):
        return hashlib.sha256(str(value).encode()).hexdigest()[:16]
    record=dict(at=time.time(),session=digest((item or {}).get("id","")),task=digest(task),
                project=digest((item or {}).get("project","")),action=action,outcome=outcome,
                ticket=digest(ticket))
    with manager.path.with_suffix(".audit.jsonl").open("a",encoding="utf8") as f:
        f.write(json.dumps(record)+"\n")


def root_ok(root):
    root=Path(root)
    if not root.is_absolute() or root.resolve(strict=True)!=root or not root.is_dir():
        raise Denied("Invalid project root")
    for p in (root,*root.parents):
        st=p.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400:
            raise Denied("Redirected project")
    return root


def valid(name):
    return name=="package.json" or isinstance(name,str) and FILENAME.fullmatch(name) and not PRIVATE.search(name)


def regular(st):
    return stat.S_ISREG(st.st_mode) and st.st_nlink==1 and not getattr(st,"st_file_attributes",0)&0x400


def inspect_file(path):
    initial=path.lstat()
    if not regular(initial):
        raise Denied("Linked or special file")
    with path.open("rb") as f:
        st=os.fstat(f.fileno())
        if not regular(st) or not os.path.samestat(st,initial) or not os.path.samestat(st,path.lstat()):
            raise Denied("File changed")
        raw=f.read(24001)
    if len(raw)>24000 or b"\0" in raw:
        raise Denied("Unsupported content")
    text=raw.decode("utf8")
    if clean(text)!=text:
        raise Denied("Sensitive content")
    return text


def validate(scope,name,args):
    if name not in tools(scope) or not isinstance(args,dict):
        raise Denied("Operation forbidden")
    fields={"list_files":set(),"read_file":{"name"},"create_file":{"name","content"}}
    fields.update(edit_file={"name","content"},test_js={"name"},check_js={"name"})
    fields.update(pytest=set(),npm_test=set(),run_js={"name"},run_python={"name"})
    if name=="run_python" and not str(args.get("name")).endswith(".py"):
        raise Denied("Expected Python")
    if name in ("run_js","test_js","check_js") and not str(args.get("name")).endswith(".js"):
        raise Denied("Expected JavaScript")
    if set(args)!=fields[name] or ("name" in args and not valid(args["name"])):
        raise Denied("Unsupported arguments")
    if name in ("create_file","edit_file"):
        text=args["content"]
        if not isinstance(text,str) or len(text)>12000 or clean(text)!=text or "\0" in text:
            raise Denied("Unsafe file contents")


@contextmanager
def pin(root):
    """Keep Windows directory components from being renamed during use."""
    if os.name!="nt":
        raise Denied("Directory pinning unavailable")
    import ctypes
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    open_dir=kernel.CreateFileW
    open_dir.restype=w.HANDLE
    open_dir.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
    close=kernel.CloseHandle
    close.argtypes=[w.HANDLE]
    with ExitStack() as stack:
        for part in (*reversed(root.parents),root):
            if part==part.parent:
                continue
            # OPEN_EXISTING, BACKUP_SEMANTICS | OPEN_REPARSE_POINT, no DELETE sharing.
            handle=open_dir(str(part),0,3,None,3,0x02200000,None)
            if handle==w.HANDLE(-1).value:
                raise Denied("Cannot lock project directory")
            stack.callback(close,handle)
            if part.lstat().st_file_attributes & 0x400:
                raise Denied("Redirected directory")
        yield


def execute(root,scope,name,args,identity):
    with pin(root):
        return _execute(root,scope,name,args,identity)


def _execute(root,scope,name,args,identity):
    validate(scope,name,args)
    root=root_ok(root)
    if not os.path.samestat(root.stat(),identity):
        raise Denied("Project replaced")
    if name=="list_files":
        return json.dumps([p.name for p in root.iterdir() if valid(p.name) and regular(p.lstat())][:100])
    path=root/args["name"]
    if name=="read_file":
        return inspect_file(path)
    if name!="create_file":
        raise Denied("Use reviewed operation")
    # Exclusive creation never follows an existing leaf or overwrites a file.
    with path.open("x",encoding="utf8") as f:
        f.write(args["content"])
    return "Created"


def approval_json(values):
    # Raw file text is checked before encoding. JSON turns a newline before a
    # decorator into "n@...", which looks like an email to the transport filter.
    if any(isinstance(v,str) and clean(v)!=v for v in values.values()):
        raise Denied("Sensitive content")
    return json.dumps(values,indent=2,ensure_ascii=False).replace(r"\n@",r"\n\u0040")


async def request_once(manager,item,task,action,detail,cwd,ticket):
    """Single-use approval shared with the Codex and ACP bridges."""
    key=item["id"]
    if key in manager.decisions or len(detail)>16000 or clean(detail)!=detail:
        raise Denied("Invalid approval request")
    future=asyncio.get_running_loop().create_future()
    manager.decisions[key]=(ticket,future)
    item["action"]=dict(ticket=ticket,reason=action,detail=detail,cwd=cwd)
    item["status"]="waiting for approval"
    try:
        audit(manager,item,task,action,"requested",ticket)
        await manager.snapshot()
        try:
            ok=await asyncio.wait_for(future,600)
        except asyncio.TimeoutError:
            ok=False
        if ok:
            audit(manager,item,task,action,"approved",ticket)
        return ok
    finally:
        manager.decisions.pop(key,None)
        item.pop("action",None)
        if item["status"]=="waiting for approval":
            item["status"]="running"


async def review(manager,item,task,name,args):
    key=item["id"]
    ticket=str(uuid4())
    action=name if name in tools("advanced") else "unsupported"
    try:
        validate(item["access"],name,args)
        restrict_writes(item,name,args)
        root=root_ok(manager.working_dir(item["project"],key))
        identity=root.stat()
        detail=approval_json(args)
        special=name in ("edit_file","test_js","check_js")
        if name in PROJECT:
            command=PROJECT[name]+(" "+args["name"] if "name" in args else "")
            suffix=".py" if name in ("pytest","run_python") else ".js"
            files={}
            with pin(root):
                for path in sorted(root.iterdir()):
                    if valid(path.name) and (path.suffix==suffix or (suffix==".js" and path.name=="package.json")):
                        files[path.name]=inspect_file(path)
                        if len(files)>40:
                            raise Denied("Project snapshot too large")
            if not files or ("name" in args and args["name"] not in files) or (name=="npm_test" and "package.json" not in files):
                raise Denied("Missing project files")
            detail=command+" (offline Docker)\n"+approval_json(files)
        if special:
            path=root/args["name"]
            with pin(root):
                original=inspect_file(path)
            if name=="edit_file":
                detail="Replace entire file. Current contents:\n"+original+"\nProposed replacement:\n"+detail
            else:
                command="node --test" if name=="test_js" else "node --check"
                detail=command+" "+args["name"]+" (offline disposable container, single file)\n"+original
        ok=await request_once(manager,item,task,name,detail,item["project"],ticket)
        item["history"].append(dict(role="status",text=("Approved: " if ok else "Declined: ")+name,task_id=task,at=time.time()))
        manager.save()
        if not ok:
            raise Denied("User declined")
        if name in PROJECT:
            validate(item["access"],name,args)
            return await run_checked(manager,item,task,name,ticket,files,command)
        if special:
            validate(item["access"],name,args)
            with pin(root):
                if not os.path.samestat(root_ok(root).stat(),identity) or inspect_file(path)!=original:
                    raise Denied("File changed while awaiting approval")
                if name=="edit_file":
                    import tempfile
                    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
                        temp=Path(f.name)
                        f.write(args["content"].encode())
                    try:
                        os.replace(temp,path)
                    finally:
                        temp.unlink(missing_ok=True)
                    result="Edited "+path.name
            if name!="edit_file":
                return await run_checked(manager,item,task,name,ticket,{path.name:original},command)
        else:
            result=execute(root,item["access"],name,args,identity)
        audit(manager,item,task,action,"executed",ticket)
        return result
    except (OSError,ValueError,RuntimeError,asyncio.TimeoutError,asyncio.CancelledError):
        audit(manager,item,task,action,"rejected",ticket)
        raise


def public(value):
    """Mask stored legacy text before a workspace or history response."""
    if isinstance(value,dict):
        return {k:public(v) for k,v in value.items()}
    if isinstance(value,list):
        return [public(v) for v in value]
    return clean(value) if isinstance(value,str) else value

async def run_checked(manager,item,task,name,ticket,files,command):
    import isolated_node
    result=clean(await asyncio.to_thread(isolated_node.run,files,command))
    root=root_ok(manager.working_dir(item["project"],item["id"]))
    with pin(root):
        if any(inspect_file(root/key)!=value for key,value in files.items()):
            raise Denied("Tested snapshot differs from disk")
    item["history"].append(dict(role="status",text=command+" - "+result,
        task_id=task,at=time.time(),exit_code=int(result.split()[1])))
    manager.save()
    await manager.observe(item,task,result)
    audit(manager,item,task,name,"executed" if result.startswith("Exit 0\n") else "failed",ticket)
    return result
