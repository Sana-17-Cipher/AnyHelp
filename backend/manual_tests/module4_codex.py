"""Opt-in real Codex smoke test with an isolated project and no network transport."""
import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions


async def main():
    with TemporaryDirectory() as tmp:
        base=Path(tmp)
        folder=base/"demo"
        folder.mkdir()
        manager=Sessions(base,str(uuid4()),{"demo":str(folder)})
        manager.catalog=[]
        await manager.handle(dict(type="task.start",task_id="smoke",project="demo",provider="codex",
            permission="ask",review=True,step_request="Answer two arithmetic questions. Do not use tools or change files.",
            step_plan="Give only numeric answers.\nSteps\n- What is 11 plus 12?\n- What is 5 times 7?"))
        item,=manager.items.values()
        for expected in ("23","35"):
            assert not manager.active and item["status"]=="waiting for approval"
            ticket=item["review"]["task_id"]
            await manager.handle(dict(type="task.review",session_id=item["id"],task_id=ticket,approve=True))
            await asyncio.wait_for(manager.active[item["id"]],120)
            assert any(e["role"]=="assistant" and e.get("task_id")==ticket and expected in e["text"] for e in item["history"])
            assert item["history"][-1]["observed"]["files"]==[]
        assert item["workflow"]["status"]=="completed" and not list(folder.iterdir())
        print("Real Codex: two approved turns completed in one thread without file changes.")


if __name__=="__main__":
    asyncio.run(main())
