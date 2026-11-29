"""Deterministic LLM core implementation for quick tests.

This class implements the :class:`LLMCore` interface and responds
deterministically with a simple echo. It is useful for unit tests where
no real LLM is required.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .llm_core import LLMCore


class DummyLLMCore(LLMCore):
    """An LLM core implementation that simply returns the user input."""

    def warm_up(
        self,
        model_name: str,
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
    ) -> None:
        """No warm-up required for the dummy."""

    def stream_chat(
        self,
        model_name: str,
        messages: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
        think: bool = False,
    ) -> Iterable[dict[str, Any]]:
        """
        Returns exactly one response chunk that mirrors the user input.

        :param model_name: Ignored.
        :param messages: List of messages; mirrors the last user message.
        :param options: Ignored.
        :param keep_alive: Ignored.
        :param think: Ignored — the dummy has nothing to think about.
        :returns: Iterator with exactly one element.
        """
        # Find the last user message
        user_input = ""
        for m in reversed(messages or []):
            if m.get("role") == "user":
                user_input = m.get("content", "") or ""
                break
        response = f"ECHO: {user_input}"
        # Return a dictionary with message.content in Ollama style
        yield {"message": {"content": response}}
