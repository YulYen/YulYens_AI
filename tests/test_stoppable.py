"""„Stop" wirkt, während der Stream noch auf sein erstes Token wartet (#113)."""

import threading
import time
from collections.abc import Iterator

import pytest

from yulyen_ai.core.llm_core import LLMCore
from yulyen_ai.core.stoppable import iter_until_stopped
from yulyen_ai.core.streaming_provider import YulYenStreamingProvider
from yulyen_ai.ui.session import SessionContext


def _never() -> bool:
    return False


def _wait_until(condition) -> bool:
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def test_without_a_stop_everything_passes_and_the_source_is_closed():
    closed = []

    def source():
        try:
            yield from ["Hallo ", "", "Welt"]
        finally:
            closed.append(True)

    assert list(iter_until_stopped(source(), _never)) == ["Hallo ", "", "Welt"]
    assert closed == [True]


def test_stop_does_not_wait_for_a_silent_source():
    """Und die Quelle wird trotzdem geschlossen, sobald sie sich meldet."""
    stop, release = threading.Event(), threading.Event()
    closed = []

    def source():
        try:
            release.wait(20)
            yield "zu spät"
            yield "viel zu spät"
        finally:
            closed.append(True)

    threading.Timer(0.2, stop.set).start()
    started = time.monotonic()
    try:
        tokens = list(iter_until_stopped(source(), stop.is_set))
        took = time.monotonic() - started
        assert closed == []
    finally:
        release.set()

    assert tokens == []
    assert took < 3
    assert _wait_until(lambda: closed == [True])


def test_the_source_never_runs_ahead_of_its_reader():
    """Sonst meldete ein Runner „fertig", während noch das dritte Wort dasteht."""
    pulled = []

    def source():
        for number in range(10):
            pulled.append(number)
            yield str(number)

    tokens = iter_until_stopped(source(), _never)
    next(tokens)
    next(tokens)
    time.sleep(0.05)
    assert pulled == [0, 1]
    tokens.close()
    assert pulled == [0, 1]


def test_an_error_in_the_source_reaches_the_caller():
    def source():
        yield "Anfang"
        raise ValueError("kaputt")

    tokens = iter_until_stopped(source(), _never)
    assert next(tokens) == "Anfang"
    with pytest.raises(ValueError, match="kaputt"):
        next(tokens)


# ---- Derselbe Streamer, gleich die nächste Frage ---------------------------


class _LoadingCore(LLMCore):
    """Der erste Aufruf hängt, bis das Modell „geladen" ist; danach antwortet es."""

    def __init__(self) -> None:
        self.loaded = threading.Event()
        self.closed: list[str] = []

    def warm_up(self, model_name, options=None, keep_alive=600) -> None:
        raise AssertionError("wird hier nicht gebraucht")

    def stream_chat(
        self, model_name, messages, options=None, keep_alive=600, think=False
    ) -> Iterator[dict]:
        question = messages[-1]["content"]
        try:
            if question == "Erste Frage":
                self.loaded.wait(20)
            for word in ("Antwort auf: ", question):
                yield {"message": {"content": word}}
        finally:
            self.closed.append(question)


def test_the_next_question_can_follow_while_the_old_run_still_hangs():
    """Im Einzelchat lebt der Streamer weiter — anders als bei „Frage an alle".

    Der aufgegebene Lauf hängt also noch am selben Objekt, wenn die nächste
    Frage kommt. Er darf ihr weder Text noch Kennzahlen unterschieben.
    """
    core = _LoadingCore()
    streamer = YulYenStreamingProvider(
        "http://unbenutzt", "LEAH", "", {}, llm_core=core
    )
    session = SessionContext()

    def ask(question, stop):
        messages = [{"role": "user", "content": question}]
        return iter_until_stopped(
            streamer.stream(messages), lambda: session.stop_requested(stop)
        )

    first_stop = session.arm_stream_stop()
    threading.Timer(0.2, session.request_stream_stop).start()
    try:
        assert list(ask("Erste Frage", first_stop)) == []
        session.disarm_stream_stop(first_stop)

        second = ask("Zweite Frage", session.arm_stream_stop())
        reply = next(second)
        # Mitten in der zweiten Antwort meldet sich das Backend zur ersten.
        core.loaded.set()
        assert _wait_until(lambda: core.closed == ["Erste Frage"])
        reply += "".join(second)
    finally:
        core.loaded.set()

    assert reply == "Antwort auf: Zweite Frage"
    assert streamer.last_stream_stats is not None
    assert streamer.last_stream_stats.tokens == 2
    assert core.closed == ["Erste Frage", "Zweite Frage"]
