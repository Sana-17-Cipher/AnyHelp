/** Live plans stay next to approvals. Finished plans follow their own last event. */
export function planPosition(
  messages: readonly { task_id?: string }[],
  workflow?: { status: string; steps: readonly { task_id?: string }[] },
): "live" | "before" | number {
  if (!workflow || workflow.status === "running" || workflow.status === "ready") return "live";
  const ids = new Set(workflow.steps.map(step => step.task_id).filter(Boolean));
  for (let i = messages.length - 1; i >= 0; i--) {
    const id = messages[i].task_id;
    if (id && ids.has(id)) return i;
  }
  // Older task events may be outside the retained history.
  return "before";
}
