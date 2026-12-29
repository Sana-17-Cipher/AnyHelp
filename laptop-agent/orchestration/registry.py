"""Provider interfaces, not model quality ratings. No permission grants here."""
import re

CLI = ("read", "edit", "terminal")
ACP = frozenset(("opencode", "kilo"))
TOOLS = {
    "read": "Read project files", "edit": "Edit files", "terminal": "Run commands",
    "list_files": "List root files", "read_file": "Read root text",
    "create_file": "Create new root text",
}
GATEWAY = ("list_files", "read_file", "create_file")
# These capabilities describe supported work through the adapter, not benchmarks.
CODE = {"analysis", "debugging", "frontend", "tests", "coding", "python", "chat"}
CAPABILITIES = {key: CODE for key in ("codex","claude","opencode","kilo","gemini","cline")}
CAPABILITIES["gateway"] = {"chat", "root files"}
CHAT = re.compile(r"^\s*(hello|hi|what is|what was|explain|why|how does|define)\b", re.I)


def policy(key, mode, prompt="", switching=False):
    if key=="gateway":
        return GATEWAY, "Approve each file operation"
    if key in ACP and mode=="tools":
        return CLI, "ACP one-time approvals"
    if key=="codex" and mode=="smart":
        return CLI, "Read-only start, approval on request"
    if key=="opencode" and mode=="smart" and not switching and CHAT.match(prompt):
        return (), "Tools disabled"
    return CLI, "Provider-managed tools"


def requirements(prompt):
    text=prompt.lower()
    tags=set()
    for name,pattern in (
        ("python",r"\b(?:python|pytest|django|flask|fastapi|py)\b"),
        ("tests",r"\b(?:tests?|pytest|jest|vitest|testing|unittest|playwright)\b"),
        ("frontend",r"\b(?:ui|frontend|front.end|react|vue|css|html|next\.?js|angular|dashboard)\b"),
        ("debugging",r"\b(?:debug\w*|fix|error\w*|traceback|failing|bug|crash\w*)\b"),
        ("analysis",r"\b(?:review|repo|repository|codebase|inspect|analy[sz]\w*|project)\b"),
    ):
        if re.search(pattern,text):
            tags.add(name)
    if CHAT.match(text) and not tags.intersection({"analysis","debugging","tests"}) and not re.search(r"\b(run|create|write|modify|edit|implement)\b",text):
        return {"chat"},set()
    if not tags and re.fullmatch(r"\s*list (?:the )?(?:top.level |root )?files[.? ]*",text):
        return {"root files"},{"list_files"}
    tools={"read"}
    if not tags:
        tags.add("coding")
    if tags & {"debugging","tests"} or re.search(r"\b(run|execute|build|test)\b",text):
        tools.add("terminal")
    if tags & {"coding","frontend","debugging","tests"} or re.search(r"\b(edit|modify|create|add|write|implement)\b",text):
        tools.add("edit")
    return tags,tools


def rank(catalog, checks, prompt, selected, mode, image=False, current="", model=""):
    tags,needed=requirements(prompt)
    choices=[]
    excluded=[]
    for agent in catalog:
        key=agent["id"]
        check=checks.get(key,{})
        tools,control=policy(key,mode,prompt,bool(current and key!=current))
        if agent.get("brokered"):
            tools=("read","edit")
            control="Reviewed root files. Offline Python and Node checks."
        supported=set(tools)
        if "read" in supported:
            supported.add("list_files")
        skills=CAPABILITIES.get(key,set())
        reason=(agent.get("reason") or "Unavailable") if not agent["available"] else check.get("reason")
        if not reason and not check.get("ready"):
            reason="Access unverified"
        if not reason and mode=="tools" and key not in ACP:
            reason="Requires a different permission mode"
        if agent.get("brokered") and image:
            reason="Attachments unavailable for brokered execution"
        if not reason and image and not ((key in ACP and mode=="tools") or (key=="codex" and mode=="smart")):
            reason="Image input unsupported in this mode"
        if not reason and image and current and current!=key:
            reason="Cannot switch agents with an attachment"
        if not reason and (not (tags-{"root files"}) <= skills or not needed <= supported):
            reason="Required tools unavailable in this mode"
        if reason:
            excluded.append(dict(id=key,name=agent["name"],reason=reason))
            continue
        options=check.get("models",[])
        choice=model if key==selected and model in options else next(iter(options),"")
        # Preserve selection and continuity, then prefer fewer tools, review and free listings.
        score=(int(key==selected and (not model or model==choice)),int(key==current),
               -len(set(tools)-needed),int(control!="Provider-managed tools"),int(bool(check.get("free"))))
        choices.append((score,dict(id=key,name=agent["name"],model=choice,
            tools=[TOOLS[t] for t in tools],control=control,access=check["access"])))
    choices.sort(key=lambda pair:pair[1]["name"])
    choices.sort(key=lambda pair:pair[0],reverse=True)
    return dict(requirements=sorted(tags),choices=[row for _,row in choices],excluded=excluded)
