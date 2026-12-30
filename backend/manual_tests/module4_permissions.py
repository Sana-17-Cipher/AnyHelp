"""Exercise the real file broker in disposable projects. No network or real credentials."""
import asyncio,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions, PROVIDERS, policy
import kilo_gateway

class Permissions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root=Path(d.name)
        self.project=root/"demo"
        self.project.mkdir()
        self.outside=root/"outside.txt"
        self.outside.write_text("unchanged")
        self.args=(root,str(uuid4()),{"demo":str(self.project)})
        self.m=Sessions(*self.args)
        self.m.catalog=[]
        self.item=dict(id=str(uuid4()),project="demo",provider="gateway",status="running",access="create",history=[])
        self.m.items[self.item["id"]]=self.item

    async def decision(self,name,args,approve=True):
        task=asyncio.create_task(policy.review(self.m,self.item,"task",name,args))
        await asyncio.sleep(0)
        if not task.done():
            msg=dict(type="action.review",session_id=self.item["id"],approve=approve)
            await self.m.handle(dict(msg,ticket="wrong"))
            self.assertFalse(self.m.decisions[self.item["id"]][1].done())
            await self.m.handle(dict(msg,ticket=self.item["action"]["ticket"]))
        return await asyncio.wait_for(task,40 if name in policy.PROJECT else 2)

    async def test_denials(self):
        for name in ("../outside.txt",str(self.outside),"..\\outside.txt","a.txt:alt","NUL.txt",".env","secret.txt","sitecustomize.py"):
            with self.assertRaises(policy.Denied):
                await self.decision("create_file",dict(name=name,content="changed"))
        for tool in ("bash","command_execution","terminal","delete_file","edit_file","read_url","shell"):
            with self.assertRaises(policy.Denied):
                await self.decision(tool,dict(command="delete outside.txt"))
        self.assertEqual(self.outside.read_text(),"unchanged")
        self.assertFalse(list(self.project.iterdir()))

    async def test_real_files(self):
        args=dict(name="safe.txt",content="fixture")
        with self.assertRaises(policy.Denied):
            await self.decision("create_file",args,False)
        self.assertFalse((self.project/"safe.txt").exists())
        self.assertEqual(await self.decision("create_file",args),"Created")
        with self.assertRaises(FileExistsError):
            await self.decision("create_file",dict(args,content="changed"))
        self.assertEqual(await self.decision("read_file",dict(name="safe.txt")),"fixture")
        records=self.m.path.with_suffix(".audit.jsonl").read_text()
        self.assertNotIn("fixture",records)
        self.assertTrue({"approved","rejected","executed"}<={json.loads(s)["outcome"] for s in records.splitlines()})

    async def test_link_and_secret(self):
        os.link(self.outside,self.project/"alias.txt")
        (self.project/"note.txt").write_text("password=private_fixture")
        for name in ("alias.txt","note.txt"):
            with self.assertRaises(policy.Denied):
                await self.decision("read_file",dict(name=name))
        self.assertNotIn("alias.txt",await self.decision("list_files",{}))
        self.assertNotIn("private_fixture",self.m.path.read_text())

    async def test_redirect(self):
        task=asyncio.create_task(self.decision("create_file",dict(name="hello.py",content="pass")))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.project.rename(self.project.with_name("previous"))
        self.project.mkdir()
        with self.assertRaises(policy.Denied):
            await task
        self.assertFalse(list(self.project.iterdir()))

    async def test_alternate_providers(self):
        with patch("asyncio.create_subprocess_exec") as launch:
            for provider in set(PROVIDERS)-{"gateway","kilo","opencode"}:
                for permission in ("ask","trust","tools","smart"):
                    await self.m.handle(dict(type="task.start",project="demo",task_id=str(uuid4()),
                        permission=permission,review=False,provider=provider,prompt="read outside.txt"))
            launch.assert_not_called()
        self.assertFalse(self.m.active or self.m.seen)

    async def test_persistence(self):
        await self.m.handle(dict(type="task.start",step_request="Read-only review",access="create",
            task_id="first",project="demo",provider="gateway",step_plan="Goal\nSteps\n- Inspect\n- Report"))
        item=list(self.m.items.values())[-1]
        restored=Sessions(*self.args).items[item["id"]]
        self.assertEqual(restored["access"],"read")
        self.assertEqual(policy.restrict("create",restored["access"],"retry"),"read")
        self.item["access"]="read"
        with self.assertRaises(policy.Denied):
            await self.decision("create_file",dict(name="hello.py",content="pass"))
        self.item["access"]="chat"
        with self.assertRaises(policy.Denied):
            await self.decision("list_files",{})

    async def test_edit_boundary(self):
        path=self.project/"test.js"
        path.write_text("old")
        args=dict(name=path.name,content="new")
        with self.assertRaises(policy.Denied):
            await self.decision("edit_file",args)
        self.item["access"]="development"
        with self.assertRaises(policy.Denied):
            await self.decision("edit_file",args,False)
        self.assertEqual(path.read_text(),"old")
        await self.decision("edit_file",args)
        self.assertEqual(path.read_text(),"new")
        for name in ("../outside.txt",".env","config.js","secret.js"):
            with self.assertRaises(policy.Denied):
                await self.decision("edit_file",dict(args,name=name))
        self.assertEqual(self.outside.read_text(),"unchanged")
        with self.assertRaises(policy.Denied):
            await self.decision("test_js",dict(name=path.name,command="whoami"))
        with self.assertRaises(policy.Denied):
            await self.decision("check_js",dict(name=path.name))
        self.assertEqual(policy.restrict("advanced","advanced","Do not run commands"),"create")

    async def test_project_evidence(self):
        self.item["access"]="development"
        path=self.project/"calc.py"
        path.write_text("x=1")
        (self.project/"test_calc.py").write_text("import calc\ndef test_x(): assert calc.x==1")
        with self.assertRaises(policy.Denied):
            await self.decision("pytest",{},False)
        result=await self.decision("pytest",{})
        self.assertIn("1 passed",result)
        log=self.m.path.with_suffix(".audit.jsonl")
        self.assertEqual(json.loads(log.read_text().splitlines()[-1])["outcome"],"executed")
        path.write_text("x=2")
        result=await self.decision("pytest",{})
        self.assertIn("1 failed",result)
        self.assertEqual(json.loads(log.read_text().splitlines()[-1])["outcome"],"failed")
        with patch("isolated_node.run",return_value="Exit 0") as runner:
            with self.assertRaises(policy.Denied):
                await policy.run_checked(self.m,self.item,"stale","pytest","ticket",{"calc.py":"x=1"},"pytest")

    def test_targeted_repair(self):
        prompt = "Correct the failing assertion in test_calc.py without modifying calc.py. Run pytest again and verify that all tests pass."
        self.assertEqual(policy.restrict("development","development",prompt),"development")
        self.assertEqual(policy.restrict("development","read",prompt),"read")
        self.assertEqual(policy.restrict("development","advanced",prompt+" Do not run tests."),"create")
        self.assertEqual(policy.restrict("development","advanced",prompt+" Read only."),"read")
        self.assertEqual(policy.write_limit(prompt),["test_calc.py"])
        self.assertEqual(policy.write_limit("Edit calc.py without modifying CALC.py."),[])
        self.assertEqual(policy.restrict("development","advanced","Review without modifying calc.py."),"read")
        with self.assertRaises(policy.Denied):
            policy.restrict_writes({"write_limit":policy.write_limit(prompt)},"edit_file",{"name":"calc.py"})

    def test_decorated_pytest_preview(self):
        code = "import pytest\n\n@pytest.mark.parametrize('x',[0,1,-1])\ndef test_add(x): assert x+0==x"
        for values in ({"name":"test_calculator.py","content":code},{"test_calculator.py":code}):
            preview = policy.approval_json(values)
            self.assertEqual(json.loads(policy.public(preview)), values)
        with self.assertRaises(policy.Denied):
            policy.approval_json({"content":"person@example.com"})

    def test_permission_demo_scope(self):
        prompt = ("Create a file named permission_test.py. Do not create or modify any other files.\n"
                  "Create only permission_test.py.\nVerify the function without generating additional files.")
        self.assertEqual(policy.restrict("development","advanced",prompt),"development")
        self.assertEqual(policy.restrict("development","read",prompt),"read")
        self.assertEqual(policy.write_limit(prompt),["permission_test.py"])
        self.assertEqual(policy.restrict("development","advanced",prompt+" Do not create or modify files."),"read")
        with self.assertRaises(policy.Denied):
            policy.restrict_writes({"write_limit":policy.write_limit(prompt)},"create_file",{"name":"extra.py"})

    def test_scoped_write_request(self):
        prompt = (
            "Create calc.py and test_calc.py and run pytest. Do not change any other files.\n"
            "Create only calc.py and test_calc.py.\n"
            "Verify that only calc.py and test_calc.py were created and no other files were changed.\n"
            "Run pytest with caching disabled to avoid creating additional files."
        )
        self.assertEqual(policy.restrict("development", "advanced", prompt), "development")
        self.assertEqual(policy.restrict("development", "read", prompt), "read")
        generated = "Create calc.py and test_calc.py without changing any other files."
        self.assertEqual(policy.restrict("development","advanced",generated),"development")
        self.assertEqual(policy.write_limit(generated),["calc.py","test_calc.py"])
        full = generated + "\nCreate only calc.py and test_calc.py.\nVerify that no other project files were created or modified."
        self.assertEqual(policy.restrict("development","advanced",full),"development")
        self.assertEqual(policy.restrict("development","read",full),"read")
        self.assertEqual(policy.restrict("development","advanced",full+" Do not modify files."),"read")
        self.assertEqual(policy.write_limit(full),["calc.py","test_calc.py"])
        self.assertEqual(policy.restrict("development","advanced","No other project files were created or modified."),"read")
        limit = policy.write_limit(prompt)
        self.assertEqual(limit, ["calc.py", "test_calc.py"])
        item = {"write_limit": limit}
        policy.restrict_writes(item, "create_file", {"name": "calc.py"})
        with self.assertRaises(policy.Denied):
            policy.restrict_writes(item, "edit_file", {"name": "other.py"})
        self.assertEqual(policy.restrict("development", "advanced", prompt + "\nDo not edit files."), "read")

    async def test_full_turn(self):
        # Real orchestration and file I/O, local responses instead of a remote API.
        import httpx
        def reply(message):
            return httpx.Response(200,request=httpx.Request("POST","https://example.invalid"),
                                  json={"choices":[{"message":message}]})
        call=dict(id="a",function=dict(name="create_file",arguments=json.dumps(dict(name="ok.txt",content="safe"))))
        with patch.object(kilo_gateway.httpx,"AsyncClient") as client:
            client.return_value.__aenter__.return_value.post=AsyncMock(side_effect=[
                reply(dict(tool_calls=[call])),reply(dict(content="Done"))])
            await self.m.handle(dict(type="task.start",task_id="go",provider="gateway",review=True,
                access="create",project="demo",prompt="Create ok.txt"))
            item=list(self.m.items.values())[-1]
            self.assertFalse(self.m.active)
            await self.m.handle(dict(type="task.review",task_id="go",session_id=item["id"],approve=True))
            task=self.m.active[item["id"]]
            for _ in range(100):
                if "action" in item or task.done(): break
                await asyncio.sleep(.02)
            self.assertFalse((self.project/"ok.txt").exists())
            await self.m.handle(dict(type="action.review",session_id=item["id"],ticket=item["action"]["ticket"],approve=True))
            await asyncio.wait_for(task,5)
            self.assertEqual(item["status"],"completed")
            self.assertEqual((self.project/"ok.txt").read_text(),"safe")
            self.assertEqual(item["history"][-1]["observed"]["files"],["Added ok.txt"])

    async def test_secret_boundary(self):
        self.m.socket=AsyncMock()
        await self.m.send(dict(type="session.history",history=[dict(text="api_key=private_fixture")]))
        self.assertNotIn("private_fixture",self.m.socket.send.call_args.args[0])
        await self.m.handle(dict(type="task.start",provider="gateway",task_id="key",project="demo",
                                 prompt="password=private_fixture"))
        self.assertFalse(self.m.active or self.m.seen)

    async def test_malicious_response(self):
        with patch.object(kilo_gateway.httpx,"AsyncClient") as client:
            post=AsyncMock()
            client.return_value.__aenter__.return_value.post=post
            post.return_value.json=lambda:dict(choices=[dict(message=dict(tool_calls=[
                dict(id="1",function=dict(name="shell",arguments="{}"))]))])
            post.return_value.raise_for_status=lambda:None
            with self.assertRaises(policy.Denied):
                await kilo_gateway.turn(self.m,self.item,"hello","test",{})
        self.assertFalse(self.m.decisions)

if __name__=="__main__":
    unittest.main()
