from __future__ import annotations

import atexit
import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import gradio as gr
import requests

from yulyen_ai.config.personas import _load_system_prompts, get_all_persona_names
from yulyen_ai.core.system_checks import fetch_model_names
from yulyen_ai.rss.feeds import _rss_cache_of
from yulyen_ai.ui.continuation import GUEST_APP as _GUEST_APP
from yulyen_ai.ui.continuation import continuable_persona
from yulyen_ai.ui.history_access import ConversationHistory
from yulyen_ai.ui.session import SessionContext
from yulyen_ai.ui.webui_ask_all import AskAllController
from yulyen_ai.ui.webui_chat import ChatController
from yulyen_ai.ui.webui_events import bind_events
from yulyen_ai.ui.webui_features import WebFeatures
from yulyen_ai.ui.webui_format import (
    ChatMessage,
    chat_header,
    conversation_markdown,
    messages_to_chat_history,
)
from yulyen_ai.ui.webui_layout import (
    as_persona_outputs,
    build_ui,
    history_outputs,
    theme_restore_js,
)
from yulyen_ai.ui.webui_self_talk import SelfTalkController
from yulyen_ai.ui.webui_style import build_theme
from yulyen_ai.wiki.lookup import (
    WikiLookup,
)

if TYPE_CHECKING:
    from yulyen_ai.config.config_singleton import Config
    from yulyen_ai.core.factory import AppFactory

# Anzeige-Nachricht im `messages`-Format (#61a) — siehe webui_format.
ChatPair = ChatMessage
Message = dict[str, str]

# GUEST_APP und die Fortsetzbarkeits-Regel liegen in ui/continuation.py. Hier nur
# re-exportiert, damit bestehende Importe aus web_ui weiter funktionieren.
GUEST_APP = _GUEST_APP

# Adressen, bei denen nur der eigene Rechner mithört.
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _warn_if_exposed_without_login(host: str, port: int, gradio_auth: Any) -> None:
    """Sagt es laut, wenn die App im Netz hängt und jeder ohne Login reindarf.

    Der Fall entsteht leicht und unbemerkt: ``ui.web.host`` steht auf einer
    Adresse, unter der andere die App erreichen, und ``ui.web.auth`` ist nicht
    (mehr) konfiguriert. Beides ist je für sich harmlos und in der Config
    weit voneinander entfernt — die Kombination ist es nicht.

    Bewusst nur eine Warnung, kein Abbruch: „im LAN ohne Login" ist ein
    legitimer Betriebsmodus für ein Heimnetz. Anders als bei einer
    konfigurierten, aber kaputten Anmeldung — die bricht ab, weil dort jemand
    ausdrücklich Schutz wollte.
    """
    if gradio_auth is not None or str(host).strip() in _LOOPBACK_HOSTS:
        return
    logging.warning(
        "[SICHERHEIT] Die WebUI horcht auf %s:%s — also nicht nur lokal — und "
        "verlangt keine Anmeldung. Jeder im selben Netz kann mitlesen und "
        "schreiben, inklusive Verlauf und gespeicherter Gespräche. Entweder "
        "ui.web.host auf 127.0.0.1 setzen oder ui.web.auth.provider einschalten.",
        host,
        port,
    )


# Auslieferungsdateien (WAV, Markdown) liegen in einem eigenen
# Verzeichnis, das am Prozessende komplett verschwindet. Sie müssen den
# Response überleben, können also nicht sofort nach dem Schreiben weg.
_tmp_dir_lock = threading.Lock()
_tmp_dir: str | None = None


def _delivery_dir(register=atexit.register) -> str:
    """Verzeichnis der Auslieferungsdateien; wird beim Beenden abgeräumt.

    ``register`` ist injizierbar, damit der Test nicht `atexit.register` global
    ersetzen muss — sonst verschwindet still, was in diesem Fenster sonst noch
    registriert.
    """
    global _tmp_dir
    with _tmp_dir_lock:
        if _tmp_dir is None:
            _tmp_dir = tempfile.mkdtemp(prefix="yulyen-webui-")
            register(shutil.rmtree, _tmp_dir, True)
    return _tmp_dir


class WebUI:
    """
    Web chat interface built with Gradio.
    Provides a graphical persona selector (with avatar) and a live chat history in the browser.
    Wiki hints and snippets are handled like the terminal UI (hint only visible, snippet as context).
    Responses from the AI model are streamed token by token and updated directly in the UI.
    """

    def __init__(
        self,
        factory: AppFactory,
        config: Config,
        wiki: WikiLookup,
        web_host: str,
        web_port: int | str,
    ) -> None:
        self.cfg = config
        self.factory = factory
        self.wiki = wiki
        self.web_host = web_host
        self.web_port = int(web_port)
        # Bewusst `Any`: im Betrieb ist das ein `Texts` (MutableMapping *plus*
        # `format()`), in Tests oft ein schlichtes dict. Beides wird hier nur
        # per `.get()` gelesen — nur `SelfTalkRunner` braucht `format()` und
        # bekommt es im Betrieb auch. Eine engere Annotation wäre eine Zusage,
        # die der Konstruktor nicht durchsetzt.
        self.texts: Any = getattr(config, "texts", {}) or {}
        # Einmal auflösen statt später nachbessern: vorher stand hier ein
        # `_t`, das None sein *konnte*, und zwanzig Zeilen weiter ein
        # `if self._t is None: self._t = …`. Für jeden Leser danach blieb der
        # Typ `Callable | None` — jeder der 24 Aufrufe war formal ein Aufruf
        # auf None. Der Fallback gehört an die Stelle, an der der Wert
        # entsteht.
        formatter = getattr(config, "t", None) or getattr(self.texts, "format", None)
        self._t: Callable[..., str] = (
            formatter if callable(formatter) else (lambda key, **kwargs: key)
        )
        # Wer bedient die UI (#53). Default DisabledAuth = kein Login.
        self.auth = factory.get_auth_provider()
        # Welche optionalen Funktionen es überhaupt gibt — eine Frage, eine
        # Stelle (`ui/webui_features.py`). Vorher standen sechs Bools mit sechs
        # verschiedenen Herleitungen nebeneinander, und dass drei davon einen
        # zweiten Schalter haben (installiertes Paket, schreibende Ablage), war
        # nur an handgeschriebenen if-Blöcken zu erkennen.
        self.features = WebFeatures.detect(self.cfg, factory.get_store())
        # Persona, Streamer und Kill-Switches gehören *nicht* hierher: die WebUI
        # ist ein Singleton und bedient alle Browser gleichzeitig. Sie liegen in
        # einem SessionContext pro Sitzung (`ui/session.py`) und werden als
        # gr.State durchgereicht.
        # Schon hier aufgelöst, nicht erst in `launch()`: der Wert wird an den
        # AskAllController weitergereicht, und was weitergereicht wird, kommt
        # beim Bauen herein (siehe docs/entwurf/webui.md).
        self.ask_all_placeholder = str(
            self.texts.get("ask_all_input_placeholder", "Deine Frage an alle …")
        )
        self.rss_cfg = getattr(config, "rss", {}) or {}
        self.tts_cfg = getattr(config, "tts", {}) or {}
        # Die streamenden Antwortwege (#56). Sie halten keinen Sitzungszustand —
        # der reist im SessionContext —, deshalb genügt ein Exemplar. Die
        # RSS-Schalter leitet der Controller aus dem Cache ab, statt sie hier
        # ein zweites Mal zu führen.
        self.chat = ChatController(
            self._t,
            self.cfg,
            wiki,
            _rss_cache_of(factory),
            self.rss_cfg,
            read_aloud=self.features.tts_read_aloud,
        )
        # Der AI-Dialog (ui/webui_self_talk.py), ebenso ohne Sitzungszustand.
        self.self_talk = SelfTalkController(self._t, factory, self.texts)
        # „Frage an alle" (siehe ui/webui_ask_all.py) — ebenfalls ohne
        # Sitzungszustand, deshalb genügt ein Exemplar.
        self.ask_all = AskAllController(
            self._t,
            factory,
            wiki,
            enabled=self.features.broadcast,
            parallel=self.features.broadcast_parallel,
            placeholder=self.ask_all_placeholder,
        )

    def _reset_conversation_state(self) -> list[Message]:
        return []

    def _open_conversation(self, persona_name: str, user: str, app: str = "web") -> str:
        """Neues Gespräch anlegen (#54).

        Die ID gehört ab hier der Oberfläche: sie liegt im `gr.State` und wird
        nach einem Streamer-Neubau erneut gesetzt, statt dass ein zweites
        Gespräch entsteht.
        """
        return self.factory.open_conversation(
            persona_name, app, user or self._fallback_user()
        )

    @staticmethod
    def _delivery_file(session: SessionContext, kind: str, suffix: str) -> Path:
        """Pfad für eine Datei, die diese Sitzung gleich ausliefert.

        Die vorherige Datei derselben Art wird dabei gelöscht: löschte man
        sofort nach dem Schreiben, wäre sie weg, bevor der Browser sie abholt.
        Die Ablage hängt an der Sitzung, damit ein Download in einem Browser
        nicht die Datei eines anderen wegräumt.
        """
        previous = session.tmp_files.get(kind)
        if previous:
            try:
                os.unlink(previous)
            except OSError:
                logging.debug("Temporäre Datei %s war schon weg", previous)
        handle, path = tempfile.mkstemp(suffix=suffix, dir=_delivery_dir())
        os.close(handle)
        session.tmp_files[kind] = path
        return Path(path)

    def _stamp_conversation(
        self, session: SessionContext, conversation_id: str
    ) -> None:
        setter = getattr(session.streamer, "set_conversation", None)
        if callable(setter):
            setter(conversation_id)

    def _stamp_user(self, session: SessionContext, user: str) -> None:
        """Identität an den frischen Streamer geben (#53).

        Sie hängt dadurch am Gespräch in der Ablage — die Grundlage für den
        Verlauf (#25) und später die Suche (#49).
        """
        setter = getattr(session.streamer, "set_user", None)
        if callable(setter):
            setter(user or self._fallback_user())

    def _on_page_load(self, request: gr.Request) -> str:
        """Identität der Browser-Sitzung einmal beim Laden einsammeln (#53).

        Bewusst hier statt `gr.Request` an jedem Handler: die Persona-Buttons
        laufen über `functools.partial`, und ob Gradio dort die Signatur
        durchschaut, ist nichts, worauf man bauen sollte. Ein Wert im
        `gr.State` ist zudem sauber pro Browser-Sitzung.
        """
        identity = self.auth.identity_from_request(request)
        if not identity.is_known:
            logging.debug(
                "Sitzung ohne erkennbare Identität (provider=%s)", self.auth.name
            )
            return self._fallback_user()
        return identity.name

    def _fallback_user(self) -> str:
        """Nutzername, wenn die Session-Identität (noch) nicht vorliegt.

        Ohne Login ist das der lokale Standardnutzer; mit Login wäre ein leerer
        Wert eine Lüge, deshalb "unknown".
        """
        identity = self.auth.identity_from_request(None)
        return identity.name or "unknown"

    def _chat_model(self, persona_name: str, app: str = "web") -> str:
        """Das Modell, mit dem dieses Gespräch zu zweit läuft (#85).

        Eine Ensemble-Persona hat solo ggf. ihr eigenes Modell; der Gast nie —
        auch nicht, wenn er zufällig wie eine Ensemble-Persona heißt. Live
        gelesen, weil die Profi-Option den Default zur Laufzeit wechseln kann.
        """
        if app == GUEST_APP:
            return str(self.factory.default_model())
        return str(self.factory.solo_model(persona_name))

    def _solo_models(self) -> dict[str, str]:
        """Persona-Key → eigenes Modell, nur wo es vom Default abweicht (#85)."""
        default = str(self.factory.default_model())
        result: dict[str, str] = {}
        for name in get_all_persona_names():
            model = str(self.factory.solo_model(name))
            if model and model != default:
                result[name.lower()] = model
        return result

    def _orchestra_hint(self) -> str:
        """Das gemeinsame Modell nennen, wenn es etwas zu unterscheiden gibt.

        Spielen ohnehin alle auf demselben, wäre der Name auf der Startseite
        nur Rauschen (#68); im Chat nennt ihn der Begrüßungssatz.
        """
        if not self._solo_models():
            return self._t("web_orchestra_hint")
        return self._t(
            "web_orchestra_hint_shared_model",
            model_name=str(self.factory.default_model()),
        )

    def _orchestra_markdown(self) -> str:
        """Die Orchester-Überschrift der Startseite — wie in `build_ui`."""
        return (
            f"## {self.texts.get('web_orchestra_title', '')}\n{self._orchestra_hint()}"
        )

    def _persona_thumbnail_path(self, persona_name: str) -> str:
        ensemble = getattr(self.cfg, "ensemble", None)
        if not ensemble:
            raise RuntimeError("No persona ensemble configured for the web UI.")
        return f"ensembles/{ensemble}/static/personas/{persona_name}/thumb.webp"

    def _persona_full_image_path(self, persona_name: str) -> str:
        ensemble = getattr(self.cfg, "ensemble", None)
        if not ensemble:
            raise RuntimeError("No persona ensemble configured for the web UI.")
        return f"ensembles/{ensemble}/static/personas/{persona_name}/full.webp"

    def _reset_updates(self) -> dict:
        """Baseline 'back to start screen' state; handlers override what differs."""
        return {
            "selected_persona_state": gr.update(value=""),
            "grid_group": gr.update(visible=True),
            "chat_group": gr.update(visible=False),
            "focus_img": gr.update(value=None, visible=True),
            "focus_md": gr.update(value=""),
            "chatbot": gr.update(value=[]),
            "input_box": gr.update(value="", visible=False, interactive=False),
            "send_btn": gr.update(visible=False, interactive=False),
            "back_btn": gr.update(visible=False),
            "history_state": self._reset_conversation_state(),
            "ask_all_group": gr.update(visible=False),
            "ask_all_results": gr.update(value="", visible=False),
            "ask_all_question": gr.update(value="", interactive=True),
            "ask_all_submit": gr.update(visible=True, interactive=True),
            "ask_all_stop_btn": gr.update(visible=False),
            "ask_all_status": gr.update(value="", visible=False),
            "self_talk_group": gr.update(visible=False),
            "self_talk_status": gr.update(value="", visible=False),
            "self_talk_persona_a": gr.update(value=None, interactive=True),
            "self_talk_persona_b": gr.update(value=None, interactive=True),
            "self_talk_prompt": gr.update(value="", interactive=True),
            "self_talk_stop_btn": gr.update(visible=False),
            "self_talk_again_btn": gr.update(visible=False),
            "briefing_btn": gr.update(visible=False),
            "read_aloud_btn": gr.update(visible=False),
            "tts_audio": gr.update(value=None, visible=False),
            "stop_btn": gr.update(visible=False),
            "regenerate_btn": gr.update(visible=False, interactive=True),
            "sources_accordion": gr.update(visible=False, open=False),
            "sources_md": gr.update(value=""),
            "ask_all_sources_accordion": gr.update(visible=False, open=False),
            "ask_all_sources_md": gr.update(value=""),
            "status_md": gr.update(value="", visible=False),
            "guest_group": gr.update(visible=False),
            "guest_status": gr.update(value="", visible=False),
            "conversation_state": "",
            "history_group": gr.update(visible=False),
            "history_status": gr.update(value="", visible=False),
            "history_pick": gr.update(choices=[], value=None),
            # Aus demselben Grund wie das Häkchen darunter: eine
            # stehengebliebene Suche zeigte beim nächsten Öffnen eine
            # gefilterte Liste, ohne dass das Feld noch sichtbar wäre.
            "history_search": gr.update(value=""),
            **self._history_selection_updates(),
        }

    def _chat_opened_updates(
        self,
        persona_key: str,
        persona: dict[str, Any],
        input_placeholder: str,
        *,
        conversation_id: str = "",
        messages: list[Message] | None = None,
        app: str = "web",
    ) -> tuple:
        """Ein Gespräch zeigen — frisch gewählt oder aus dem Verlauf geholt.

        Beide Wege gehen hier durch: der Unterschied ist allein, ob schon
        Nachrichten da sind.
        """
        name = str(persona["name"])
        messages = list(messages or [])
        read_aloud, regenerate = self.chat.answer_tool_updates(messages)

        updates = self._reset_updates()
        updates.update(
            selected_persona_state=gr.update(value=persona_key),
            grid_group=gr.update(visible=False),
            chat_group=gr.update(visible=True),
            # Gast-Personas haben kein Portrait: Komponente ausblenden statt
            # einen leeren Bildrahmen zu zeigen (#28).
            focus_img=(
                gr.update(value=None, visible=False)
                if app == GUEST_APP
                else gr.update(value=self._persona_full_image_path(name), visible=True)
            ),
            # Modell live lesen (Profi-Option) — und solo ggf. das eigene (#85).
            focus_md=gr.update(
                value=chat_header(
                    name, persona["description"], self._chat_model(name, app)
                )
            ),
            chatbot=gr.update(value=messages_to_chat_history(messages)),
            input_box=gr.update(
                value="", visible=True, interactive=True, placeholder=input_placeholder
            ),
            send_btn=gr.update(visible=True, interactive=True),
            back_btn=gr.update(visible=True),
            briefing_btn=gr.update(visible=self.chat.briefing_enabled),
            read_aloud_btn=read_aloud,
            regenerate_btn=regenerate,
            history_state=messages,
            # Ohne die ID schriebe eine Fortsetzung ins Leere: SqliteStore.append
            # steigt bei leerer conversation_id sofort aus.
            conversation_state=conversation_id,
        )
        return as_persona_outputs(updates)

    def _reset_ui_updates(self) -> tuple:
        return as_persona_outputs(self._reset_updates())

    def _on_persona_selected(
        self,
        session: SessionContext,
        user: str,
        *,
        key: str = "",
        persona_info: dict[str, dict[str, Any]] | None = None,
        input_placeholder: str = "",
    ) -> tuple:
        persona = (persona_info or {}).get(key)
        if not persona:
            session.clear_persona()
            return self._reset_ui_updates()

        # Den Namen einmal binden und dann *ihn* benutzen, statt ihn über den
        # Sitzungszustand wieder auszulesen, den man gerade geschrieben hat.
        persona_name = str(persona["name"])
        session.bot = persona_name
        session.streamer = self.factory.get_streamer_for_persona(persona_name)
        self._stamp_user(session, user)
        conversation_id = self._open_conversation(persona_name, user)
        self._stamp_conversation(session, conversation_id)
        return self._chat_opened_updates(
            key, persona, input_placeholder, conversation_id=conversation_id
        )

    def _on_reset_to_start(self, session: SessionContext) -> tuple:
        self.ask_all.cancel(session)
        # Zusätzlich zum `cancels` am Reset-Button: das cancels bricht nur den
        # asyncio-Task ab, der Kill-Switch beendet die Arbeit im Backend (#35).
        session.request_stream_stop()
        session.clear_persona()
        return self._reset_ui_updates()

    def _available_models(self, default_model: str) -> list[str]:
        """Installierte Ollama-Modelle für das Profi-Dropdown; Fallback: Default."""
        backend = str(self.cfg.core.get("backend", "ollama")).strip().lower()
        if backend != "ollama":
            return [default_model]
        try:
            names = fetch_model_names(self.cfg.core.get("ollama_url", ""), timeout=2.0)
        except (requests.RequestException, ValueError) as exc:
            logging.warning(
                "Modellliste nicht abrufbar (%s) — Dropdown zeigt nur den Standard.",
                exc,
            )
            return [default_model]
        choices = [n for n in names if n]
        if default_model and default_model not in choices:
            choices.insert(0, default_model)
        return choices or [default_model]

    def _on_model_selected(
        self, session: SessionContext, choice: str | None, conversation_id: str
    ):
        """Override des Default-Modells; config.yaml bleibt unangetastet.

        Liefert (Statuszeile, Orchester-Überschrift): das Orchester spielt auf
        dem Default und nennt es (#85), die Zeile darf also nicht beim alten
        Modell stehen bleiben. Solo-Modelle einzelner Personas bleiben, wie sie
        sind — die Profi-Option wechselt nur den Default, schlägt dabei aber
        auch ``default_model:`` des Ensembles (#105).
        """
        choice = (choice or "").strip()
        if not choice:
            return gr.update(value="", visible=False), gr.update()
        # Über die Factory, nicht per cfg.override (#105): die Wahl schlägt auch
        # das Ensemble-Modell, und core.model_name bleibt, was eingetragen ist.
        self.factory.choose_default_model(choice)
        if session.bot:
            # Laufendes Gespräch: Streamer neu bauen (History lebt im gr.State),
            # damit auch die Cutoff-Zeile im System-Prompt zum Modell passt.
            session.streamer = self.factory.get_streamer_for_persona(session.bot)
            # Der neue Streamer schreibt in dasselbe Gespräch weiter (#54).
            # Über die UI ist dieser Fall derzeit nicht auslösbar — das
            # Modell-Dropdown sitzt unter „Mehr" auf der Startseite und
            # ist während eines Chats nicht sichtbar. Die Verdrahtung steht
            # trotzdem, damit sie nicht fehlt, sobald es das ist.
            self._stamp_conversation(session, conversation_id)
            self._stamp_user(session, "")
        logging.info("Modell per UI gewechselt: %s", choice)
        return (
            gr.update(
                value=self._t("web_model_switched", model_name=choice), visible=True
            ),
            gr.update(value=self._orchestra_markdown()),
        )

    def _on_read_aloud(
        self, session: SessionContext, history_state: list[Message] | None
    ):
        """Liest die letzte Antwort mit der Piper-Stimme der Persona vor."""
        last_reply = next(
            (
                m.get("content", "")
                for m in reversed(history_state or [])
                if m.get("role") == "assistant"
            ),
            "",
        )
        if not session.bot or not last_reply.strip():
            gr.Warning(self._t("tts_no_reply"))
            return gr.update(value=None, visible=False)
        try:
            # Lazy wie im Terminal: piper_tts importiert piper auf Modulebene
            from yulyen_ai.tts.piper_tts import create_wav

            out_wav = self._delivery_file(session, "tts", ".wav")
            create_wav(
                last_reply,
                session.bot,
                voices_dir=Path("voices"),
                out_wav=out_wav,
                tts_cfg=self.tts_cfg,
                language=getattr(self.cfg, "language", "de"),
            )
        except Exception as exc:
            logging.warning("TTS: Vorlesen fehlgeschlagen: %s", exc)
            gr.Warning(self._t("tts_error", reason=str(exc)))
            return gr.update(value=None, visible=False)
        return gr.update(value=str(out_wav), visible=True)

    def _on_show_ask_all(self, session: SessionContext) -> tuple:
        session.clear_persona()
        updates = self._reset_updates()
        updates.update(
            grid_group=gr.update(visible=False),
            ask_all_group=gr.update(visible=True),
            back_btn=gr.update(visible=True),
        )
        return as_persona_outputs(updates)

    # ---------- Verlauf (#25) ----------
    @property
    def _history(self) -> ConversationHistory:
        """Nutzergebundener Zugriff auf die Ablage — siehe ui/history_access."""
        storage_cfg = getattr(self.cfg, "storage", None) or {}
        return ConversationHistory(
            self.factory.get_store,
            limit=storage_cfg.get("history_limit", 50),
            fallback_user=self._fallback_user(),
        )

    def _history_selection_updates(self, preview: str = "") -> dict[str, Any]:
        """Alles, was an *einem* gewählten Gespräch hängt; ohne Vorschau: keins.

        Mit jeder neuen Auswahl geht auch die Rückfrage zum Löschen weg — ein
        „Ja" gilt nur für das Gespräch, nach dem gefragt wurde.
        """
        chosen = bool(preview)
        return {
            "history_preview": gr.update(value=preview, visible=chosen),
            "history_open_btn": gr.update(interactive=chosen),
            "history_export_btn": gr.update(interactive=chosen),
            "history_delete_btn": gr.update(interactive=chosen),
            "history_confirm_row": gr.update(visible=False),
            "history_file": gr.update(value=None, visible=False),
        }

    def _history_view_updates(
        self,
        user: str,
        status: str = "",
        selected: str | None = None,
        preview: str = "",
    ) -> tuple:
        """Die Verlauf-Seite, wahlweise mit Meldung und gewähltem Gespräch."""
        choices = self._history.choices(user)
        status = status or ("" if choices else self._t("history_empty"))
        updates = self._reset_updates()
        updates.update(
            grid_group=gr.update(visible=False),
            back_btn=gr.update(visible=True),
            history_group=gr.update(visible=True),
            history_pick=gr.update(choices=choices, value=selected),
            history_status=gr.update(value=status, visible=bool(status)),
            **self._history_selection_updates(preview),
        )
        return as_persona_outputs(updates)

    def _on_show_history(self, session: SessionContext, user: str) -> tuple:
        session.clear_persona()
        return self._history_view_updates(user)

    def _on_history_search(self, query: str | None, user: str) -> tuple:
        """Schränkt die Auswahlliste auf die Fundstellen ein (#49).

        Leere Eingabe heißt „alles" — kein Sonderfall, sondern die Liste, die
        ohne Suche dastünde. Die Auswahl wird dabei zurückgesetzt: ein noch
        gewähltes Gespräch, das nicht mehr in den Treffern steht, wäre ein
        Zustand, den die Liste nicht mehr zeigt.
        """
        choices = self._history.search_choices(query or "", user)
        return history_outputs(
            history_pick=gr.update(choices=choices, value=None),
            history_status=gr.update(
                value=self._t("history_search_empty"), visible=not choices
            ),
            **self._history_selection_updates(),
        )

    def _on_history_selected(self, conversation_id: str | None, user: str) -> tuple:
        """Vorschau des gewählten Gesprächs; erst jetzt sind die Knöpfe wach."""
        loaded = self._history.load(conversation_id, user)
        if loaded is None:
            return history_outputs(**self._history_selection_updates())
        ref, messages = loaded
        preview = conversation_markdown(ref, messages, self._t)
        return history_outputs(
            history_status=gr.update(value="", visible=False),
            **self._history_selection_updates(preview),
        )

    # Die Regel selbst steht in ui/continuation.py.
    _continuable_persona = staticmethod(continuable_persona)

    def _on_history_open(
        self,
        session: SessionContext,
        conversation_id: str | None,
        user: str,
        persona_info: dict[str, dict[str, Any]] | None = None,
        input_placeholder: str = "",
    ) -> tuple:
        """Gespräch in den Chat holen — fortsetzbar, nicht nur ansehbar."""
        loaded = self._history.load(conversation_id, user)
        if loaded is None:
            return self._history_view_updates(user, self._t("history_not_found"))

        ref, messages = loaded
        persona = self._continuable_persona(ref.persona, ref.app, persona_info)
        if not persona:
            # Gast-Personas leben nur in ihrer Sitzung; ihr Verlauf bleibt
            # lesbar, fortsetzen lässt er sich ohne den Prompt aber nicht.
            return self._history_view_updates(
                user,
                self._t("history_persona_gone", persona=ref.persona),
                selected=ref.id,
                preview=conversation_markdown(ref, messages, self._t),
            )

        persona_name = str(persona["name"])
        session.bot = persona_name
        session.streamer = self.factory.get_streamer_for_persona(persona_name)
        self._stamp_user(session, ref.user)
        self._stamp_conversation(session, ref.id)

        return self._chat_opened_updates(
            ref.persona.lower(),
            persona,
            input_placeholder,
            conversation_id=ref.id,
            messages=messages,
        )

    def _on_history_export(
        self, session: SessionContext, conversation_id: str | None, user: str
    ) -> Any:
        loaded = self._history.load(conversation_id, user)
        if loaded is None:
            return gr.update(value=None, visible=False)
        ref, messages = loaded
        path = self._delivery_file(session, "export", ".md")
        path.write_text(conversation_markdown(ref, messages, self._t), encoding="utf-8")
        return gr.update(value=str(path), visible=True)

    def _on_history_delete(self, conversation_id: str | None, user: str) -> tuple:
        """Löschen ist endgültig — hierher kommt nur das „Ja" der Rückfrage."""
        # Nur eigene Gespräche: das Löschen ist der einzige der vier
        # Verlauf-Wege, der sich nicht rückgängig machen lässt.
        deleted = self._history.delete(conversation_id, user)
        message = "history_deleted" if deleted else "history_not_found"
        return history_outputs(
            history_pick=gr.update(choices=self._history.choices(user), value=None),
            history_search=gr.update(value=""),
            history_status=gr.update(value=self._t(message), visible=True),
            **self._history_selection_updates(),
        )

    def _on_show_guest(self, session: SessionContext) -> tuple:
        """Formular für eine Gast-Persona zeigen (#28)."""
        session.clear_persona()
        updates = self._reset_updates()
        updates.update(
            grid_group=gr.update(visible=False),
            # Rückweg zur Startseite, solange noch kein Gast läuft
            back_btn=gr.update(visible=True),
            guest_group=gr.update(visible=True),
        )
        return as_persona_outputs(updates)

    def _on_start_guest(
        self,
        session: SessionContext,
        name: str | None,
        prompt: str | None,
        temperature: float | None,
        user: str,
        *,
        input_placeholder: str = "",
    ) -> tuple:
        """Gast-Persona anlegen — nur im Sitzungsspeicher, kein YAML.

        Bewusst ohne Persistenz: ein Schreiben nach `ensembles/` müsste die
        Singleton-Kette Config → personas.py → Factory-Cache neu laden. Das ist
        eine eigene Ausbaustufe, kein Beiwerk.
        """
        name = (name or "").strip()
        prompt = (prompt or "").strip()

        if not name or not prompt:
            updates = self._reset_updates()
            updates.update(
                grid_group=gr.update(visible=False),
                back_btn=gr.update(visible=True),
                guest_group=gr.update(visible=True),
                guest_status=gr.update(
                    value=self._t("guest_missing_fields"), visible=True
                ),
            )
            return as_persona_outputs(updates)

        options = {
            "temperature": float(temperature if temperature is not None else 0.7)
        }
        session.bot = name
        session.streamer = self.factory.get_streamer_for_guest(name, prompt, options)
        self._stamp_user(session, user)
        conversation_id = self._open_conversation(name, user, app=GUEST_APP)
        self._stamp_conversation(session, conversation_id)
        logging.info("Gast-Persona '%s' gestartet (nur Sitzung)", name)

        persona = {"name": name, "description": self._t("guest_description")}
        # Als GUEST_APP: kein Bild, und immer das gemeinsame Modell (#85).
        return self._chat_opened_updates(
            name.lower(),
            persona,
            input_placeholder,
            conversation_id=conversation_id,
            app=GUEST_APP,
        )

    def _on_show_self_talk(self, session: SessionContext) -> tuple:
        session.clear_persona()
        updates = self._reset_updates()
        updates.update(
            grid_group=gr.update(visible=False),
            back_btn=gr.update(visible=True),
            self_talk_group=gr.update(visible=True),
        )
        return as_persona_outputs(updates)

    def _start_server(self, demo: gr.Blocks) -> None:
        launch_kwargs: dict[str, Any] = {
            "server_name": self.web_host,
            "server_port": self.web_port,
            # `show_api=False` gibt es in Gradio 6 nicht mehr; `footer_links`
            # hat es ersetzt. Die Absicht bleibt dieselbe: die API-Seite nicht
            # im Fuß anbieten. „gradio" und „settings" bleiben stehen.
            "footer_links": ["gradio", "settings"],
            # Seit Gradio 6 gehört das Lade-Skript hierher, nicht an
            # `gr.Blocks(js=…)` — dort wird es stillschweigend verworfen (#61a).
            "js": getattr(self, "theme_load_js", None),
            # Dasselbe gilt für `theme`: am Blocks-Konstruktor wirkungslos.
            "theme": build_theme(),
        }

        # Anmeldung gilt jetzt unabhängig von `share` (#53): die App horcht per
        # Default auf 0.0.0.0, war im LAN aber ungeschützt, weil das alte
        # share_auth nur beim Share-Link griff.
        gradio_auth = self.auth.gradio_auth()
        if gradio_auth is not None:
            launch_kwargs["auth"] = gradio_auth
        logging.info("WebUI-Anmeldung: provider=%s", self.auth.name)
        _warn_if_exposed_without_login(self.web_host, self.web_port, gradio_auth)

        ui_cfg = getattr(self.cfg, "ui", None)
        if ui_cfg is not None:
            if isinstance(ui_cfg, dict):
                web_cfg = ui_cfg.get("web") or {}
            else:
                web_cfg = getattr(ui_cfg, "web", {}) or {}

            if web_cfg.get("share"):
                if gradio_auth is None:
                    logging.warning(
                        "Gradio share disabled: 'ui.web.share' is on but no login is "
                        "configured — see 'ui.web.auth'."
                    )
                else:
                    launch_kwargs["share"] = True

        demo.launch(**launch_kwargs)

    def launch(self) -> None:
        ui = self.texts
        default_model = str(self.factory.default_model())
        project_title = ui.get("project_name")
        choose_persona_txt = ui.get("web_solo_hint", ui.get("choose_persona"))
        back_label = ui.get("web_back_button", "← Zur Auswahl")
        send_button_label = ui.get("send_button")
        input_placeholder = str(ui.get("input_placeholder", ""))
        input_label = ui.get("input_label", "Nachricht")
        persona_btn_suffix = ui.get("persona_button_suffix")
        ask_all_button_label = ui.get("ask_all_button_label", "Frage an alle")
        ask_all_title = ui.get("ask_all_title", "Frage an alle Personas")
        ask_all_description = ui.get("ask_all_description", "")
        ask_all_input_placeholder = self.ask_all_placeholder
        ask_all_moderator_label = ui.get(
            "ask_all_moderator_label", "Fazit 🎭 dazu (ein zusätzlicher Modelllauf)"
        )
        self_talk_button_label = ui.get("self_talk_button_label", "AI Dialog")
        self_talk_title = ui.get("self_talk_title", "AI Dialog")
        self_talk_description = ui.get(
            "self_talk_description", "Zwei Personas sprechen automatisch."
        )
        self_talk_persona_a_label = ui.get("self_talk_persona_a_label", "Persona A")
        self_talk_persona_b_label = ui.get("self_talk_persona_b_label", "Persona B")
        self_talk_prompt_label = ui.get("self_talk_prompt_label", "Start-Prompt")
        self_talk_start_label = ui.get("self_talk_start_label", "AI Dialog starten")
        self_talk_again_label = ui.get("self_talk_again_label", "Neuer Dialog")
        self_talk_prompt_placeholder = ui.get(
            "self_talk_prompt_placeholder", "Gib den Start-Prompt ein …"
        )
        advanced_label = ui.get("web_advanced_label", "Mehr")
        model_dropdown_label = ui.get("web_model_dropdown_label", "Modell")
        model_hint = ui.get("web_model_hint", "")
        model_choices = self._available_models(default_model)
        briefing_label = ui.get("web_briefing_button", "Briefing 📰")
        read_aloud_label = ui.get("web_read_aloud_button", "Vorlesen 🔊")
        stop_label = ui.get("web_stop_button", "Stop ⏹")
        regenerate_label = ui.get("web_regenerate_button", "Nochmal 🔄")
        sources_label = ui.get("web_sources_label", "Quellen 📚")
        theme_light_label = ui.get("web_theme_light", "☀️ Hell")
        theme_dark_label = ui.get("web_theme_dark", "🌙 Dunkel")
        # Das Lade-Skript des Theme-Umschalters (#69) wandert in Gradio 6 vom
        # Blocks-Konstruktor nach `launch()`. Es hier zu merken hält
        # `build_ui` frei davon und macht es für den Verdrahtungstest greifbar.
        self.theme_load_js = theme_restore_js(theme_light_label, theme_dark_label)
        guest_card_label = ui.get("guest_card_label", "Gast anlegen")
        guest_title = ui.get("guest_title", "Gast-Persona")
        guest_description = ui.get(
            "guest_description", "Eigene Persona, nur für diese Sitzung."
        )
        guest_name_label = ui.get("guest_name_label", "Name")
        guest_prompt_label = ui.get("guest_prompt_label", "System-Prompt")
        guest_prompt_placeholder = ui.get("guest_prompt_placeholder", "Du bist …")
        guest_temperature_label = ui.get("guest_temperature_label", "Temperatur")
        guest_start_label = ui.get("guest_start_label", "Gast starten")
        history_card_label = ui.get("history_card_label", "Verlauf öffnen")
        history_title = ui.get("history_title", "Verlauf")
        history_description = ui.get("history_description", "Frühere Gespräche")
        history_pick_label = ui.get("history_pick_label", "Gespräch")
        history_search_placeholder = ui.get(
            "history_search_placeholder", "In den Gesprächen suchen …"
        )
        history_open_label = ui.get("history_open_label", "Öffnen")
        history_export_label = ui.get("history_export_label", "Als Markdown")
        history_delete_label = ui.get("history_delete_label", "Löschen")
        history_confirm_question = ui.get(
            "history_confirm_question", "Dieses Gespräch endgültig löschen?"
        )
        history_confirm_yes_label = ui.get("history_confirm_yes_label", "Ja, löschen")
        history_confirm_no_label = ui.get("history_confirm_no_label", "Abbrechen")

        persona_info = {p["name"].lower(): p for p in _load_system_prompts()}

        demo, components = build_ui(
            persona_thumbnail_path_fn=self._persona_thumbnail_path,
            persona_info=persona_info,
            broadcast_enabled=self.features.broadcast,
            project_title=project_title,
            choose_persona_txt=choose_persona_txt,
            solo_title=ui.get("web_solo_title", "Solo"),
            solo_models=self._solo_models(),
            solo_model_label=ui.get("web_solo_model_label", "Modell:"),
            orchestra_title=ui.get("web_orchestra_title", "Orchester"),
            orchestra_hint=self._orchestra_hint(),
            persona_btn_suffix=persona_btn_suffix,
            input_placeholder=input_placeholder,
            input_label=input_label,
            back_label=back_label,
            send_button_label=send_button_label,
            ask_all_button_label=ask_all_button_label,
            ask_all_title=ask_all_title,
            ask_all_description=ask_all_description,
            ask_all_input_placeholder=ask_all_input_placeholder,
            ask_all_moderator_label=ask_all_moderator_label,
            self_talk_button_label=self_talk_button_label,
            self_talk_title=self_talk_title,
            self_talk_description=self_talk_description,
            self_talk_persona_a_label=self_talk_persona_a_label,
            self_talk_persona_b_label=self_talk_persona_b_label,
            self_talk_prompt_label=self_talk_prompt_label,
            self_talk_start_label=self_talk_start_label,
            self_talk_again_label=self_talk_again_label,
            self_talk_prompt_placeholder=self_talk_prompt_placeholder,
            advanced_label=advanced_label,
            model_dropdown_label=model_dropdown_label,
            model_hint=model_hint,
            model_choices=model_choices,
            model_value=default_model,
            briefing_label=briefing_label,
            read_aloud_label=read_aloud_label,
            stop_label=stop_label,
            regenerate_label=regenerate_label,
            sources_label=sources_label,
            theme_light_label=theme_light_label,
            theme_dark_label=theme_dark_label,
            guest_card_label=guest_card_label,
            guest_title=guest_title,
            guest_description=guest_description,
            guest_name_label=guest_name_label,
            guest_prompt_label=guest_prompt_label,
            guest_prompt_placeholder=guest_prompt_placeholder,
            guest_temperature_label=guest_temperature_label,
            guest_start_label=guest_start_label,
            history_card_label=history_card_label,
            history_title=history_title,
            history_description=history_description,
            history_pick_label=history_pick_label,
            history_search_placeholder=history_search_placeholder,
            history_open_label=history_open_label,
            history_export_label=history_export_label,
            history_delete_label=history_delete_label,
            history_confirm_question=history_confirm_question,
            history_confirm_yes_label=history_confirm_yes_label,
            history_confirm_no_label=history_confirm_no_label,
            history_enabled=self.features.history,
        )
        # Gradio 4.x requires events to be bound within a Blocks context.
        # Reopening the demo as a context lets us keep the existing structure
        # while still registering the events correctly.
        with demo:
            bind_events(
                self,
                components,
                persona_info,
                input_placeholder,
            )
        self._start_server(demo)
