"""Live Module 3 to 4 workflow. Approve only the exact disposable fixture."""
import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions, OPENCODE_MODEL


async def check():
    with TemporaryDirectory() as temp:
        base = Path(temp)
        folder = base/"demo"
        folder.mkdir()
        args = (base,str(uuid4()),{"demo":str(folder)})
        def connect():
            manager = Sessions(*args)
            manager.catalog = []
            manager.send = AsyncMock()
            return manager

        manager = connect()
        goal = "Create calc.py defining add(a,b) returning a+b and test_calc.py testing add(2,3)==5. Run pytest. Do not change any other files."
        await manager.prepare_plan("plan","demo",None,goal,"development")
        result = manager.send.await_args.args[0]
        assert result.get("text") and not result["clarify"],result
        print("Generated plan:",result["text"],flush=True)
        # Use the editable plan interface to fix the exact steps being authorised.
        plan = result["text"].split("\nSteps\n")[0] + """\nSteps
- Create calc.py containing only def add(a,b): return a+b
- Create test_calc.py containing from calc import add and def test_add(): assert add(2,3)==5 on separate lines.
- Run pytest using the pytest action and report the result.
- Verify exactly one test passes without failures.
- Verify no other project files were modified."""
        await manager.handle(dict(type="task.start",task_id="live",project="demo",provider="opencode",
                                  model=OPENCODE_MODEL,access="development",step_request=goal,step_plan=plan))
        key, = manager.items
        expected = {"calc.py":"defadd(a,b):returna+b","test_calc.py":"fromcalcimportadddeftest_add():assertadd(2,3)==5"}
        for index in range(5):
            manager = connect()
            item = manager.items[key]
            assert not manager.active and item["workflow"]["steps"][index]["state"]=="ready"
            await manager.handle(dict(type="task.review",session_id=key,task_id=item["review"]["task_id"],approve=True))
            task = manager.active[key]
            seen = set()
            while not task.done():
                action = item.get("action")
                if action and action["ticket"] not in seen:
                    seen.add(action["ticket"])
                    name = action["reason"]
                    ok = name in ("read_file","list_files") or (index==2 and name=="pytest")
                    if name=="create_file" and index<2:
                        data = json.loads(action["detail"])
                        ok = data["name"]==list(expected)[index] and "".join(data["content"].split())==expected[data["name"]]
                    print(index+1,name,ok,flush=True)
                    await manager.handle(dict(type="action.review",session_id=key,ticket=action["ticket"],approve=ok))
                await asyncio.sleep(.1)
            await task
            print(item["history"][-1],flush=True)
            assert item["workflow"]["steps"][index]["state"]=="completed"
        assert item["workflow"]["status"]=="completed"
        assert set(p.name for p in folder.iterdir())==set(expected)
        assert any(m.get("exit_code")==0 and "Test output: 1 passed" in m.get("diagnostics",[]) for m in item["history"])
        assert "Verified pytest: 1 passed" in item["workflow"]["steps"][3]["proof"]
        assert "other scanned files unchanged" in item["workflow"]["steps"][4]["proof"]


if __name__=="__main__":
    asyncio.run(asyncio.wait_for(check(),300))
