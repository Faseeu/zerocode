from types import SimpleNamespace

import pytest

from zerocode.contracts.errors import AllProvidersFailed
from zerocode.main import main


def test_cli_reports_all_provider_failure_without_traceback(tmp_path, monkeypatch, capsys):
    class Gateway:
        provider_names = ["mock"]
        skipped_models = []

        def complete(self, request, only=None):
            assert only == "mock"
            raise AllProvidersFailed("provider quota exhausted")

    monkeypatch.setattr("sys.argv", ["zerocode", "hello"])
    monkeypatch.setenv("ZEROCODE_WORKSPACE", str(tmp_path))
    monkeypatch.setattr("zerocode.main.build_gateway", lambda workspace: Gateway())
    monkeypatch.setattr("zerocode.main.available_models", lambda: (SimpleNamespace(key="mock"),))
    monkeypatch.setattr("zerocode.main.default_model_key", lambda options: "mock")

    with pytest.raises(SystemExit) as exit_error:
        main()

    assert exit_error.value.code == 1
    assert capsys.readouterr().out.strip() == "Request failed: provider quota exhausted"
