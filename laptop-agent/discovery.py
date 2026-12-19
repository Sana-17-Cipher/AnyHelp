from pathlib import Path
import sqlite3
import os


def discover(projects, home=None):
    home = home or Path.home()
    folders = {os.path.normcase(str(Path(path).resolve())): name
               for name, path in projects.items() if Path(path).is_dir()}
    sources = [
        ("codex", home / ".codex/state_5.sqlite",
         "SELECT id,cwd,title,updated_at FROM threads WHERE archived=0 ORDER BY updated_at DESC"),
        *((name, home / f".local/share/{name}/{name}.db",
           "SELECT id,directory,title,time_updated/1000 FROM session WHERE parent_id IS NULL AND time_archived IS NULL ORDER BY time_updated DESC")
          for name in ("opencode", "kilo"))
    ]
    results = []
    for agent, path, query in sources:
        if not path.is_file():
            continue
        try:
            db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.5)
            try:
                for key, cwd, title, updated in db.execute(query):
                    if not cwd:
                        continue
                    folder = os.path.normcase(os.path.normpath(cwd.removeprefix("\\\\?\\")))
                    if folder in folders:
                        results.append(dict(provider=agent, project=folders[folder], nativeId=key,
                                            title=(title or key)[:90], updated=updated))
            finally:
                db.close()
        except sqlite3.Error:
            continue
    return results

def transcript(agent, key, home=None):
    """Read visible messages only. Never import system instructions or tool output."""
    import json
    from collections import deque
    home = home or Path.home()
    rows = deque()
    size = 0

    def add(role, text):
        nonlocal size
        if role not in ("user", "assistant") or not isinstance(text, str) or not text.strip():
            return
        text = text[-32000:]
        rows.append({"role":role, "text":text})
        size += len(text)
        while size > 120000 or len(rows) > 300:
            size -= len(rows.popleft()["text"])

    try:
        if agent == "codex":
            root = (home / ".codex/sessions").resolve()
            with sqlite3.connect((home / ".codex/state_5.sqlite").as_uri()+"?mode=ro", uri=True) as db:
                result = db.execute("SELECT rollout_path FROM threads WHERE id=?", (key,)).fetchone()
            if not result:
                return []
            path = Path(result[0].removeprefix(chr(92)*2+"?"+chr(92))).resolve()
            if not path.is_relative_to(root) or path.suffix != ".jsonl":
                return []
            with path.open(encoding="utf8") as f:
                for line in f:
                    event = json.loads(line)
                    if event.get("type") != "event_msg":
                        continue
                    data = event["payload"]
                    if data.get("type") == "item_completed":
                        obj = data["item"]
                        role = {"UserMessage":"user","AgentMessage":"assistant"}.get(obj.get("type"))
                        if role:
                            for part in obj.get("content",[]):
                                add(role,part.get("text"))
                        continue
                    role = {"user_message":"user","agent_message":"assistant"}.get(data.get("type"))
                    add(role,data.get("message"))
        elif agent in ("opencode","kilo"):
            path = home / f".local/share/{agent}/{agent}.db"
            with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as db:
                for role, text in db.execute("""
                    SELECT json_extract(m.data,'$.role'),json_extract(p.data,'$.text')
                    FROM message m JOIN part p ON p.message_id=m.id
                    WHERE m.session_id=? AND json_extract(p.data,'$.type')='text'
                    AND coalesce(json_extract(p.data,'$.synthetic'),0)=0
                    AND coalesce(json_extract(p.data,'$.ignored'),0)=0
                    ORDER BY m.time_created,p.time_created,p.id""",(key,)):
                    add(role,text)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        pass
    return list(rows)