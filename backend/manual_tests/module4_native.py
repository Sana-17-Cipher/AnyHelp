"""Opt-in live Kilo smoke. Only approve the exact disposable fixture."""
import asyncio, sys, tempfile, json
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions

async def check():
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp)
        root=base/"demo"
        root.mkdir()
        target=root/"demo.js"
        target.write_text("console.log(1)")
        m=Sessions(base,str(uuid4()),{"demo":str(root)})
        m.catalog=[]
        m.send=AsyncMock()
        m.snapshot=AsyncMock()
        await m.handle(dict(type="task.start",provider="kilo",task_id="live",project="demo",access="development",
            review=True,prompt="Use edit_file on demo.js to replace its entire contents with console.log(42) then use test_js on demo.js. Report the exit code."))
        item=next(iter(m.items.values()))
        key=item["id"]
        await m.handle(dict(type="task.review",session_id=key,task_id="live",approve=True))
        task=m.active[key]
        seen=set()
        while not task.done():
            action=item.get("action")
            if action and action["ticket"] not in seen:
                seen.add(action["ticket"])
                detail=action["detail"]
                name=action["reason"]
                ok=name=="edit_file" and json.loads(detail.split("Proposed replacement:\n")[-1]) in [
                    {"name":"demo.js","content":"console.log(42)"+suffix} for suffix in ("",";","\n",";\n")]
                ok=ok or (name=="test_js" and "demo.js" in detail and "42" in target.read_text())
                ok=ok or name=="list_files" or (name=="read_file" and json.loads(detail)=={"name":"demo.js"})
                print(name,ok,flush=True)
                await m.handle(dict(type="action.review",session_id=key,ticket=action["ticket"],approve=ok))
            await asyncio.sleep(.1)
        await task
        print(item["status"],target.read_text(),item["history"][-2:])
        assert "42" in target.read_text() and item["status"]=="completed"
        assert any(x["action"]=="test_js" and x["outcome"]=="executed" for x in map(json.loads,m.path.with_suffix(".audit.jsonl").read_text().splitlines()))

if __name__=="__main__":
    asyncio.run(check())
