"""OpenCode and Kilo ACP. Only one-shot permissions, never persistent grants."""
import asyncio
import json
import time
from uuid import uuid4


async def turn(manager, proc, item, prompt, task_id, usage, image, wire_model=None):
    async def write(**message):
        proc.stdin.write((json.dumps(dict(jsonrpc="2.0",**message))+chr(10)).encode())
        await proc.stdin.drain()

    async def ask():
        content = [dict(type="text",text=prompt)]
        if image:
            prefix, data = image.split(",",1)
            content.append(dict(type="image",mimeType=prefix[5:-7],data=data))
        await write(id=4,method="session/prompt",params=dict(sessionId=item["native_id"],prompt=content))

    await write(id=1,method="initialize",params=dict(protocolVersion=1,clientCapabilities={}))
    started = False
    while True:
        # Wait only on provider output. The approval timer runs separately.
        line = await asyncio.wait_for(proc.stdout.readline(), timeout=300 if item["provider"]=="kilo" else 120)
        if not line:
            break
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        key, method = msg.get("id"), msg.get("method")
        params = msg.get("params") or {}
        if method == "session/request_permission":
            call = params.get("toolCall") or {}
            opts = {o["kind"]:o["optionId"] for o in params["options"]}
            ticket = str(uuid4())
            future = asyncio.get_running_loop().create_future()
            manager.decisions[item["id"]] = (ticket,future)
            label = str(call.get("title") or call.get("kind") or "Tool request")
            detail = json.dumps(call.get("rawInput") or call.get("locations"),ensure_ascii=False)
            item["action"] = dict(ticket=ticket,detail=detail[:8000],reason=label,cwd=item["project"])
            item["status"] = "waiting for approval"
            await manager.snapshot()
            try:
                ok = await asyncio.wait_for(future,600)
            except asyncio.TimeoutError:
                ok = False
            item.pop("action",None)
            manager.decisions.pop(item["id"],None)
            item["status"] = "running"
            choice = opts.get("allow_once" if ok and len(detail)<=8000 else "reject_once")
            outcome = dict(outcome="selected",optionId=choice) if choice else dict(outcome="cancelled")
            item["history"].append(dict(role="status",text=("Approved: " if choice and choice==opts.get("allow_once") else "Declined: ")+label,task_id=task_id,at=time.time()))
            manager.save()
            await manager.snapshot()
            await write(id=key,result=dict(outcome=outcome))
        elif method and key is not None:
            await write(id=key,error=dict(code=-32601,message="Unsupported"))
        elif method == "session/update" and started:
            update = params["update"]
            if update["sessionUpdate"] == "agent_message_chunk":
                text = update["content"].get("text","")
                if not text:
                    continue
                last = item["history"][-1]
                if last["role"]=="assistant":
                    last["text"] += text
                else:
                    item["history"].append(dict(role="assistant",text=text,at=time.time(),task_id=task_id))
                await manager.send(dict(type="task.event",session_id=item["id"],task_id=task_id,text=text,delta=True))
        elif method:
            continue
        elif msg.get("error"):
            return False
        elif key == 1:
            options = dict(cwd=str(manager.working_dir(item["project"],item["id"])),mcpServers=[])
            if item.get("native_id"):
                options["sessionId"]=item["native_id"]
            await write(id=2,method="session/load" if "sessionId" in options else "session/new",params=options)
        elif key == 2:
            item["native_id"]=msg["result"].get("sessionId") or item["native_id"]
            item["can_continue"]=True
            manager.save()
            await manager.snapshot()
            if item.get("model"):
                await write(id=3,method="session/set_model",params=dict(sessionId=item["native_id"],modelId=wire_model or item["model"]))
            else:
                started=True
                await ask()
        elif key == 3:
            started=True
            await ask()
        elif key == 4:
            counts=msg["result"].get("usage") or {}
            if isinstance(counts.get("totalTokens"),int):
                usage["tokens"]=counts["totalTokens"]
            return msg["result"].get("stopReason")=="end_turn"
    return False
