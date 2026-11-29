from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from yulyen_ai.config.config_singleton import Config
from yulyen_ai.config.personas import get_all_persona_names
from yulyen_ai.security.tinyguard import input_refused
from yulyen_ai.wiki.lookup import WikiLookup, inject_wiki_context


class UnknownPersonaError(ValueError):
    """Raised when an unknown persona is requested."""

    pass


class AiApiProvider:
    """Provides AI answers through the API.

    Two shapes: ``answer()`` for a single question (mail adapter, MCP server),
    and ``stream_messages()`` for the OpenAI-compatible endpoints (#37), which
    take a client-supplied history and stream tokens back.
    """

    def __init__(self, *, wiki: WikiLookup, factory: Any) -> None:
        self.wiki = wiki
        self.factory = factory
        self.cfg = factory.get_config() if factory is not None else Config()
        self._known_personas = tuple(get_all_persona_names())
        self._persona_lookup = {name.lower(): name for name in self._known_personas}

    def known_personas(self) -> tuple[str, ...]:
        return self._known_personas

    def resolve_persona(self, persona: str) -> str:
        """Canonical persona name, case-insensitive. Raises on unknown names."""
        persona_key = (persona or "").strip().lower()
        if persona_key not in self._persona_lookup:
            known = ", ".join(self._known_personas)
            raise UnknownPersonaError(
                f"Unknown persona '{(persona or '').strip()}'. "
                f"Available personas: {known}."
            )
        return self._persona_lookup[persona_key]

    def stream_messages(
        self, messages: list[dict[str, Any]], persona: str
    ) -> Iterator[str]:
        """Token stream for a client-supplied history (OpenAI semantics, #37).

        The history is passed through as the client sent it — no Karl, no
        heuristic trimming: an OpenAI client owns its context window. Guard,
        wiki injection and conversation recording come along because they live in
        the streamer, which is the same one the UI uses.
        """
        canonical_persona = self.resolve_persona(persona)
        history = [dict(m) for m in messages or []]

        # Der Streamer wird vorgezogen: er bringt den Guard mit, und der muss
        # den Wiki-Kontext sehen, *bevor* er im Prompt landet.
        streamer = self.factory.get_streamer_for_persona(canonical_persona)

        last_user_index = next(
            (
                i
                for i in range(len(history) - 1, -1, -1)
                if history[i].get("role") == "user"
            ),
            None,
        )
        if last_user_index is not None:
            question = str(history[last_user_index].get("content") or "")
            guard = getattr(streamer, "guard", None)
            # Erst der Guard, dann das Netz — wie in `respond_one_shot` (#64b).
            # Die Absage selbst kommt weiter aus `stream()`.
            contexts = (
                []
                if input_refused(guard, question)
                else self.wiki.snippets(question, canonical_persona, guard)[1]
            )
            if contexts:
                # Wie im UI: die Kontext-System-Messages stehen unmittelbar vor
                # dem User-Turn, auf den sie sich beziehen.
                tail = history[last_user_index:]
                del history[last_user_index:]
                inject_wiki_context(history, contexts, getattr(streamer, "guard", None))
                history.extend(tail)

        streamer.set_conversation(
            self.factory.open_conversation(canonical_persona, "api")
        )
        reply = ""
        for token in streamer.stream(messages=history):
            reply += token
            yield token
        # Erst am Ende aufzeichnen: vorher steht die Antwort nicht fest, und ein
        # abgebrochener Stream soll nicht als vollständiger Turn dastehen (#59).
        streamer.record_conversation(
            [*history, {"role": "assistant", "content": reply}]
        )

    def answer(self, question: str, persona: str, *, app: str = "api") -> str:
        """Handles a question for the given persona and returns the answer as text.

        ``app`` names the channel in the conversation store — the MCP server
        (#39) answers through this same path and records as ``mcp``.
        """

        frage = (question or "").strip()

        if len(frage) == 0:
            return self.cfg.texts["empty_question"]

        canonical_persona = self.resolve_persona(persona)

        streamer = self.factory.get_streamer_for_persona(canonical_persona)
        # Ein Gespräch pro Anfrage (#54): die API kennt keine Sitzung, jede
        # Anfrage steht für sich.
        streamer.set_conversation(
            self.factory.open_conversation(canonical_persona, app)
        )

        return streamer.respond_one_shot(
            frage, persona=canonical_persona, wiki=self.wiki
        ).strip()
