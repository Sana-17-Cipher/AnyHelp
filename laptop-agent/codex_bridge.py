"""Codex stdio adapter. Only individual, correlated decisions can grant approval."""
import asyncio
import json
import time
from uuid import uuid4


async def turn(manager, proc, item, prompt, task_id, usage, image=None):
    async def write(message):
        proc.stdin.write((json.dumps(message)+chr(10)).encode())
        await proc.stdin.drain()

    async def request(number, method, params):
        await write(dict(id=number, method=method, params=params))

    await request(1, "initialize", {"clientInfo":{"name":"anyhelp","title":"AnyHelp","version":"1.0"}})
    steering = {}
    cwd = str(manager.working_dir(item["project"],item["id"]))
    async for line in proc.stdout:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method = msg.get("method")
        data = msg.get("params") or {}
        key = msg.get("id")
        if method and key is not None:
            if method not in ("item/commandExecution/requestApproval","item/fileChange/requestApproval"):
                await write({"id":key,"error":{"code":-32601,"message":"Unsupported request"}})
                continue
            label = data.get("command") or data.get("grantRoot") or data.get("reason")
            if not label:
                await write({"id":key,"result":{"decision":"decline"}})
                continue
            ticket = str(uuid4())
            future = asyncio.get_running_loop().create_future()
            manager.decisions[item["id"]] = (ticket,future)
            item["action"] = dict(ticket=ticket,detail=str(label),reason=data.get("reason"),cwd=data.get("cwd") or cwd)
            item["status"] = "waiting for approval"
            await manager.snapshot()
            try:
                ok = await asyncio.wait_for(future,600)
            except asyncio.TimeoutError:
                ok = False
            item.pop("action",None)
            manager.decisions.pop(item["id"],None)
            item["status"] = "running"
            item["history"].append(dict(role="status",text=("Approved: " if ok else "Declined: ")+str(label),task_id=task_id,at=time.time()))
            manager.save()
            await manager.snapshot()
            await write({"id":key,"result":{"decision":"accept" if ok else "decline"}})
        elif not method and key in steering:
            text = steering.pop(key)
            if "error" in msg:
                await manager.send(dict(type="error",message="Steering failed. Send a follow-up."))
            else:
                item["history"].append(dict(role="user",text=text,task_id=task_id,at=time.time()))
                manager.save()
                await manager.handle(dict(type="session.get",session_id=item["id"]))
        elif not method and key == 4:
            limits = (msg.get("result") or {}).get("rateLimits") or {}
            manager.limits = [dict(used=w["usedPercent"], minutes=w.get("windowDurationMins"), reset=w.get("resetsAt"))
                              for w in (limits.get("primary"),limits.get("secondary")) if w and "usedPercent" in w]
        elif not method and "error" in msg:
            raise ValueError("Codex request failed")
        elif not method and key == 1:
            await write({"method":"initialized"})
            await request(4,"account/rateLimits/read",{})
            options = dict(cwd=cwd,approvalPolicy="on-request",sandbox="read-only")
            if item.get("model"):
                options["model"] = item["model"]
            if item.get("native_id"):
                await request(2,"thread/resume",dict(options,threadId=item["native_id"]))
            else:
                await request(2,"thread/start",options)
        elif not method and key == 2:
            item["native_id"] = msg["result"]["thread"]["id"]
            item["can_continue"] = True
            manager.save()
            await manager.snapshot()
            inputs = [{"type":"text","text":prompt}]
            if image:
                inputs.append({"type":"image","url":image})
            await request(3,"turn/start",{"threadId":item["native_id"],"input":inputs})
        elif not method and key == 3:
            turn_id = msg["result"]["turn"]["id"]
            async def steer(text):
                ticket = str(uuid4())
                steering[ticket] = text
                await request(ticket,"turn/steer",dict(threadId=item["native_id"],expectedTurnId=turn_id,
                                                       input=[dict(type="text",text=text)]))
            manager.controls[item["id"]] = steer
            item["steerable"] = True
            await manager.snapshot()
        elif method == "thread/tokenUsage/updated":
            count = data["tokenUsage"]["last"]["totalTokens"]
            if isinstance(count,int):
                usage["tokens"] = count
        elif method == "item/completed":
            obj = data["item"]
            if obj["type"] == "agentMessage":
                text = obj["text"]
                item["history"].append(dict(role="assistant",text=text,task_id=task_id,at=time.time()))
                manager.save()
                await manager.send(dict(type="task.event",session_id=item["id"],task_id=task_id,text=text))
        elif method == "turn/completed":
            return data["turn"]["status"] == "completed"
    return False
