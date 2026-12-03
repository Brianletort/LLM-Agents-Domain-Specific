from atlas_lab.skills.loader import load_skill


def test_procurement_skill_cannot_pay_or_read_workspaces():
    skill = load_skill("procurement_exception")
    assert skill["version"] == "1.0.0"
    assert "submit_case" in skill["permitted_tools"]
    assert "lookup_workspace" not in skill["permitted_tools"]
    assert "payment" not in skill["purpose"].lower()
    assert "does not pay" in skill["purpose"].lower() or "Do not pay" in skill["purpose"]
