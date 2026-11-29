import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

from yulyen_ai.config.texts import Texts
from yulyen_ai.ui.terminal_ui import TerminalUI
from yulyen_ai.wiki.lookup import WikiLookup, WikiSnippet

from tests.doubles import factory_double, store_double, streamer_double


def _create_terminal_ui() -> TerminalUI:
    locales_dir = Path(__file__).resolve().parents[1] / "locales"
    catalog = Texts(language="de", locales_dir=locales_dir)
    dummy_config = SimpleNamespace(
        texts=catalog,
        t=catalog.format,
        core={"model_name": "dummy"},
        ui={"experimental": {"broadcast_mode": True}},
        context_management={
            "strategy": "heuristic",
            "karl": {
                "model": "same_as_chat",
                "summary_max_tokens": 512,
                "keep_last_messages": 2,
                "log_dir": "logs",
            },
        },
    )

    # Die Überschriften nennen das gemeinsame Modell, und das kennt seit #105
    # nur die Factory (Profi-Wahl, Ensemble-Modell, core.model_name).
    factory = factory_double()
    factory.default_model.return_value = "dummy"
    return TerminalUI(factory=factory, config=dummy_config, wiki=WikiLookup())


def test_terminal_ui_start_menu_shows_ask_all_when_enabled(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()

    prompts = iter(["exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(prompts))

    ui._start_dialog_flow()

    out = capsys.readouterr().out
    assert ui.texts["terminal_start_menu_ask_all_option"] in out


def test_terminal_ui_trims_history_when_context_is_full(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    ui.bot = "LEAH"
    ui.streamer = streamer_double(persona_options={"num_ctx": "128"})

    ui.history = [
        {"role": "system", "content": "Regeln"},
        {"role": "user", "content": "Alte Frage"},
        {"role": "assistant", "content": "Antwort"},
        {"role": "user", "content": "Neue Frage"},
    ]

    trimmed_history = ui.history[1:].copy()
    calls: dict[str, object] = {}

    def fake_context_near_limit(history, persona_options):  # type: ignore[no-redef]
        calls["context_called"] = True
        return True

    def fake_karl(messages, num_ctx):  # type: ignore[no-redef]
        calls["karl_args"] = (list(messages), num_ctx)
        return trimmed_history

    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.context_near_limit", fake_context_near_limit
    )
    monkeypatch.setattr(
        "yulyen_ai.core.context_utils.karl_prepare_quick_and_dirty", fake_karl
    )

    ui._ensure_context_headroom()

    captured = capsys.readouterr()

    assert calls.get("context_called") is True
    assert calls["karl_args"][1] == 128
    assert ui.history == trimmed_history
    assert "Einen Moment: LEAH holt sich Latte Macchiato ..." in captured.out
    assert "Ältere Nachrichten wurden entfernt" in captured.out


def test_terminal_ui_broadcast_flag_hides_askall(monkeypatch, capsys) -> None:
    locales_dir = Path(__file__).resolve().parents[1] / "locales"
    catalog = Texts(language="de", locales_dir=locales_dir)
    dummy_config = SimpleNamespace(
        texts=catalog,
        t=catalog.format,
        core={"model_name": "dummy"},
        ui={"experimental": {"broadcast_mode": False}},
        context_management={
            "strategy": "heuristic",
            "karl": {
                "model": "same_as_chat",
                "summary_max_tokens": 512,
                "keep_last_messages": 2,
                "log_dir": "logs",
            },
        },
    )

    ui = TerminalUI(
        factory=factory_double(),
        config=dummy_config,
        wiki=WikiLookup(),
    )
    prompts = iter(["4", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(prompts))

    ui._start_dialog_flow()

    out = capsys.readouterr().out
    assert ui.texts["terminal_start_menu_ask_all_option"] not in out
    assert ui.texts["terminal_invalid_selection"] in out


def test_terminal_ui_run_ask_all_flow_calls_broadcast(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    question = "Testfrage"

    monkeypatch.setattr("builtins.input", lambda _: question)

    def fake_broadcast(  # type: ignore[no-redef]
        factory, question_input, on_token, *, context_messages=None
    ):
        assert question_input == question
        # Ohne keyword_finder darf kein Wiki-Kontext mitgegeben werden
        assert context_messages == []
        on_token("LEAH", "Hallo")
        on_token("MAX", "Hi")

    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.broadcast_to_ensemble", fake_broadcast
    )

    ui._run_ask_all_flow()

    out = capsys.readouterr().out
    assert ui.texts["terminal_askall_block_start"] in out
    assert ui.texts["terminal_askall_block_end"] in out
    assert "[LEAH]" in out
    assert "[MAX]" in out


def test_terminal_ui_run_ask_all_flow_passes_wiki_context(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    ui.wiki = WikiLookup(keyword_finder=object())

    monkeypatch.setattr("builtins.input", lambda _: "Frage")
    monkeypatch.setattr(
        "yulyen_ai.wiki.lookup.lookup_wiki_snippet",
        lambda *args, **kwargs: (["🕵️ Hinweis"], [WikiSnippet("Thema", "Snippet")]),
    )

    def fake_inject(history, contexts, guard=None):
        history.append({"role": "system", "content": "WIKI"})

    monkeypatch.setattr("yulyen_ai.ui.terminal_ui.inject_wiki_context", fake_inject)

    captured: dict = {}

    def fake_broadcast(factory, question, on_token, *, context_messages=None):
        captured["context_messages"] = context_messages

    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.broadcast_to_ensemble", fake_broadcast
    )

    ui._run_ask_all_flow()

    out = capsys.readouterr().out
    assert "🕵️ Hinweis" in out
    assert captured["context_messages"] == [{"role": "system", "content": "WIKI"}]


def _answers(monkeypatch, *replies: str) -> None:
    """`input()` der Reihe nach beantworten — Frage, dann das Fazit-Häkchen."""
    it = iter(replies)
    monkeypatch.setattr("builtins.input", lambda _: next(it))


def _broadcast_returning(monkeypatch, *pairs: tuple[str, str]) -> None:
    def fake_broadcast(factory, question, on_token=None, *, context_messages=None):
        return [{"persona": p, "reply": r} for p, r in pairs]

    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.broadcast_to_ensemble", fake_broadcast
    )


def test_terminal_ask_all_asks_no_verdict_by_default(monkeypatch, capsys) -> None:
    """Leere Eingabe heißt Nein — das Fazit kostet einen vollen Modelllauf."""
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    _answers(monkeypatch, "Frage", "")
    _broadcast_returning(monkeypatch, ("LEAH", "A"), ("DORIS", "B"))
    mock_verdict = Mock()
    monkeypatch.setattr("yulyen_ai.ui.terminal_ui.iter_verdict", mock_verdict)

    ui._run_ask_all_flow()

    mock_verdict.assert_not_called()
    assert ui.texts["ask_all_moderator_heading"] not in capsys.readouterr().out


def test_terminal_ask_all_prints_the_verdict_when_asked_for(
    monkeypatch, capsys
) -> None:
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    _answers(monkeypatch, "Frage", "j")
    _broadcast_returning(monkeypatch, ("LEAH", "A"), ("DORIS", "B"))

    captured: dict = {}

    def fake_verdict(factory, question, replies, **kwargs):
        captured["replies"] = replies
        yield {"type": "token", "token": "Einigkeit."}
        yield {"type": "done", "reply": "Einigkeit."}

    monkeypatch.setattr("yulyen_ai.ui.terminal_ui.iter_verdict", fake_verdict)

    ui._run_ask_all_flow()

    out = capsys.readouterr().out
    assert ui.texts["ask_all_moderator_heading"] in out
    assert "Einigkeit." in out
    assert captured["replies"] == {"LEAH": "A", "DORIS": "B"}


def test_terminal_ui_run_ask_all_flow_requires_question(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    monkeypatch.setattr("builtins.input", lambda _: "")
    mock_broadcast = Mock()
    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.broadcast_to_ensemble", mock_broadcast
    )

    ui._run_ask_all_flow()

    out = capsys.readouterr().out
    assert ui.texts["terminal_askall_missing_question"] in out
    mock_broadcast.assert_not_called()


def test_terminal_ui_tts_uses_explicit_persona(monkeypatch) -> None:
    ui = _create_terminal_ui()
    ui.tts_auto_wav_enabled = True
    ui.bot = None
    ui.config = SimpleNamespace(language="de")
    ui.tts_cfg = {
        "enabled": True,
        "features": {"terminal_auto_create_wav": True},
        "voices": {},
    }

    calls: dict[str, object] = {}

    fake_piper = ModuleType("yulyen_ai.tts.piper_tts")
    fake_audio = ModuleType("yulyen_ai.tts.audio_player")

    def fake_create_wav(text, persona, voices_dir, out_wav, tts_cfg, language):
        calls["create"] = {
            "text": text,
            "persona": persona,
            "voices_dir": str(voices_dir),
            "out_wav": str(out_wav),
            "language": language,
        }

    def fake_play_wav(path, block):
        calls["play"] = {"path": str(path), "block": block}

    fake_piper.create_wav = fake_create_wav
    fake_audio.play_wav = fake_play_wav
    monkeypatch.setitem(sys.modules, "yulyen_ai.tts.piper_tts", fake_piper)
    monkeypatch.setitem(sys.modules, "yulyen_ai.tts.audio_player", fake_audio)

    ui._maybe_create_tts_wav("Hallo Selftalk", block=True, persona_name="LEAH")

    assert calls["create"]["persona"] == "LEAH"
    assert calls["create"]["language"] == "de"
    assert calls["play"]["block"] is True


def test_terminal_ui_tts_skips_without_persona(monkeypatch) -> None:
    ui = _create_terminal_ui()
    ui.tts_auto_wav_enabled = True
    ui.bot = None

    create_mock = Mock()
    play_mock = Mock()

    fake_piper = ModuleType("yulyen_ai.tts.piper_tts")
    fake_audio = ModuleType("yulyen_ai.tts.audio_player")
    fake_piper.create_wav = create_mock
    fake_audio.play_wav = play_mock

    monkeypatch.setitem(sys.modules, "yulyen_ai.tts.piper_tts", fake_piper)
    monkeypatch.setitem(sys.modules, "yulyen_ai.tts.audio_player", fake_audio)

    ui._maybe_create_tts_wav("Hallo ohne Persona")

    create_mock.assert_not_called()
    play_mock.assert_not_called()


# ---- Quellen im Terminal (#32a) --------------------------------------------


def _snippet(**kwargs) -> WikiSnippet:
    defaults = {
        "topic": "Deutschland",
        "snippet": "Berlin ist die Hauptstadt.",
        "link": "http://127.0.0.1:8080/wiki/Deutschland",
        "source": "local",
        "full_length": 8432,
    }
    defaults.update(kwargs)
    return WikiSnippet(**defaults)


def test_sources_command_prints_link_length_and_the_injected_text(capsys) -> None:
    ui = _create_terminal_ui()
    ui.last_wiki_snippets = [_snippet()]

    ui._handle_sources_command()

    out = capsys.readouterr().out
    assert "1. Deutschland" in out
    assert "http://127.0.0.1:8080/wiki/Deutschland" in out
    # Gekürzt: beide Zahlen, sonst ist nicht erkennbar, was das Modell nicht sah
    assert "26 von 8432 Zeichen" in out
    assert "gekürzt" in out
    # Der Ausschnitt selbst — der eigentliche Grund für das Kommando
    assert "Berlin ist die Hauptstadt." in out


def test_sources_command_marks_complete_snippets(capsys) -> None:
    ui = _create_terminal_ui()
    ui.last_wiki_snippets = [_snippet(snippet="Kurz.", full_length=5, source="online")]

    ui._handle_sources_command()

    out = capsys.readouterr().out
    assert "vollständig" in out
    assert "gekürzt" not in out


def test_sources_command_says_so_when_nothing_was_injected(capsys) -> None:
    ui = _create_terminal_ui()

    ui._handle_sources_command()

    out = capsys.readouterr().out
    assert ui.texts["terminal_sources_empty"] in out


def test_chat_loop_records_the_injected_snippets(monkeypatch) -> None:
    ui = _create_terminal_ui()
    ui.bot = "LEAH"
    ui.wiki = WikiLookup(keyword_finder=object())
    ui.streamer = streamer_double(stream=lambda messages: iter(["Antwort"]))

    snippets = [_snippet()]
    monkeypatch.setattr(
        "yulyen_ai.wiki.lookup.lookup_wiki_snippet",
        lambda *a, **k: (["hint"], snippets),
    )
    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.inject_wiki_context", lambda *a, **k: None
    )
    monkeypatch.setattr(TerminalUI, "_start_dialog_flow", lambda self: True)
    monkeypatch.setattr(TerminalUI, "_ensure_context_headroom", lambda self: None)
    monkeypatch.setattr(TerminalUI, "_maybe_create_tts_wav", lambda self, reply: None)

    prompts = iter(["Was ist Deutschland?", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(prompts))

    ui.launch()

    assert ui.last_wiki_snippets == snippets


def test_ask_all_flow_records_the_injected_snippets(monkeypatch) -> None:
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    ui.wiki = WikiLookup(keyword_finder=object())

    snippets = [_snippet()]
    monkeypatch.setattr("builtins.input", lambda _: "Frage")
    monkeypatch.setattr(
        "yulyen_ai.wiki.lookup.lookup_wiki_snippet", lambda *a, **k: ([], snippets)
    )
    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.inject_wiki_context", lambda *a, **k: None
    )
    monkeypatch.setattr(
        "yulyen_ai.ui.terminal_ui.broadcast_to_ensemble", lambda *a, **k: None
    )

    ui._run_ask_all_flow()

    assert ui.last_wiki_snippets == snippets


def test_new_conversation_drops_the_recorded_snippets(monkeypatch) -> None:
    ui = _create_terminal_ui()
    ui.last_wiki_snippets = [_snippet()]

    monkeypatch.setattr(TerminalUI, "choose_persona", lambda self: None)
    monkeypatch.setattr(TerminalUI, "print_welcome", lambda self: None)
    monkeypatch.setattr("builtins.input", lambda _: "1")

    ui._start_dialog_flow()

    assert ui.last_wiki_snippets == []


# ---- Datei-Austausch abschaltbar (#54) -------------------------------------


def test_save_command_is_refused_when_the_exchange_is_off(capsys) -> None:
    ui = _create_terminal_ui()
    ui.file_exchange_enabled = False

    ui._handle_save_command("irgendwo.json")

    assert "abgeschaltet" in capsys.readouterr().out


def test_start_menu_hides_loading_when_the_exchange_is_off(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    ui.file_exchange_enabled = False
    monkeypatch.setattr("builtins.input", lambda _: "exit")

    ui._start_dialog_flow()

    out = capsys.readouterr().out
    assert ui.texts["terminal_start_menu_load_option"] not in out
    assert ui.texts["terminal_start_menu_new_option"] in out


def test_start_menu_shows_loading_by_default(monkeypatch, capsys) -> None:
    ui = _create_terminal_ui()
    monkeypatch.setattr("builtins.input", lambda _: "exit")

    ui._start_dialog_flow()

    assert ui.texts["terminal_start_menu_load_option"] in capsys.readouterr().out


# ---- Volltextsuche (#49) ----------------------------------------------------


def _hit(persona="LEAH", snippet="… Kiwix serviert »ZIM« …"):
    from yulyen_ai.storage.store import SearchHit

    return SearchHit(
        conversation_id="c1",
        persona=persona,
        updated_at="2026-09-06T10:11:12",
        title="Was ist Kiwix?",
        role="assistant",
        idx=1,
        snippet=snippet,
    )


def _terminal_with_store(hits=()):
    ui = _create_terminal_ui()
    ui.factory = factory_double()
    store = store_double()
    store.search.return_value = list(hits)
    ui.factory.get_store.return_value = store
    return ui, store


def test_search_command_prints_persona_date_and_the_hit(capsys) -> None:
    ui, _store = _terminal_with_store([_hit()])

    ui._handle_search_command("Kiwix")

    out = capsys.readouterr().out
    assert "LEAH" in out
    assert "2026-09-06 10:11" in out
    assert "ZIM" in out


def test_search_without_a_term_shows_the_usage_and_asks_nothing(capsys) -> None:
    """Eine leere Suche kostet keinen Datenbankzugriff — und sagt, wie es geht."""
    ui, store = _terminal_with_store()

    ui._handle_search_command("   ")

    assert ui.texts["terminal_search_usage"] in capsys.readouterr().out
    store.search.assert_not_called()


def test_search_says_so_when_nothing_matches(capsys) -> None:
    ui, _store = _terminal_with_store([])

    ui._handle_search_command("Rhabarber")

    assert ui.texts["terminal_search_empty"] in capsys.readouterr().out


def test_the_terminal_search_is_not_user_bound(capsys) -> None:
    """Im Terminal gibt es keine Anmeldung, die fehlen könnte (#72).

    Wie `load` und `delete` dort auch: ohne `user` gerufen. Ein gesetzter Wert
    wäre hier eine Schranke gegen die eigenen Gespräche.
    """
    ui, store = _terminal_with_store([])

    ui._handle_search_command("Kiwix")

    assert store.search.call_args.kwargs.get("user") is None
