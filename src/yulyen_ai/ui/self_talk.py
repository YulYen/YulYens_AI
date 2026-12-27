from __future__ import annotations

import logging
import re
import time
from collections.abc import Generator

from colorama import Fore, Style

from yulyen_ai.config.personas import get_all_persona_names
from yulyen_ai.config.texts import Texts
from yulyen_ai.core.context_utils import (
    context_near_limit,
    karl_prepare_quick_and_dirty,
)
from yulyen_ai.core.streaming_provider import LLM_ERROR_MESSAGE
from yulyen_ai.ui.persona_chooser import prompt_persona_choice

# Das Wort, mit dem eine Persona den Dialog beendet (siehe Leitplanke in den
# Locales). Es ist ein Signal ans Programm, kein Text für den Leser.
END_TOKEN = "_endegelaende_"
_END_TOKEN_PATTERN = re.compile(r"[_*`]*endegelaende[_*`]*|_ende_\s*$")


def _choose_persona(texts: Texts, prompt_key: str) -> str:
    names = get_all_persona_names()
    persona_name = prompt_persona_choice(names, texts, prompt_key)
    print(texts["terminal_persona_selected"].format(persona_name=persona_name))
    return persona_name


def _prompt_initial(texts: Texts) -> str:
    while True:
        initial = input(texts["terminal_self_talk_initial_prompt"] + " ").strip()
        if initial:
            return initial
        hint = texts.get("terminal_self_talk_initial_prompt_required")
        if hint:
            print(f"{Fore.YELLOW}{hint}{Style.RESET_ALL}")


def _build_self_talk_guardrail(
    texts: Texts, persona_self: str, persona_other: str, task: str
) -> str:
    return texts.format(
        "terminal_self_talk_guardrail",
        persona_self=persona_self,
        persona_other=persona_other,
        task=task,
    )


def is_end_of_self_talk(reply: str) -> bool:
    stripped_reply = (reply or "").strip()
    return "endegelaende" in stripped_reply or stripped_reply.endswith("_ende_")


def without_end_token(reply: str) -> str:
    """Die Antwort ohne das Schlusswort — auch, während es noch ankommt.

    Beim Streamen steht am Ende erst `_en`, dann `_endege`. Ein solcher Anfang
    bleibt ebenfalls weg, sonst blitzte das Wort kurz auf.
    """
    shown = _END_TOKEN_PATTERN.sub("", reply or "")
    start = shown.rfind("_")
    if start >= 0 and END_TOKEN.startswith(shown[start:]):
        shown = shown[:start]
    return shown.rstrip()


class SelfTalkRunner:
    """Zwei Personas im Wechsel. **Ohne Obergrenze**, das ist entschieden.

    Der Dialog geht so lange, wie er braucht: er endet mit dem Schlusswort,
    wenn das Modell nicht antwortet (`failed`) oder wenn der Nutzer anhält.
    """

    def __init__(
        self,
        factory,
        texts: Texts,
        persona_a: str,
        persona_b: str,
        initial_prompt: str,
    ):
        self.persona_a = persona_a
        self.persona_b = persona_b
        self.turn_a = True
        self.turn_index = 1
        self.finished = False
        self.failed = False
        # Self-Talk ist Orchester (#85): beide auf dem gemeinsamen Modell.
        self.streamer_a = factory.get_streamer_for_orchestra(persona_a)
        self.streamer_b = factory.get_streamer_for_orchestra(persona_b)
        # Bewusst ohne Gesprächs-ID (#77): der AI-Dialog ist ein Artefakt, kein
        # Nutzergespräch, und wird nicht in der Ablage aufgezeichnet.

        self.history_a: list[dict[str, str]] = [
            {
                "role": "user",
                "content": _build_self_talk_guardrail(
                    texts, persona_a, persona_b, initial_prompt
                ),
            }
        ]
        self.history_b: list[dict[str, str]] = [
            {
                "role": "user",
                "content": _build_self_talk_guardrail(
                    texts, persona_b, persona_a, initial_prompt
                ),
            }
        ]

    def _current_turn(self):
        if self.turn_a:
            return self.persona_a, self.streamer_a, self.history_a
        return self.persona_b, self.streamer_b, self.history_b

    @property
    def speaker(self) -> str:
        """Wer als Nächstes dran ist."""
        return self.persona_a if self.turn_a else self.persona_b

    @staticmethod
    def _keep_task_in_context(history: list[dict[str, str]], streamer) -> None:
        """Vor dem Kontextlimit kürzen, aber nie den Auftrag.

        Die erste Nachricht trägt Aufgabe und Schlusswort. Ohne diesen Schritt
        wirft das Backend bei einem langen Dialog genau sie als Erste hinaus —
        und zwei Personas ohne Auftrag finden kein Ende mehr.
        """
        options = streamer.persona_options or {}
        if context_near_limit(history, options):
            history[1:] = karl_prepare_quick_and_dirty(
                history[1:], int(options["num_ctx"])
            )

    def stream_turn(self) -> Generator[str, None, None]:
        """Den nächsten Beitrag Token für Token.

        In die Verläufe kommt nur ein **fertiger** Beitrag; wer den Generator
        vorher schließt, bricht ihn ab. `speaker` vorher lesen — danach ist
        schon der andere dran.
        """
        persona_name, streamer, history = self._current_turn()
        heard = history[-1]["content"]
        self._keep_task_in_context(history, streamer)
        reply = ""
        t_start = time.time()
        first_token_time: float | None = None
        chunk_count = 0

        tokens = streamer.stream(messages=history)
        try:
            for token in tokens:
                if first_token_time is None:
                    first_token_time = time.time()
                reply += token
                chunk_count += 1
                yield token
        finally:
            close = getattr(tokens, "close", None)
            if close is not None:
                close()

        if self.turn_a:
            self.history_a.append({"role": "assistant", "content": reply})
            self.history_b.append({"role": "user", "content": reply})
        else:
            self.history_b.append({"role": "assistant", "content": reply})
            self.history_a.append({"role": "user", "content": reply})

        t_end = time.time()
        t_first_ms = (
            None
            if first_token_time is None
            else int((first_token_time - t_start) * 1000)
        )
        logging.info(
            "Self talk stream done for %s: chunks=%d chars=%d t_first_ms=%s t_total_ms=%d",
            persona_name,
            chunk_count,
            len(reply),
            t_first_ms,
            int((t_end - t_start) * 1000),
        )
        if chunk_count == 0:
            logging.warning(
                "Self talk stream for %s produced no output chunks.", persona_name
            )

        # Ohne Obergrenze liefe ein totes Backend sonst im Kreis, so schnell es
        # kann. Der Fehler kann mitten im Beitrag kommen, deshalb `in`. Ein
        # leerer Beitrag ist noch keiner, zwei hintereinander schon.
        both_silent = not reply.strip() and not heard.strip()
        self.failed = LLM_ERROR_MESSAGE in reply or both_silent
        self.finished = self.failed or is_end_of_self_talk(reply)
        if not self.finished:
            self.turn_a = not self.turn_a
            self.turn_index += 1

    def run_turn(self, on_token=None) -> tuple[str, str, bool, int]:
        """Einen Beitrag am Stück — für das Terminal."""
        persona_name = self.speaker
        turn_index = self.turn_index
        reply = ""
        for token in self.stream_turn():
            reply += token
            if on_token is not None:
                on_token(persona_name, token)
        return persona_name, reply, self.finished, turn_index


def run(factory, config, terminal_ui) -> None:
    texts = config.texts
    print(texts["terminal_self_talk_title"])
    persona_a = _choose_persona(texts, "terminal_self_talk_persona_a_prompt")
    persona_b = _choose_persona(texts, "terminal_self_talk_persona_b_prompt")
    initial_prompt = _prompt_initial(texts)

    runner = SelfTalkRunner(factory, texts, persona_a, persona_b, initial_prompt)

    logging.info("Starting self talk between %s and %s", persona_a, persona_b)
    logging.info("Initial prompt length: %d", len(initial_prompt))

    try:
        while True:
            active_persona = runner.speaker
            logging.info(
                "Self talk turn %d: persona=%s history_a=%d history_b=%d",
                runner.turn_index,
                active_persona,
                len(runner.history_a),
                len(runner.history_b),
            )
            print(
                f"{Fore.CYAN}[{active_persona}]{Style.RESET_ALL} ", end="", flush=True
            )
            persona_name, reply, should_stop, turn_index = runner.run_turn(
                on_token=lambda _persona, token: print(token, end="", flush=True)
            )
            print()
            terminal_ui._maybe_create_tts_wav(reply, True, persona_name=persona_name)
            logging.info(
                "Self talk turn %d complete (reply length: %d)", turn_index, len(reply)
            )
            if not reply.strip():
                logging.warning(
                    "Self talk turn %d returned an empty reply.", turn_index
                )
            if should_stop:
                logging.info(
                    "Self talk ended with end token at turn %d (reply suffix).",
                    turn_index,
                )
                break
    except KeyboardInterrupt:
        logging.info("Self talk stopped by user.")
        print()
        print(texts.get("terminal_self_talk_exit", "Stopping AI Dialog."))
