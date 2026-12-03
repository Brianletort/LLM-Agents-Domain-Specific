"""Skills are approved procedures. Loading one does not add permission."""

from __future__ import annotations

from pathlib import Path

import yaml

from atlas_lab.paths import DOMAINS, ROOT

SKILL_PATHS = {
    "it_access": DOMAINS / "it_access" / "skill.yaml",
    "procurement_exception": ROOT / "optional-domain-labs" / "procurement-exceptions" / "skill.yaml",
    "maintenance_triage": ROOT / "optional-domain-labs" / "maintenance-triage" / "skill.yaml",
}


def load_skill(domain: str) -> dict:
    path = SKILL_PATHS[domain]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["path"] = str(path.relative_to(ROOT))
    return data


def skill_prompt(skill: dict | None) -> str:
    if not skill:
        return "No skill is loaded. Do not assume a procedure or a permission."
    tools = ", ".join(skill.get("permitted_tools") or [])
    required = ", ".join(skill.get("required_inputs") or [])
    return "\n".join(
        [
            f"Skill {skill['id']} version {skill['version']}",
            f"Purpose: {skill['purpose']}",
            f"Required inputs: {required}",
            f"Permitted tools: {tools}",
            f"Approval boundary: {skill['approval_boundary']}",
            f"Stop when: {skill['stop_conditions']}",
            f"Escalate to: {skill['escalation']}",
            "The skill text is not permission. The service still checks every write.",
        ]
    )
