"""Connectivity smoke test and mocked unit tests for FINTRIX Gemini integration.

Run manually to verify live Gemini connectivity:
    python -m ai_engine.test_gemini

Run mocked unit tests without live API calls:
    pytest ai_engine/test_gemini.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.genai import errors
from pydantic import ValidationError

from ai_engine.config import AIConfig, DEFAULT_GEMINI_MODEL, load_config
from ai_engine.gemini_client import (
    GeminiAuthError,
    GeminiClient,
    GeminiClientError,
    GeminiConfigError,
    GeminiEmptyResponseError,
    GeminiModelUnavailableError,
    GeminiNetworkError,
    GeminiQuotaError,
)
from ai_engine.schemas import (
    AIQueryRequest,
    AIResponse,
    ParsedIntent,
    ResponseDecision,
    SupportedLanguage,
)

SMOKE_TEST_PROMPT = "Reply with exactly: FINTRIX AI is ready!"


def run_smoke_test(client: GeminiClient | None = None) -> int:
    """Execute the manual Gemini connectivity smoke test and return an exit code."""
    config = client.config if client is not None else load_config()
    print(f"Configured model: {config.gemini_model}")
    print(f"API key status: {'configured' if config.has_api_key else 'missing'}")

    try:
        active_client = client if client is not None else GeminiClient(config=config)
        reply = active_client.generate_text(SMOKE_TEST_PROMPT)
    except GeminiModelUnavailableError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if client is None:
            try:
                probe_client = GeminiClient(config=config)
                compatible = probe_client.list_compatible_models()
                print(
                    f"Available compatible models: {', '.join(compatible[:10]) or 'none found'}",
                    file=sys.stderr,
                )
            except GeminiClientError:
                pass
        return 1
    except GeminiClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not reply or not reply.strip():
        print("ERROR: Received an empty response from Gemini.", file=sys.stderr)
        return 1

    print(f"Connectivity check passed. Response: {reply}")
    return 0


# ---------------------------------------------------------------------------
# Mocked unit tests (safe for ordinary pytest runs; never call live Gemini API)
# ---------------------------------------------------------------------------


def test_load_config_missing_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing GEMINI_API_KEY loads gracefully and fails cleanly when required."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    cfg = load_config(env_path=None)
    assert cfg.has_api_key is False
    assert cfg.gemini_model == DEFAULT_GEMINI_MODEL

    with pytest.raises(GeminiConfigError):
        GeminiClient(config=cfg)


def test_load_config_from_env_file_and_secret_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Config loads from .env path and never exposes the API key in str/repr."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    fake_secret = "AIzaSyFakeSecretValueForTesting12345"
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"GEMINI_API_KEY={fake_secret}\nGEMINI_MODEL={DEFAULT_GEMINI_MODEL}\n",
        encoding="utf-8",
    )

    cfg = load_config(env_path=env_file)
    assert cfg.has_api_key is True
    assert cfg.gemini_model == DEFAULT_GEMINI_MODEL
    assert fake_secret not in repr(cfg)
    assert fake_secret not in str(cfg)

    with pytest.raises(GeminiConfigError):
        GeminiClient(config=AIConfig(gemini_api_key=fake_secret, gemini_model="   "))


def test_schemas_match_fintrix_contracts() -> None:
    """Pydantic schemas match documented FINTRIX contracts and supported values."""
    req = AIQueryRequest(text="What is Ravi Kumar's SIP?", language="te")
    assert req.language == SupportedLanguage.TELUGU

    req_ta = AIQueryRequest(text="ரவி குமார் SIP என்ன?", language="ta-IN")
    assert req_ta.language == SupportedLanguage.TAMIL

    intent = ParsedIntent(intent="get_sip_amount")
    assert intent.client_name is None
    assert intent.town is None
    assert intent.draft_language is None

    full_intent = ParsedIntent(
        intent="draft_reminder",
        client_name="Ravi Kumar",
        town="Medchal",
        draft_language="ta-IN",
    )
    assert full_intent.draft_language == SupportedLanguage.TAMIL

    for decision in ("answer", "clarify", "unavailable", "refuse", "draft", "confirm"):
        resp = AIResponse(decision=decision, reply="Verified reply.")
        assert resp.decision == ResponseDecision(decision)
        assert resp.evidence == []
        assert resp.draft is None

    with pytest.raises(ValidationError):
        AIQueryRequest(text="Hello", language="fr")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        AIResponse(decision="invalid", reply="Test")  # type: ignore[arg-type]


def _make_mock_client(
    *,
    api_key: str = "AIzaSyFakeSecretValueForTesting12345",
    model: str = DEFAULT_GEMINI_MODEL,
) -> tuple[GeminiClient, MagicMock]:
    """Create a GeminiClient backed by a mocked google-genai SDK client."""
    sdk_mock = MagicMock()
    cfg = AIConfig(gemini_api_key=api_key, gemini_model=model)
    client = GeminiClient(config=cfg, client=sdk_mock)
    return client, sdk_mock


def test_generate_text_and_json_success() -> None:
    """Mocked GeminiClient returns trimmed text and validated JSON models."""
    client, sdk_mock = _make_mock_client()
    sdk_mock.models.generate_content.return_value = SimpleNamespace(
        text="  FINTRIX AI is ready!  "
    )
    assert client.generate_text(SMOKE_TEST_PROMPT) == "FINTRIX AI is ready!"

    sdk_mock.models.generate_content.return_value = SimpleNamespace(
        text='{"intent": "get_sip", "client_name": "Ravi Kumar", "town": "Medchal"}'
    )
    parsed = client.generate_json("Extract intent", response_schema=ParsedIntent)
    assert isinstance(parsed, ParsedIntent)
    assert parsed.intent == "get_sip"
    assert parsed.client_name == "Ravi Kumar"
    assert parsed.town == "Medchal"


def test_gemini_auth_error_sanitized() -> None:
    """Authentication failures raise GeminiAuthError without leaking secrets."""
    secret = "AIzaSySecretKeyShouldNeverAppear"
    client, sdk_mock = _make_mock_client(api_key=secret)
    sdk_mock.models.generate_content.side_effect = errors.ClientError(
        401,
        {"error": {"code": 401, "message": f"Invalid key {secret}", "status": "UNAUTHENTICATED"}},
    )

    with pytest.raises(GeminiAuthError) as exc_info:
        client.generate_text(SMOKE_TEST_PROMPT)
    assert secret not in str(exc_info.value)


def test_gemini_model_unavailable_error() -> None:
    """Unavailable model errors raise GeminiModelUnavailableError."""
    client, sdk_mock = _make_mock_client(model="gemini-nonexistent")
    sdk_mock.models.generate_content.side_effect = errors.ClientError(
        404,
        {"error": {"code": 404, "message": "Model not found", "status": "NOT_FOUND"}},
    )

    with pytest.raises(GeminiModelUnavailableError):
        client.generate_text(SMOKE_TEST_PROMPT)


def test_gemini_quota_error() -> None:
    """Quota exhaustion errors raise GeminiQuotaError."""
    client, sdk_mock = _make_mock_client()
    sdk_mock.models.generate_content.side_effect = errors.ClientError(
        429,
        {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
    )

    with pytest.raises(GeminiQuotaError):
        client.generate_text(SMOKE_TEST_PROMPT)


def test_gemini_network_and_empty_response_errors() -> None:
    """Network timeouts and empty responses raise dedicated FINTRIX errors."""
    client, sdk_mock = _make_mock_client()
    sdk_mock.models.generate_content.side_effect = TimeoutError("timed out")

    with pytest.raises(GeminiNetworkError):
        client.generate_text(SMOKE_TEST_PROMPT)

    sdk_mock.models.generate_content.side_effect = None
    sdk_mock.models.generate_content.return_value = SimpleNamespace(text="   ")

    with pytest.raises(GeminiEmptyResponseError):
        client.generate_text(SMOKE_TEST_PROMPT)


def test_smoke_test_exit_codes() -> None:
    """run_smoke_test returns 0 on non-empty reply and 1 on failure."""
    client, sdk_mock = _make_mock_client()
    sdk_mock.models.generate_content.return_value = SimpleNamespace(
        text="FINTRIX AI is ready!"
    )
    assert run_smoke_test(client=client) == 0

    sdk_mock.models.generate_content.return_value = SimpleNamespace(text="")
    assert run_smoke_test(client=client) == 1


if __name__ == "__main__":
    sys.exit(run_smoke_test())
