from fastapi.testclient import TestClient

from atlas_lab.runtime.loop import run_scenario
from atlas_lab.web.app import app


def test_control_room_renders_the_stored_status(settings, monkeypatch):
    monkeypatch.setenv("ATLAS_CHECKPOINT", "m2c2")
    task = run_scenario(settings, "m2c2", "access-submit")
    client = TestClient(app)
    page = client.get(f"/?task={task['id']}")
    assert page.status_code == 200
    assert "DETERMINISTIC FIXTURE" in page.text
    assert "WAITING_FOR_CONFIRMATION" in page.text
    assert "CANARY-RESTRICTED-PAYROLL-8841" not in page.text
    paused = client.post(f"/tasks/{task['id']}/pause", follow_redirects=False)
    assert paused.status_code == 303

    stranger = TestClient(app)
    denied = stranger.post(f"/tasks/{task['id']}/cancel", follow_redirects=False)
    assert denied.status_code == 403
