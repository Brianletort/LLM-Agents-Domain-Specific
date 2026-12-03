from atlas_lab.skills.loader import load_skill


def test_maintenance_skill_cannot_control_equipment_or_request_access():
    skill = load_skill("maintenance_triage")
    assert "submit_work_order" in skill["permitted_tools"]
    assert "lookup_workspace" not in skill["permitted_tools"]
    assert "submit_request" not in skill["permitted_tools"]
    text = skill["purpose"] + skill["approval_boundary"]
    assert "repair" in text.lower()
