import json
import unittest
from unittest.mock import AsyncMock, patch
from module2_sessions import sessions
import native_client


class OpenCodeUsage(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_events_only(self):
        events = [
            {"type": "step_finish", "part": {"tokens": {"total": 12}}},
            {"type": "step_finish", "part": {"tokens": {"input": None, "output": 1}}},
            {"type": "text", "part": {"text": "reply", "cost": 99}},
            {"type": "step_finish", "part": {"tokens": {"input": 3, "output": 2}}},
        ]
        proc = AsyncMock(returncode=0)
        proc.communicate.return_value = ("\n".join(map(json.dumps, events)).encode(), None)
        totals = {}
        with patch("native_client.asyncio.create_subprocess_exec", return_value=proc):
            result = await native_client.opencode_proposal(["opencode"], None, "test", totals)
        self.assertEqual(result, "reply")
        self.assertEqual(totals, {"tokens": 17})


if __name__ == "__main__":
    unittest.main()
