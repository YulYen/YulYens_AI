import threading
import time

import pytest

from yulyen_ai.core.dummy_llm_core import DummyLLMCore
from yulyen_ai.core.orchestrator import (
    broadcast_to_ensemble,
    iter_broadcast_events,
    iter_broadcast_events_parallel,
)
from yulyen_ai.core.streaming_provider import YulYenStreamingProvider


class _DummyFactory:
    def __init__(self):
        self._cache: dict[str, YulYenStreamingProvider] = {}

    def get_streamer_for_orchestra(self, persona: str) -> YulYenStreamingProvider:
        if persona not in self._cache:
            self._cache[persona] = YulYenStreamingProvider(
                base_url="",
                persona=persona,
                persona_prompt="",
                persona_options={},
                model_name="dummy",
                llm_core=DummyLLMCore(),
            )
        return self._cache[persona]


def test_broadcast_to_ensemble_collects_dummy_responses():
    factory = _DummyFactory()
    responses = broadcast_to_ensemble(
        factory, "Ping", persona_names=["Alpha", "Beta"], on_token=None
    )

    assert responses == [
        {"persona": "Alpha", "reply": "ECHO: Ping"},
        {"persona": "Beta", "reply": "ECHO: Ping"},
    ]


def test_broadcast_to_ensemble_streams_tokens_in_order():
    factory = _DummyFactory()
    captured: list[tuple[str, str]] = []

    broadcast_to_ensemble(
        factory,
        "Hallo zusammen",
        persona_names=["Gamma", "Delta"],
        on_token=lambda persona, token: captured.append((persona, token)),
    )

    assert captured[0][0] == "Gamma"
    assert captured[-1][0] == "Delta"
    assert all(isinstance(item[1], str) for item in captured)


class _RecordingFactory:
    """Factory whose streamers record the exact messages they receive."""

    def __init__(self):
        self.seen_messages: dict[str, list[dict[str, str]]] = {}

    def get_streamer_for_orchestra(self, persona: str):
        factory = self

        class _Streamer:
            def stream(self, messages):
                factory.seen_messages[persona] = [m.copy() for m in messages]
                yield f"ECHO: {messages[-1]['content']}"

        return _Streamer()


def test_broadcast_passes_context_messages_before_user_prompt():
    factory = _RecordingFactory()
    context = [
        {"role": "system", "content": "Guardrail"},
        {"role": "system", "content": "WIKI SNIPPET"},
    ]

    responses = broadcast_to_ensemble(
        factory,
        "Ping",
        persona_names=["Alpha", "Beta"],
        context_messages=context,
    )

    assert [r["reply"] for r in responses] == ["ECHO: Ping", "ECHO: Ping"]
    for persona in ("Alpha", "Beta"):
        assert factory.seen_messages[persona] == context + [
            {"role": "user", "content": "Ping"}
        ]


def test_broadcast_without_context_messages_sends_only_user_prompt():
    factory = _RecordingFactory()

    broadcast_to_ensemble(factory, "Ping", persona_names=["Alpha"])

    assert factory.seen_messages["Alpha"] == [{"role": "user", "content": "Ping"}]


def test_iter_broadcast_events_yields_tokens_and_done_per_persona():
    factory = _DummyFactory()
    events = list(
        iter_broadcast_events(factory, "Ping", persona_names=["Alpha", "Beta"])
    )

    # Pro Persona: mindestens ein Token-Event, abgeschlossen mit genau einem done.
    done_events = [e for e in events if e["type"] == "done"]
    assert [e["persona"] for e in done_events] == ["Alpha", "Beta"]
    assert all(e["reply"] == "ECHO: Ping" for e in done_events)

    token_events = [e for e in events if e["type"] == "token"]
    assert token_events, "expected streamed token events"
    # Die Token ergeben zusammengesetzt genau die fertige Antwort. Den
    # kumulierten Text trägt das Token-Event bewusst nicht mehr (#64d) — er
    # wurde pro Token neu gebaut und war quadratisch in der Antwortlänge.
    alpha_tokens = [e for e in token_events if e["persona"] == "Alpha"]
    assert "".join(e["token"] for e in alpha_tokens).strip() == "ECHO: Ping"
    assert "reply" not in alpha_tokens[-1]

    # Reihenfolge: alle Alpha-Events kommen vor dem ersten Beta-Event
    personas_seen = [e["persona"] for e in events]
    assert personas_seen.index("Beta") > personas_seen.index("Alpha")
    assert events[-1] == {"type": "done", "persona": "Beta", "reply": "ECHO: Ping"}


def _broadcast_worker_threads() -> list[threading.Thread]:
    return [
        t
        for t in threading.enumerate()
        if t.name.startswith("broadcast-") and t.is_alive()
    ]


def test_parallel_broadcast_completes_every_persona():
    factory = _DummyFactory()
    events = list(
        iter_broadcast_events_parallel(factory, "Ping", persona_names=["Alpha", "Beta"])
    )

    # Ordnungs-unabhängig: pro Persona genau ein done mit vollem Reply …
    done_events = {e["persona"]: e["reply"] for e in events if e["type"] == "done"}
    assert done_events == {"Alpha": "ECHO: Ping", "Beta": "ECHO: Ping"}

    # … und die Token-Events kumulieren pro Persona korrekt.
    for persona in ("Alpha", "Beta"):
        token_events = [
            e for e in events if e["type"] == "token" and e["persona"] == persona
        ]
        assert token_events, f"expected token events for {persona}"
        rebuilt = "".join(e["token"] for e in token_events)
        assert rebuilt.strip() == "ECHO: Ping"
        assert all("reply" not in e for e in token_events)

    assert not _broadcast_worker_threads()


def test_parallel_broadcast_passes_context_messages():
    factory = _RecordingFactory()
    context = [{"role": "system", "content": "WIKI SNIPPET"}]

    events = list(
        iter_broadcast_events_parallel(
            factory, "Ping", persona_names=["Alpha", "Beta"], context_messages=context
        )
    )

    assert {e["persona"] for e in events if e["type"] == "done"} == {"Alpha", "Beta"}
    for persona in ("Alpha", "Beta"):
        assert factory.seen_messages[persona] == context + [
            {"role": "user", "content": "Ping"}
        ]


def test_parallel_broadcast_streams_personas_concurrently():
    """Beide Personas müssen gleichzeitig streamen (sequenziell würde das hängen)."""
    started = {"Alpha": threading.Event(), "Beta": threading.Event()}

    class _LockstepFactory:
        def get_streamer_for_orchestra(self, persona: str):
            other = "Beta" if persona == "Alpha" else "Alpha"

            class _Streamer:
                def stream(self, messages):
                    started[persona].set()
                    yield "x"
                    # Weiter geht es erst, wenn die andere Persona auch streamt.
                    assert started[other].wait(timeout=5)
                    yield "y"

            return _Streamer()

    events = list(
        iter_broadcast_events_parallel(
            _LockstepFactory(), "Ping", persona_names=["Alpha", "Beta"]
        )
    )

    done_events = {e["persona"]: e["reply"] for e in events if e["type"] == "done"}
    assert done_events == {"Alpha": "xy", "Beta": "xy"}


class _EndlessFactory:
    def get_streamer_for_orchestra(self, persona: str):
        class _Streamer:
            def stream(self, messages):
                for i in range(100_000):
                    yield f"t{i}"
                    time.sleep(0.001)

        return _Streamer()


def test_parallel_broadcast_close_stops_all_workers():
    gen = iter_broadcast_events_parallel(
        _EndlessFactory(), "Ping", persona_names=["Alpha", "Beta"]
    )
    first = next(gen)
    assert first["type"] == "token"

    # Simuliert Gradio cancels: Generator schließen → Worker müssen enden.
    gen.close()
    assert not _broadcast_worker_threads()


def test_a_finished_broadcast_leaves_the_callers_kill_switch_alone():
    """Ein normal beendeter Broadcast darf das Event des Aufrufers nicht setzen.

    Vorher benutzte der Generator genau dieses Objekt als sein eigenes
    Abschaltsignal und setzte es im `finally` — auch beim sauberen Ende. Für
    den Aufrufer war „fertig" damit nicht mehr von „abgebrochen" zu
    unterscheiden, und das Ask-All-Fazit (#27) lief hinter dieser Unterscheidung
    still nie an. Ein Aufgerufener fasst den Kill-Switch seines Aufrufers nicht
    an.
    """
    stop = threading.Event()

    events = list(
        iter_broadcast_events_parallel(
            _DummyFactory(), "Ping", persona_names=["Alpha", "Beta"], stop_event=stop
        )
    )

    assert [e for e in events if e["type"] == "done"]
    assert not stop.is_set()


def test_parallel_broadcast_external_stop_event_stops_workers():
    """Kill-Switch von außen (Gradio schließt den Generator beim Cancel nicht)."""
    stop = threading.Event()
    events: list[dict[str, str]] = []

    for event in iter_broadcast_events_parallel(
        _EndlessFactory(), "Ping", persona_names=["Alpha", "Beta"], stop_event=stop
    ):
        events.append(event)
        if sum(1 for e in events if e["type"] == "token") >= 3:
            stop.set()

    # Beide Worker beenden sich nach dem Stop-Signal mit einem done-Event.
    assert sum(1 for e in events if e["type"] == "done") == 2
    assert not _broadcast_worker_threads()


def test_the_kill_switch_works_before_the_first_token():
    """Das Modell lädt noch — kein Worker kommt dazu, den Schalter zu prüfen."""
    release = threading.Event()

    class _SilentFactory:
        def get_streamer_for_orchestra(self, persona: str):
            class _Streamer:
                def stream(self, messages):
                    release.wait(20)
                    yield "zu spät"

            return _Streamer()

    stop = threading.Event()
    stop.set()
    started = time.monotonic()
    try:
        events = list(
            iter_broadcast_events_parallel(
                _SilentFactory(), "Ping", ["Alpha", "Beta"], stop_event=stop
            )
        )
        took = time.monotonic() - started
    finally:
        release.set()

    assert events == []
    assert took < 3


# ---- Ask-All zeichnet nicht auf (#77) -------------------------------------


class _StoreBackedFactory(_DummyFactory):
    """Factory mit echtem Store — wie im Betrieb, nur in einer Temp-Datei."""

    def __init__(self, store):
        super().__init__()
        self.store = store

    def get_streamer_for_orchestra(self, persona):
        streamer = super().get_streamer_for_orchestra(persona)
        streamer.store = self.store
        return streamer

    def open_conversation(self, persona, app, user="local"):
        return self.store.start(user=user, persona=persona, model="dummy", app=app)


def _broadcast_store(tmp_path):
    from yulyen_ai.storage import SqliteStore

    return SqliteStore(tmp_path / "conversations.sqlite3")


@pytest.mark.parametrize(
    "broadcast", [iter_broadcast_events, iter_broadcast_events_parallel]
)
def test_a_broadcast_leaves_no_trace_in_the_store(tmp_path, broadcast):
    """Ask-All zeichnet nicht auf — entschieden am 2026-11-10 (#77).

    Vier parallele Antworten auf eine Frage sind kein „Gespräch mit einer
    Persona", und mehr kennt die Ablage nicht. Der Code tat seit #59 das
    Gegenteil der Doku: je Frage vier Gespräche unter dem Eigentümer `local`,
    mit Anmeldung für niemanden sichtbar, im gemeinsamen Topf mitten im
    Verlauf. Beide Wege stehen hier, weil der parallele ein eigener Codeweg
    ist.
    """
    store = _broadcast_store(tmp_path)
    factory = _StoreBackedFactory(store)

    events = list(broadcast(factory, "Ping", persona_names=["Alpha", "Beta"]))

    assert [e["reply"] for e in events if e["type"] == "done"] == ["ECHO: Ping"] * 2
    assert store.list_conversations() == []
