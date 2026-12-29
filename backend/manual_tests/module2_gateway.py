import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from sessions import Sessions


async def main():
    with TemporaryDirectory(dir=r"C:\sandbox\test2") as root:
        folder=Path(root)/"project"
        folder.mkdir()
        m=Sessions(Path(root),str(uuid4()),{"test":str(folder)})
        m.catalog=[]
        key=None
        for n,prompt in enumerate(["Use create_file to create test.txt containing only APPLE99.", "What word did I give you? Answer from memory.", "Use list_files to list this folder."]):
            await m.handle(dict(type="task.start",session_id=key,provider="gateway",access="create",project="test",task_id=str(n),prompt=prompt))
            item=next(iter(m.items.values()))
            key=item["id"]
            while m.active:
                action=item.get("action")
                if action:
                    await m.handle(dict(type="action.review",session_id=key,ticket=action["ticket"],approve=n==0 and action["reason"]=="create_file"))
                await asyncio.sleep(.1)
            print(n,item["status"],item["history"][-2]["text"][:75],flush=True)
            assert item["status"]==("failed" if n==2 else "completed")
            if n==0: assert (folder/"test.txt").read_text().strip()=="APPLE99"
            if n==1: assert "APPLE99" in item["history"][-2]["text"]
            if n==2: assert item["history"][-2]["text"].startswith("Declined:")


if __name__=="__main__":
    asyncio.run(main())
