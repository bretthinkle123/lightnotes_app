"""Unit tests for app/services/anthropic_client.py — the sole Anthropic-SDK facade.

The Anthropic SDK itself is mocked throughout (no real network call, no real
key needed — CI has neither). Covers T4: model id, explicit timeout, and the
structured-output contract are set correctly on the one `messages.parse` call.
"""

from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from app.config.secrets import SecretNotConfiguredError
from app.schemas import RecipeResponse
from app.services import anthropic_client


@dataclass
class _FakeParsedResponse:
    """Stand-in for anthropic's ParsedMessage — exposes just .parsed_output."""

    parsed_output: RecipeResponse


def _install_fake_anthropic_client(monkeypatch, parsed_output: RecipeResponse) -> MagicMock:
    """Patch anthropic.Anthropic so no real SDK/network call is ever made.

    Returns the mock client instance so the test can assert on how it (and
    its .messages.parse) were called.
    """
    fake_client = MagicMock()
    fake_client.messages.parse.return_value = _FakeParsedResponse(parsed_output=parsed_output)
    fake_constructor = MagicMock(return_value=fake_client)
    monkeypatch.setattr(anthropic_client.anthropic, "Anthropic", fake_constructor)
    return fake_client


def test_generate_recipe_calls_messages_parse_exactly_once(monkeypatch, sample_recipe_response):
    """The facade issues exactly one messages.parse call per generate_recipe call."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    result = anthropic_client.generate_recipe("system prompt", "user prompt")

    assert fake_client.messages.parse.call_count == 1
    assert result is sample_recipe_response


def test_generate_recipe_uses_the_pinned_model(monkeypatch, sample_recipe_response):
    """The request always targets claude-opus-4-8 (the plan's pinned model)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("system prompt", "user prompt")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["model"] == "claude-opus-4-8"


def test_generate_recipe_sets_an_explicit_timeout(monkeypatch, sample_recipe_response):
    """An explicit outbound timeout (~60s) is set on every call — the STRIDE
    Denial of Service mitigation for the Anthropic call."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("system prompt", "user prompt")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["timeout"] == 60.0


def test_generate_recipe_requests_structured_output_as_recipe_response(
    monkeypatch, sample_recipe_response
):
    """output_format is the RecipeResponse schema — guarantees the four-vibe
    shape without post-hoc validation."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("system prompt", "user prompt")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["output_format"] is RecipeResponse


def test_generate_recipe_passes_system_and_user_prompt_through(monkeypatch, sample_recipe_response):
    """The system/user prompt text reaches the SDK call unmodified."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("SYSTEM TEXT", "USER TEXT")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["system"] == "SYSTEM TEXT"
    assert call_kwargs["messages"] == [{"role": "user", "content": "USER TEXT"}]


def test_generate_recipe_raises_when_api_key_missing(monkeypatch):
    """Absent ANTHROPIC_API_KEY fails loudly via the secrets facade, before
    any SDK client is constructed — the AC5 fail-closed contract."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with pytest.raises(SecretNotConfiguredError):
        anthropic_client.generate_recipe("system prompt", "user prompt")
