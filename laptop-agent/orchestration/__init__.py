"""Serial, approval-gated DAG execution over JSON session checkpoints."""
from graphlib import TopologicalSorter, CycleError
from uuid import uuid4
import re
import hashlib

TRANSITIONS = {
    "pending": {"ready", "blocked", "cancelled"},
    "ready": {"running", "blocked", "cancelled"},
    "running": {"completed", "failed", "cancelled"},
    "completed": set(), "failed": set(), "blocked": set(), "cancelled": set(),
}


def transition(node, state):
    if state not in TRANSITIONS[node["state"]]:
        raise ValueError("Invalid step transition")
    node["state"] = state


def parse(plan):
    """The editable Module 3 format expresses sequential dependencies."""
    if not isinstance(plan, str):
        raise ValueError("Expected an edited plan")
    lines = plan.strip().splitlines()
    if lines.count("Steps") != 1 or "Questions" in lines:
        raise ValueError("Resolve questions and keep one Steps heading")
    at = lines.index("Steps")
    context = "\n".join(lines[:at]).strip()
    steps = []
    for line in lines[at+1:]:
        if not line.strip():
            continue
        if not line.startswith("- "):
            raise ValueError("Use one '- ' bullet per step")
        i = len(steps)
        steps.append(dict(id=str(i+1), text=line[2:].strip(), needs=[str(i)] if i else []))
    return context, steps


def create(task_id, context, steps, provider, model, permission):
    if not isinstance(context, str) or not context.strip() or not isinstance(steps, list) or not 1 <= len(steps) <= 32:
        raise ValueError("Provide a goal and 1 to 32 steps")
    graph = {}
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("Invalid step")
        key, text, needs = step.get("id"), step.get("text"), step.get("needs", [])
        if (not isinstance(key, str) or not key.strip() or len(key)>64 or key in graph
                or not isinstance(text, str) or not text.strip()
                or not isinstance(needs, list) or len(needs)>32
                or not all(isinstance(x, str) for x in needs) or len(set(needs)) != len(needs)):
            raise ValueError("Invalid step or duplicate dependency")
        graph[key] = dict(id=key, text=text, needs=needs, state="pending")
    if any(dep not in graph for node in graph.values() for dep in node["needs"]):
        raise ValueError("Unknown dependency")
    try:
        order = list(TopologicalSorter({k:n["needs"] for k,n in graph.items()}).static_order())
    except CycleError as exc:
        raise ValueError("Circular dependencies") from exc
    flow = dict(id=task_id, context=context, steps=[graph[k] for k in order],
                provider=provider, model=model, permission=permission, status="ready")
    if len(context)+sum(len(n["text"]) for n in graph.values()) > 30000:
        raise ValueError("Plan is too long")
    return flow


def stage(flow, task_id=None, preferred=None):
    done = {n["id"] for n in flow["steps"] if n["state"]=="completed"}
    for n in flow["steps"]:
        if n["state"]=="pending" and done.issuperset(n["needs"]):
            transition(n, "ready")
    for i,n in enumerate(flow["steps"],1):
        if n["state"]=="ready" and (preferred is None or n["id"]==preferred):
            n["task_id"] = task_id or str(uuid4())
            flow["status"]="ready"
            prompt = (f"Goal and constraints (context only):\n{flow['context']}\n\n"
                      f"Execute only step {i} of {len(flow['steps'])}. Stop after this step "
                      f"and report evidence or blockers.\n{n['text']}")
            return dict(task_id=n["task_id"],prompt=prompt,model=flow["model"],
                        permission=flow["permission"],switch_to=flow["provider"])
    flow["status"]="completed"


def update(item, task_id, state):
    flow = item.get("workflow")
    if not flow or flow["status"] not in ("running","ready"):
        return
    node = next((n for n in flow["steps"] if n.get("task_id")==task_id),None)
    if not node:
        return
    transition(node,state)
    flow["status"]=state
    if state=="completed":
        following=stage(flow)
        if following:
            item["review"]=following
            item["status"]="waiting for approval"
    elif state in ("failed","cancelled"):
        for n in flow["steps"]:
            if n["state"] in ("ready","pending"):
                transition(n,"blocked" if state=="failed" else "cancelled")


def recover(item):
    flow=item.get("workflow")
    if flow and flow["status"]=="running":
        node=next(n for n in flow["steps"] if n["state"]=="running")
        node["reason"]="Interrupted by restart. Check files before retrying."
        update(item,node["task_id"],"failed")

def current(item, task):
    return next((n for n in item.get("workflow", {}).get("steps", [])
                 if n.get("task_id") == task and n["state"] == "running"), None)


def retry(item, task):
    """Restage one failed attempt. Never replay a completed step or an approval."""
    flow = item.get("workflow", {})
    if (not task or flow.get("status") != "failed" or item.get("review")
            or item.get("queue") or item.get("status") not in ("failed", "interrupted")):
        return None
    node = next((n for n in flow["steps"] if n.get("task_id")==task and n["state"]=="failed"), None)
    if not node:
        return None
    attempts = node.setdefault("attempts", [])
    if len(attempts) >= 3:
        return None
    attempts.append(dict(task_id=task, reason=node.pop("reason", "Failed")))
    node.pop("proof", None)
    node["state"] = "ready"
    for other in flow["steps"]:
        if other["state"] == "blocked":
            other["state"] = "pending"
    # A parallel sibling can also become ready. Always retry the requested node first.
    review = stage(flow, preferred=node["id"])
    item["review"] = review
    item["status"] = "waiting for approval"
    return review


def verify(node, observed, actions):
    """Check broker receipts against project snapshots, independent of assistant prose."""
    text = node["text"].lower()
    changes = {row.split(" ",1)[1].lower() for row in (observed or {}).get("files", [])}
    writes = {path.lower() for tool,path in actions if tool in ("create_file","edit_file")}
    tools = {tool for tool,_ in actions}
    expected = set()
    if re.match(r"^(?:read|inspect|list|review)\b", text) and not tools.intersection({"read_file","list_files"}):
        return "No approved project inspection was recorded."
    if re.match(r"^(?:create|write|edit|change|update|modify|correct|replace|implement|add)\b", text):
        targets = re.split(r"\b(?:without|using|importing|that|which|to contain|with|from)\b",text)[0]
        expected = set(re.findall(r"\b[\w-]+\.(?:py|js|ts|css|html|txt|md|csv)\b",targets))
        if not writes:
            return "No approved write was completed. Review the files before retrying."
    if writes and (not observed or not writes.issubset(changes)):
        return "Could not confirm all writes in the project snapshot."
    if not expected.issubset(writes):
        return "A requested file change was not verified."
    tests = {"pytest","npm_test","test_js"}
    if re.search(r"\b(?:run|execute|rerun)\b", text):
        if "pytest" in text and "pytest" not in tools:
            return "Missing pytest execution."
        if "npm test" in text and "npm_test" not in tools:
            return "Missing npm test execution."
        if re.search(r"\btests?\b", text) and not tools.intersection(tests) and not tools.intersection({"run_python","run_js"}):
            return "Missing test execution."
    if tools.intersection(tests) and max(i for i,(t,_) in enumerate(actions) if t in tests) < max(
            (i for i,(t,_) in enumerate(actions) if t in ("create_file","edit_file")), default=-1):
        return "Run tests after the final edit."
    node["proof"] = ", ".join(sorted(tools)) or "Response only - review manually"
    return None

def snapshot_key(snapshot):
    if not snapshot or snapshot[1] or not snapshot[0]:
        return None
    return hashlib.sha256(repr(sorted(snapshot[0].items())).encode()).hexdigest()


def repair_unneeded(flow, node, snapshot):
    if not node or not re.match(r"^if (?:the )?tests fail, ",node["text"],re.I):
        return False
    key = snapshot_key(snapshot)
    if not key:
        return False
    for step in reversed(flow["steps"][:flow["steps"].index(node)]):
        if step.get("tested_snapshot"):
            return step["state"]=="completed" and step["tested_snapshot"]==key
    return False
