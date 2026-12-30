"""Ein Turn im Persona-Chat: Kontext holen, streamen, aufzeichnen (#56).

Das hier ist der Lebenszyklus einer Antwort — von „Nutzer drückt Senden" bis
„der Gesprächsstand steht in der Ablage". Er liegt in einem eigenen Modul, weil
er eine **Regel** besitzt und nicht bloß Zeilen: an ihm hängen vier Entscheidungen,
die das Projekt teuer erkauft hat und die man beim Umbau leicht umdreht.

1. **Die Button-Updates reisen im selben Yield wie der Text (#35).** Der
   naheliegende Weg — ein kleines Event vor dem Stream, `btn.click(toggle)
   .then(stream)` — kostete gemessen ~3,5 s bis zum ersten Token, weil das
   gequeuete `.then()` erst nach einem vollen Roundtrip startet. `with_controls`
   hängt sie stattdessen an jeden Yield an.

2. **Aufgezeichnet wird erst, wenn der Turn steht (#59).** Nicht in `stream()`,
   denn dort entstehen *Versuche*: „Nochmal 🔄" dreimal gedrückt schrieb drei
   Fragen und drei Antworten in die Ablage, während die Oberfläche eine zeigte,
   und „Stop ⏹" verlor die Antwort ganz. Deshalb genau ein
   `record_conversation` am Ende von `stream_reply` — **auch beim Abbruch**, denn
   die Teilantwort ist das, was der Nutzer behält.

3. **Der Kill-Switch wird über Identität geprüft, nicht über den Wert.** Ein
   neuer Stream ersetzt `session.stream_stop`; ein noch laufender alter
   Generator darf auf den Schalter des neuen nicht reagieren. Deshalb immer
   `session.stop_requested(stop)` und nicht `stop.is_set()` allein.

4. **Hinweis-Bubbles bleiben aus der LLM-History heraus.** Wiki-Hinweis,
   RSS-Hinweis, Kompressionswarnung stehen in derselben Spalte wie eine Antwort,
   sind aber keine: Das Modell soll sie nicht als eigenes Gesagtes lesen, und
   die Ablage spiegelt die History, nicht die Anzeige. Wer eine neue
   Hinweis-Bubble einführt, gibt sie nicht ins Kontextfenster. Dasselbe gilt für
   einen Ausfall des Modells und für „Stop" vor dem ersten Wort: die Frage
   bleibt offen, und „Nochmal" stellt sie erneut.

5. **Jeder Yield vor dem ersten Token endet mit `waiting_bubble()`.** Als
   Anhängsel an die Yields, die es ohnehin gibt — ein eigener direkt dahinter
   käme im selben Moment an, und der Browser verwirft dann einen von beiden.

**Die RSS-Schalter werden abgeleitet, nicht mitgeführt.** Vorher standen
`rss_cache`, `rss_enabled` und `briefing_enabled` als drei Felder nebeneinander,
die von Hand konsistent gehalten werden mussten — ein `rss_enabled = True` neben
einem Cache ohne Feeds war ein Zustand, den der Code widerspruchslos annahm.
Jetzt ist der Cache die einzige Eingabe und die beiden Schalter sind Properties.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

import gradio as gr

from yulyen_ai.config.personas import get_drink
from yulyen_ai.core.context_utils import context_near_limit, shrink_history_for_context
from yulyen_ai.core.stoppable import iter_until_stopped
from yulyen_ai.core.streaming_provider import StreamStats, split_llm_error
from yulyen_ai.rss.feeds import RssCache, inject_rss_context
from yulyen_ai.rss.trigger import feeds_for_question
from yulyen_ai.security.tinyguard import input_refused
from yulyen_ai.ui.session import SessionContext
from yulyen_ai.ui.webui_format import (
    ChatMessage,
    bot_bubble,
    format_status_line,
    format_wiki_sources,
    readable_reply,
    user_bubble,
    waiting_bubble,
)
from yulyen_ai.ui.webui_layout import STREAM_OUTPUT_KEYS
from yulyen_ai.wiki.lookup import WikiLookup, WikiSnippet, inject_wiki_context

if TYPE_CHECKING:
    from yulyen_ai.config.config_singleton import Config

Message = dict[str, str]

# Wie oft gestreamte Updates höchstens an den Browser gehen (Sekunden). Ohne
# Drossel schickt Gradio ein Websocket-Frame pro Token. Der erste Chunk geht
# immer sofort durch (last_flush startet bei 0.0). Zweite Timing-Stellschraube
# neben security.stream_holdback_chars (#51).
STREAM_FLUSH_INTERVAL_S = 0.1


class ChatController:
    """Die streamenden Antwortwege der WebUI: Chat, Briefing, Nochmal.

    Hält **keinen** Sitzungszustand — der liegt im `SessionContext`, der durch
    jeden Aufruf gereicht wird (die WebUI ist ein Singleton für alle Browser).
    Was hier steht, ist für alle Sitzungen gleich.
    """

    def __init__(
        self,
        t: Callable[..., str],
        cfg: Config,
        wiki: WikiLookup,
        rss_cache: RssCache,
        rss_cfg: dict | None = None,
        *,
        read_aloud: bool = False,
    ) -> None:
        self._t = t
        self.cfg = cfg
        self.wiki = wiki
        self.rss_cache = rss_cache
        self.rss_cfg = rss_cfg or {}
        self.read_aloud = read_aloud

    # ---------- Abgeleitete Schalter ----------
    @property
    def rss_enabled(self) -> bool:
        """Die Quelle ist an, sobald Feeds konfiguriert sind."""
        return bool(self.rss_cache.feed_names)

    @property
    def briefing_enabled(self) -> bool:
        """Der Knopf ist eine zweite, getrennte Frage (#73)."""
        return self.rss_enabled and bool(self.rss_cfg.get("show_button", True))

    # ---------- Ablage ----------
    @staticmethod
    def record_conversation(streamer: Any, messages: list[Message] | None) -> None:
        """Den Gesprächsstand in die Ablage spiegeln (#59).

        Nimmt den **Streamer**, nicht die Sitzung: aufgezeichnet wird in das
        Gespräch des Streams, der gerade endet — siehe `stream_reply`.
        """
        recorder = getattr(streamer, "record_conversation", None)
        if callable(recorder):
            recorder(list(messages or []))

    # ---------- Kontext-Kompression ----------
    def handle_context_warning(
        self,
        session: SessionContext,
        llm_history: list[Message],
        chat_history: list[ChatMessage],
    ) -> bool:
        if not context_near_limit(llm_history, session.streamer.persona_options):
            return False

        drink = get_drink(session.bot or "")
        warn = self._t("context_wait_message", persona_name=session.bot, drink=drink)

        chat_history.append(bot_bubble(warn))

        persona_options = getattr(session.streamer, "persona_options", {}) or {}
        llm_history[:] = shrink_history_for_context(
            llm_history,
            self.cfg,
            persona_options,
            llm_core=getattr(session.streamer, "_llm_core", None),
            chat_model_name=getattr(session.streamer, "model_name", ""),
            persona_name=session.bot,
        )
        return True

    # ---------- Statuszeile (#36) ----------
    @staticmethod
    def last_stream_stats(session: SessionContext) -> StreamStats | None:
        """Kennzahlen des Providers — nur, wenn es wirklich welche sind.

        Vor dem ersten Stream ist das Attribut None; Testdoubles setzen es gar
        nicht. Die isinstance-Prüfung hält halbe Werte aus der Anzeige heraus,
        statt sie zu formatieren.
        """
        return ChatController._stats_of(session.streamer)

    @staticmethod
    def _stats_of(streamer: Any) -> StreamStats | None:
        stats = getattr(streamer, "last_stream_stats", None)
        return stats if isinstance(stats, StreamStats) else None

    def status_update(
        self,
        session: SessionContext,
        history: list[Message] | None,
        stats: StreamStats | None,
    ) -> Any:
        line = format_status_line(
            self._t,
            getattr(session.streamer, "persona_options", None),
            history,
            stats,
        )
        return gr.update(value=line, visible=bool(line))

    # ---------- Wiki-Quellen (#32) ----------
    def wiki_source_updates(self, snippets: list[WikiSnippet] | None) -> tuple:
        """Accordion + Markdown; ohne Treffer bleibt das Accordion unsichtbar."""
        markdown = format_wiki_sources(snippets, self._t)
        return gr.update(visible=bool(markdown)), gr.update(value=markdown)

    @staticmethod
    def wiki_sources_unchanged() -> tuple:
        return gr.update(), gr.update()

    # ---------- Der Stream selbst ----------
    def stream_reply(
        self,
        session: SessionContext,
        message_history: list[Message],
        chat_history: list[ChatMessage],
    ) -> Iterator[tuple]:
        # Die Quellen-Slots stehen vor dem Stream schon fest und bleiben hier
        # unangetastet — gr.update() ohne Wert ist ein No-op für die Anzeige.
        keep = self.wiki_sources_unchanged()
        # Statuszeile erst im Schluss-Yield: Tempo und Füllstand stehen vorher
        # nicht fest, und jeder Wert pro Yield kostet Bandbreite (#36).
        status_keep = gr.update()
        # Gedrosselt wie in der Ask-All-Ansicht: nicht jedes Token einzeln über
        # den Socket schicken; last_flush=0.0 lässt den ersten Chunk sofort durch.
        reply = ""
        last_flush = 0.0
        stop = session.arm_stream_stop()
        # Explizites Iterator-Handle, damit der Stream beim Stop deterministisch
        # geschlossen wird (close() löst das finally im Streaming-Provider aus und
        # beendet damit den Ollama-Stream) statt erst irgendwann per GC.
        #
        # Der Streamer wird hier *einmal* gebunden und bis zum Schluss benutzt.
        # Die Sitzung kann währenddessen weiterziehen („Neues Gespräch", andere
        # Persona): bis dieser Generator den Kill-Switch bemerkt, hängt an
        # `session.streamer` womöglich schon der Streamer des *neuen*
        # Gesprächs. Am Ende noch einmal aus der Sitzung gelesen, landeten
        # Frage und Teilantwort im falschen Gespräch.
        streamer = session.streamer
        tokens = iter_until_stopped(
            streamer.stream(messages=message_history),
            lambda: session.stop_requested(stop),
        )
        try:
            for token in tokens:
                reply += token
                now = time.monotonic()
                if now - last_flush >= STREAM_FLUSH_INTERVAL_S:
                    last_flush = now
                    yield (
                        None,
                        chat_history + [bot_bubble(readable_reply(self._t, reply))],
                        message_history,
                        *keep,
                        status_keep,
                    )
        finally:
            tokens.close()
            stopped = session.stop_requested(stop)
            session.disarm_stream_stop(stop)

        # Angehalten vor dem ersten Wort (#113): die Persona hat nichts gesagt.
        unanswered = stopped and not reply.strip()
        if stopped:
            # Teilantwort behalten — sie ist der Grund, warum man abbricht.
            reply = (reply + self._t("web_stream_stopped_suffix")).lstrip()

        # Finalize: add the completed reply to the history
        chat_history.append(bot_bubble(readable_reply(self._t, reply)))
        # Eine Fehlermeldung hat die Persona nicht gesagt: sie steht weder im
        # nächsten Prompt noch in der Ablage. Was vorher kam, zählt als Antwort.
        answer, failure = split_llm_error(reply)
        # Ohne ein Wort bleibt die Frage offen, und „Nochmal" stellt sie erneut.
        if not unanswered and (failure is None or answer):
            message_history.append({"role": "assistant", "content": answer})
        # Jetzt — und nur jetzt — steht der Gesprächsstand fest (#59). Auch beim
        # Abbruch: die Teilantwort ist das, was der Nutzer behält, also gehört
        # sie in die Ablage. Vorher zeichnete `stream()` Versuche auf, weshalb
        # „Nochmal" verdoppelte und „Stop" die Antwort ganz verlor.
        self.record_conversation(streamer, message_history)
        stats = self._stats_of(streamer)
        yield (
            None,
            chat_history,
            message_history,
            *keep,
            self.status_update(session, message_history, stats),
        )

    # ---------- Der normale Turn ----------
    def respond_streaming(
        self,
        session: SessionContext,
        user_input: str,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:

        # Safety check: persona not selected yet → UI should prevent this, but we double-check
        if not session.bot:
            yield (
                "",
                chat_history,
                history_state,
                *self.wiki_sources_unchanged(),
                gr.update(),
            )
            return

        # Eine leere Eingabe ist keine Frage. Enter im leeren Feld schickte
        # sonst einen vollen Modelllauf los und legte ein Gespräch ohne Titel
        # in die Ablage; Ask-All und `answer()` weisen sie ebenfalls ab.
        if not (user_input or "").strip():
            yield (
                "",
                chat_history,
                history_state,
                *self.wiki_sources_unchanged(),
                gr.update(),
            )
            return

        # 1) Maintain a dedicated LLM history without UI hints (and compress if needed)
        llm_history = list(history_state or [])

        # 2) Clear the input field and show the user message in the chat window
        #    Die Quellen der vorigen Antwort gehören nicht zur neuen Frage und
        #    verschwinden deshalb sofort (#32).
        logging.debug("User input received (%d chars)", len(user_input))
        chat_history.append(user_bubble(user_input))
        yield (
            "",
            [*chat_history, waiting_bubble()],
            llm_history,
            *self.wiki_source_updates([]),
            gr.update(),
        )

        # 3) Wiki hint and snippet (top hit)
        #
        # Erst der Guard, dann das Netz (#88): eine Eingabe, die `stream()`
        # gleich ablehnt, löst keinen Abruf aus — sonst stünde im Chat erst
        # „schlägt nach" und dann die Absage, und im Online-Modus ginge der
        # Suchbegriff trotzdem hinaus.
        guard = getattr(session.streamer, "guard", None)
        refused = input_refused(guard, user_input)
        wiki_hints, contexts = (
            ([], []) if refused else self.wiki.snippets(user_input, session.bot, guard)
        )

        # Display the UI hints (do not add them to the LLM context window)
        for wiki_hint in wiki_hints:
            if wiki_hint:
                chat_history.append(bot_bubble(wiki_hint))
        if wiki_hints or contexts:
            yield (
                None,
                [*chat_history, waiting_bubble()],
                llm_history,
                *self.wiki_source_updates(contexts),
                gr.update(),
            )

        # 4) Optional: inject wiki context
        if contexts:
            inject_wiki_context(
                llm_history, contexts, getattr(session.streamer, "guard", None)
            )

        # 4b) Optional: RSS-Meldungen, wenn die Frage danach ist (#73).
        #     Nichts wird hier geholt — der Cache ist schon gefüllt oder eben
        #     nicht; ein Turn wartet nie auf das Netz.
        rss_hint = (
            None
            if refused
            else self._inject_rss_if_asked(session, user_input, llm_history)
        )
        if rss_hint:
            chat_history.append(bot_bubble(rss_hint))
            yield (
                None,
                [*chat_history, waiting_bubble()],
                llm_history,
                *self.wiki_sources_unchanged(),
                gr.update(),
            )

        # 5) Send the user question to the LLM
        user_message = {"role": "user", "content": user_input}
        llm_history.append(user_message)

        # 6) Compress the context if needed and record that in chat history
        if self.handle_context_warning(session, llm_history, chat_history):
            yield (
                None,
                [*chat_history, waiting_bubble()],
                llm_history,
                *self.wiki_sources_unchanged(),
                gr.update(),
            )

        # 7) Stream the answer
        yield from self.stream_reply(session, llm_history, chat_history)

    # ---------- RSS als Quelle (#73) ----------
    def _inject_rss_if_asked(
        self, session: SessionContext, user_input: str, llm_history: list[Message]
    ) -> str | None:
        """Hängt den Meldungs-Block an, wenn die Frage eine Nachrichtenfrage ist.

        Liefert den Hinweis für die Anzeige — oder ``None``, wenn nichts
        injiziert wurde. Der Hinweis ist Beiwerk und landet **nicht** in der
        LLM-History.
        """
        if not self.rss_enabled:
            return None
        names = feeds_for_question(user_input, self.rss_cache.feed_names)
        if not names:
            return None
        items = self.rss_cache.items_for(list(names))
        result = inject_rss_context(
            llm_history,
            items,
            self.rss_cache,
            getattr(session.streamer, "guard", None),
        )
        if not result:
            return None
        return self._rss_hint(session.bot, list(names), result.dropped)

    def _rss_hint(
        self, persona: str | None, names: list[str], dropped: int
    ) -> str | None:
        """„📰 LEAH hat dazu tagesschau gelesen (Stand 14:20)."

        Der Stand gehört sichtbar dazu: der Cache ist bis zu einer Stunde alt,
        und der Nutzer soll das wissen, ohne ins Log zu schauen.
        """
        if not names:
            return None
        stamp = self.rss_cache.filled_at
        hint = self._t(
            "rss_hint",
            persona_name=persona or "",
            feed_names=", ".join(names),
            stand=stamp.strftime("%H:%M") if stamp else "?",
        )
        if dropped:
            hint = f"{hint}\n{self._t('wiki_context_dropped', count=dropped)}"
        return hint

    # ---------- Senden ⇄ Stop (#35) ----------
    def answer_tool_updates(self, history: list[Message] | None) -> tuple:
        """„Vorlesen" und „Nochmal" — nur da, wenn sie etwas tun können.

        „Vorlesen" braucht eine Antwort. „Nochmal" gibt es auch bei einer
        offenen Frage: dann ist das Modell ausgefallen.
        """
        role = history[-1].get("role") if history else None
        return (
            gr.update(
                visible=role == "assistant" and self.read_aloud, interactive=True
            ),
            gr.update(visible=role in ("assistant", "user"), interactive=True),
        )

    @staticmethod
    def streaming_button_updates() -> tuple:
        """Senden → Stop; was sich auf die letzte Antwort bezieht, ruht (#35)."""
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            gr.update(interactive=False),
            gr.update(interactive=False),
        )

    def idle_button_updates(self, history: list[Message] | None) -> tuple:
        """Stop → Senden, dazu die Knöpfe zur eben fertigen Antwort."""
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            *self.answer_tool_updates(history),
        )

    def with_controls(self, generator: Iterator[tuple]) -> Iterator[tuple]:
        """Hängt die Button-Updates an die Yields des Stream-Generators an.

        Bewusst im selben Yield statt als eigene `.then()`-Events davor und
        danach: der Umweg über ein zweites, gequeuetes Event kostete gemessen
        ~3,5 s bis zum ersten Token und hätte damit #17 zunichte gemacht.

        Der Schlusszustand wird als zusätzlicher Yield mit denselben Chat-/
        State-Werten geschickt — `gr.update()` ginge hier nicht, weil ein
        gr.State den Update-Marker als echten Wert übernehmen würde.
        """
        streaming = self.streaming_button_updates()
        unchanged = tuple(gr.update() for _ in streaming)
        settled: tuple = ()
        for item in generator:
            first = not settled
            settled = self._settle(settled, item)
            yield (*item, *(streaming if first else unchanged))
        if settled:
            history = settled[STREAM_OUTPUT_KEYS.index("history_state")]
            yield (*settled, *self.idle_button_updates(history))

    @staticmethod
    def _settle(settled: tuple, item: tuple) -> tuple:
        """Der volle Stand nach `item`: Updates verschmolzen, Werte ersetzt.

        Der Schluss-Yield schickt ihn komplett. Kommt er zu dicht hinter dem
        vorigen an, verschluckt der Browser dessen Update; die Statuszeile und
        die Quellen blieben dann leer. Es sind immer Kopien, denn Gradio nimmt
        beim Ausliefern den `value` aus dem Update heraus.
        """
        before = settled or (None,) * len(item)
        return tuple(
            {**(old or {}), **new} if isinstance(new, dict) else new
            for old, new in zip(before, item, strict=True)
        )

    def respond_streaming_with_controls(
        self,
        session: SessionContext,
        user_input: str,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:
        yield from self.with_controls(
            self.respond_streaming(session, user_input, chat_history, history_state)
        )

    def respond_briefing_with_controls(
        self,
        session: SessionContext,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:
        yield from self.with_controls(
            self.respond_briefing(session, chat_history, history_state)
        )

    def regenerate_with_controls(
        self,
        session: SessionContext,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:
        yield from self.with_controls(
            self.regenerate(session, chat_history, history_state)
        )

    @staticmethod
    def on_stop_stream(session: SessionContext) -> None:
        """Stoppt den laufenden Stream (#35).

        Eigenes Gradio-Event statt `cancels`: nur so läuft der Handler
        garantiert und der Generator kommt geordnet zum Ende — mit Teilantwort
        im Verlauf, statt sie wegzuwerfen. Die Knöpfe stellt dessen letzter
        Yield zurück, nicht dieser Handler: er weiß nicht, ob eine Antwort steht.
        """
        session.request_stream_stop()

    # ---------- Nochmal (#35) ----------
    def regenerate(
        self,
        session: SessionContext,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:
        """Letzte Antwort verwerfen und mit identischem Kontext neu streamen.

        Endet der Verlauf mit einer Frage, ist das Modell ausgefallen: dann gibt
        es nichts zu verwerfen, die Frage geht einfach noch einmal hinaus.

        Varianz kommt allein aus der Temperatur der Persona — es wird nichts am
        Prompt gedreht. Die Quellen bleiben aus demselben Grund stehen: gleicher
        Kontext, gleiche Snippets (#32).
        """
        chat_history = list(chat_history or [])
        llm_history = list(history_state or [])
        keep = self.wiki_sources_unchanged()

        if not session.bot or not session.streamer:
            yield gr.update(), chat_history, llm_history, *keep, gr.update()
            return

        last_role = llm_history[-1].get("role") if llm_history else None
        if last_role not in ("assistant", "user"):
            gr.Warning(self._t("web_regenerate_nothing"))
            yield gr.update(), chat_history, llm_history, *keep, gr.update()
            return

        if last_role == "assistant":
            llm_history.pop()
        # In der Anzeige ist die Antwort die letzte Bot-Zeile; Wiki-/Briefing-Hints
        # sind ebenfalls Bot-Zeilen, stehen aber davor und bleiben stehen.
        if chat_history and chat_history[-1].get("role") == "assistant":
            chat_history.pop()
        waiting = [*chat_history, waiting_bubble()]
        yield gr.update(), waiting, llm_history, *keep, gr.update()

        # gr.update() statt None: ein noch nicht abgeschickter Entwurf im
        # Eingabefeld soll durch das Neuerzeugen nicht verloren gehen.
        for _input_value, updated_chat, updated_state, *rest in self.stream_reply(
            session, llm_history, chat_history
        ):
            yield gr.update(), updated_chat, updated_state, *rest

    # ---------- Briefing (#73) ----------
    def respond_briefing(
        self,
        session: SessionContext,
        chat_history: list[ChatMessage],
        history_state: list[Message] | None,
    ) -> Iterator[tuple]:
        """Wie respond_streaming, nur mit RSS-Feeds statt Wiki als Kontext."""
        keep = self.wiki_sources_unchanged()
        if not session.bot or not self.briefing_enabled:
            yield gr.update(), chat_history, history_state, *keep, gr.update()
            return

        llm_history = list(history_state or [])
        briefing_prompt = self._t("briefing_user_prompt")
        chat_history.append(user_bubble(briefing_prompt))
        # Kein Wiki im Spiel — die Quellen der vorigen Antwort sind hier hinfällig.
        yield (
            gr.update(),
            [*chat_history, waiting_bubble()],
            llm_history,
            *self.wiki_source_updates([]),
            gr.update(),
        )

        # Der Knopf holt nichts mehr selbst — er nimmt denselben Cache wie die
        # automatische Injektion (#73). Damit ist er eine Abkürzung, kein
        # zweiter Code-Pfad, und er wartet nie auf das Netz.
        items = self.rss_cache.items_for(self.rss_cache.feed_names)
        # Reihenfolge wie beim Wiki-Kontext: erst System-Messages, dann User-Turn.
        # Injiziert wird vor dem Hinweis, weil erst die Tür sagt, wie viel sie
        # verworfen hat; `llm_history` wird bis zum Stream von niemandem gelesen.
        result = inject_rss_context(
            llm_history,
            items,
            self.rss_cache,
            getattr(session.streamer, "guard", None),
        )
        hint = self._rss_hint(session.bot, self.rss_cache.feed_names, result.dropped)
        if hint:
            chat_history.append(bot_bubble(hint))
            waiting = [*chat_history, waiting_bubble()]
            yield None, waiting, llm_history, *keep, gr.update()

        if not result:
            chat_history.append(bot_bubble(self._t("briefing_empty")))
            yield None, chat_history, llm_history, *keep, gr.update()
            return

        llm_history.append({"role": "user", "content": briefing_prompt})

        if self.handle_context_warning(session, llm_history, chat_history):
            waiting = [*chat_history, waiting_bubble()]
            yield None, waiting, llm_history, *keep, gr.update()

        yield from self.stream_reply(session, llm_history, chat_history)
