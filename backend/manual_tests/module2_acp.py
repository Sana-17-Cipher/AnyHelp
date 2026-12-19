"""Opt-in sandbox test for one-time tool rejection via ACP."""
import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop-agent"))
from sessions import Sessions


async def check(provider):
    models = {"kilo": "kilo/kilo-auto/free", "opencode": "opencode/big-pickle"}
    with TemporaryDirectory() as root:
        manager = Sessions(Path(root), str(uuid4()), {"test": r"C:\sandbox\test2"})
        manager.catalog = []
        await manager.handle(dict(type="task.start", provider=provider, project="test",
                                  model=models[provider], permission="tools", review=True,
                                  prompt="Use the bash tool to run echo GREEN. If denied, stop immediately.",
                                  task_id="test"))
        item = next(iter(manager.items.values()))
        decisions = set()
        for _ in range(4200 if provider == "kilo" else 900):
            action = item.get("action")
            if action and action["ticket"] not in decisions:
                decisions.add(action["ticket"])
                await manager.handle(dict(type="action.review", session_id=item["id"],
                                          ticket=action["ticket"], approve=False))
                print("Rejected one request", flush=True)
            if not manager.active:
                break
            await asyncio.sleep(.2)
        if manager.active:
            await manager.handle(dict(type="task.cancel", session_id=item["id"]))
            await asyncio.gather(*list(manager.active.values()))
        print(provider, item["status"], len(decisions), flush=True)
        assert decisions and any(h["text"].startswith("Declined:") for h in item["history"])
        assert item["status"] == "completed"


if __name__ == "__main__":
    asyncio.run(check(sys.argv[1]))
