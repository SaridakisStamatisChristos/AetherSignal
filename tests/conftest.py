import pytest
@pytest.fixture(autouse=True)
def isolated_studio_settings(tmp_path,monkeypatch):
    monkeypatch.setenv("AETHERSIGNAL_TEST_SETTINGS",str(tmp_path/"studio.ini"))
