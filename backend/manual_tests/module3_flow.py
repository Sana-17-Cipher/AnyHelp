import asyncio
import json
from pathlib import Path
import sys
import tempfile
from uuid import uuid4
from unittest.mock import AsyncMock, patch
import httpx


root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "laptop-agent"))
from sessions import Sessions
import evidence
import planner
import kilo_gateway


async def check():
    rows = list(map(json.loads, (root/"ml/candidates-v2.jsonl").read_text().splitlines()))
    assert len(rows) == 120
    for row in rows:
        if "instruction" in row:
            assert planner.clean(row["instruction"]) == row["instruction"]
        else:
            assert all(len(x) < 180 for x in evidence.findings(row["log"]))
    for line in ("error TS2304", "cannot find symbol", "TypeError: invalid", "error[E0308]", "2 passed"):
        assert list(evidence.findings(line))
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        folder = base / "demo"
        folder.mkdir()
        (folder/"example.py").write_text("print('orchard')")
        (folder/".env").write_text("API_KEY=private_value")
        assert evidence.inspect(folder, "example")["files"] == ["example.py"]
        before = evidence.inspect(folder)
        (folder/"sample.js").write_text("console.log(1)")
        assert evidence.changes(before, evidence.inspect(folder))["files"] == ["Added sample.js"]
        print("120 input checks and file/diagnostic checks passed",flush=True)
        manager = Sessions(base,str(uuid4()),{"demo":str(folder)})
        manager.send = AsyncMock()
        manager.snapshot = AsyncMock()
        request = "Read example.py and state the string it prints. Do not execute or edit files."
        with patch("sessions.executable", return_value="codex"), patch.object(
            planner, "plan", AsyncMock(return_value=("Read example.py", False))
        ) as plan:
            await manager.handle(dict(type="plan.request",request_id="p",project="demo",prompt=request))
            await manager.planning
            assert "example.py" in plan.call_args.args[-1]["files"]
        result = manager.send.call_args.args[0]
        assert result.get("clarify") is False, result
        prompt = request + "\nApproved plan:\n" + result["text"]
        await manager.handle(dict(type="task.start",task_id="blocked",project="demo",provider="codex",
                                  review=True,prompt=prompt))
        assert not manager.active and manager.send.call_args.args[0]["status"]=="failed"
        def reply(message):
            return httpx.Response(200,request=httpx.Request("POST","https://example.invalid"),
                                  json={"choices":[{"message":message}]})
        call=dict(id="read",function=dict(name="read_file",arguments=json.dumps(dict(name="example.py"))))
        with patch.object(kilo_gateway.httpx,"AsyncClient") as client:
            post=AsyncMock(side_effect=[reply(dict(tool_calls=[call])),reply(dict(content="orchard"))])
            client.return_value.__aenter__.return_value.post=post
            await manager.handle(dict(type="task.start",task_id="t",project="demo",provider="gateway",
                                      review=True,prompt=prompt,access="read"))
            session_id, = manager.items
            item=manager.items[session_id]
            assert item["status"]=="waiting for approval" and not manager.active
            await manager.handle(dict(type="task.review",session_id=session_id,task_id="t",approve=True))
            task=manager.active[session_id]
            for _ in range(100):
                if "action" in item or task.done(): break
                await asyncio.sleep(.02)
            assert post.await_count==1
            await manager.handle(dict(type="action.review",session_id=session_id,ticket=item["action"]["ticket"],approve=True))
            await asyncio.wait_for(task,10)
            assert item["status"]=="completed",item["history"][-1]
            assert "print('orchard')" in str(post.call_args.kwargs)
            assert item["history"][-1]["observed"]["files"]==[]
            print("Offline planning, native denial, approved read and report passed")


asyncio.run(check())
