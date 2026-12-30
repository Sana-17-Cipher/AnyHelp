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
        target=root/"calc.py"
        target.write_text("def add(a,b): return a-b")
        m=Sessions(base,str(uuid4()),{"demo":str(root)})
        m.catalog=[]
        m.send=AsyncMock()
        m.snapshot=AsyncMock()
        await m.handle(dict(type="task.start",provider="opencode" if "--opencode" in sys.argv else "gateway" if "--gateway" in sys.argv else "kilo",task_id="live",project="demo",access="development",
            review=True,prompt="First edit_file calc.py to contain def add(a,b): return a+b then create_file test_calc.py containing from calc import add and def test_add(): assert add(2,3)==5 on separate lines. Then call pytest with empty arguments. Do not change any other files. Report exit code."))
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
                ok=name in ("list_files","pytest","read_file")
                if name in ("edit_file","create_file"):
                    data=json.loads(detail.split("Proposed replacement:\n")[-1])
                    body="".join(data["content"].split())
                    ok=(data["name"],body) in [("calc.py","defadd(a,b):returna+b"),("test_calc.py","fromcalcimportadddeftest_add():assertadd(2,3)==5")]
                print(name,ok,flush=True)
                await m.handle(dict(type="action.review",session_id=key,ticket=action["ticket"],approve=ok))
            await asyncio.sleep(.1)
        await task
        print(item["status"],target.read_text(),item["history"][-2:])
        assert (root/"test_calc.py").exists() and "a+b" in target.read_text().replace(" ","") and item["status"]=="completed"
        assert any(x["action"]=="pytest" and x["outcome"]=="executed" for x in map(json.loads,m.path.with_suffix(".audit.jsonl").read_text().splitlines()))

if __name__=="__main__":
    asyncio.run(check())
