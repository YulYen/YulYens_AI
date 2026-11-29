"""Abstract base class for all LLM cores.

This interface defines the minimal methods an LLM core must provide.
By using this base class, different implementations (e.g. for Ollama or
a dummy used in tests) can be swapped seamlessly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Any


class LLMCore(ABC):
    """Interface for accessing a large language model."""

    @abstractmethod
    def warm_up(
        self,
        model_name: str,
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
    ) -> None:
        """
        Warms up the model so the first token is available faster.

        :param model_name: Name of the model to warm up
        :param options: Generation options (num_ctx, …) — should match real
            requests so the model is loaded with the right KV-cache size
        :param keep_alive: Keep-alive timeout in seconds
        """
        raise NotImplementedError

    @abstractmethod
    def stream_chat(
        self,
        model_name: str,
        messages: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
        think: bool = False,
    ) -> Iterable[dict[str, Any]]:
        """
        Starts a chat in streaming mode.

        :param model_name: Name of the model
        :param messages: List of messages (in the LLM format)
        :param options: Generation options (temperature, top_p, …)
        :param keep_alive: Keep-alive timeout in seconds
        :param think: Let a reasoning model think first (#106). Only a persona
            with ``think: true`` sets it; every other caller keeps ``False``.
            The thinking is discarded — callers read ``message.content`` only.
        :returns: Iterable over the model's response chunks
        """
        raise NotImplementedError
