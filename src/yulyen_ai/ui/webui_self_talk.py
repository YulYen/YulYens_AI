"""Ein AI-Dialog in der WebUI: Formular, laufendes Gespräch, Ende.

Die Regeln dieses Wegs:

1. **Es gibt keine Obergrenze** — entschieden von Yul am 2026-12-27. Der Dialog
   endet mit dem Schlusswort, mit „Stop" oder wenn das Modell nicht antwortet.
   Wer hier eine Rundenzahl einbaut, dreht eine Entscheidung um.
2. **Deshalb muss „Stop" sofort wirken** und den Dialog stehen lassen. Der
   Beitrag kommt Token für Token durch `iter_until_stopped`, das auch dann nach
   dem Kill-Switch sieht, wenn noch keines da ist.
   Vorher gab es nur „Neue Unterhaltung", und das warf den Dialog weg.
3. **Start, Beiträge und Ende sind ein einziger Generator.** Der Runner lebt nur
   darin; an der Sitzung hängt allein der Kill-Switch.
4. **Das Formular behält seine Werte**, bei einem Fehler wie bei „Neuer Dialog".

Aufgezeichnet wird nichts (#77).

Hält wie `ChatController` **keinen** Sitzungszustand.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

import gradio as gr

from yulyen_ai.core.stoppable import iter_until_stopped
from yulyen_ai.ui.self_talk import SelfTalkRunner, without_end_token
from yulyen_ai.ui.session import SessionContext
from yulyen_ai.ui.webui_chat import STREAM_FLUSH_INTERVAL_S
from yulyen_ai.ui.webui_format import (
    ChatMessage,
    bot_bubble,
    chat_header,
    readable_reply,
    user_bubble,
)
from yulyen_ai.ui.webui_layout import self_talk_outputs

if TYPE_CHECKING:
    from yulyen_ai.core.factory import AppFactory


def _speaker_bubble(speaker: str, text: str) -> ChatMessage:
    """Ein Beitrag. Beide Personas stehen links, der Name sagt, wer spricht."""
    return bot_bubble(f"**{speaker}**\n{text}")


class SelfTalkController:
    """Der streamende Antwortweg „AI Dialog"."""

    def __init__(self, t: Callable[..., str], factory: AppFactory, texts: Any) -> None:
        self._t = t
        self.factory = factory
        self.texts = texts

    def _form_error(self, persona_a: str, persona_b: str, prompt: str) -> str:
        if not persona_a or not persona_b:
            return self._t("self_talk_persona_required")
        if persona_a == persona_b:
            return self._t("self_talk_persona_distinct_required")
        if not prompt:
            return self._t("terminal_self_talk_initial_prompt_required")
        return ""

    def run(
        self,
        session: SessionContext,
        persona_a: str | None,
        persona_b: str | None,
        start_prompt: str | None,
    ) -> Iterator[tuple]:
        persona_a = (persona_a or "").strip()
        persona_b = (persona_b or "").strip()
        start_prompt = (start_prompt or "").strip()

        error = self._form_error(persona_a, persona_b, start_prompt)
        if error:
            yield self_talk_outputs(
                self_talk_status=gr.update(value=error, visible=True)
            )
            return

        runner = SelfTalkRunner(
            self.factory, self.texts, persona_a, persona_b, start_prompt
        )
        stop = session.arm_stream_stop()
        chat = [user_bubble(start_prompt)]
        yield self_talk_outputs(
            self_talk_status=gr.update(value="", visible=False),
            self_talk_group=gr.update(visible=False),
            chat_group=gr.update(visible=True),
            focus_img=gr.update(value=None, visible=False),
            focus_md=gr.update(
                value=chat_header(
                    f"{persona_a} ↔ {persona_b}", self.texts.get("self_talk_title", "")
                )
            ),
            chatbot=gr.update(value=chat),
            self_talk_stop_btn=gr.update(visible=True),
        )
        try:
            while not runner.finished and not session.stop_requested(stop):
                yield from self._turn(session, stop, runner, chat)
        finally:
            stopped = session.stop_requested(stop)
            session.disarm_stream_stop(stop)

        yield self_talk_outputs(
            chatbot=gr.update(value=chat),
            status_md=gr.update(value=self._ending(runner, stopped), visible=True),
            self_talk_stop_btn=gr.update(visible=False),
            self_talk_again_btn=gr.update(visible=True),
        )

    def _turn(
        self,
        session: SessionContext,
        stop: threading.Event,
        runner: SelfTalkRunner,
        chat: list[ChatMessage],
    ) -> Iterator[tuple]:
        """Ein Beitrag; am Ende hängt er an `chat`, auch als Teilantwort."""
        speaker = runner.speaker
        # Bis zum ersten Token vergehen Sekunden — so lange steht der Name da.
        yield self_talk_outputs(
            chatbot=gr.update(value=[*chat, _speaker_bubble(speaker, "…")])
        )
        reply = ""
        last_flush = 0.0
        tokens = iter_until_stopped(
            runner.stream_turn(), lambda: session.stop_requested(stop)
        )
        try:
            for token in tokens:
                reply += token
                now = time.monotonic()
                shown = readable_reply(self._t, without_end_token(reply))
                if shown and now - last_flush >= STREAM_FLUSH_INTERVAL_S:
                    last_flush = now
                    yield self_talk_outputs(
                        chatbot=gr.update(
                            value=[*chat, _speaker_bubble(speaker, shown)]
                        )
                    )
        finally:
            tokens.close()

        shown = readable_reply(self._t, without_end_token(reply))
        if shown and session.stop_requested(stop):
            shown += self._t("web_stream_stopped_suffix")
        # Leer heißt: nur das Schlusswort, oder angehalten vor dem ersten Token.
        if shown:
            chat.append(_speaker_bubble(speaker, shown))

    def _ending(self, runner: SelfTalkRunner, stopped: bool) -> str:
        if runner.failed:
            return self._t("self_talk_failed")
        if stopped and not runner.finished:
            return self._t("self_talk_stopped")
        return self._t("self_talk_finished")

    @staticmethod
    def stop(session: SessionContext) -> None:
        """Anhalten; den Rest macht der letzte Yield des Generators."""
        session.request_stream_stop()

    @staticmethod
    def show_form() -> tuple:
        """Zurück zum Formular, mit den Werten von eben."""
        return self_talk_outputs(
            self_talk_group=gr.update(visible=True),
            chat_group=gr.update(visible=False),
            chatbot=gr.update(value=[]),
            status_md=gr.update(value="", visible=False),
            self_talk_again_btn=gr.update(visible=False),
        )
