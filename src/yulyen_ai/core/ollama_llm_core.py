"""Thin wrapper around the Ollama client.

Eine Regel wohnt hier: **kein Modell denkt bei uns** (#78). Qwen 3.x, Gemma 4
und andere Reasoning-Modelle schicken ihre Überlegung in `message.thinking`
voraus; der Streamer liest nur `message.content`. Ohne `think=False` bleibt die
Antwort deshalb lange leer — die Stoppuhr mäße das Nachdenken als Latenz, und
der Judge bekäme es bezahlt, ohne es zu sehen.

`think=False` geht an **jedes** Modell, nicht nur an die, die per
`show().capabilities` „thinking" melden. So war es bis 2026-11-15, und dabei
fiel Googles QAT-Fassung von Gemma 4 durch: Sie meldet die Fähigkeit nicht,
denkt aber trotzdem — 618 Tokens Überlegung für eine Fünf-Wort-Antwort, im
Live-Test zweimal eine leere Antwort. Ollama 0.40.16 nimmt `think=False` bei
allen sieben getesteten Modellen an, auch bei denen ohne die Fähigkeit;
abgewiesen wird nur `think=True`.

**Ausnahme seit #106:** Eine Persona mit `think: true` in `personas_base.yaml`
lässt ihr Modell denken. Nur `stream_chat` reicht den Wunsch durch, und nur der
Persona-Streamer setzt ihn; Warm-up, Karl und Fazit bleiben bei `False`. Das
Denken wird verworfen, nicht angezeigt — der Streamer liest weiter nur
`message.content`, die Denk-Chunks laufen leer durch.
"""

from __future__ import annotations

from typing import Any

from ollama import Client

# LLM‑Interface importieren
from .llm_core import LLMCore


class OllamaLLMCore(LLMCore):
    """Minimal wrapper for the Ollama client."""

    def __init__(self, base_url: str) -> None:
        """
        Initializes the Ollama client.

        :param base_url: URL of the Ollama server (e.g. http://localhost:11434)
        """
        self._client = Client(host=base_url)

    def warm_up(
        self,
        model_name: str,
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
    ) -> None:
        """
        Performs a dummy call to preload the model.

        :param model_name: Name of the model to warm up
        :param options: Generation options (num_ctx, …) so the model loads
            with the same KV-cache size as real requests
        :param keep_alive: Keep-alive timeout in seconds
        """
        self._client.chat(
            model=model_name,
            keep_alive=keep_alive,
            messages=[{"role": "user", "content": "..."}],
            options=options or {},
            # Fest: der Warm-up soll nur laden, nie denken (#106).
            think=False,
        )

    def stream_chat(
        self,
        model_name: str,
        messages: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
        think: bool = False,
    ):
        """
        Starts a streaming chat.

        :param model_name: Name of the model
        :param messages: List of messages (in Ollama format)
        :param options: Generation options (temperature, top_p, …)
        :param keep_alive: Keep-alive timeout
        :param think: Let the model think first (#106); default ``False``
        :returns: Iterator over the response chunks
        """
        return self._client.chat(
            model=model_name,
            keep_alive=keep_alive,
            messages=messages,
            options=options or {},
            stream=True,
            think=bool(think),
        )
