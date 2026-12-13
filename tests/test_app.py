from types import SimpleNamespace

from zerocode.agent.workspace import Workspace
from zerocode.app import build_gateway


def test_gateway_skips_model_when_provider_sdk_import_fails(tmp_path, monkeypatch):
    options = (
        SimpleNamespace(key="broken", label="Broken", rpm_limit=5, tpm_limit=500),
        SimpleNamespace(key="working", label="Working", rpm_limit=10, tpm_limit=1000),
    )
    monkeypatch.setattr("zerocode.app.available_models", lambda: options)

    def create_agent(key, workspace):
        if key == "broken":
            raise ImportError("SDK missing")
        return object()

    monkeypatch.setattr("zerocode.app.create_agent", create_agent)
    gateway = build_gateway(Workspace(tmp_path))

    assert gateway.provider_names == ["working"]
    assert gateway.skipped_models == [("Broken", "SDK missing")]
