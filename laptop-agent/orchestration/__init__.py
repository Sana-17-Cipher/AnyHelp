"""Serial, approval-gated DAG execution over JSON session checkpoints."""
from graphlib import TopologicalSorter, CycleError
from uuid import uuid4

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


def stage(flow, task_id=None):
    done = {n["id"] for n in flow["steps"] if n["state"]=="completed"}
    for n in flow["steps"]:
        if n["state"]=="pending" and done.issuperset(n["needs"]):
            transition(n, "ready")
    for i,n in enumerate(flow["steps"],1):
        if n["state"]=="ready":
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
