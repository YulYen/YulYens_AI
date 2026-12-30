"""Der AI-Dialog in der WebUI: läuft, solange er braucht, und lässt sich anhalten.

Gefahren wird der **echte** `SelfTalkRunner` mit Streamer-Doubles: was hier
zählt — Stop mitten im Beitrag, Schlusswort, totes Backend — entscheidet sich im
Zusammenspiel von Runner und Controller, nicht in einem von beiden.
"""

import threading
from itertools import count
from unittest.mock import patch

import gradio as gr
import pytest

from tests.doubles import factory_double, streamer_double
from yulyen_ai.config.texts import Texts
from yulyen_ai.core.streaming_provider import LLM_ERROR_MESSAGE
from yulyen_ai.ui.self_talk import SelfTalkRunner, without_end_token
from yulyen_ai.ui.session import SessionContext
from yulyen_ai.ui.webui_layout import SELF_TALK_OUTPUT_KEYS
from yulyen_ai.ui.webui_self_talk import SelfTalkController

TEXTS = Texts("de")


def _controller(replies_a, replies_b):
    """Zwei Personas; ihre Beiträge sind Listen von Tokens."""
    factory = factory_double()
    streamers = []
    for replies in (replies_a, replies_b):
        turns = iter(replies)
        streamer = streamer_double()
        streamer.stream.side_effect = lambda messages, turns=turns: iter(next(turns))
        streamers.append(streamer)
    factory.get_streamer_for_orchestra.side_effect = streamers
    return SelfTalkController(TEXTS.format, factory, TEXTS)


@pytest.fixture(autouse=True)
def _every_token_reaches_the_screen():
    clock = count(1000)
    with patch(
        "yulyen_ai.ui.webui_self_talk.time.monotonic", side_effect=lambda: next(clock)
    ):
        yield


def _named(updates) -> dict:
    return dict(zip(SELF_TALK_OUTPUT_KEYS, updates, strict=True))


def _run(controller, session=None, a="LEAH", b="PETER", prompt="Plant ein Picknick"):
    generator = controller.run(session or SessionContext(), a, b, prompt)
    return map(_named, generator)


def _bubbles(out) -> list[str]:
    return [message["content"] for message in out["chatbot"]["value"]]


@pytest.mark.parametrize(
    "a,b,prompt,key",
    [
        (None, "PETER", "Los", "self_talk_persona_required"),
        ("LEAH", "LEAH", "Los", "self_talk_persona_distinct_required"),
        ("LEAH", "PETER", "  ", "terminal_self_talk_initial_prompt_required"),
    ],
)
def test_an_incomplete_form_only_says_what_is_missing(a, b, prompt, key):
    outputs = list(_run(_controller([], []), a=a, b=b, prompt=prompt))

    assert len(outputs) == 1
    out = outputs[0]
    assert out.pop("self_talk_status") == gr.update(value=TEXTS[key], visible=True)
    # Alles andere bleibt, wie es ist — auch, was schon im Formular steht.
    assert all(update == gr.update() for update in out.values())


def test_the_dialog_replaces_the_form_and_ends_with_the_end_token():
    outputs = list(_run(_controller([["Hallo"]], [["Tschüss ", "_endege", "laende_"]])))

    first, last = outputs[0], outputs[-1]
    assert first["self_talk_group"]["visible"] is False
    assert first["chat_group"]["visible"] is True
    assert first["self_talk_stop_btn"]["visible"] is True
    # Durch das echte `gr.Chatbot`: im Paarformat startete der Dialog nach #61a
    # nicht mehr, und kein Test hatte es gemerkt.
    gr.Chatbot().postprocess(last["chatbot"]["value"])
    assert _bubbles(last) == [
        "Plant ein Picknick",
        "**LEAH**\nHallo",
        "**PETER**\nTschüss",
    ]
    assert last["status_md"]["value"] == TEXTS["self_talk_finished"]
    assert last["self_talk_stop_btn"]["visible"] is False
    assert last["self_talk_again_btn"]["visible"] is True


def test_the_end_token_never_flashes_up_while_it_arrives():
    outputs = list(_run(_controller([["Bis dann ", "_", "ende", "gelaen", "de_"]], [])))

    shown = [text for out in outputs[1:] for text in _bubbles(out)]
    assert not [text for text in shown if "_" in text or "ende" in text]


def test_a_reply_that_is_only_the_end_token_leaves_no_empty_bubble():
    outputs = list(_run(_controller([["Hallo"]], [["_endegelaende_"]])))

    assert _bubbles(outputs[-1]) == ["Plant ein Picknick", "**LEAH**\nHallo"]


def test_there_is_no_limit_on_the_number_of_turns():
    """Entschieden am 2026-12-27: der Dialog geht so lange, wie er braucht."""
    turns = 150
    controller = _controller(
        [["weiter"]] * turns, [["weiter"]] * (turns - 1) + [["fertig _endegelaende_"]]
    )

    last = list(_run(controller))[-1]

    assert len(_bubbles(last)) == 1 + 2 * turns
    assert last["status_md"]["value"] == TEXTS["self_talk_finished"]


def test_stop_works_in_the_middle_of_a_reply_and_keeps_the_dialog():
    """Vorher wirkte der Schalter erst nach dem Beitrag, und einen Knopf gab es
    gar nicht: anhalten hieß, den Dialog wegzuwerfen."""
    session = SessionContext()
    pulled = []

    def endless():
        for number in count(1):
            assert number < 50, "der Stream lief nach dem Stop weiter"
            pulled.append(number)
            yield f"Wort{number} "

    controller = _controller([["Hallo"]], [endless()])
    outputs = []
    for out in _run(controller, session):
        outputs.append(out)
        if len(pulled) == 3:
            controller.stop(session)
    last = outputs[-1]

    assert len(pulled) == 3, "der Stream lief nach dem Stop weiter"
    assert _bubbles(last)[1] == "**LEAH**\nHallo"
    assert _bubbles(last)[2].startswith("**PETER**\nWort1 Wort2 Wort3")
    assert _bubbles(last)[2].endswith(TEXTS["web_stream_stopped_suffix"])
    assert last["status_md"]["value"] == TEXTS["self_talk_stopped"]
    assert last["self_talk_again_btn"]["visible"] is True
    assert session.stream_stop is None


def test_stop_works_before_the_first_word_of_a_reply():
    """Das Modell lädt noch — der Dialog wartet nicht darauf (#113)."""
    session = SessionContext()
    release = threading.Event()
    waited_out = []

    def silent():
        if not release.wait(5):
            waited_out.append(True)
        yield "zu spät"

    controller = _controller([["Hallo"]], [silent()])
    outputs = []
    try:
        for out in _run(controller, session):
            outputs.append(out)
            if _bubbles(out)[-1] == "**PETER**\n…":
                threading.Timer(0.2, controller.stop, [session]).start()
    finally:
        release.set()
    last = outputs[-1]

    assert not waited_out, "Stop hat auf das erste Wort gewartet"
    assert _bubbles(last) == ["Plant ein Picknick", "**LEAH**\nHallo"]
    assert last["status_md"]["value"] == TEXTS["self_talk_stopped"]


@pytest.mark.parametrize(
    "reply,bubbles",
    [
        ([LLM_ERROR_MESSAGE], 2),
        (["Hallo, ich ", LLM_ERROR_MESSAGE], 2),
        ([], 1),
    ],
    ids=["fehler", "fehler_mittendrin", "schweigen"],
)
def test_a_dead_backend_ends_the_dialog(reply, bubbles):
    """Ohne Obergrenze liefe der Fehler sonst im Kreis, so schnell er kann."""
    last = list(_run(_controller([reply] * 5, [reply] * 5)))[-1]

    assert len(_bubbles(last)) == bubbles
    assert last["status_md"]["value"] == TEXTS["self_talk_failed"]


def test_one_silent_turn_does_not_end_the_dialog():
    controller = _controller([["Hallo"], ["Ach so _endegelaende_"]], [[]])

    last = list(_run(controller))[-1]

    assert _bubbles(last)[1:] == ["**LEAH**\nHallo", "**LEAH**\nAch so"]
    assert last["status_md"]["value"] == TEXTS["self_talk_finished"]


def test_new_dialog_brings_the_form_back_without_touching_it():
    out = _named(SelfTalkController.show_form())

    assert out["self_talk_group"]["visible"] is True
    assert out["chat_group"]["visible"] is False
    assert out["self_talk_again_btn"]["visible"] is False


def test_a_long_dialog_keeps_its_task_in_context():
    """Was zuerst herausfiele, ist die erste Nachricht: Auftrag und Schlusswort."""
    factory = factory_double()
    streamer = streamer_double(persona_options={"num_ctx": 2000})
    streamer.stream.side_effect = lambda messages: iter(["bla " * 200])
    factory.get_streamer_for_orchestra.side_effect = None
    factory.get_streamer_for_orchestra.return_value = streamer
    runner = SelfTalkRunner(factory, TEXTS, "LEAH", "PETER", "Plant ein Picknick")

    for _ in range(40):
        runner.run_turn()

    for history in (runner.history_a, runner.history_b):
        assert "Plant ein Picknick" in history[0]["content"]
        assert len(history) < 20


@pytest.mark.parametrize(
    "reply,shown",
    [
        ("Tschüss _endegelaende_", "Tschüss"),
        ("Tschüss **_endegelaende_**", "Tschüss"),
        ("Tschüss _ende_", "Tschüss"),
        ("Tschüss _endeg", "Tschüss"),
        ("Das Wochenende_ist schön", "Das Wochenende_ist schön"),
        ("Am Ende wird alles gut", "Am Ende wird alles gut"),
        ("", ""),
    ],
)
def test_only_the_end_token_is_removed(reply, shown):
    assert without_end_token(reply) == shown
