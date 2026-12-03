import pytest

from atlas_lab.settings import Settings


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_STATE_ROOT", str(tmp_path))
    monkeypatch.setenv("ATLAS_RUN_MODE", "fixture")
    monkeypatch.setenv("ATLAS_TRACE_EXPORT", "off")
    monkeypatch.setenv("ATLAS_MODEL_ID", "course-model")
    monkeypatch.setenv("ATLAS_MODEL_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("ATLAS_TEMPERATURE", "0")
    return Settings.from_env()
