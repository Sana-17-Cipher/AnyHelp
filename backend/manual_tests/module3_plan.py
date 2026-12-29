import asyncio
from pathlib import Path
import sys
import tempfile
from uuid import uuid4
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "laptop-agent"))
from sessions import Sessions
from planner import clean


async def check():
    assert "private_value" not in clean("token=private_value")
    with tempfile.TemporaryDirectory() as folder:
        manager = Sessions(Path(folder), str(uuid4()), {"sandbox": "C:/sandbox/test1"})
        manager.send = AsyncMock()
        msg = dict(type="plan.request", request_id="trial", project="sandbox",
                   session_id="missing", prompt="Plan the feature from our previous message.")
        await manager.handle(msg)
        assert manager.send.call_args.args[0].get("error")
        manager.items["demo"] = dict(id="demo",project="sandbox",history=[
            dict(role="user",text="Add a local project filter called Orchard. No database changes.")])
        msg["session_id"] = "demo"
        await manager.handle(msg)
        await manager.planning
        result = manager.send.call_args.args[0]
        print(result)
        assert "orchard" in result["text"].lower() and not manager.active


asyncio.run(check())
