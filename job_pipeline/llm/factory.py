"""Build the right ``ClaudeClient`` for this machine's auth mode."""

from __future__ import annotations

from typing import Any

from ..config import Secrets, load_secrets
from .base import ClaudeClient, LLMError

DEMO_MESSAGE = (
    "This is the demo profile with made-up data, so AI features are turned off. "
    "Start your own profile to use them."
)


def _refuse_in_demo() -> None:
    """The demo shows what the app does without spending anyone's credits."""
    from ..demo import is_demo

    if is_demo():
        raise LLMError(DEMO_MESSAGE)


def build_llm(secrets: Secrets | None = None) -> ClaudeClient:
    """Return a client for the configured auth mode.

    Raises ``LLMError`` with a user-facing message when the mode can't work
    (no API key, Claude Code CLI not installed, ...).
    """
    s = secrets or load_secrets()
    _refuse_in_demo()
    from .budget import check

    check(s)  # monthly budget in "stop" mode
    if s.provider == "openai":
        from .openai_client import OpenAIClient

        return OpenAIClient(s)
    if s.auth_mode == "claude_code":
        from .cli_client import ClaudeCodeClient

        return ClaudeCodeClient(
            cli_path=s.claude_cli_path, oauth_token=s.claude_code_oauth_token
        )
    from .api_client import AnthropicAPIClient

    return AnthropicAPIClient(api_key=s.anthropic_api_key)


def llm_available(secrets: Secrets | None = None) -> bool:
    """Cheap check (no network): could `build_llm` succeed right now?"""
    s = secrets or load_secrets()
    if s.auth_mode == "chatgpt":
        from ..onboarding.chatgpt_login import connected

        return connected()
    if s.auth_mode == "openai_api":
        return bool(s.openai_api_key)
    if s.auth_mode == "claude_code":
        from .cli_client import resolve_claude_cli

        return resolve_claude_cli(s.claude_cli_path) is not None
    return bool(s.anthropic_api_key)


def self_check(model: str, secrets: Secrets | None = None) -> dict[str, Any]:
    """Make one tiny call end to end and report how auth went."""
    s = secrets or load_secrets()
    info: dict[str, Any] = {"auth_mode": s.auth_mode, "model": model, "ok": False, "detail": ""}
    try:
        client = build_llm(s)
        reply = client.text("Reply with exactly: OK", model=model,
                            max_tokens=2048 if s.provider == "openai" else 5)
        info["ok"] = "ok" in reply.lower()
        name = "OpenAI" if s.provider == "openai" else "Claude"
        info["model"] = getattr(client, "resolve_model", lambda m: m)(model)
        info["detail"] = f"Connected to {name}." if info["ok"] else "Unexpected test reply."
        if s.auth_mode == "claude_code" and getattr(client, "api_key_was_present", False):
            info["detail"] += " (An ANTHROPIC_API_KEY in the environment was ignored.)"
    except LLMError as e:
        info["detail"] = str(e)
    return info
