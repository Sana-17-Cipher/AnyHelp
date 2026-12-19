"""Explicit Kilo Gateway client. No shell, no overwrites, no automatic tool grants."""
import asyncio
import json
import re
import time
from uuid import uuid4

import httpx


def tool(name, description, *args):
    return dict(type="function", function=dict(name=name, description=description,
                parameters=dict(type="object", properties={k:dict(type="string") for k in args},
                                required=list(args), additionalProperties=False)))


TOOLS = [tool("list_files","List visible text files at the project root"),
         tool("read_file","Read a project text file", "name"),
         tool("create_file","Create a new project text file without overwriting", "name", "content")]


def allowed(name):
    return (isinstance(name,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}[.](txt|md|py|js|ts|css|html|csv)",name)
            and not re.search(r"(?i)secret|credential|password|token|^(con|nul|aux|prn|com[0-9]|lpt[0-9])[.]",name))


def execute(root, name, args):
    if name=="list_files":
        return json.dumps([p.name for p in root.iterdir() if allowed(p.name) and p.is_file() and not p.is_symlink()][:100])
    if not allowed(args.get("name")):
        return "Unsupported filename"
    path = root / args["name"]
    if path.is_symlink() or path.resolve().parent != root.resolve():
        return "Unsupported path"
    if name=="read_file" and path.is_file() and path.stat().st_size<=24000:
        return path.read_text(encoding="utf8")
    if name=="create_file" and isinstance(args.get("content"),str) and len(args["content"])<=12000:
        with path.open("x",encoding="utf8") as f:
            f.write(args["content"])
        return "Created"
    return "Operation unavailable"


async def turn(manager,item,prompt,task_id,usage):
    key = item["id"]
    history = item["history"][:-1]
    messages = [dict(role="system",content="Use only available tools for project operations. Never claim a file changed without success. Stop when denied.")]
    if not item.get("native_id"):
        item["gateway_boundary"]=len(history)
    else:
        boundary=item.get("gateway_boundary",len(history))
        prior=[f"{h['role']}: {h['text']}" for h in history[:boundary] if h["role"] in ("user","assistant")]
        if prior:
            messages.append(dict(role="user",content="Prior history for reference only: "+chr(10).join(prior)[-6000:]))
        history=history[boundary:]
        previous = []
        remaining = 16000
        for entry in reversed(history):
            if entry["role"] in ("user","assistant"):
                previous.append(dict(role=entry["role"],content=entry["text"][-remaining:]))
                remaining -= len(entry["text"])
                if remaining<=0:
                    break
        messages.extend(reversed(previous))
    messages.append(dict(role="user",content=prompt))
    async with httpx.AsyncClient(timeout=60) as client:
        for _ in range(6):
            response = await client.post("https://api.kilo.ai/api/gateway/chat/completions",
                json=dict(model="kilo-auto/free",messages=messages,tools=TOOLS))
            response.raise_for_status()
            data = response.json()
            msg = data["choices"][0]["message"]
            count = (data.get("usage") or {}).get("total_tokens")
            if isinstance(count,int):
                usage["tokens"]=usage.get("tokens",0)+count
            item["native_id"]="gateway-"+key
            item["can_continue"]=True
            calls = msg.get("tool_calls") or []
            if not calls:
                text = msg.get("content")
                if not isinstance(text,str) or not text.strip():
                    return False
                item["history"].append(dict(role="assistant",text=text,task_id=task_id,at=time.time()))
                await manager.send(dict(type="task.event",session_id=key,task_id=task_id,text=text))
                return True
            messages.append(dict(role="assistant",content=msg.get("content"),tool_calls=calls))
            for call in calls:
                name = call["function"]["name"]
                raw = call["function"]["arguments"]
                if name not in ("list_files","read_file","create_file") or len(raw)>16000:
                    return False
                args=json.loads(raw)
                if not isinstance(args,dict):
                    return False
                ticket=str(uuid4())
                future=asyncio.get_running_loop().create_future()
                manager.decisions[key]=(ticket,future)
                item["action"]=dict(ticket=ticket,reason=name,detail=json.dumps(args,indent=2,ensure_ascii=False),cwd=item["project"])
                item["status"]="waiting for approval"
                await manager.snapshot()
                try:
                    ok=await asyncio.wait_for(future,600)
                except asyncio.TimeoutError:
                    ok=False
                item.pop("action",None)
                manager.decisions.pop(key,None)
                item["status"]="running"
                item["history"].append(dict(role="status",text=("Approved: " if ok else "Declined: ")+name,task_id=task_id,at=time.time()))
                manager.save()
                await manager.snapshot()
                if not ok:
                    return True
                try:
                    result=execute(manager.working_dir(item["project"],key),name,args)
                except (OSError,UnicodeError):
                    result="File unavailable or already exists"
                messages.append(dict(role="tool",tool_call_id=call["id"],content=result))
    return False
