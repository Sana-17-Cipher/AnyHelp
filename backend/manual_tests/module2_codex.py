"""Opt-in real Codex test. Uses the laptop account and two provider turns."""
import asyncio
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop-agent"))
from sessions import Sessions


async def check():
    project = Path(r"C:\sandbox\test2")
    assert project.is_dir()
    os.environ.pop("ANYHELP_EXISTING_SESSIONS", None)
    with TemporaryDirectory() as directory:
        args = (Path(directory), str(uuid4()), {"sandbox": str(project)})
        manager = Sessions(*args)
        marker = "ANYHELP" + uuid4().hex[:8]
        request = dict(type="task.start", project="sandbox", provider="codex",
                       prompt=f"Reply only {marker}. No tools or files.", task_id="first")
        await manager.handle(request)
        item = next(iter(manager.items.values()))
        await manager.handle(dict(request, session_id=item["id"], task_id="second",
                                  prompt="Repeat the previous reply exactly. No tools or files."))
        await manager.handle(request)
        while manager.active:
            await asyncio.gather(*list(manager.active.values()))
        restored = Sessions(*args)
        await restored.handle(request)
        assert not restored.active and len(restored.items) == 1
        saved = restored.items[item["id"]]
        assert saved["native_id"] and saved["status"] == "completed"
        replies = [m for m in saved["history"] if m["role"] == "assistant"]
        assert [m["task_id"] for m in replies] == ["first", "second"]
        assert all(marker in m["text"] for m in replies)
        print("Codex queue, context recall, persistence and duplicate suppression passed.")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(), 180))
