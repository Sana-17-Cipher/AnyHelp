"""Run against the installed native Kilo CLI. Only a literal echo is allowed."""
import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop-agent"))
from sessions import Sessions


async def check():
    with TemporaryDirectory() as root:
        manager = Sessions(Path(root), str(uuid4()), {"test": r"C:\sandbox\test2"})
        manager.catalog = []
        key = None
        allowed = False
        word = "KIWI" + uuid4().hex[:6]
        for n, prompt in enumerate([f"Remember {word}. Use the bash tool to run exactly echo GREEN and report its output. No other tools.",
                                    "Repeat only the word I asked you to remember. No tools."]):
            await manager.handle(dict(type="task.start",provider="kilo",project="test",model="kilo/kilo-auto/free",
                                      permission="tools",review=True,prompt=prompt,task_id=str(n),session_id=key))
            item = next(iter(manager.items.values()))
            key = item["id"]
            while manager.active:
                action = item.get("action")
                if action:
                    args = json.loads(action["detail"])
                    ok = (not n and not allowed and isinstance(args,dict) and args.get("command")=="echo GREEN"
                          and set(args)<= {"command","description","timeout","workdir"} and not args.get("workdir"))
                    allowed |= ok
                    await manager.handle(dict(type="action.review",session_id=key,ticket=action["ticket"],approve=ok))
                await asyncio.sleep(.1)
            print("Turn",n+1,item["status"],"approved echo",allowed,flush=True)
            assert item["status"]=="completed"
            if not n:
                native = item["native_id"]
                assert allowed and "GREEN" in item["history"][-2]["text"]
            else:
                assert native==item["native_id"] and word in item["history"][-2]["text"]
                print("Native session reuse and recall passed")


if __name__=="__main__":
    asyncio.run(asyncio.wait_for(check(),120))
