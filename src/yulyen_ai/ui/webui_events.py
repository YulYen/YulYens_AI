"""Die Gradio-Events der WebUI verdrahten (#56).

Reine Verkabelung — hier steht nicht, *was* ein Handler tut, nur welcher Knopf
ihn ruft und welche Komponenten er bedient. Zwischen der Handler-Logik machten
diese Zeilen die Klasse unlesbar; hier stehen sie am Stück und lassen sich als
Ganzes überfliegen.

Der Ort ist auch der ehrliche: `webui_layout.py` **baut** die Oberfläche,
dieses Modul **verbindet** sie, `web_ui.py` beantwortet die Klicks. Drei
Fragen, drei Dateien.

Die teuren Fehler sitzen genau hier — ein Ausgabe-Key, der in
``PERSONA_OUTPUT_KEYS`` fehlt, ein `cancels` auf ein `queue=False`-Event (das
verhindert den App-Start komplett, #35), eine `inputs=`-Liste, die nicht mehr
zur Signatur passt. Das Netz dafür ist `tests/test_web_ui_wiring.py`, und es
prüft **jede** hier gebundene Bindung.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

import gradio as gr

from yulyen_ai.ui.webui_layout import (
    ASK_ALL_OUTPUT_KEYS,
    FOCUS_INPUT_JS,
    HISTORY_OUTPUT_KEYS,
    PERSONA_OUTPUT_KEYS,
    SELF_TALK_OUTPUT_KEYS,
    STREAM_CONTROL_KEYS,
    STREAM_OUTPUT_KEYS,
)

if TYPE_CHECKING:  # pragma: no cover - nur für die Typprüfung
    from yulyen_ai.ui.web_ui import WebUI


def bind_events(
    ui: WebUI,
    components: dict[str, Any],
    persona_info: dict[str, dict[str, Any]],
    input_placeholder: str,
) -> None:
    chatbot = components["chatbot"]
    input_box = components["input_box"]
    send_btn = components["send_btn"]
    history_state = components["history_state"]
    ask_all_results = components["ask_all_results"]
    ask_all_question = components["ask_all_question"]
    ask_all_submit = components["ask_all_submit"]
    ask_all_card_btn = components["ask_all_card_btn"]
    ask_all_moderator_check = components["ask_all_moderator_check"]
    ask_all_outputs = [components[key] for key in ASK_ALL_OUTPUT_KEYS]
    self_talk_card_btn = components["self_talk_card_btn"]
    self_talk_persona_a = components["self_talk_persona_a"]
    self_talk_persona_b = components["self_talk_persona_b"]
    self_talk_prompt = components["self_talk_prompt"]
    self_talk_start_btn = components["self_talk_start_btn"]
    model_dropdown = components["model_dropdown"]
    model_status = components["model_status"]
    briefing_btn = components["briefing_btn"]
    read_aloud_btn = components["read_aloud_btn"]
    tts_audio = components["tts_audio"]
    stop_btn = components["stop_btn"]
    regenerate_btn = components["regenerate_btn"]

    # Same order as the update dicts resolved via _as_persona_outputs()
    persona_outputs = [components[key] for key in PERSONA_OUTPUT_KEYS]

    # Parameter, die aus `inputs=` kommen, stehen bewusst ohne Default da:
    # ein Handler, der stillschweigend auf einen leeren Nutzer zurückfällt,
    # schreibt Gespräche unter der falschen Identität weg.
    user_state = components["user_state"]
    # Persona, Streamer und Kill-Switches dieser Browser-Sitzung (siehe
    # ui/session.py). Steht bewusst als *erster* Input jedes Handlers, der
    # sie braucht — die Reihenfolge hier ist die Parameterreihenfolge dort.
    session_state = components["session_state"]

    # Identität einmal pro Browser-Sitzung einsammeln (#53).
    components["demo"].load(
        fn=ui._on_page_load, inputs=[], outputs=[user_state], queue=False
    )

    # Alles, was eine Seite mit Eingabefeld öffnet, setzt danach den Cursor
    # hinein. `fn=None`: das läuft nur im Browser.
    def then_focus_input(event: Any) -> None:
        event.then(fn=None, js=FOCUS_INPUT_JS)

    portraits = dict(components["persona_portraits"])
    for key, btn in components["persona_buttons"]:
        chosen = gr.on(
            triggers=[btn.click, portraits[key].select],
            fn=partial(
                ui._on_persona_selected,
                key=key,
                persona_info=persona_info,
                input_placeholder=input_placeholder,
            ),
            inputs=[session_state, user_state],
            outputs=persona_outputs,
            queue=False,
        )
        then_focus_input(chosen)

    # Profi-Option: .change feuert nur bei Nutzer-Interaktion, nicht beim
    # Initialwert; bewusst außerhalb der PERSONA_OUTPUT_KEYS gehalten.
    model_dropdown.change(
        fn=ui._on_model_selected,
        inputs=[session_state, model_dropdown, components["conversation_state"]],
        outputs=[model_status, components["orchestra_md"]],
        queue=False,
    )

    # Stream-Steuerung (#35): die Button-Updates reisen in denselben Yields
    # mit (siehe ChatController.with_controls) — ein vorgeschaltetes Event hätte den
    # ersten Token um Sekunden verzögert. Aus demselben Grund hängen auch die
    # Quellen (#32) an denselben Yields.
    stream_buttons = [components[key] for key in STREAM_CONTROL_KEYS]
    stream_outputs = [
        *(components[key] for key in STREAM_OUTPUT_KEYS),
        *stream_buttons,
    ]

    input_submit_evt = input_box.submit(
        fn=ui.chat.respond_streaming_with_controls,
        inputs=[session_state, input_box, chatbot, history_state],
        outputs=stream_outputs,
        queue=True,
    )

    send_click_evt = send_btn.click(
        fn=ui.chat.respond_streaming_with_controls,
        inputs=[session_state, input_box, chatbot, history_state],
        outputs=stream_outputs,
        queue=True,
    )

    # Kein `cancels`: der Kill-Switch beendet den Generator geordnet, damit
    # die Teilantwort im Verlauf bleibt.
    stop_btn.click(
        fn=ui.chat.on_stop_stream,
        inputs=[session_state],
        outputs=[],
        queue=False,
    )

    regenerate_evt = regenerate_btn.click(
        fn=ui.chat.regenerate_with_controls,
        inputs=[session_state, chatbot, history_state],
        outputs=stream_outputs,
        queue=True,
    )

    briefing_evt = briefing_btn.click(
        fn=ui.chat.respond_briefing_with_controls,
        inputs=[session_state, chatbot, history_state],
        outputs=stream_outputs,
        queue=True,
    )

    # queue=True: die Piper-Synthese längerer Antworten dauert Sekunden
    read_aloud_btn.click(
        fn=ui._on_read_aloud,
        inputs=[session_state, history_state],
        outputs=[tts_audio],
        queue=True,
    )

    if ask_all_card_btn is not None:
        then_focus_input(
            ask_all_card_btn.click(
                fn=ui._on_show_ask_all,
                inputs=[session_state],
                outputs=persona_outputs,
                queue=False,
            )
        )

    if components["history_card_btn"] is not None:
        components["history_card_btn"].click(
            fn=ui._on_show_history,
            inputs=[session_state, user_state],
            outputs=persona_outputs,
            queue=False,
        )

    # user_state gehört in *jeden* Verlauf-Handler: die Gesprächs-ID kommt
    # vom Client und wird von Gradio nicht gegen die Auswahlliste geprüft.
    history_view = [components[key] for key in HISTORY_OUTPUT_KEYS]
    # `.input`, nicht `.change`: nach dem Löschen leert ein Handler das Feld,
    # und die Suche danach räumte dessen Meldung gleich wieder ab.
    components["history_search"].input(
        fn=ui._on_history_search,
        inputs=[components["history_search"], user_state],
        outputs=history_view,
    )

    components["history_pick"].input(
        fn=ui._on_history_selected,
        inputs=[components["history_pick"], user_state],
        outputs=history_view,
        queue=False,
    )

    history_opened = components["history_open_btn"].click(
        fn=partial(
            ui._on_history_open,
            persona_info=persona_info,
            input_placeholder=input_placeholder,
        ),
        inputs=[session_state, components["history_pick"], user_state],
        outputs=persona_outputs,
        queue=False,
    )
    then_focus_input(history_opened)

    components["history_export_btn"].click(
        fn=ui._on_history_export,
        inputs=[session_state, components["history_pick"], user_state],
        outputs=[components["history_file"]],
        queue=False,
    )

    # Löschen fragt erst nach. Die Rückfrage gehört zur Auswahl und geht mit ihr
    # (`_history_selection_updates`).
    components["history_delete_btn"].click(
        fn=lambda: gr.update(visible=True),
        outputs=[components["history_confirm_row"]],
        queue=False,
    )
    components["history_confirm_no"].click(
        fn=lambda: gr.update(visible=False),
        outputs=[components["history_confirm_row"]],
        queue=False,
    )
    components["history_confirm_yes"].click(
        fn=ui._on_history_delete,
        inputs=[components["history_pick"], user_state],
        outputs=history_view,
        queue=False,
    )

    components["guest_card_btn"].click(
        fn=ui._on_show_guest,
        inputs=[session_state],
        outputs=persona_outputs,
        queue=False,
    )

    guest_started = components["guest_start_btn"].click(
        fn=partial(
            ui._on_start_guest,
            input_placeholder=input_placeholder,
        ),
        inputs=[
            session_state,
            components["guest_name"],
            components["guest_prompt"],
            components["guest_temperature"],
            user_state,
        ],
        outputs=persona_outputs,
        queue=False,
    )
    then_focus_input(guest_started)

    if self_talk_card_btn is not None:
        self_talk_card_btn.click(
            fn=ui._on_show_self_talk,
            inputs=[session_state],
            outputs=persona_outputs,
            queue=False,
        )

    self_talk_outputs = [components[key] for key in SELF_TALK_OUTPUT_KEYS]
    self_talk_inputs = [
        session_state,
        self_talk_persona_a,
        self_talk_persona_b,
        self_talk_prompt,
    ]
    self_talk_evt = gr.on(
        triggers=[self_talk_start_btn.click, self_talk_prompt.submit],
        fn=ui.self_talk.run,
        inputs=self_talk_inputs,
        outputs=self_talk_outputs,
        queue=True,
        # Sonst zieht Gradio einen pulsierenden Rahmen um die ganze Seite; dass
        # etwas läuft, zeigt schon die Bubble mit dem Namen.
        show_progress="hidden",
        # Gradio lässt je Handler sonst nur einen Lauf zu, für alle Browser
        # zusammen. Ein Dialog ohne Ende sperrte damit jeden anderen aus.
        concurrency_limit=None,
    )
    # Wie im Einzelchat ohne `cancels`: der Generator soll geordnet enden.
    components["self_talk_stop_btn"].click(
        fn=ui.self_talk.stop, inputs=[session_state], outputs=[], queue=False
    )
    components["self_talk_again_btn"].click(
        fn=ui.self_talk.show_form, inputs=[], outputs=self_talk_outputs, queue=False
    )

    ask_all_submit_evt = ask_all_submit.click(
        fn=ui.ask_all.submit,
        inputs=[
            session_state,
            ask_all_question,
            ask_all_results,
            ask_all_moderator_check,
        ],
        outputs=ask_all_outputs,
        queue=True,
    )

    ask_all_question_evt = ask_all_question.submit(
        fn=ui.ask_all.submit,
        inputs=[
            session_state,
            ask_all_question,
            ask_all_results,
            ask_all_moderator_check,
        ],
        outputs=ask_all_outputs,
        queue=True,
    )

    # Wie im Einzelchat ohne `cancels`: die Teilantworten bleiben stehen.
    components["ask_all_stop_btn"].click(
        fn=ui.ask_all.cancel, inputs=[session_state], outputs=[], queue=False
    )

    # Der Weg zurück bricht laufende Streams aktiv ab (#2): das Schließen
    # des Generators löst über GeneratorExit das finally in
    # YulYenStreamingProvider.stream aus, das den LLM-Stream beendet.
    components["back_btn"].click(
        fn=ui._on_reset_to_start,
        inputs=[session_state],
        outputs=persona_outputs,
        queue=False,
        cancels=[
            input_submit_evt,
            send_click_evt,
            self_talk_evt,
            briefing_evt,
            regenerate_evt,
            ask_all_submit_evt,
            ask_all_question_evt,
        ],
    )
