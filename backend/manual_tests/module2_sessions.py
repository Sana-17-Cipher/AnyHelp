"""Exercise Module 2 with a fake provider and an isolated local history."""
import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop-agent"))
import sessions


def provider_arguments(provider, prompt, native_id):
    if prompt == "wait":
        return ["-c", "import time; time.sleep(60)"]
    event = {
        "type": "text",
        "sessionID": native_id or "fixture-session",
        "part": {"text": f"reply {prompt}"},
    }
    return ["-c", f"print({json.dumps(event)!r})"]


async def check_sessions():
    with TemporaryDirectory() as directory:
        device_id = str(uuid4())
        root = Path(directory)
        projects = {"example": directory}
        manager = sessions.Sessions(root, device_id, projects)
        manager.catalog = []
        for invalid in ("..", "../outside", "C:\\temp", "NUL", "No project", "example", "bad."):
            await manager.handle({"type": "project.create", "name": invalid})
        assert manager.projects == projects
        await manager.handle({"type":"project.create", "name":"Fresh app"})
        fresh = Path(manager.projects["Fresh app"])
        assert fresh.is_dir() and not list(fresh.iterdir())
        assert sessions.Sessions(root, device_id, projects).projects["Fresh app"] == str(fresh)
        assert "Fresh app" not in sessions.Sessions(root, str(uuid4()), projects).projects
        first, second = str(uuid4()), str(uuid4())
        here = manager.working_dir("No project", first)
        assert here == manager.working_dir("No project", first)
        assert here != manager.working_dir("No project", second)
        assert here != fresh
        prompt = {"type": "task.start", "project": "example", "task_id": "first", "prompt": "first"}
        with (
            patch.object(sessions.policy, "allowed_provider",return_value=True),  # Python fixture only
            patch.object(sessions.policy, "brokered_provider",side_effect=lambda key: key == "gateway"),
            patch.object(sessions, "executable", return_value=[sys.executable]),
            patch.object(sessions, "arguments", side_effect=provider_arguments) as arguments,
        ):
            await manager.handle({**prompt, "project": "unknown"})
            assert not manager.items
            await manager.handle({**prompt, "review": True})
            reviewed = next(iter(manager.items.values()))
            assert not manager.active and reviewed["status"] == "waiting for approval"
            await manager.handle({"type":"task.review", "session_id":reviewed["id"], "task_id":"first", "approve":True})
            await asyncio.gather(*manager.active.values())
            item = next(iter(manager.items.values()))
            assert item["status"] == "completed"
            assert item["native_id"] == "fixture-session"

            continuation = {**prompt, "session_id": item["id"], "task_id": "second", "prompt": "second"}
            await manager.handle(continuation)
            await asyncio.gather(*manager.active.values())
            assert arguments.call_args.args[-1] == "fixture-session"
            assert len(item["history"]) == 7
            await manager.handle(continuation)
            assert not manager.active
            await manager.handle({"type":"session.edit", "session_id":item["id"], "action":"rename", "title":"Fixture"})
            assert item["title"] == "Fixture"

            await manager.handle({**continuation, "task_id": "third", "prompt": "wait"})
            queued = {**continuation, "task_id": "queued"}
            await manager.handle(queued)
            assert len(item["queue"]) == 1
            await manager.handle({"type":"queue.pause","session_id":item["id"]})
            assert item["queue_paused"] and item["id"] in manager.active
            await manager.handle({"type":"queue.resume","session_id":item["id"],"task_id":"stale"})
            assert item["queue_paused"]
            await manager.handle({"type":"queue.resume","session_id":item["id"],"task_id":"queued"})
            assert not item["queue_paused"] and len(item["queue"]) == 1
            await manager.handle({"type":"queue.remove", "session_id":item["id"], "task_id":"queued"})
            await manager.handle(queued)
            assert not item["queue"]
            await manager.handle({"type": "task.cancel", "session_id": item["id"]})
            await asyncio.gather(*manager.active.values())
            assert item["status"] == "cancelled"
            await manager.handle({**continuation, "task_id": "running", "prompt": "wait"})
            await asyncio.sleep(0.3)
            await manager.handle({"type": "task.cancel", "session_id": item["id"]})
            await asyncio.gather(*manager.active.values())
            assert item["status"] == "cancelled" and not manager.started

        restored = sessions.Sessions(root, device_id, projects)
        restored.catalog = []
        imported = {"type": "session.import", "provider": "codex", "project": "example",
                    "nativeId": "external-test", "request_id": "import-on-phone"}
        count = len(restored.items)
        await restored.handle({**imported, "project": "../outside"})
        assert len(restored.items) == count
        with patch.object(sessions, "discover", return_value=[imported]):
            await restored.handle({**imported, "nativeId":"not-in-project"})
            assert len(restored.items) == count
            await restored.handle(imported)
            await restored.handle(imported)
        assert len(restored.items) == count + 1
        assert list(restored.items.values())[-1]["native_id"] == "external-test"
        with patch.object(sessions, "executable", return_value=[sys.executable]):
            await restored.handle({**prompt, "provider":"gateway", "task_id": "hold", "review": True})
            held = list(restored.items.values())[-1]
            reopened = sessions.Sessions(root, device_id, projects)
            reopened.catalog = []
            await reopened.handle({"type":"task.review", "session_id":held["id"], "task_id":"hold", "approve":False})
            assert reopened.items[held["id"]]["status"] == "cancelled" and not reopened.active
        assert restored.items[item["id"]]["status"] == "cancelled"
        assert restored.items[item["id"]]["history"] == item["history"]
        assert not sessions.Sessions(root, str(uuid4()), projects).items


if __name__ == "__main__":
    assert sessions.arguments("codex", "prompt", "native") == ["exec", "--json", "--skip-git-repo-check", "resume", "native", "-"]
    assert sessions.arguments("kilo", "prompt", "native") == ["run", "--format", "json", "--session", "native", "--", "prompt"]
    assert sessions.event_fields("codex", {"type": "thread.started", "thread_id": "native"}) == ("native", None)
    assert sessions.event_fields("cline", {"type": "run_result", "text": "reply"}) == (None, "reply")
    asyncio.run(check_sessions())
    print("Project validation, session continuation, cancellation, persistence and device isolation passed.")
