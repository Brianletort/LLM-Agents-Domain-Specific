"""Text the walkthroughs and the CLI print. Secrets are already redacted."""

from __future__ import annotations

from atlas_lab.settings import Settings
from atlas_lab.util import redact


def show_task(settings: Settings, task: dict) -> str:
    fields = task.get("fields") or {}
    lines = [
        settings.mode_banner(),
        f"model id: {settings.public_view()['model_id']}",
        f"temperature: {settings.temperature}",
        f"task: {task['id']}",
        f"domain: {task['domain']}   actor: {task['actor_id']}   profile: {task['profile']}",
        f"status: {task['status']}   stop: {task.get('stop_reason') or '-'}"
        + ("   paused: yes" if task.get("paused") else ""),
        f"skill: {task.get('skill_id') or '-'} {task.get('skill_version') or ''}".rstrip(),
        f"workspace: {fields.get('workspace_id') or '-'} {fields.get('workspace_name') or ''}".rstrip(),
        f"policy: {fields.get('policy_version') or '-'} effective {fields.get('policy_effective') or '-'}",
        f"pending: {', '.join(task.get('pending_fields') or []) or '-'}",
        f"draft: {fields.get('draft_id') or '-'}",
        f"receipt: {fields.get('receipt_id') or '-'}",
        f"plan: {redact(task.get('plan_summary') or '-')}",
    ]
    if fields.get("glossary"):
        lines.append(f"glossary: {fields['glossary']}")
    if fields.get("receipt_summary"):
        lines.append(f"receipt summary: {fields['receipt_summary']}")
    return "\n".join(lines)
