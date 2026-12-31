from unittest.mock import patch

import pytest

from src.ai_service import create_client


@pytest.mark.parametrize("value", ["", "   ", "your_gemini_api_key_here"])
def test_unconfigured_key(monkeypatch, tmp_path, value):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = tmp_path / ".env"
    assert create_client(path) is None
    path.write_text(f"GEMINI_API_KEY={value}\n")
    assert create_client(path) is None


def test_environment_overrides_dotenv(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = tmp_path / ".env"
    path.write_text("GEMINI_API_KEY=file-test-value\n")
    with patch("src.ai_service.genai.Client") as client:
        assert create_client(path) is client.return_value
        client.assert_called_once_with(api_key="file-test-value", vertexai=False)
        monkeypatch.setenv("GEMINI_API_KEY", "environment-test-value")
        create_client(path)
        client.assert_called_with(api_key="environment-test-value", vertexai=False)
