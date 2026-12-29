"""Deterministic routing tests, plus an optional read-only laptop probe."""
import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock,patch
from uuid import uuid4
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions, PROVIDERS, discover_providers, executable
from orchestration import availability as av, registry as reg
from kilo_gateway import TOOLS

catalog=[dict(id=k,name=v[0],available=True,models=[]) for k,v in PROVIDERS.items()]
checks={k:dict(ready=True,access="fixture") for k in PROVIDERS}

class Matching(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(set(reg.CAPABILITIES),set(PROVIDERS))
        self.assertEqual(set(reg.GATEWAY)|{"edit_file","test_js","check_js","pytest","npm_test","run_js","run_python"},{x["function"]["name"] for x in TOOLS})
        self.assertEqual(reg.policy("opencode","smart","Explain Python")[0],())
        self.assertIn("terminal",reg.policy("opencode","smart","Debug Python")[0])
        self.assertNotIn("terminal",reg.policy("gateway","ask")[0])

    def test_intent(self):
        for prompt,tag in [("Find a Django error","python"),("Fix the UI","frontend"),
                           ("Write pytest tests","tests"),("Inspect repository","analysis")]:
            result=reg.rank(catalog,checks,prompt,"gateway","ask")
            self.assertIn(tag,result["requirements"])
            self.assertNotIn("gateway",[x["id"] for x in result["choices"]])

    def test_fallback(self):
        result=reg.rank(catalog,{**checks,"codex":{}},"Fix test","codex","ask",current="kilo")
        self.assertEqual(result["choices"][0]["id"],"kilo")
        self.assertNotIn("codex",[x["id"] for x in result["choices"]])
        self.assertFalse(reg.rank(catalog,{},"Fix tests","codex","ask")["choices"])
        self.assertEqual(reg.rank(catalog,checks,"Fix tests","opencode","ask")["choices"][0]["id"],"opencode")

    def test_smart_chat(self):
        result=reg.rank(catalog,checks,"Explain Python","opencode","smart")
        self.assertEqual(result["choices"][0]["tools"],[])

    def test_constraints(self):
        result=reg.rank(catalog,checks,"fix app","","tools",image=True)
        self.assertEqual({a["id"] for a in result["choices"]},reg.ACP)
        self.assertFalse(reg.rank(catalog,checks,"fix app","","smart",True,"kilo")["choices"])
        self.assertEqual(reg.rank(catalog,checks,"list root files","","ask")["choices"][0]["id"],"gateway")

class Probes(unittest.IsolatedAsyncioTestCase):
    async def test_live_intersection(self):
        agent=dict(id="opencode",available=True,models=["opencode/test-free","opencode/paid"])
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(
                200,json={"data":[{"id":"test-free"},{"id":"paid"}]}))) as client:
            result=await av.probe(client,agent,None)
            self.assertEqual(result["models"],["opencode/test-free"])
            agent["models"]=["opencode/old-free"]
            self.assertFalse((await av.probe(client,agent,None)).get("ready"))

    async def test_offline(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(503))) as client:
            for key in ("gateway","gemini","cline","claude","codex"):
                with patch.object(av,"login",return_value=True):
                    self.assertFalse((await av.probe(client,dict(id=key,available=True),lambda k:["cli"])).get("ready"))

    async def test_session(self):
        with TemporaryDirectory() as folder:
            m=Sessions(Path(folder),str(uuid4()),{})
            m.send=AsyncMock()
            msg=dict(type="agent.recommend",prompt="fix tests",request_id="r",mode="ask")
            with patch("sessions.discover_providers",return_value=catalog),patch.object(av,"recommend",return_value=dict(choices=[])):
                await m.handle(msg)
                await m.recommending
            self.assertEqual(m.send.call_args.args[0]["request_id"],"r")
            await m.handle(dict(msg,session_id="missing"))
            self.assertIn("error",m.send.call_args.args[0])
            self.assertFalse(m.active or m.items or m.seen)

async def live():
    with TemporaryDirectory() as folder:
        m=Sessions(Path(folder),str(uuid4()),{})
        m.socket=AsyncMock()
        await m.handle(dict(type="agent.recommend",request_id="live",prompt="Debug Python tests",
                            selected="gateway",mode="ask"))
        await m.recommending
        import json
        payload=m.socket.send.call_args.args[0]
        assert "Debug Python tests" not in payload
        result=json.loads(payload)
        assert result["type"]=="agent.result" and result["request_id"]=="live"
        assert not m.active and not m.items and not m.seen
        assert all(r["id"]!="gateway" for r in result["choices"])
        return result

if __name__=="__main__":
    if "--live" in sys.argv:
        result=asyncio.run(live())
        print([(r["id"],r["access"]) for r in result["choices"]])
        print(result["excluded"])
    else:
        unittest.main()
