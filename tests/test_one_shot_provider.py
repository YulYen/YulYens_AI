"""Der Einzelfrage-Weg `AiApiProvider.answer()` — Mail-Adapter und MCP-Server.

Bis 4.0 hingen diese Tests am HTTP-Endpunkt `/ask`. Der ist weg (über HTTP
fragt man `/v1`), der Weg dahinter nicht: Mail und MCP gehen genau hier durch.
Deshalb fragen die Tests ihn jetzt direkt.
"""

import pytest

from yulyen_ai.api.provider import UnknownPersonaError
from yulyen_ai.config.config_singleton import Config
from yulyen_ai.config.personas import get_all_persona_names
from yulyen_ai.core.factory import AppFactory
from yulyen_ai.core.streaming_provider import YulYenStreamingProvider

# Die Live-Fälle (Identität, Portugal, Spahn, fünf Wörter) sind am 2026-11-26
# ins Lab umgezogen (`tests/test_live_api.py` dort): sie prüfen Modell und
# Prompt, nicht diesen Weg.


@pytest.fixture
def provider():
    Config.reset_instance()
    cfg = Config("config.yaml")
    cfg.ensemble = "classic"
    cfg.override("core", {"include_date": False, "backend": "dummy"})
    cfg.override("wiki", {"mode": False})
    yield AppFactory().get_one_shot_provider()
    Config.reset_instance()


def test_an_empty_question_gets_the_hint(provider):
    assert provider.answer("", "PETER") == "Bitte stell mir eine Frage 🙂"


def test_an_unknown_persona_names_the_known_ones(provider):
    with pytest.raises(UnknownPersonaError) as excinfo:
        provider.answer("Hallo?", "UNKNOWN")

    message = str(excinfo.value)
    assert "Unknown persona" in message
    assert "Available personas" in message
    for name in get_all_persona_names():
        assert name in message


def test_persona_name_normalized(provider, monkeypatch):
    """Der Persona-Name wird normalisiert — 'leah' erreicht den Streamer als LEAH."""
    captured: dict[str, str] = {}

    def fake_respond(self, user_input, persona, wiki):
        captured["persona_arg"] = persona
        return f"Persona arg: {persona} | Bot attr: {self.persona}"

    monkeypatch.setattr(YulYenStreamingProvider, "respond_one_shot", fake_respond)

    answer = provider.answer("Wer bist du?", "leah")

    assert "Persona arg: LEAH" in answer
    assert "Bot attr: LEAH" in answer
    assert captured.get("persona_arg") == "LEAH"


def test_one_shot_turns_are_recorded_in_the_store(provider, monkeypatch, tmp_path):
    """Seit #54 ist der Store die Aufzeichnung, nicht mehr die Logdatei.

    Der echte Pfad läuft gegen das Dummy-Backend, nur der Store wird
    untergeschoben — sonst prüfte der Test seine eigene Nachbildung.
    """
    from yulyen_ai.storage import SqliteStore

    store = SqliteStore(tmp_path / "conversations.sqlite3")
    monkeypatch.setattr(AppFactory, "get_store", lambda self: store)

    provider.answer("Wer bist du?", "leah")

    refs = store.list_conversations()
    assert len(refs) == 1, "jede Einzelfrage legt genau ein Gespräch an"
    _ref, messages = store.load(refs[0].id)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "Wer bist du?"
    assert messages[1]["content"] == "ECHO: Wer bist du?"
