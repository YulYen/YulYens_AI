import json
from typing import Any

import gradio as gr

from yulyen_ai.ui.session import SessionContext
from yulyen_ai.ui.webui_style import PAGE_CSS

# Theme-Umschalter (#69). Der Wechsel läuft **vollständig im Browser** — genau
# das ist der Fix: die Vorgängerfassung waren zwei `<a href="?__theme=…">`, also
# ein voller Seitenreload. Der bringt einen neuen `session_hash`, und damit ist
# jeder `gr.State` (Persona, Streamer, `conversation_state`, Gast) neu — ein
# kosmetischer Klick warf getippten Text und das laufende Gespräch weg.
#
# Im mitgelieferten Gradio-Bundle ist Dark-Mode nichts weiter als die Klasse
# `dark` am `<body>` (Funktion `Ue` in `assets/Index-*.js`). Die setzen wir
# selbst; der Server erfährt davon nichts und muss es auch nicht.
THEME_STORAGE_KEY = "yulyen-theme"
THEME_TOGGLE_ELEM_ID = "theme-toggle"


def _js_str(value: str) -> str:
    """String -> JS-Literal. `ensure_ascii=False` haelt Emoji lesbar im Skript."""
    return json.dumps(value, ensure_ascii=False)


def _theme_helpers_js(light_label: str, dark_label: str) -> str:
    """Gemeinsamer Rumpf beider Skripte — beide müssen für sich lauffähig sein.

    Der Umschalter darf sich nicht darauf verlassen, dass das Lade-Skript
    vorher lief: sonst wäre ein Klick vor dem Ende des Ladens wirkungslos.
    """
    return f"""
        const KEY = {_js_str(THEME_STORAGE_KEY)};
        // Der Knopf bietet immer den *anderen* Zustand an.
        const OTHER_LABEL = {{
            dark: {_js_str(light_label)},
            light: {_js_str(dark_label)},
        }};
        const current = () =>
            document.body.classList.contains("dark") ? "dark" : "light";
        const apply = (mode) => {{
            const dark = mode === "dark";
            document.body.classList.toggle("dark", dark);
            // Eingebettet hängt Gradio die Klasse ans <gradio-app> statt an
            // den Body; beides zu setzen ist billiger als die Fallunterscheidung.
            const app = document.querySelector("gradio-app");
            if (app) app.classList.toggle("dark", dark);
            const host = document.getElementById({_js_str(THEME_TOGGLE_ELEM_ID)});
            const btn =
                host && (host.tagName === "BUTTON" ? host : host.querySelector("button"));
            if (btn) btn.textContent = OTHER_LABEL[mode];
        }};
        const remember = (mode) => {{
            // Privater Modus wirft hier — die Wahl gilt dann nur für diese Seite.
            try {{ localStorage.setItem(KEY, mode); }} catch (e) {{}}
        }};
        const remembered = () => {{
            try {{
                const stored = localStorage.getItem(KEY);
                return stored === "dark" || stored === "light" ? stored : null;
            }} catch (e) {{ return null; }}
        }};
    """


def theme_restore_js(light_label: str, dark_label: str) -> str:
    """Läuft beim Laden der Seite — seit Gradio 6 über `launch(js=…)`.

    **Bewusst ein reiner Anweisungsblock, keine Pfeilfunktion.** Gradio 5
    erwartete am Blocks-Konstruktor ein `() => {…}` und rief es auf; Gradio 6
    führt den String direkt aus und **ignoriert eine Pfeilfunktion
    stillschweigend** — sie wird ausgewertet, aber nie gerufen. Im Browser
    gemessen: mit Pfeilfunktion lief der Rumpf null Mal, als nackter Block
    einmal. Der Umschalter am Knopf (`theme_toggle_js`) braucht weiterhin die
    Funktionsform, denn dort ist es ein Event-Handler.

    Der `setTimeout` ist kein Zieren: Gradio setzt sein eigenes Theme während
    der Initialisierung. Wer davor schreibt, verliert oder flackert.
    """
    return f"""
        {_theme_helpers_js(light_label, dark_label)}
        setTimeout(function () {{ apply(remembered() || current()); }}, 0);
    """


def theme_toggle_js(light_label: str, dark_label: str) -> str:
    """Läuft beim Klick auf den Umschalter — ohne Serverrunde, ohne Reload."""
    return f"""
        () => {{
            {_theme_helpers_js(light_label, dark_label)}
            const next = current() === "dark" ? "light" : "dark";
            remember(next);
            apply(next);
        }}
    """


# Icons der Funktionskarten (#70). Vorher stand `static/YUL_YEN.png` **zweimal**
# auf der Startseite — als Bild der Karte „Gast anlegen" und der Karte
# „Verlauf". Beide sind Funktionen, keine Personen; dasselbe Porträt zweimal
# neben den vier Persona-Karten liest sich wie zwei weitere Gesprächspartner.
# `ST.png` und `ALL.png` waren nicht dasselbe Bild, aber dieselbe Sorte Fehler:
# gezeichnete Figuren neben gezeichneten Figuren. Die vier Funktionskarten
# tragen jetzt Strich-Icons, die vier Persona-Karten ihre Porträts — der
# Unterschied ist damit auf einen Blick sichtbar (das ist die Diagnose aus #68).
#
# Inline-SVG statt `gr.Image`: skaliert scharf, nimmt über `currentColor` das
# Theme mit (#69) und spart pro Karte eine Gradio-Komponente samt Datei-Endpunkt.
# `aria-hidden`, weil direkt darunter derselbe Sachverhalt als Text steht —
# ein Screenreader soll ihn nicht zweimal vorlesen.
CARD_ICONS = {
    # Zwei Sprechblasen, die einander antworten.
    "self_talk": """
        <rect x="2.75" y="4" width="12.5" height="9" rx="2.5"/>
        <path d="M6.5 13v3.2L10 13"/>
        <rect x="8.75" y="11" width="12.5" height="9" rx="2.5"/>
        <path d="M17.5 20v3.2L14 20"/>
    """,
    # Theatermaske.
    "guest": """
        <path d="M4 3.75h16v7.25a8 8 0 0 1-16 0V3.75z"/>
        <path d="M8.5 9.25h2M13.5 9.25h2"/>
        <path d="M9 13.5c.9 1 2 1.5 3 1.5s2.1-.5 3-1.5"/>
    """,
    # Archivkasten mit Deckel.
    "history": """
        <rect x="2.75" y="3.75" width="18.5" height="4.5" rx="1.25"/>
        <path d="M4.75 8.25v11a1.25 1.25 0 0 0 1.25 1.25h12a1.25 1.25 0 0 0 1.25-1.25v-11"/>
        <path d="M10 12.5h4"/>
    """,
    # Eine Frage, die sich auf mehrere verteilt.
    "ask_all": """
        <rect x="7" y="2.5" width="10" height="7.5" rx="2.25"/>
        <path d="M12 10v3"/>
        <path d="M4.5 17.5v-3a1.5 1.5 0 0 1 1.5-1.5h12a1.5 1.5 0 0 1 1.5 1.5v3"/>
        <path d="M12 13v4.5"/>
        <rect x="2.5" y="17.5" width="4" height="4" rx="1.25"/>
        <rect x="10" y="17.5" width="4" height="4" rx="1.25"/>
        <rect x="17.5" y="17.5" width="4" height="4" rx="1.25"/>
    """,
}


def card_icon_html(name: str) -> str:
    """Das Icon einer Funktionskarte als fertiges Inline-SVG.

    Ein unbekannter Name ist ein Tippfehler und soll hier auffallen, nicht als
    leere Karte im Browser.
    """
    return (
        '<div class="card-icon">'
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" '
        'aria-hidden="true" focusable="false">'
        f"{CARD_ICONS[name]}"
        "</svg>"
        "</div>"
    )


# Ins Eingabefeld springen, sobald eine Seite mit einem offen ist. Nur mit Maus:
# auf dem Handy klappte sonst ungefragt die Tastatur über das halbe Bild.
FOCUS_INPUT_JS = """() => {
    if (!window.matchMedia("(pointer: fine)").matches) return;
    let tries = 20;
    const focus = () => {
        const field = [...document.querySelectorAll(
            ".chat-input-row textarea, .chat-input-row input"
        )].find((el) => el.offsetParent && !el.disabled);
        if (field) field.focus();
        else if (tries-- > 0) setTimeout(focus, 50);
    };
    focus();
}"""


def _compact_card(icon: str, title: str, description: str, label: str) -> gr.Button:
    """Eine flache Karte der Startseite: Icon, Text, Knopf in einer Zeile.

    Gibt den Knopf zurück — er ist das Einzige, was jemand verdrahtet.
    """
    with gr.Group(elem_classes=["persona-card", "compact-card"]):
        gr.HTML(card_icon_html(icon))
        gr.Markdown(
            f"<div class='name'>{title}</div><div class='desc'>{description}</div>"
        )
        return gr.Button(label, variant="secondary")


# Single source of truth for the order of the "switch view" output components.
# Every handler bound to these outputs builds a dict keyed by these names and
# resolves it via as_persona_outputs() — never by positional index.
PERSONA_OUTPUT_KEYS = (
    "selected_persona_state",
    "grid_group",
    "chat_group",
    "focus_img",
    "focus_md",
    "chatbot",
    "input_box",
    "send_btn",
    "back_btn",
    "history_state",
    "ask_all_group",
    "ask_all_results",
    "ask_all_question",
    "ask_all_submit",
    "ask_all_stop_btn",
    "ask_all_status",
    "self_talk_group",
    "self_talk_status",
    "self_talk_persona_a",
    "self_talk_persona_b",
    "self_talk_prompt",
    "self_talk_stop_btn",
    "self_talk_again_btn",
    "briefing_btn",
    "read_aloud_btn",
    "tts_audio",
    "stop_btn",
    "regenerate_btn",
    "sources_accordion",
    "sources_md",
    "ask_all_sources_accordion",
    "ask_all_sources_md",
    "status_md",
    "guest_group",
    "guest_status",
    "conversation_state",
    "history_group",
    "history_status",
    "history_pick",
    "history_search",
    "history_preview",
    "history_open_btn",
    "history_export_btn",
    "history_delete_btn",
    "history_confirm_row",
    "history_file",
)

# Ausgaben jedes streamenden Handlers, in dieser Reihenfolge. Die Quellen (#32)
# reisen bewusst in denselben Yields mit statt als eigenes .then()-Event davor —
# das hätte den ersten Token um Sekunden verzögert (siehe ChatController.with_controls).
STREAM_OUTPUT_KEYS = (
    "input_box",
    "chatbot",
    "history_state",
    "sources_accordion",
    "sources_md",
    "status_md",
)

# Was ChatController.with_controls hinter STREAM_OUTPUT_KEYS anhängt.
STREAM_CONTROL_KEYS = ("send_btn", "stop_btn", "read_aloud_btn", "regenerate_btn")

# Reihenfolge der Ask-All-Ausgaben — dieselbe, die AskAllController.state aufbaut.
ASK_ALL_OUTPUT_KEYS = (
    "ask_all_question",
    "ask_all_status",
    "ask_all_results",
    "ask_all_submit",
    "ask_all_stop_btn",
    "ask_all_sources_accordion",
    "ask_all_sources_md",
)


# Was der AI-Dialog anfasst. In dieser Liste und der nächsten steht kein
# `gr.State` — deshalb darf `_partial_outputs` Ungenanntes mit `gr.update()`
# stehen lassen.
SELF_TALK_OUTPUT_KEYS = (
    "self_talk_status",
    "self_talk_group",
    "chat_group",
    "focus_img",
    "focus_md",
    "chatbot",
    "status_md",
    "self_talk_stop_btn",
    "self_talk_again_btn",
)


# Was sich *innerhalb* der Verlauf-Seite ändert: Suchen, Auswählen, Löschen.
HISTORY_OUTPUT_KEYS = (
    "history_pick",
    "history_search",
    "history_status",
    "history_preview",
    "history_open_btn",
    "history_export_btn",
    "history_delete_btn",
    "history_confirm_row",
    "history_file",
)


def _partial_outputs(keys: tuple[str, ...], updates: dict[str, Any]) -> tuple:
    """Benannte Updates in die Reihenfolge von `keys`; der Rest bleibt, wie er ist."""
    unknown = set(updates) - set(keys)
    if unknown:
        raise KeyError(f"Unknown output keys: {sorted(unknown)}")
    return tuple(updates.get(key, gr.update()) for key in keys)


def self_talk_outputs(**updates: Any) -> tuple:
    return _partial_outputs(SELF_TALK_OUTPUT_KEYS, updates)


def history_outputs(**updates: Any) -> tuple:
    return _partial_outputs(HISTORY_OUTPUT_KEYS, updates)


def as_persona_outputs(updates: dict) -> tuple:
    """Ein benanntes Update-Dict in die Reihenfolge von PERSONA_OUTPUT_KEYS bringen.

    Die Keys stehen hier statt bei den Handlern, weil die Komponenten, die sie
    benennen, hier gebaut werden: ein Key ohne Komponente fällt so beim Lesen
    einer Datei auf statt beim Klicken im Browser.
    """
    unknown = set(updates) - set(PERSONA_OUTPUT_KEYS)
    if unknown:
        raise KeyError(f"Unknown persona-output keys: {sorted(unknown)}")
    return tuple(updates[key] for key in PERSONA_OUTPUT_KEYS)


def build_ui(
    *,
    persona_thumbnail_path_fn,
    persona_info,
    broadcast_enabled,
    project_title,
    choose_persona_txt,
    solo_title,
    solo_models,
    solo_model_label,
    orchestra_title,
    orchestra_hint,
    persona_btn_suffix,
    input_placeholder,
    input_label,
    back_label,
    send_button_label,
    ask_all_button_label,
    ask_all_title,
    ask_all_description,
    ask_all_input_placeholder,
    ask_all_moderator_label,
    self_talk_button_label,
    self_talk_title,
    self_talk_description,
    self_talk_persona_a_label,
    self_talk_persona_b_label,
    self_talk_prompt_label,
    self_talk_start_label,
    self_talk_again_label,
    self_talk_prompt_placeholder,
    advanced_label,
    model_dropdown_label,
    model_hint,
    model_choices,
    model_value,
    briefing_label,
    read_aloud_label,
    stop_label,
    regenerate_label,
    sources_label,
    theme_light_label,
    theme_dark_label,
    guest_card_label,
    guest_title,
    guest_description,
    guest_name_label,
    guest_prompt_label,
    guest_prompt_placeholder,
    guest_temperature_label,
    guest_start_label,
    history_card_label,
    history_title,
    history_description,
    history_pick_label,
    history_search_placeholder,
    history_open_label,
    history_export_label,
    history_delete_label,
    history_confirm_question,
    history_confirm_yes_label,
    history_confirm_no_label,
    history_enabled,
):
    # Kein `js=` mehr am Blocks-Konstruktor: Gradio 6 hat die Parameter nach
    # `launch()` verschoben. Es *warnt* zwar, aber `demo.js` bleibt `None` —
    # das Lade-Skript des Theme-Umschalters (#69) hörte damit still auf zu
    # wirken. Gemeldet hat das nur der Verdrahtungstest; im Browser wäre es
    # als „Theme wird nach dem Neuladen vergessen" aufgefallen, also spät.
    # Das Skript reicht `WebUI._start_server` an `launch()` weiter.
    # `analytics_enabled=False`: sonst startet Gradio einen Versionscheck und
    # eine Analytics-Meldung an Hugging Face — nicht-daemonische Threads, die
    # bei gestörtem Netz auch einen abgebrochenen Start minutenlang festhalten
    # (docs/entwurf/webui.md, „Gradios Telemetrie ist aus").
    with gr.Blocks(title=project_title, analytics_enabled=False) as demo:
        selected_persona_state = gr.Textbox(value="", visible=False)

        gr.HTML(f"<style>{PAGE_CSS}</style>", elem_classes="page-css")
        # Kopfzeile: links der Weg zurück, rechts das Theme. **Ein** Rückweg für
        # alle Unterseiten, immer an derselben Stelle — vorher stand er je nach
        # Seite unter dem Chat, über dem Formular oder neben „Senden".
        #
        # Theme-Umschalter (#69). Der Startwert ist eine Annahme — der Server
        # weiß nicht, was der Browser gerade anzeigt; `theme_restore_js` setzt
        # die Beschriftung beim Laden gerade.
        with gr.Row(elem_classes="top-bar"):
            back_btn = gr.Button(
                back_label, visible=False, size="sm", elem_classes="back-btn"
            )
            theme_toggle_btn = gr.Button(
                theme_dark_label,
                size="sm",
                variant="secondary",
                elem_id=THEME_TOGGLE_ELEM_ID,
            )
        # Bewusst hier gebunden statt in `_bind_events`: es gibt keinen
        # Python-Handler, der gebunden werden könnte. `fn=None` heißt für
        # Gradio "nur das Skript, keine Serverrunde" (`backend_fn: false`) —
        # und genau daran hängt der Fix: kein Request, kein Reload, keine
        # neue Sitzung.
        theme_toggle_btn.click(
            fn=None,
            inputs=None,
            outputs=None,
            js=theme_toggle_js(theme_light_label, theme_dark_label),
        )
        gr.Markdown(f"# {project_title}")

        with gr.Group(visible=True, elem_classes="start-page") as grid_group:
            # Die Startseite beantwortet **eine** Frage: mit wem willst du
            # reden? (#68) Deshalb sind nur die Personas große Karten, das
            # Orchester liegt als flache Zeile darunter, und was man beim ersten
            # Besuch nicht braucht (Gast, Modellwahl), steht zugeklappt unten.
            #
            # Solo und Orchester (#85): solo spielt eine Persona ggf. mit ihrem
            # eigenen Modell, im Orchester alle auf dem gemeinsamen.
            gr.Markdown(f"## {solo_title}\n{choose_persona_txt}")
            with gr.Row(elem_classes=["card-row", "solo-row"], equal_height=True):
                persona_buttons = []
                persona_portraits = []
                for key, p in persona_info.items():
                    with gr.Column(scale=1, min_width=170):
                        with gr.Group(elem_classes="persona-card"):
                            # Gradio macht aus dem Bild einen Knopf; also wählt
                            # er auch, und `alt_text` gibt ihm einen Namen.
                            portrait = gr.Image(
                                persona_thumbnail_path_fn(p["name"]),
                                alt_text=p["name"],
                                show_label=False,
                                container=False,
                                buttons=[],
                                elem_classes="persona-img",
                            )
                            persona_portraits.append((key, portrait))
                            # Das Modell steht nur dort, wo es vom Default
                            # abweicht — sonst wäre es auf jeder Karte Rauschen.
                            solo_model = solo_models.get(key)
                            solo_line = (
                                f"<div class='solo-model'>{solo_model_label}"
                                f" {solo_model}</div>"
                                if solo_model
                                else ""
                            )
                            gr.Markdown(
                                f"<div class='name'>{p['name']}</div>"
                                f"{solo_line}"
                                f"<div class='desc'>{p['description']}</div>"
                            )
                            btn = gr.Button(
                                f"{p['name']}{persona_btn_suffix}",
                                variant="secondary",
                            )
                            persona_buttons.append((key, btn))

            orchestra_md = gr.Markdown(f"## {orchestra_title}\n{orchestra_hint}")
            with gr.Row(elem_classes="card-row", equal_height=True):
                with gr.Column(scale=1, min_width=280):
                    self_talk_card_btn = _compact_card(
                        "self_talk",
                        self_talk_title,
                        self_talk_description,
                        self_talk_button_label,
                    )

                ask_all_card_btn = None
                if broadcast_enabled:
                    with gr.Column(scale=1, min_width=280):
                        ask_all_card_btn = _compact_card(
                            "ask_all",
                            ask_all_title,
                            ask_all_description,
                            ask_all_button_label,
                        )

                # Der Verlauf hält beides, Solo- und Orchester-Gespräche; er
                # steht beim Orchester, damit die Reihe nicht allein bleibt.
                # Ohne Ablage keine Verlauf-Karte (#72) — sie könnte sich nie
                # füllen.
                history_card_btn = None
                if history_enabled:
                    with gr.Column(scale=1, min_width=280):
                        history_card_btn = _compact_card(
                            "history",
                            history_title,
                            history_description,
                            history_card_label,
                        )

            with gr.Accordion(
                advanced_label, open=False, elem_classes="advanced-accordion"
            ):
                # Der Gast ist ein Gespräch zu zweit, spielt aber auf dem
                # gemeinsamen Modell — ein eigenes bekommt er nicht.
                guest_card_btn = _compact_card(
                    "guest", guest_title, guest_description, guest_card_label
                )
                # Profi-Option: Modell nur für diese Sitzung wechseln.
                model_dropdown = gr.Dropdown(
                    choices=model_choices,
                    value=model_value,
                    label=model_dropdown_label,
                    interactive=len(model_choices) > 1,
                )
                gr.Markdown(model_hint, elem_classes="advanced-hint")
                model_status = gr.Markdown("", visible=False)

        # Ab hier die Unterseiten. `gr.Column` statt `gr.Group`: eine Group legt
        # eine graue Fläche unter alles und klebt die Felder aneinander.
        #
        # Die Gesprächsseite, gemeinsam für Einzelchat und AI-Dialog.
        with gr.Column(visible=False) as chat_group:
            # Der Kopf über einem Gespräch: klein, damit die Eingabe ohne Scrollen
            # erreichbar bleibt. Der AI-Dialog benutzt ihn mit, dann ohne Bild.
            with gr.Row(elem_classes="focus-row"):
                focus_img = gr.Image(
                    show_label=False,
                    container=False,
                    buttons=[],
                    elem_classes="portrait",
                )
                focus_md = gr.Markdown("", elem_classes="focus-text")

            # `messages` seit #61a: das Paarformat ist in Gradio 5 deprecated und
            # in 6 ersatzlos weg — den Parameter `type` gibt es dort nicht mehr,
            # er steht hier also nicht. `buttons` ersetzt `show_copy_button`
            # (Gradio 6).
            #
            # Die Höhe rechnet das CSS aus dem Fenster aus. Jede Nachricht steht in
            # ihrer eigenen Bubble: sonst verschmelzen im AI-Dialog zwei Sprecher.
            chatbot = gr.Chatbot(
                show_label=False,
                buttons=["copy"],
                height="var(--chat-height)",
                group_consecutive_messages=False,
                elem_classes="chat",
            )
            # Quellen-Transparenz (#32): zugeklappt direkt unter dem Chat. Zeigt den
            # Text, den das Modell tatsächlich als Kontext bekommen hat — inklusive
            # der Länge, damit ein an wiki.snippet_limit gekürzter Artikel als
            # solcher erkennbar ist.
            with gr.Accordion(
                sources_label, open=False, visible=False, elem_classes="wiki-sources"
            ) as sources_accordion:
                sources_md = gr.Markdown("", elem_classes="wiki-sources-body")
            with gr.Row(elem_classes="chat-tools"):
                briefing_btn = gr.Button(
                    briefing_label, variant="secondary", size="sm", visible=False
                )
                read_aloud_btn = gr.Button(
                    read_aloud_label, variant="secondary", size="sm", visible=False
                )
                # Regenerate steht bei den Sekundär-Aktionen; Stop gehört in die
                # Eingabezeile, weil es den laufenden Stream betrifft (#35).
                regenerate_btn = gr.Button(
                    regenerate_label, variant="secondary", size="sm", visible=False
                )
                # Der AI-Dialog hat keine Eingabezeile, sein Stop steht hier.
                self_talk_stop_btn = gr.Button(
                    stop_label, variant="stop", size="sm", visible=False
                )
                self_talk_again_btn = gr.Button(
                    self_talk_again_label, variant="secondary", size="sm", visible=False
                )
                # Statuszeile (#36): Kontext-Füllstand und Tempo der letzten Antwort.
                status_md = gr.Markdown("", visible=False, elem_classes="chat-status")
            tts_audio = gr.Audio(
                visible=False,
                autoplay=True,
                interactive=False,
                show_label=False,
                buttons=[],
                elem_classes="tts-audio",
            )
            with gr.Row(elem_classes="chat-input-row"):
                # Unsichtbar, aber ein Screenreader sagt sonst nur „Textbox".
                input_box = gr.Textbox(
                    label=input_label,
                    show_label=False,
                    container=False,
                    placeholder=input_placeholder,
                    visible=False,
                    interactive=False,
                    # Darüber scrollt das Feld, statt aus dem Bild zu wachsen.
                    max_lines=5,
                    scale=5,
                )
                send_btn = gr.Button(
                    send_button_label,
                    variant="primary",
                    visible=False,
                    interactive=False,
                    scale=1,
                    min_width=110,
                )
                # Nimmt den Platz von send_btn ein, solange gestreamt wird.
                stop_btn = gr.Button(
                    stop_label,
                    variant="stop",
                    visible=False,
                    scale=1,
                    min_width=110,
                )

        with gr.Column(visible=False) as self_talk_group:
            gr.Markdown(f"## {self_talk_title}\n{self_talk_description}")
            with gr.Row():
                self_talk_persona_a = gr.Dropdown(
                    choices=[p["name"] for p in persona_info.values()],
                    value=None,
                    label=self_talk_persona_a_label,
                    interactive=True,
                )
                self_talk_persona_b = gr.Dropdown(
                    choices=[p["name"] for p in persona_info.values()],
                    value=None,
                    label=self_talk_persona_b_label,
                    interactive=True,
                )
            self_talk_prompt = gr.Textbox(
                label=self_talk_prompt_label,
                placeholder=self_talk_prompt_placeholder,
                interactive=True,
            )
            self_talk_status = gr.Markdown("", visible=False, elem_classes="notice")
            self_talk_start_btn = gr.Button(self_talk_start_label, variant="primary")

        # Gast-Persona (#28): lebt nur in der Sitzung — kein YAML, kein Reload.
        with gr.Column(visible=False) as guest_group:
            gr.Markdown(f"## {guest_title}\n{guest_description}")
            guest_name = gr.Textbox(label=guest_name_label, interactive=True)
            guest_prompt = gr.Textbox(
                label=guest_prompt_label,
                placeholder=guest_prompt_placeholder,
                lines=5,
                interactive=True,
            )
            guest_temperature = gr.Slider(
                minimum=0.0,
                maximum=1.5,
                value=0.7,
                step=0.05,
                label=guest_temperature_label,
                interactive=True,
            )
            guest_status = gr.Markdown("", visible=False, elem_classes="notice")
            guest_start_btn = gr.Button(guest_start_label, variant="primary")

        # Verlauf (#25) auf der Ablage aus #54 — bewusst ein Dropdown statt
        # gr.Dataframe: die Komponente verlor in Gradio 4.44 Updates aus
        # Generatoren und verfälschte mit Mess-Zeilen die Browser-Tests.
        # Unter Gradio 5 ist das **nicht nachgemessen** — der Wechsel stünde
        # ohnehin nur zur Debatte, wenn jemand einen Grund dafür hätte.
        with gr.Column(visible=False) as history_group:
            gr.Markdown(f"## {history_title}\n{history_description}")
            # Suchen ist dasselbe Bedürfnis wie Blättern (#49) — deshalb ein
            # Feld *in* dieser Karte statt einer eigenen. Es schränkt die
            # Auswahl darunter ein; Vorschau, Öffnen, Export und Löschen hängen
            # unverändert am selben Dropdown.
            history_search = gr.Textbox(
                label=history_search_placeholder,
                show_label=False,
                container=False,
                placeholder=history_search_placeholder,
                interactive=True,
            )
            history_pick = gr.Dropdown(
                choices=[], label=history_pick_label, interactive=True
            )
            history_status = gr.Markdown("", visible=False, elem_classes="notice")
            history_preview = gr.Markdown(
                "", visible=False, elem_classes="history-preview"
            )
            # Gesperrt, bis ein Gespräch gewählt ist — sonst liefen alle drei ins
            # Leere und meldeten „Dieses Gespräch gibt es nicht (mehr)".
            with gr.Row(elem_classes="history-actions"):
                history_open_btn = gr.Button(
                    history_open_label, variant="primary", interactive=False
                )
                history_export_btn = gr.Button(history_export_label, interactive=False)
                history_delete_btn = gr.Button(
                    history_delete_label, interactive=False, elem_classes="danger-btn"
                )
            # Löschen ist endgültig, also eine Rückfrage. Sie erscheint erst nach
            # dem Klick und verschwindet mit jeder neuen Auswahl: ein „Ja" gilt
            # nur für das Gespräch, nach dem gefragt wurde.
            with gr.Row(
                visible=False, elem_classes=["notice", "confirm-row"]
            ) as history_confirm_row:
                gr.Markdown(history_confirm_question)
                history_confirm_yes = gr.Button(
                    history_confirm_yes_label, variant="stop", size="sm"
                )
                history_confirm_no = gr.Button(history_confirm_no_label, size="sm")
            history_file = gr.File(visible=False)

        with gr.Column(visible=False) as ask_all_group:
            gr.Markdown(f"## {ask_all_title}\n{ask_all_description}")
            with gr.Row(elem_classes="ask-all-strip"):
                for p in persona_info.values():
                    gr.Image(
                        persona_thumbnail_path_fn(p["name"]),
                        alt_text=p["name"],
                        show_label=False,
                        container=False,
                        buttons=[],
                        elem_classes="portrait",
                    )
            with gr.Row(elem_classes="chat-input-row"):
                ask_all_question = gr.Textbox(
                    label=ask_all_title,
                    show_label=False,
                    container=False,
                    placeholder=ask_all_input_placeholder,
                    interactive=True,
                    scale=5,
                )
                ask_all_submit = gr.Button(
                    send_button_label, variant="primary", scale=1, min_width=110
                )
                # Nimmt den Platz von „Senden" ein, solange die Runde läuft.
                ask_all_stop_btn = gr.Button(
                    stop_label, variant="stop", visible=False, scale=1, min_width=110
                )
            # Opt-in, Default aus: das Fazit (#27) kostet einen vollen
            # Modelllauf am Ende der Runde. Bewusst kein Config-Schalter
            # daneben — ein Häkchen, das man pro Frage setzt, *ist* die
            # Entscheidung; ein zweiter Schalter könnte sie nur verbergen.
            ask_all_moderator_check = gr.Checkbox(
                label=ask_all_moderator_label,
                value=False,
                container=False,
                elem_classes="ask-all-verdict",
            )
            ask_all_status = gr.Markdown("", visible=False, elem_classes="notice")
            # Bewusst Markdown statt gr.Dataframe: die Dataframe-Komponente
            # verlor in Gradio 4.44 Streaming-Updates aus Generatoren
            # (Frontend fror nach den ersten Yields ein). Unter Gradio 5 nicht
            # nachgemessen; Markdown trägt hier ohnehin.
            ask_all_results = gr.Markdown(
                "",
                visible=False,
                elem_classes="ask-all-results",
            )
            # Eigenes Accordion statt des Einzelchat-Accordions (#32a): das
            # sitzt außerhalb dieser Gruppe und stünde hier über dem Block.
            with gr.Accordion(
                sources_label, open=False, visible=False, elem_classes="wiki-sources"
            ) as ask_all_sources_accordion:
                ask_all_sources_md = gr.Markdown("", elem_classes="wiki-sources-body")
        history_state = gr.State([])
        # Identität der Browser-Sitzung, beim Laden gefüllt (#53).
        user_state = gr.State("")
        # Laufendes Gespräch in der Ablage (#54) — überlebt einen
        # Streamer-Neubau, etwa beim Modellwechsel.
        conversation_state = gr.State("")
        # Persona, Streamer und Kill-Switches dieser Browser-Sitzung. Gradio
        # legt pro Sitzung eine eigene Kopie des Default-Werts an, deshalb
        # reicht es, das Objekt als Input durchzureichen und in-place zu
        # ändern — am WebUI-Singleton wären sie für alle Browser dieselben.
        session_state = gr.State(SessionContext())

    components = {
        "demo": demo,
        "selected_persona_state": selected_persona_state,
        "grid_group": grid_group,
        "chat_group": chat_group,
        "focus_img": focus_img,
        "focus_md": focus_md,
        "chatbot": chatbot,
        "input_box": input_box,
        "send_btn": send_btn,
        "back_btn": back_btn,
        "persona_buttons": persona_buttons,
        "persona_portraits": persona_portraits,
        "history_state": history_state,
        "user_state": user_state,
        "conversation_state": conversation_state,
        "session_state": session_state,
        "guest_card_btn": guest_card_btn,
        "guest_group": guest_group,
        "guest_status": guest_status,
        "guest_name": guest_name,
        "guest_prompt": guest_prompt,
        "guest_temperature": guest_temperature,
        "guest_start_btn": guest_start_btn,
        "history_card_btn": history_card_btn,
        "history_group": history_group,
        "history_status": history_status,
        "history_pick": history_pick,
        "history_search": history_search,
        "history_preview": history_preview,
        "history_open_btn": history_open_btn,
        "history_export_btn": history_export_btn,
        "history_delete_btn": history_delete_btn,
        "history_confirm_row": history_confirm_row,
        "history_confirm_yes": history_confirm_yes,
        "history_confirm_no": history_confirm_no,
        "history_file": history_file,
        "ask_all_group": ask_all_group,
        "ask_all_results": ask_all_results,
        "ask_all_question": ask_all_question,
        "ask_all_submit": ask_all_submit,
        "ask_all_stop_btn": ask_all_stop_btn,
        "ask_all_status": ask_all_status,
        "ask_all_moderator_check": ask_all_moderator_check,
        "ask_all_card_btn": ask_all_card_btn,
        "self_talk_card_btn": self_talk_card_btn,
        "self_talk_group": self_talk_group,
        "self_talk_status": self_talk_status,
        "self_talk_persona_a": self_talk_persona_a,
        "self_talk_persona_b": self_talk_persona_b,
        "self_talk_prompt": self_talk_prompt,
        "self_talk_start_btn": self_talk_start_btn,
        "self_talk_stop_btn": self_talk_stop_btn,
        "self_talk_again_btn": self_talk_again_btn,
        "model_dropdown": model_dropdown,
        "model_status": model_status,
        "orchestra_md": orchestra_md,
        "briefing_btn": briefing_btn,
        "read_aloud_btn": read_aloud_btn,
        "tts_audio": tts_audio,
        "stop_btn": stop_btn,
        "regenerate_btn": regenerate_btn,
        "sources_accordion": sources_accordion,
        "sources_md": sources_md,
        "ask_all_sources_accordion": ask_all_sources_accordion,
        "ask_all_sources_md": ask_all_sources_md,
        "status_md": status_md,
        "theme_toggle_btn": theme_toggle_btn,
    }
    return demo, components
