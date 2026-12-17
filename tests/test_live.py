"""No inference requests in CI."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from forgeai.coding import BudgetExceeded
from forgeai.live import Live, context

LOCAL = "ollama_chat/qwen2.5:3b"


def test_evidence_gates() -> None:
    events: list[dict[str, object]] = []

    def actions() -> set[str]:
        _, schema = context(json.dumps(events))
        return {choice["properties"]["action"]["enum"][0] for choice in schema["oneOf"]}

    assert "apply_patch" not in actions()
    events.append(
        {"action": "read_file", "arguments": {"path": "shipping.py"}, "result": ["x"]}
    )
    events.append({"action": "run_tests", "result": {"code": 1, "stderr": "failure"}})
    assert "apply_patch" in actions() and "run_tests" not in actions()
    events.append({"action": "apply_patch", "result": {"shipping.py": "M"}})
    assert "run_tests" in actions() and "complete" not in actions()
    events.append({"action": "run_tests", "result": {"code": 0, "stderr": "OK"}})
    assert "complete" in actions() and "apply_patch" not in actions()


def test_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORGEAI_LIVE_ENABLED", raising=False)
    with patch("forgeai.live.import_module") as module, pytest.raises(RuntimeError):
        Live(LOCAL, "fix")("[]")
    module.assert_not_called()


def test_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    with patch("forgeai.live.import_module") as module:
        with pytest.raises(BudgetExceeded):
            Live(LOCAL, "fix", tokens=4095)("[]")
        with pytest.raises(BudgetExceeded):
            Live("openai/test", "fix", rate=20, max_usd=0.001)("[]")
        module.assert_not_called()


def test_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    provider = Live("anthropic/test", "fix", rate=10, max_usd=1)
    with patch("forgeai.live.import_module") as module:
        call = module.return_value.completion
        call.return_value = SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=50, completion_tokens=10),
            choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
        )
        assert provider("[]") == "{}"
        assert call.call_args.kwargs["num_retries"] == 0
        assert provider.usage.estimated_usd == pytest.approx(0.0006)
        call.side_effect = Exception("sensitive")
        with pytest.raises(RuntimeError, match="Inference unavailable"):
            provider("[]")
        assert provider.usage.incomplete
        with pytest.raises(BudgetExceeded):
            provider("[]")
        assert call.call_count == 2


def test_invalid_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for model in ("openai/test", "ollama_chat/a-cloud", "other/test"):
        with pytest.raises(ValueError):
            Live(model, "fix", rate=10, max_usd=1)


def test_patch_schema_requires_read_implementation() -> None:
    import json

    from forgeai.live import context

    history = [
        dict(action="read_file", arguments=dict(path="rates.py"), result=["def f():..."]),
        dict(action="run_tests", result=dict(code=1, stderr="fail")),
    ]
    _, schema = context(json.dumps(history), True, ("rates.py", "checkout.py", "test_rates.py"))
    patches = [
        c["properties"]["path"]["enum"]
        for c in schema["oneOf"]
        if c["properties"]["action"]["enum"] == ["apply_patch"]
    ]
    assert patches == [["rates.py"]]
