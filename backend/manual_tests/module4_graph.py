"""Run with backend/.venv/Scripts/python.exe backend/manual_tests/module4_graph.py."""
import asyncio
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from module2_sessions import sessions, provider_arguments
import orchestration as dag


def step(key,*needs):
    return dict(id=key,text=key,needs=list(needs))


class Graph(unittest.TestCase):
    def test_invalid(self):
        for nodes in ([],[step("a","b")],[step("a"),step("a")],[step("a","b"),step("b","a")]):
            with self.assertRaises(ValueError):
                dag.create("x","goal",nodes,"codex","","ask")
        with self.assertRaises(ValueError):
            dag.transition({"state":"pending"},"completed")
        for plan in ("Steps\nsome text","Goal\nSteps\n- go\nQuestions\n- why?"):
            with self.assertRaises(ValueError):
                dag.parse(plan)

    def test_conditional_repair(self):
        snapshot = ({"calc.py": b"original"}, False)
        node = {"text":"If tests fail, correct the code and rerun pytest."}
        flow = {"steps":[{"state":"completed","tested_snapshot":dag.snapshot_key(snapshot)},node]}
        self.assertTrue(dag.repair_unneeded(flow,node,snapshot))
        self.assertFalse(dag.repair_unneeded(flow,node,({"calc.py":b"changed"},False)))
        self.assertFalse(dag.repair_unneeded(flow,node,(snapshot[0],True)))
        node["text"]="Run pytest"
        self.assertFalse(dag.repair_unneeded(flow,node,snapshot))

    def test_proof(self):
        node = {"text":"Create calc.py and test_calc.py"}
        actions = [("create_file","calc.py"),("create_file","test_calc.py")]
        files = {"files":["Added calc.py","Added test_calc.py"]}
        self.assertTrue(dag.verify(node, files, []))
        self.assertTrue(dag.verify(node, files, actions[:1]))
        self.assertTrue(dag.verify(node, None, actions))
        self.assertIsNone(dag.verify(node, files, actions))
        node["text"]="Run pytest"
        self.assertTrue(dag.verify(node, files, actions))
        self.assertTrue(dag.verify(node, files, [("pytest","")]+actions))
        self.assertIsNone(dag.verify(node, files, [("pytest","")]))

    def test_retry(self):
        flow=dag.create("a","goal",[step("first"),step("second","first"),step("last","second")],"opencode","","ask")
        item={"workflow":flow,"status":"failed"}
        dag.stage(flow,"a")
        dag.update(item,"a","running")
        dag.update(item,"a","completed")
        for attempt in range(4):
            task=item.pop("review")["task_id"]
            dag.update(item,task,"running")
            dag.update(item,task,"failed")
            item["status"]="failed"
            self.assertIsNone(dag.retry(item,"stale"))
            result=dag.retry(item,task)
            if attempt==3:
                self.assertIsNone(result)
                break
            self.assertNotEqual(result["task_id"],task)
            self.assertEqual([s["state"] for s in flow["steps"]],["completed","ready","pending"])
            self.assertIsNone(dag.retry(item,task))

    def test_diamond(self):
        nodes=[step("join","left","right"),step("left","root"),step("right","root"),step("root")]
        flow=dag.create("x","goal",nodes,"codex","","ask")
        item={"workflow":flow}
        ticket=dag.stage(flow)
        for expected in ["root","left","right","join"]:
            self.assertTrue(ticket["prompt"].endswith("\n"+expected))
            dag.update(item,ticket["task_id"],"running")
            dag.update(item,ticket["task_id"],"completed")
            ticket=item.pop("review",None)
        self.assertIsNone(ticket)
        self.assertEqual(flow["status"],"completed")


class Session(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args=(Path(tmp.name),str(uuid4()),{"demo":tmp.name})
        self.reload()
        self.msg=dict(type="task.start",task_id="first",step_request="Fix demo",project="demo",
                      step_plan="Goal\nConstraints\n- Never delete\nSteps\n- Inspect\n- Verify")
        fixture=patch.object(sessions.policy,"allowed_provider",return_value=True)
        self.addCleanup(fixture.stop)
        fixture.start()  # fixture command uses only the local Python test double
        broker = patch.object(sessions.policy, "brokered_provider",return_value=False)
        self.addCleanup(broker.stop)
        broker.start()
        for key,options in [("executable",dict(return_value=[sys.executable])),
                            ("arguments",dict(side_effect=provider_arguments))]:
            mock=patch.object(sessions,key,**options)
            self.addCleanup(mock.stop)
            self.mock=mock.start()

    def reload(self):
        self.m=sessions.Sessions(*self.args)
        self.m.catalog=[]

    @property
    def item(self):
        return next(iter(self.m.items.values()))

    def states(self):
        return [s["state"] for s in self.item["workflow"]["steps"]]

    async def decide(self,approve=True):
        await self.m.handle(dict(type="task.review",session_id=self.item["id"],
                                 task_id=self.item["review"]["task_id"],approve=approve))

    async def wait(self):
        await asyncio.wait_for(self.m.active[self.item["id"]],10)

    async def test_restore_and_continue(self):
        await self.m.handle(self.msg)
        await self.m.handle(self.msg)
        self.assertEqual(self.states(),["ready","pending"])
        self.assertFalse(self.m.active)
        await self.decide()
        await self.wait()
        self.reload()
        self.assertEqual(self.states(),["completed","ready"])
        self.assertIn("Never delete",self.item["review"]["prompt"])
        await self.m.handle(dict(type="task.review",session_id=self.item["id"],task_id="first",approve=True))
        self.assertFalse(self.m.active)
        await self.decide()
        await self.wait()
        self.reload()
        self.assertEqual(self.states(),["completed","completed"])
        self.assertEqual(self.mock.call_count,2)
        self.assertEqual(self.mock.call_args.args[2],"fixture-session")

    async def test_structured_and_stale_approval(self):
        plan=dict(context="Project checks",steps=[step("verify","inspect"),step("inspect")])
        await self.m.handle({**self.msg,"step_plan":plan})
        self.assertTrue(self.item["review"]["prompt"].endswith("inspect"))
        with patch.object(sessions,"executable",return_value=None):
            await self.decide()
        self.assertFalse(self.m.active)
        self.assertEqual(self.item["review"]["task_id"],"first")
        await self.decide(False)

    async def test_reject(self):
        await self.m.handle(self.msg)
        await self.decide(False)
        self.reload()
        self.assertEqual(self.states(),["cancelled","cancelled"])
        self.mock.assert_not_called()

    async def test_failure(self):
        self.mock.side_effect=lambda *args:["-c","raise SystemExit(1)"]
        await self.m.handle(self.msg)
        await self.decide()
        await self.wait()
        self.assertEqual(self.states(),["failed","blocked"])
        self.assertNotIn("review",self.item)

    async def test_resume_after_restart(self):
        await self.m.handle(self.msg)
        await self.decide()
        await self.wait()
        failed_id = self.item["review"]["task_id"]
        self.mock.side_effect=lambda *args:["-c","raise SystemExit(1)"]
        await self.decide()
        await self.wait()
        self.reload()
        self.assertEqual(self.states(),["completed","failed"])
        msg=dict(type="workflow.retry",session_id=self.item["id"],task_id=failed_id)
        await self.m.handle(msg)
        self.reload()
        self.assertEqual(self.states(),["completed","ready"])
        self.assertFalse(self.m.active)
        retry_id=self.item["review"]["task_id"]
        self.assertNotEqual(retry_id,failed_id)
        await self.m.handle(msg)
        self.assertEqual(self.item["review"]["task_id"],retry_id)
        self.mock.side_effect=provider_arguments
        await self.decide()
        await self.wait()
        self.assertEqual(self.states(),["completed","completed"])
        self.assertEqual(self.mock.call_count,3)

    async def test_interrupt(self):
        self.mock.side_effect=lambda *args:["-c","import time;time.sleep(30)"]
        await self.m.handle(self.msg)
        await self.decide()
        other=sessions.Sessions(*self.args)
        interrupted=other.items[self.item["id"]]
        self.assertEqual(interrupted["status"],"interrupted")
        self.assertEqual(interrupted["workflow"]["status"],"failed")
        await self.m.handle(dict(type="task.cancel",session_id=self.item["id"]))
        await self.wait()
        self.assertEqual(self.states(),["cancelled","cancelled"])

if __name__=="__main__":
    unittest.main()
