from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

import yulyen_ai.config.models as models
import yulyen_ai.config.personas as personas
from yulyen_ai.auth import AuthProvider, build_auth_provider
from yulyen_ai.config.config_singleton import Config
from yulyen_ai.core.dummy_llm_core import DummyLLMCore
from yulyen_ai.core.llm_core import LLMCore
from yulyen_ai.core.streaming_provider import YulYenStreamingProvider
from yulyen_ai.rss.feeds import RssCache, build_rss_cache
from yulyen_ai.security.tinyguard import BasicGuard, create_guard
from yulyen_ai.storage import ConversationStore, NullStore, build_store
from yulyen_ai.ui.terminal_ui import TerminalUI
from yulyen_ai.ui.web_ui import WebUI
from yulyen_ai.wiki.lookup import WikiLookup
from yulyen_ai.wiki.spacy_keyword_finder import SpacyKeywordFinder, resolve_spacy_model

if TYPE_CHECKING:  # zur Laufzeit bewusst nicht importiert (optionale Abhängigkeit)
    from yulyen_ai.core.ollama_llm_core import OllamaLLMCore

from yulyen_ai.core.utils import (
    LOCAL_USER,
    is_ollama_module_not_found,
    system_prompt_with_date,
    wiki_mode_enabled,
    with_timestamps,
)


class AppFactory:
    """
    Builds core objects based on the global config (singleton).
    SRP: NO starting threads/servers/logging and NO launch() here.
    Lazy creation: objects are created in the getters and cached.
    """

    def __init__(self) -> None:
        self._cfg = Config()
        self._keyword_finder: SpacyKeywordFinder | None = None
        self._wiki_lookup: WikiLookup | None = None
        self._rss_cache: RssCache | None = None
        self._api_provider = None
        self._one_shot_provider = None
        self._ui = None  # TerminalUI or WebUI
        self._store: ConversationStore | None = None
        self._auth: AuthProvider | None = None
        self._warmed_up = False
        # Profi-Wahl des gemeinsamen Modells (#105); None = keine.
        self._model_choice: str | None = None

    # --------- Lazy‑Singleton Getter ---------
    def get_config(self) -> Config:
        return self._cfg

    def get_auth_provider(self) -> AuthProvider:
        """Wer bedient die Web-UI (#53) — ein Provider pro Prozess.

        Hier statt in der ``WebUI``, weil auch die Ablage die Antwort braucht
        (siehe :meth:`get_store`) und ein zweiter Aufbau die Meldungen über
        unbrauchbare Passwörter doppelt ausgeben würde.
        """
        if self._auth is None:
            ui_cfg = getattr(self._cfg, "ui", {}) or {}
            web_cfg = ui_cfg.get("web") if isinstance(ui_cfg, dict) else None
            self._auth = build_auth_provider(web_cfg)
        return self._auth

    def get_store(self) -> ConversationStore:
        """Ablage der Gespräche (#54) — ein Handle pro Prozess."""
        if self._store is None:
            storage_cfg = getattr(self._cfg, "storage", None) or {}
            if self._recording_blocked_without_login(storage_cfg):
                self._store = NullStore()
            else:
                self._store = build_store(storage_cfg)
        return self._store

    def _recording_blocked_without_login(self, storage_cfg: dict) -> bool:
        """Ohne Anmeldung wird nichts aufgezeichnet (#72).

        Der Grund ist nicht das fehlende Passwort, sondern was ohne eines aus
        der Ablage wird: ``DisabledAuth`` gibt *jedem* Besucher die Identität
        ``local``, also tragen alle Gespräche denselben Eigentümer. Die
        Eigentümerprüfung im Verlauf greift dann ins Leere — wer die Seite
        erreicht, liest, öffnet, setzt fort und löscht die Gespräche aller
        anderen. Ein gemeinsamer Topf ist ein legitimer Betriebsmodus, aber
        keiner, in den man ohne eigenes Zutun hineinrutschen soll.

        Bewusst nur für die Web-UI: Terminal und API haben keine Anmeldung,
        die fehlen könnte. Deren Betrieb ändert sich durch diese Regel nicht.
        """
        ui_cfg = getattr(self._cfg, "ui", {}) or {}
        ui_type = ui_cfg.get("type") if isinstance(ui_cfg, dict) else None
        if ui_type != "web":
            return False
        if not storage_cfg.get("enabled", True):
            return False  # ohnehin aus — build_store sagt es selbst
        if self.get_auth_provider().identifies_users:
            return False
        if storage_cfg.get("shared_without_login", False):
            logging.warning(
                "[STORE] storage.shared_without_login ist gesetzt: die Web-UI "
                "zeichnet ohne Anmeldung auf, und *alle* Gespräche gehören dem "
                "Nutzer '%s'. Jeder, der die Seite erreicht, sieht im Verlauf "
                "die Gespräche aller anderen und kann sie fortsetzen und "
                "löschen. Nur bewusst benutzen (Einzelplatz, abgeschottetes "
                "Netz) — sonst ui.web.auth.provider einschalten.",
                LOCAL_USER,
            )
            return False
        logging.warning(
            "[STORE] Keine Anmeldung konfiguriert (ui.web.auth.provider = '%s') "
            "— es werden keine Gespräche aufgezeichnet, der Verlauf bleibt aus. "
            "Grund: ohne Anmeldung sind alle Besucher derselbe Nutzer, ein "
            "Verlauf wäre für jeden Besucher der Verlauf aller. Entweder "
            "ui.web.auth.provider setzen oder — für den Einzelplatz — "
            "storage.shared_without_login: true.",
            self.get_auth_provider().name,
        )
        return True

    def default_model(self) -> str:
        """Das gemeinsame Modell: Orchester, Gast und jede Persona ohne eigenes.

        Die Profi-Wahl, sonst ``default_model:`` des Ensembles, sonst
        ``core.model_name`` — die Regel steht in ``config/models.py`` (#105).
        """
        return self._model_choice or models.shared_model(self._cfg)

    def choose_default_model(self, model_name: str) -> None:
        """Profi-Option der WebUI: das gemeinsame Modell bis zum Neustart wechseln.

        Schlägt das Ensemble-Modell und ``core.model_name`` (#105). Eigene
        Solo-Modelle einzelner Personas bleiben, wie sie sind. Bewusst hier
        und nicht per ``cfg.override``: ``core.model_name`` ist, was der
        Betreiber eingetragen hat — die Wahl im Dropdown ist Laufzeitzustand.
        """
        self._model_choice = (model_name or "").strip() or None

    def solo_model(self, persona_name: str) -> str:
        """Das Modell, mit dem eine Persona **solo** antwortet (#85).

        Ihr eigenes ``model`` aus ``personas_base.yaml``, sonst der Default. Ein
        Name außerhalb des Ensembles (Gast, Self-Talk-Meta) bekommt den Default
        — der Gast hat bewusst kein eigenes Modell. Mit
        ``core.allow_ensemble_models: false`` immer der Default (#105).
        """
        return models.persona_model(self._cfg, persona_name) or self.default_model()

    def persona_thinks(self, persona_name: str) -> bool:
        """Darf das Modell für diese Persona denken (#106)?

        ``think: true`` aus ``personas_base.yaml`` gilt überall, wo die Persona
        spricht — Solo wie Orchester. Ein Name außerhalb des Ensembles (Gast,
        Fazit) denkt nie.
        """
        try:
            return personas.get_think(persona_name)
        except ValueError:
            return False

    def has_soloists(self) -> bool:
        """True, sobald mindestens eine Persona solo ein anderes Modell spielt."""
        default = self.default_model()
        return any(
            self.solo_model(name) != default
            for name in personas.get_all_persona_names()
        )

    def open_conversation(self, persona: str, app: str, user: str = LOCAL_USER) -> str:
        """Neues Gespräch anlegen und seine ID liefern (#54).

        Hier statt in jeder Oberfläche, weil alle vier Kanäle (Web, Terminal,
        API, Mail) dasselbe brauchen — inklusive der Regel, dass ein Fehler beim
        Aufzeichnen nie den Betrieb stoppt.
        """
        try:
            return self.get_store().start(
                user=user or LOCAL_USER,
                persona=persona,
                # Aufgezeichnet wird nur das Solo (#77) — also immer mit dem
                # Modell, das solo antwortet (#85).
                model=self.solo_model(persona),
                app=app,
            )
        except Exception:
            logging.exception("Gespräch konnte nicht angelegt werden")
            return ""

    def get_keyword_finder(self) -> SpacyKeywordFinder | None:
        if self._keyword_finder is None:
            if wiki_mode_enabled(self._cfg.wiki["mode"]):
                variant = resolve_spacy_model(self._cfg)
                try:
                    self._keyword_finder = SpacyKeywordFinder(variant)
                except (OSError, ImportError) as exc:
                    logging.warning(
                        "Could not initialize spaCy keyword finder: %s. "
                        "Disabling wiki features.",
                        exc,
                    )
                    self._keyword_finder = None
            else:
                self._keyword_finder = None
        return self._keyword_finder

    def get_wiki_lookup(self) -> WikiLookup:
        """Die Wiki-Einstellungen als ein Objekt (statt fünf Argumente je Klasse)."""
        if self._wiki_lookup is None:
            self._wiki_lookup = WikiLookup.from_config(
                self._cfg, self.get_keyword_finder()
            )
        return self._wiki_lookup

    def get_rss_cache(self) -> RssCache:
        """Der RSS-Cache — einmal gebaut, von allen Oberflächen geteilt (#73).

        Wie `get_wiki_lookup()`: eine Quelle, ein Objekt. Der Hintergrund-Thread
        startet hier **nicht** von selbst — das tut `launch.py`, damit ein Test
        oder ein `--doctor`-Lauf nie ins Netz greift.
        """
        if self._rss_cache is None:
            self._rss_cache = build_rss_cache(getattr(self._cfg, "rss", None))
        return self._rss_cache

    def warm_up_model(self) -> None:
        """One-time model preload so the first real request hits a warm model.

        Synchronous by design (SRP: no threads here — launch.py wraps this in a
        daemon thread). Never raises: the app must start even if Ollama is down.
        """
        if self._warmed_up:
            return
        self._warmed_up = True

        core_cfg = self._cfg.core
        backend = self._determine_backend(core_cfg)
        if backend == "dummy":
            logging.debug("Warm-up skipped: dummy backend needs no preload.")
            return

        model_name = self.default_model()
        try:
            llm_core = self._create_llm_core(backend, core_cfg.get("ollama_url"))
        except Exception:
            logging.exception("Warm-up skipped: could not create LLM core.")
            return

        # Warm with the largest persona num_ctx so the KV cache fits every
        # persona and Ollama does not reload on the first real request.
        num_ctx_values = []
        for name in personas.get_all_persona_names():
            opts = personas.get_options(name) or {}
            try:
                num_ctx_values.append(int(opts["num_ctx"]))
            except (KeyError, TypeError, ValueError):
                continue
        options: dict[str, Any] = {"num_predict": 1}
        if num_ctx_values:
            options["num_ctx"] = max(num_ctx_values)

        keep_alive = int(core_cfg.get("keep_alive", 600))
        t0 = time.monotonic()
        try:
            llm_core.warm_up(model_name, options=options, keep_alive=keep_alive)
        except Exception:
            logging.exception("Warm-up failed for model %s", model_name)
            return
        logging.info(
            "Warm-up for model %s done (num_ctx=%s, keep_alive=%s) in %d ms",
            model_name,
            options.get("num_ctx"),
            keep_alive,
            (time.monotonic() - t0) * 1000,
        )

    def get_streamer_for_persona(self, persona_name: str) -> YulYenStreamingProvider:
        """Streamer für das **Solo** mit dieser Persona — mit ihrem eigenen Modell.

        Jeder Weg, der genau *eine* Persona fragt (Chat in Web und Terminal,
        API, Mail), ist ein Solo (#85). Wer mehrere Personas zusammenspielen
        lässt, nimmt ``get_streamer_for_orchestra``.
        """
        return self._persona_streamer(persona_name, self.solo_model(persona_name))

    def get_streamer_for_orchestra(self, persona_name: str) -> YulYenStreamingProvider:
        """Streamer für das **Orchester** (Ask-All, Self-Talk): gemeinsames Modell.

        Eigene Modelle bleiben hier bewusst außen vor (#85): vier Personas auf
        vier Modellen hieße Modellwechsel mit Ladezeit zwischen jeder Antwort
        bzw. vier Modelle gleichzeitig im VRAM.
        """
        return self._persona_streamer(persona_name, self.default_model())

    def _persona_streamer(
        self, persona_name: str, model_name: str
    ) -> YulYenStreamingProvider:
        # get_options liefert None, wenn eine Persona keine llm_options hat;
        # der Provider erwartet ein dict und würde sonst beim ersten
        # Kontext-Check über None stolpern (von mypy gefunden, #52).
        return self._build_streamer(
            persona_name,
            system_prompt_with_date(persona_name, self._cfg, model_name),
            personas.get_options(persona_name) or {},
            model_name,
            think=self.persona_thinks(persona_name),
        )

    def get_streamer_for_guest(
        self, name: str, prompt: str, options: dict | None = None
    ) -> YulYenStreamingProvider:
        """Streamer für eine Gast-Persona, die nur in der Sitzung lebt (#28).

        Identisch zum Persona-Pfad, nur ohne Umweg über die Ensemble-YAML —
        Guard, Wiki, Kontext-Management und Gesprächs-Ablage kommen dadurch gratis
        mit, statt für den Gast nachgebaut zu werden.

        Der Gast denkt nie (#106) — und damit auch das Ask-All-Fazit nicht,
        das über diesen Weg läuft: Zusammenfassen ist keine Denkaufgabe, und
        das Fazit käme sonst erst nach dem Nachdenken.
        """
        return self._build_streamer(
            name,
            with_timestamps(prompt, self._cfg),
            dict(options or {}),
            self.default_model(),
        )

    def _build_streamer(
        self,
        persona_name: str,
        persona_prompt: str,
        options: dict,
        model_name: str,
        *,
        think: bool = False,
    ) -> YulYenStreamingProvider:
        core_cfg = self._cfg.core
        log_prefix = self._cfg.logging["conversation_prefix"]
        conv_log_file = (
            f"{log_prefix}_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.json"
        )

        base_url = core_cfg.get("ollama_url")
        backend = self._determine_backend(core_cfg)
        llm_core = self._create_llm_core(backend, base_url)

        logging.debug(
            "Creating streamer for %s with backend '%s', model '%s', think=%s",
            persona_name,
            backend,
            model_name,
            think,
        )

        streamer_base_url = base_url if base_url is not None else ""

        log_cfg = getattr(self._cfg, "logging", {}) or {}
        streamer = YulYenStreamingProvider(
            base_url=streamer_base_url,
            model_name=model_name,
            keep_alive=int(core_cfg.get("keep_alive", 600)),
            persona=persona_name,
            persona_prompt=persona_prompt,
            persona_options=options,
            log_file=conv_log_file,
            llm_core=llm_core,  # inject
            store=self.get_store(),
            jsonl_log=bool(log_cfg.get("conversation_jsonl", False)),
            think=think,
        )

        # Security guard configured via YAML
        sec_cfg = getattr(self._cfg, "security", None)
        guard = self._build_guard(sec_cfg)
        if guard:
            streamer.set_guard(guard)

        # Optional: Straddle-Schutz gegen wahrgenommene Latenz abwägen (#51).
        holdback = (sec_cfg or {}).get("stream_holdback_chars")
        if holdback is not None:
            streamer.set_stream_holdback(holdback)

        return streamer

    def get_llm_core(self) -> LLMCore:
        """Bare LLM core for callers that need raw completions.

        Used by the eval judge (#41), which must not go through a persona
        prompt or the guard. Not cached: the cores are cheap handles and a
        session model override must take effect on the next call.
        """
        core_cfg = self._cfg.core
        backend = self._determine_backend(core_cfg)
        return self._create_llm_core(backend, core_cfg.get("ollama_url"))

    def _determine_backend(self, core_cfg: dict) -> str:
        """Reads the desired LLM backend type from the config."""

        raw_backend = core_cfg.get("backend", "ollama")
        if raw_backend is None:
            return "ollama"

        if isinstance(raw_backend, str):
            backend = raw_backend.strip().lower()
        else:
            backend = str(raw_backend).strip().lower()

        if not backend:
            return "ollama"

        if backend in {"ollama", "dummy"}:
            return backend

        raise ValueError(
            "Unknown value for core.backend: "
            f"{raw_backend!r}. Supported options are 'ollama' and 'dummy'."
        )

    def _create_llm_core(self, backend: str, base_url: str | None) -> LLMCore:
        """Creates the concrete LLM core implementation based on the backend."""

        if backend == "dummy":
            return DummyLLMCore()

        if backend == "ollama":
            if not base_url:
                raise KeyError(
                    "core.ollama_url must be set when core.backend is configured as 'ollama'."
                )

            try:
                ollama_core_cls = self._load_ollama_core_class()
            except ModuleNotFoundError as exc:
                if is_ollama_module_not_found(exc):
                    raise RuntimeError(
                        "The Ollama backend is enabled (core.backend: 'ollama'), "
                        "but the Python package 'ollama' is not installed. "
                        "Install it with 'pip install ollama' or set core.backend to 'dummy'."
                    ) from exc
                raise

            return ollama_core_cls(base_url=base_url)

        raise ValueError(f"Unsupported backend: {backend!r}")

    def _load_ollama_core_class(self) -> type[OllamaLLMCore]:
        """Isolated import to encapsulate the optional dependency cleanly."""

        from yulyen_ai.core.ollama_llm_core import OllamaLLMCore

        return OllamaLLMCore

    def build_guard(self) -> BasicGuard | None:
        """Ein frischer Guard nach der aktuellen Config — oder None.

        Für Aufrufer, die prüfen müssen, ohne einen Streamer zu haben: der
        Broadcast injiziert den Wiki-Kontext *einmal für alle Personas*, bevor
        die Streamer existieren. Bewusst nicht gecacht und bewusst frisch: der
        Wrongdoing-Lock ist Sitzungszustand und darf nicht zwischen Aufrufern
        wandern (dieselbe Regel wie bei ``_build_streamer``).
        """
        return self._build_guard(getattr(self._cfg, "security", None))

    def _build_guard(self, sec_cfg: dict | None) -> BasicGuard | None:
        if not isinstance(sec_cfg, dict):
            return None

        enabled = bool(sec_cfg.get("enabled", True))
        if not enabled:
            return None

        raw_guard_name = sec_cfg.get("guard", "BasicGuard")
        guard_name = (
            "BasicGuard" if raw_guard_name is None else str(raw_guard_name).strip()
        )
        if not guard_name:
            guard_name = "BasicGuard"

        guard_settings = dict(sec_cfg)
        guard_settings["enabled"] = enabled

        try:
            return create_guard(guard_name, guard_settings)
        except ValueError as exc:
            raise ValueError(
                f"Unknown security guard in security.guard: {raw_guard_name!r}"
            ) from exc

    def get_one_shot_provider(self):
        """Builds the shared provider behind /v1, the mail adapter and the MCP server."""
        if self._one_shot_provider is None:
            from yulyen_ai.api.provider import AiApiProvider

            self._one_shot_provider = AiApiProvider(
                wiki=self.get_wiki_lookup(), factory=self
            )
        return self._one_shot_provider

    def get_api_provider(self):
        """Only expose the provider to HTTP (/v1) when enabled in YAML."""
        if not bool(self._cfg.api["enabled"]):
            return None
        if self._api_provider is None:
            self._api_provider = self.get_one_shot_provider()
        return self._api_provider

    def get_ui(self):
        """
        Builds TerminalUI or WebUI—without starting it.
        Important: no default for web_port → access directly from YAML.
        """
        if self._ui is not None:
            return self._ui

        ui_type = self._cfg.ui["type"]  # None | "terminal" | "web"
        if ui_type is None:
            self._ui = None
            return None

        if ui_type == "terminal":
            self._ui = TerminalUI(self, self._cfg, self.get_wiki_lookup())
        elif ui_type == "web":
            web_cfg = self._cfg.ui["web"]
            self._ui = WebUI(
                self,
                self._cfg,
                self.get_wiki_lookup(),
                web_host=web_cfg["host"],
                web_port=int(web_cfg["port"]),
            )
        else:
            raise ValueError(
                f"Unknown UI type: {ui_type!r} (expected 'web' or 'terminal')"
            )

        return self._ui
