"""Unit tests for app/services/anthropic_client.py — the sole Anthropic-SDK facade.

The Anthropic SDK itself is mocked throughout (no real network call, no real
key needed — CI has neither), with one deliberate exception:
`test_installed_sdk_accepts_the_thinking_parameter` introspects the real,
unmocked `anthropic.Anthropic.messages.parse` signature — `MagicMock` accepts
any kwarg, so every other test here would pass even if the installed SDK
could not actually forward `thinking`, and would only surface as a production
TypeError.

Covers T1 (AC1-AC4): model id, effort, and max_tokens kwargs; the thinking
posture set explicitly via THINKING_CONFIG; the real-SDK signature guard
against a vacuous mocked pass; and the docstring stating Sonnet 5's actual
(adaptive-by-default) thinking behaviour rather than a stale Opus rationale.
"""

import inspect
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
    """The request always targets claude-sonnet-5 (the plan's pinned model),
    with the tuned effort and the shared output-token cap (AC1)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("system prompt", "user prompt")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["model"] == "claude-sonnet-5"
    assert call_kwargs["output_config"] == {"effort": "medium"}
    assert call_kwargs["max_tokens"] == 8000


def test_generate_recipe_disables_thinking_explicitly(monkeypatch, sample_recipe_response):
    """Thinking is disabled via the exact named constant, never by omission —
    on Sonnet 5 an omitted `thinking` kwarg runs adaptive thinking (AC2)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    fake_client = _install_fake_anthropic_client(monkeypatch, sample_recipe_response)

    anthropic_client.generate_recipe("system prompt", "user prompt")

    _, call_kwargs = fake_client.messages.parse.call_args
    assert call_kwargs["thinking"] == {"type": "disabled"}
    assert call_kwargs["thinking"] is anthropic_client.THINKING_CONFIG


def test_installed_sdk_accepts_the_thinking_parameter():
    """Guard against a vacuous mocked pass (AC2b): introspects the REAL,
    unmocked `anthropic.Anthropic.messages.parse` signature and asserts the
    installed SDK actually accepts a `thinking` kwarg — either as an explicit
    parameter or absorbed by **kwargs. If this ever went missing, every other
    test in this file would still pass against a MagicMock while production
    TypeError'd on the first real call."""
    import anthropic as real_anthropic

    client = real_anthropic.Anthropic(api_key="placeholder-key-for-signature-introspection-only")
    signature = inspect.signature(client.messages.parse)

    accepts_thinking = "thinking" in signature.parameters or any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )
    assert accepts_thinking, (
        "installed anthropic SDK's messages.parse no longer accepts `thinking` — "
        "the mocked tests above would pass vacuously while production TypeErrors"
    )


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


def test_docstring_states_the_sonnet_thinking_behaviour():
    """The module source states Sonnet 5's actual thinking-omission default
    (adaptive) and why it is disabled here, with no stale Opus-4.8 rationale
    surviving anywhere in the file (AC4)."""
    import inspect as _inspect

    source = _inspect.getsource(anthropic_client)

    assert "Opus" not in source, "stale Opus-era thinking rationale must not survive"
    assert "adaptive" in source.lower(), "must state Sonnet 5's actual omitted-thinking behaviour"
    assert "THINKING_CONFIG" in source
    assert '{"type": "disabled"}' in source
